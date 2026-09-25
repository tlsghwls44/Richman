"""Synthetic-fixture-only OpenDART receipt and raw-content provenance.

This module has no HTTP client, credential handling, provider configuration,
or persistence beyond the existing P2-03 capture tables. Callers inject a
transport whose only job is to return bounded synthetic bytes.
"""

from __future__ import annotations

import io
import json
import re
import stat
import unicodedata
import xml.etree.ElementTree as ElementTree
import zipfile
import zlib
from collections.abc import Mapping
from contextlib import nullcontext
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from enum import StrEnum
from pathlib import PurePosixPath
from types import MappingProxyType
from typing import Protocol, cast, runtime_checkable
from uuid import UUID, uuid4

from pydantic import Field, ValidationInfo, field_validator, model_validator
from sqlalchemy import select
from sqlalchemy.engine import Connection, Engine

from core.market_data.artifact_store import TemporaryLocalArtifactStore
from core.market_data.canonical import canonical_sha256
from core.market_data.capture import (
    CaptureResult,
    capture_raw_artifact,
    preflight_capture_rights,
    request_set_sha256,
)
from core.market_data.contracts import (
    ArtifactCaptureRef,
    ContractModel,
    RequestParameter,
    RightsDecisionCode,
    RightsPolicy,
    SanitizedRequestIdentity,
    SourceResource,
    ValidationDisposition,
    ValidationSeverity,
    evaluate_rights,
)
from core.market_data.persistence import artifact_captures, validation_findings
from core.market_data.validation import (
    SYNTHETIC_VALIDATION_STORAGE,
    ValidationLineageError,
    ValidationReport,
    ValidationRightsDeniedError,
    ValidationRuleResult,
    ValidationSubject,
    _load_capture_and_policy,
    validate_capture,
)

OPENDART_SOURCE_KEY = "opendart_open_api"
OPENDART_RULE_VERSION = "p2-07-v1"
OPENDART_CAPTURE_PURPOSE = "synthetic_fixture_capture"
OPENDART_CAPTURE_STORAGE = SYNTHETIC_VALIDATION_STORAGE
OPENDART_PROVENANCE_PURPOSE = "synthetic_fixture_provenance_read"
OPENDART_PROVENANCE_STORAGE = SYNTHETIC_VALIDATION_STORAGE

# Application safety caps, not provider guarantees.
SEARCH_MAX_RESPONSE_BYTES = 256 * 1024
SEARCH_MAX_RECEIPTS = 100
CONTENT_MAX_RESPONSE_BYTES = 8 * 1024 * 1024
ZIP_MAX_MEMBERS = 32
ZIP_MAX_MEMBER_UNCOMPRESSED_BYTES = 8 * 1024 * 1024
ZIP_MAX_TOTAL_UNCOMPRESSED_BYTES = 32 * 1024 * 1024

OPENDART_LAST_REPRT_AT = "N"
OPENDART_PAGE_NO = 1
OPENDART_PAGE_COUNT = 100
OPENDART_OPERATION_SEARCH = "search_receipts"
OPENDART_OPERATION_CONTENT = "fetch_receipt_content"
OPENDART_RCEPT_NO_INTERNAL_CONTRACT = "14_DIGIT_DISCOVERED_RECEIPT"
OPENDART_RCEPT_NO_WIRE_SPEC_DEBT = "OPEN"
# A future real-transport audit must reopen the public XBRL receipt-number debt.
OPENDART_WITHDRAWAL_CHAIN = "NOT_PROVEN"
OPENDART_WITHDRAWAL_EVIDENCE_DEBT = "OPEN"

_RECEIPT_NUMBER_RE = re.compile(r"^[0-9]{14}$")
_CORP_CODE_RE = re.compile(r"^[0-9]{8}$")
_DATE_TEXT_RE = re.compile(r"^[0-9]{8}$")
_REPORT_CODE_RE = re.compile(r"^[0-9]{5}$")
_DRIVE_PATH_RE = re.compile(r"^[A-Za-z]:")
_SEARCH_ENVELOPE_KEYS = frozenset(
    {"status", "message", "page_no", "page_count", "total_count", "total_page", "list"}
)
_STATUS_ENVELOPE_KEYS = frozenset({"status", "message"})
_RECEIPT_FIELDS = frozenset(
    {
        "corp_code",
        "corp_name",
        "stock_code",
        "corp_cls",
        "report_nm",
        "rcept_no",
        "flr_nm",
        "rcept_dt",
        "rm",
    }
)
_REQUIRED_RECEIPT_FIELDS = frozenset(
    {"corp_code", "corp_name", "report_nm", "rcept_no", "rcept_dt"}
)


class OpenDartResourceKey(StrEnum):
    DISCLOSURE_RECEIPT_SEARCH = "disclosure_receipt_search"
    ORIGINAL_DISCLOSURE_DOCUMENT = "original_disclosure_document"
    RECEIPT_FINANCIAL_XBRL = "receipt_financial_xbrl"


OPENDART_RESOURCE_KEYS = tuple(item.value for item in OpenDartResourceKey)


class OpenDartContentKind(StrEnum):
    DISCLOSURE_DOCUMENT = "DISCLOSURE_DOCUMENT"
    FINANCIAL_XBRL = "FINANCIAL_XBRL"


class OpenDartProviderStatus(StrEnum):
    SUCCESS = "000"
    NO_DATA = "013"
    FILE_ABSENT = "014"
    REQUEST_LIMIT = "020"


class OpenDartDetailType(StrEnum):
    A001 = "A001"
    A002 = "A002"
    A003 = "A003"


class OpenDartResponseClassification(StrEnum):
    VALID_RECEIPTS = "VALID_RECEIPTS"
    NO_DATA = "NO_DATA"
    DISCOVERY_TRUNCATED = "DISCOVERY_TRUNCATED"
    DOCUMENTED_PROVIDER_ERROR = "DOCUMENTED_PROVIDER_ERROR"
    MALFORMED_RESPONSE = "MALFORMED_RESPONSE"
    UNKNOWN_PROVIDER_STATUS = "UNKNOWN_PROVIDER_STATUS"
    VALID_CONTENT = "VALID_CONTENT"
    FILE_ABSENT = "FILE_ABSENT"
    REQUEST_LIMIT = "REQUEST_LIMIT"
    RECEIPT_CONTENT_DRIFT = "RECEIPT_CONTENT_DRIFT"
    OVERSIZED_RESPONSE = "OVERSIZED_RESPONSE"
    TRANSPORT_FAILURE = "TRANSPORT_FAILURE"


_CONTENT_RESOURCE_BY_KIND: Mapping[OpenDartContentKind, OpenDartResourceKey] = MappingProxyType(
    {
        OpenDartContentKind.DISCLOSURE_DOCUMENT: (OpenDartResourceKey.ORIGINAL_DISCLOSURE_DOCUMENT),
        OpenDartContentKind.FINANCIAL_XBRL: OpenDartResourceKey.RECEIPT_FINANCIAL_XBRL,
    }
)


class OpenDartError(RuntimeError):
    """Base symbolic adapter error; provider messages and bytes are excluded."""


class OpenDartRequestError(OpenDartError, ValueError):
    """Raised when a bounded query does not match the v1 request contract."""


class OpenDartLineageError(OpenDartError):
    """Raised when authoritative persisted capture lineage does not match."""


class OpenDartReceiptNotDiscoveredError(OpenDartLineageError):
    """Raised when a receipt number is absent from the authoritative search."""


@dataclass(frozen=True, slots=True)
class OpenDartTransportResponse:
    """Synthetic-only transport response with raw bytes omitted from repr."""

    body: bytes = field(repr=False)

    def __post_init__(self) -> None:
        if not isinstance(self.body, bytes):
            raise TypeError("body must be bytes")


@runtime_checkable
class OpenDartTransport(Protocol):
    """Injected single-attempt transport boundary; no real client is provided."""

    def fetch(self, request: SanitizedRequestIdentity) -> OpenDartTransportResponse:
        """Return one synthetic response for a credential-free request identity."""


class OpenDartReceipt(ContractModel):
    """Exact source evidence for one discovered 14-digit filing receipt."""

    corp_code: str
    corp_name: str
    stock_code: str | None = None
    corp_cls: str | None = None
    report_nm: str
    rcept_no: str
    flr_nm: str | None = None
    rcept_dt: date
    rm_source_text: str | None = None

    @field_validator("corp_code")
    @classmethod
    def validate_corp_code(cls, value: str) -> str:
        if not _CORP_CODE_RE.fullmatch(value):
            raise ValueError("corp_code must contain exactly eight digits")
        return value

    @field_validator("corp_name", "report_nm")
    @classmethod
    def validate_required_source_text(cls, value: str, info: ValidationInfo) -> str:
        if not value.strip():
            name = info.field_name or "source field"
            raise ValueError(f"{name} must not be empty")
        return value

    @field_validator("rcept_no")
    @classmethod
    def validate_rcept_no(cls, value: str) -> str:
        if not _RECEIPT_NUMBER_RE.fullmatch(value):
            raise ValueError("rcept_no must contain exactly fourteen digits")
        return value

    @field_validator("rcept_dt", mode="before")
    @classmethod
    def parse_rcept_dt(cls, value: object) -> date:
        if not isinstance(value, str) or not _DATE_TEXT_RE.fullmatch(value):
            raise ValueError("rcept_dt must use strict YYYYMMDD source text")
        try:
            return date(int(value[0:4]), int(value[4:6]), int(value[6:8]))
        except ValueError:
            raise ValueError("rcept_dt must be a valid calendar date") from None


class OpenDartDiscoveryProvenance(ContractModel):
    """Usable in-memory receipt result tied to an authoritative capture."""

    capture_id: UUID
    run_id: UUID
    policy_version: str
    request_sha256: str
    classification: OpenDartResponseClassification
    corp_code: str
    bgn_de: date
    end_de: date
    pblntf_detail_ty: OpenDartDetailType
    receipts: tuple[OpenDartReceipt, ...] = Field(max_length=SEARCH_MAX_RECEIPTS)
    fetched_at: datetime
    source_revision: None
    evaluation_token: UUID
    validation_rule_set_fingerprint: str

    @field_validator("fetched_at")
    @classmethod
    def require_aware_fetched_at(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("fetched_at must be timezone-aware")
        return value

    @field_validator("validation_rule_set_fingerprint")
    @classmethod
    def validate_rule_fingerprint(cls, value: str) -> str:
        if not re.fullmatch(r"[0-9a-f]{64}", value):
            raise ValueError("validation fingerprint must be SHA-256")
        return value

    @model_validator(mode="after")
    def validate_usable_classification(self) -> OpenDartDiscoveryProvenance:
        if self.classification not in {
            OpenDartResponseClassification.VALID_RECEIPTS,
            OpenDartResponseClassification.NO_DATA,
        }:
            raise ValueError("discovery provenance requires a usable classification")
        if self.classification is OpenDartResponseClassification.NO_DATA and self.receipts:
            raise ValueError("NO_DATA provenance cannot contain receipts")
        if any(receipt.corp_code != self.corp_code for receipt in self.receipts):
            raise ValueError("receipt corp_code must match its discovery query")
        return self


class OpenDartContentProvenance(ContractModel):
    """Bounded receipt filing and raw byte-artifact lineage, without semantics."""

    discovery_capture_id: UUID
    discovery_request_sha256: str
    discovery_policy_version: str
    discovery_evaluation_token: UUID
    discovery_rule_set_fingerprint: str
    content_capture_id: UUID
    content_policy_version: str
    rcept_no: str
    content_kind: OpenDartContentKind
    reprt_code: str | None
    request_sha256: str
    content_sha256: str
    content_length: int = Field(ge=0)
    fetched_at: datetime
    source_revision: None
    evaluation_token: UUID
    validation_rule_set_fingerprint: str

    @field_validator("rcept_no")
    @classmethod
    def validate_receipt_number(cls, value: str) -> str:
        if not _RECEIPT_NUMBER_RE.fullmatch(value):
            raise ValueError("rcept_no must contain exactly fourteen digits")
        return value

    @field_validator("reprt_code")
    @classmethod
    def validate_report_code(cls, value: str | None) -> str | None:
        if value is not None and not _REPORT_CODE_RE.fullmatch(value):
            raise ValueError("reprt_code must contain exactly five digits")
        return value

    @field_validator("fetched_at")
    @classmethod
    def require_aware_fetched_at(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("fetched_at must be timezone-aware")
        return value

    @field_validator(
        "discovery_request_sha256",
        "discovery_rule_set_fingerprint",
        "request_sha256",
        "content_sha256",
        "validation_rule_set_fingerprint",
    )
    @classmethod
    def validate_sha256(cls, value: str, info: ValidationInfo) -> str:
        if not re.fullmatch(r"[0-9a-f]{64}", value):
            name = info.field_name or "digest"
            raise ValueError(f"{name} must be SHA-256")
        return value

    @model_validator(mode="after")
    def validate_content_kind_parameters(self) -> OpenDartContentProvenance:
        if self.content_kind is OpenDartContentKind.DISCLOSURE_DOCUMENT:
            if self.reprt_code is not None:
                raise ValueError("document provenance cannot carry reprt_code")
        elif self.reprt_code is None:
            raise ValueError("XBRL provenance requires reprt_code")
        return self


@dataclass(frozen=True, slots=True)
class OpenDartParsedSearch:
    """Bounded search parse classification without raw payload or provider text."""

    classification: OpenDartResponseClassification
    receipts: tuple[OpenDartReceipt, ...] = ()
    failing_rule_id: str | None = None


@dataclass(frozen=True, slots=True)
class OpenDartDiscoveryOutcome:
    """Search evidence outcome; provenance is present only after VALID replay."""

    request: SanitizedRequestIdentity
    evaluation_token: UUID
    classification: OpenDartResponseClassification
    capture: CaptureResult | None
    validation: ValidationReport | None
    provenance: OpenDartDiscoveryProvenance | None
    transport_attempts: int


@dataclass(frozen=True, slots=True)
class OpenDartContentOutcome:
    """Content evidence outcome; provenance is absent for all fail-closed cases."""

    request: SanitizedRequestIdentity
    evaluation_token: UUID
    classification: OpenDartResponseClassification
    capture: CaptureResult | None
    validation: ValidationReport | None
    provenance: OpenDartContentProvenance | None
    transport_attempts: int


@dataclass(frozen=True, slots=True)
class OpenDartFinancialAuthority:
    """Authoritative P2-07 discovery and FINANCIAL_XBRL evidence for P2-08."""

    receipt: OpenDartReceipt
    discovery_capture: ArtifactCaptureRef
    content_subject: ValidationSubject
    reprt_code: str
    discovery_request: SanitizedRequestIdentity
    discovery_validation: ValidationReport
    content_request: SanitizedRequestIdentity
    content_validation: ValidationReport


@dataclass(frozen=True, slots=True)
class _DiscoveryQuery:
    corp_code: str
    bgn_de: date
    end_de: date
    pblntf_detail_ty: OpenDartDetailType


@dataclass(frozen=True, slots=True)
class _ContentQuery:
    rcept_no: str
    content_kind: OpenDartContentKind
    reprt_code: str | None


@dataclass(frozen=True, slots=True)
class _SearchDocument:
    status: str
    envelope: Mapping[str, object] = field(repr=False)


class _StrictJsonError(ValueError):
    pass


def _duplicate_free_object(pairs: list[tuple[str, object]]) -> dict[str, object]:
    result: dict[str, object] = {}
    for key, value in pairs:
        if key in result:
            raise _StrictJsonError
        result[key] = value
    return result


def _reject_json_constant(_value: str) -> object:
    raise _StrictJsonError


def _decode_json_document(payload: bytes) -> object:
    try:
        text = payload.decode("utf-8", errors="strict")
        return json.loads(
            text,
            object_pairs_hook=_duplicate_free_object,
            parse_constant=_reject_json_constant,
        )
    except (UnicodeDecodeError, json.JSONDecodeError, _StrictJsonError, RecursionError):
        raise ValueError("MALFORMED_RESPONSE") from None


def _require_date(value: date, *, field_name: str) -> date:
    if isinstance(value, datetime) or not isinstance(value, date):
        raise OpenDartRequestError(f"{field_name} must be a date")
    return value


def _discovery_query(
    corp_code: str,
    bgn_de: date,
    end_de: date,
    pblntf_detail_ty: str,
) -> _DiscoveryQuery:
    if not isinstance(corp_code, str) or not _CORP_CODE_RE.fullmatch(corp_code):
        raise OpenDartRequestError("corp_code must contain exactly eight digits")
    beginning = _require_date(bgn_de, field_name="bgn_de")
    ending = _require_date(end_de, field_name="end_de")
    if beginning > ending:
        raise OpenDartRequestError("bgn_de must not be later than end_de")
    # Inclusive ranges contain one more calendar date than the date delta.
    if (ending - beginning).days > 30:
        raise OpenDartRequestError("discovery date window must not exceed 31 inclusive dates")
    if not isinstance(pblntf_detail_ty, str):
        raise OpenDartRequestError("unsupported pblntf_detail_ty")
    try:
        detail_type = OpenDartDetailType(pblntf_detail_ty)
    except ValueError:
        raise OpenDartRequestError("unsupported pblntf_detail_ty") from None
    return _DiscoveryQuery(
        corp_code=corp_code,
        bgn_de=beginning,
        end_de=ending,
        pblntf_detail_ty=detail_type,
    )


def opendart_discovery_request_identity(
    *,
    corp_code: str,
    bgn_de: date,
    end_de: date,
    pblntf_detail_ty: str,
) -> SanitizedRequestIdentity:
    """Build the fixed one-page, credential-free receipt search identity."""

    query = _discovery_query(corp_code, bgn_de, end_de, pblntf_detail_ty)
    return SanitizedRequestIdentity(
        resource=SourceResource(
            source_key=OPENDART_SOURCE_KEY,
            resource_key=OpenDartResourceKey.DISCLOSURE_RECEIPT_SEARCH.value,
        ),
        operation=OPENDART_OPERATION_SEARCH,
        parameters=(
            RequestParameter(name="corp_code", value=query.corp_code),
            RequestParameter(name="bgn_de", value=query.bgn_de.strftime("%Y%m%d")),
            RequestParameter(name="end_de", value=query.end_de.strftime("%Y%m%d")),
            RequestParameter(name="last_reprt_at", value=OPENDART_LAST_REPRT_AT),
            RequestParameter(name="pblntf_detail_ty", value=query.pblntf_detail_ty.value),
            RequestParameter(name="page_no", value=str(OPENDART_PAGE_NO)),
            RequestParameter(name="page_count", value=str(OPENDART_PAGE_COUNT)),
        ),
    )


def opendart_content_request_identity(
    *,
    rcept_no: str,
    content_kind: OpenDartContentKind,
    reprt_code: str | None = None,
) -> SanitizedRequestIdentity:
    """Build one receipt-specific content identity with explicit XBRL report code."""

    query = _content_query(rcept_no, content_kind, reprt_code)
    resource = _CONTENT_RESOURCE_BY_KIND[query.content_kind]
    parameters = [
        RequestParameter(name="rcept_no", value=query.rcept_no),
        RequestParameter(name="content_kind", value=query.content_kind.value),
    ]
    if query.reprt_code is not None:
        parameters.append(RequestParameter(name="reprt_code", value=query.reprt_code))
    return SanitizedRequestIdentity(
        resource=SourceResource(source_key=OPENDART_SOURCE_KEY, resource_key=resource.value),
        operation=OPENDART_OPERATION_CONTENT,
        parameters=tuple(parameters),
    )


def _content_query(
    rcept_no: str,
    content_kind: OpenDartContentKind,
    reprt_code: str | None,
) -> _ContentQuery:
    if not isinstance(rcept_no, str) or not _RECEIPT_NUMBER_RE.fullmatch(rcept_no):
        raise OpenDartRequestError("rcept_no must contain exactly fourteen digits")
    if not isinstance(content_kind, OpenDartContentKind):
        raise OpenDartRequestError("unsupported content_kind")
    if content_kind is OpenDartContentKind.DISCLOSURE_DOCUMENT:
        if reprt_code is not None:
            raise OpenDartRequestError("document content does not accept reprt_code")
    elif (
        reprt_code is None
        or not isinstance(reprt_code, str)
        or not _REPORT_CODE_RE.fullmatch(reprt_code)
    ):
        raise OpenDartRequestError("XBRL content requires a five-digit reprt_code")
    return _ContentQuery(rcept_no, content_kind, reprt_code)


def _search_document(payload: bytes) -> _SearchDocument:
    if not isinstance(payload, bytes):
        raise TypeError("payload must be bytes")
    if len(payload) > SEARCH_MAX_RESPONSE_BYTES:
        raise ValueError("OVERSIZED_RESPONSE")
    document = _decode_json_document(payload)
    if not isinstance(document, dict):
        raise ValueError("MALFORMED_RESPONSE")
    source = cast(dict[object, object], document)
    if not all(isinstance(key, str) for key in source):
        raise ValueError("MALFORMED_RESPONSE")
    status = source.get("status")
    if not isinstance(status, str):
        raise ValueError("MALFORMED_RESPONSE")
    return _SearchDocument(status=status, envelope=cast(Mapping[str, object], source))


def _source_receipt(row: Mapping[str, object], query: _DiscoveryQuery) -> OpenDartReceipt:
    if not _REQUIRED_RECEIPT_FIELDS.issubset(row):
        raise ValueError("MISSING_REQUIRED_FIELDS")
    if not set(row).issubset(_RECEIPT_FIELDS):
        raise ValueError("MALFORMED_RESPONSE")
    for name in _REQUIRED_RECEIPT_FIELDS:
        if not isinstance(row[name], str):
            raise ValueError("MISSING_REQUIRED_FIELDS")
    for name in _RECEIPT_FIELDS - _REQUIRED_RECEIPT_FIELDS:
        if name in row and row[name] is not None and not isinstance(row[name], str):
            raise ValueError("MALFORMED_RESPONSE")
    try:
        receipt = OpenDartReceipt.model_validate(
            {
                "corp_code": row["corp_code"],
                "corp_name": row["corp_name"],
                "stock_code": row.get("stock_code"),
                "corp_cls": row.get("corp_cls"),
                "report_nm": row["report_nm"],
                "rcept_no": row["rcept_no"],
                "flr_nm": row.get("flr_nm"),
                "rcept_dt": row["rcept_dt"],
                "rm_source_text": row.get("rm"),
            }
        )
    except Exception:
        raise ValueError("INVALID_RECEIPT_IDENTITY") from None
    if receipt.corp_code != query.corp_code or not query.bgn_de <= receipt.rcept_dt <= query.end_de:
        raise ValueError("INVALID_RECEIPT_IDENTITY")
    return receipt


def parse_opendart_search_response(
    payload: bytes,
    *,
    corp_code: str,
    bgn_de: date,
    end_de: date,
    pblntf_detail_ty: str,
) -> OpenDartParsedSearch:
    """Classify one bounded documented search response without provider text."""

    query = _discovery_query(corp_code, bgn_de, end_de, pblntf_detail_ty)
    try:
        decoded = _search_document(payload)
    except ValueError as exc:
        reason = str(exc)
        if reason == "OVERSIZED_RESPONSE":
            return OpenDartParsedSearch(OpenDartResponseClassification.OVERSIZED_RESPONSE)
        return OpenDartParsedSearch(
            OpenDartResponseClassification.MALFORMED_RESPONSE,
            failing_rule_id="opendart.search_envelope",
        )

    status = decoded.status
    envelope = decoded.envelope
    if status not in {item.value for item in OpenDartProviderStatus}:
        return OpenDartParsedSearch(
            OpenDartResponseClassification.UNKNOWN_PROVIDER_STATUS,
            failing_rule_id="opendart.search_envelope",
        )
    if status == OpenDartProviderStatus.NO_DATA.value:
        if set(envelope) != _STATUS_ENVELOPE_KEYS or not isinstance(envelope.get("message"), str):
            return OpenDartParsedSearch(
                OpenDartResponseClassification.MALFORMED_RESPONSE,
                failing_rule_id="opendart.search_envelope",
            )
        return OpenDartParsedSearch(OpenDartResponseClassification.NO_DATA)
    if status in {
        OpenDartProviderStatus.FILE_ABSENT.value,
        OpenDartProviderStatus.REQUEST_LIMIT.value,
    }:
        if set(envelope) != _STATUS_ENVELOPE_KEYS or not isinstance(envelope.get("message"), str):
            return OpenDartParsedSearch(
                OpenDartResponseClassification.MALFORMED_RESPONSE,
                failing_rule_id="opendart.search_envelope",
            )
        return OpenDartParsedSearch(
            (
                OpenDartResponseClassification.REQUEST_LIMIT
                if status == OpenDartProviderStatus.REQUEST_LIMIT.value
                else OpenDartResponseClassification.DOCUMENTED_PROVIDER_ERROR
            ),
            failing_rule_id="opendart.search_envelope",
        )
    if set(envelope) != _SEARCH_ENVELOPE_KEYS:
        return OpenDartParsedSearch(
            OpenDartResponseClassification.MALFORMED_RESPONSE,
            failing_rule_id="opendart.search_envelope",
        )
    if not isinstance(envelope.get("message"), str):
        return OpenDartParsedSearch(
            OpenDartResponseClassification.MALFORMED_RESPONSE,
            failing_rule_id="opendart.search_envelope",
        )
    raw_rows = envelope.get("list")
    if not isinstance(raw_rows, list):
        return OpenDartParsedSearch(
            OpenDartResponseClassification.MALFORMED_RESPONSE,
            failing_rule_id="opendart.search_required_fields",
        )
    if len(raw_rows) > SEARCH_MAX_RECEIPTS:
        return OpenDartParsedSearch(
            OpenDartResponseClassification.DISCOVERY_TRUNCATED,
            failing_rule_id="opendart.search_page_completeness",
        )
    if any(
        not isinstance(value, int) or isinstance(value, bool)
        for value in (
            envelope.get("page_no"),
            envelope.get("page_count"),
            envelope.get("total_count"),
            envelope.get("total_page"),
        )
    ):
        return OpenDartParsedSearch(
            OpenDartResponseClassification.MALFORMED_RESPONSE,
            failing_rule_id="opendart.search_required_fields",
        )
    page_no = cast(int, envelope["page_no"])
    page_count = cast(int, envelope["page_count"])
    total_count = cast(int, envelope["total_count"])
    total_page = cast(int, envelope["total_page"])
    if min(page_no, page_count, total_count, total_page) < 0:
        return OpenDartParsedSearch(
            OpenDartResponseClassification.MALFORMED_RESPONSE,
            failing_rule_id="opendart.search_required_fields",
        )

    receipts: list[OpenDartReceipt] = []
    for raw_row in raw_rows:
        if not isinstance(raw_row, dict):
            return OpenDartParsedSearch(
                OpenDartResponseClassification.MALFORMED_RESPONSE,
                failing_rule_id="opendart.search_required_fields",
            )
        try:
            receipts.append(_source_receipt(cast(Mapping[str, object], raw_row), query))
        except ValueError as exc:
            failing_rule = (
                "opendart.search_required_fields"
                if str(exc) == "MISSING_REQUIRED_FIELDS"
                else "opendart.search_receipt_identity"
            )
            return OpenDartParsedSearch(
                OpenDartResponseClassification.MALFORMED_RESPONSE,
                failing_rule_id=failing_rule,
            )
    identifiers = [receipt.rcept_no for receipt in receipts]
    if len(identifiers) != len(set(identifiers)):
        return OpenDartParsedSearch(
            OpenDartResponseClassification.MALFORMED_RESPONSE,
            failing_rule_id="opendart.search_duplicate_receipt",
        )

    complete = (
        page_no == OPENDART_PAGE_NO
        and page_count == OPENDART_PAGE_COUNT
        and total_page == 1
        and total_count == len(receipts)
    )
    if not complete:
        return OpenDartParsedSearch(
            OpenDartResponseClassification.DISCOVERY_TRUNCATED,
            failing_rule_id="opendart.search_page_completeness",
        )
    return OpenDartParsedSearch(
        OpenDartResponseClassification.VALID_RECEIPTS,
        receipts=tuple(receipts),
    )


def _valid_rule_result() -> ValidationRuleResult:
    return ValidationRuleResult(
        severity=ValidationSeverity.INFO,
        disposition=ValidationDisposition.VALID,
        reason_code="VALID-SOURCE-STRUCTURE",
    )


def _rule_result_for_parse(
    parsed: OpenDartParsedSearch,
    *,
    rule_id: str,
) -> ValidationRuleResult:
    if parsed.classification in {
        OpenDartResponseClassification.VALID_RECEIPTS,
        OpenDartResponseClassification.NO_DATA,
    }:
        return _valid_rule_result()
    if parsed.failing_rule_id != rule_id:
        return _valid_rule_result()
    if parsed.classification is OpenDartResponseClassification.DISCOVERY_TRUNCATED:
        return ValidationRuleResult(
            severity=ValidationSeverity.WARNING,
            disposition=ValidationDisposition.QUARANTINED,
            reason_code=parsed.classification.value.replace("_", "-"),
        )
    return ValidationRuleResult(
        severity=ValidationSeverity.CRITICAL,
        disposition=ValidationDisposition.REJECTED,
        reason_code=parsed.classification.value.replace("_", "-"),
    )


OPENDART_SEARCH_VALIDATION_RULE_IDS = (
    "opendart.search_envelope",
    "opendart.search_required_fields",
    "opendart.search_request_binding",
    "opendart.search_receipt_identity",
    "opendart.search_duplicate_receipt",
    "opendart.search_page_completeness",
)
OPENDART_CONTENT_VALIDATION_RULE_IDS = (
    "opendart.content_request_binding",
    "opendart.content_nonempty",
    "opendart.content_container",
    "opendart.content_archive_safety",
)


@dataclass(frozen=True, slots=True)
class OpenDartSearchValidationRule:
    """One immutable P2-07 rule bound to one exact discovery request."""

    rule_id: str
    query: _DiscoveryQuery
    expected_request_sha256: str
    rule_version: str = OPENDART_RULE_VERSION

    def __post_init__(self) -> None:
        if self.rule_id not in OPENDART_SEARCH_VALIDATION_RULE_IDS:
            raise ValueError("unsupported OpenDART search rule")
        if self.rule_version != OPENDART_RULE_VERSION:
            raise ValueError("OpenDART rule version must be p2-07-v1")

    def evaluate(self, subject: ValidationSubject) -> ValidationRuleResult:
        request = opendart_discovery_request_identity(
            corp_code=self.query.corp_code,
            bgn_de=self.query.bgn_de,
            end_de=self.query.end_de,
            pblntf_detail_ty=self.query.pblntf_detail_ty.value,
        )
        if self.rule_id == "opendart.search_request_binding":
            if (
                subject.capture.resource.source_key != OPENDART_SOURCE_KEY
                or subject.capture.resource.resource_key
                != OpenDartResourceKey.DISCLOSURE_RECEIPT_SEARCH.value
                or subject.capture.request_sha256 != self.expected_request_sha256
                or canonical_sha256(request) != self.expected_request_sha256
            ):
                return ValidationRuleResult(
                    severity=ValidationSeverity.CRITICAL,
                    disposition=ValidationDisposition.REJECTED,
                    reason_code="REQUEST-BINDING-MISMATCH",
                )
            return _valid_rule_result()
        parsed = parse_opendart_search_response(
            subject.payload,
            corp_code=self.query.corp_code,
            bgn_de=self.query.bgn_de,
            end_de=self.query.end_de,
            pblntf_detail_ty=self.query.pblntf_detail_ty.value,
        )
        return _rule_result_for_parse(parsed, rule_id=self.rule_id)


def opendart_search_validation_rules(
    *,
    corp_code: str,
    bgn_de: date,
    end_de: date,
    pblntf_detail_ty: str,
) -> tuple[OpenDartSearchValidationRule, ...]:
    query = _discovery_query(corp_code, bgn_de, end_de, pblntf_detail_ty)
    request = opendart_discovery_request_identity(
        corp_code=corp_code,
        bgn_de=bgn_de,
        end_de=end_de,
        pblntf_detail_ty=pblntf_detail_ty,
    )
    digest = canonical_sha256(request)
    return tuple(
        OpenDartSearchValidationRule(rule_id, query, digest)
        for rule_id in OPENDART_SEARCH_VALIDATION_RULE_IDS
    )


def _xml_error_classification(payload: bytes) -> OpenDartResponseClassification | None:
    if not payload.lstrip().startswith(b"<"):
        return None
    upper = payload.upper()
    if b"<!DOCTYPE" in upper or b"<!ENTITY" in upper:
        return OpenDartResponseClassification.MALFORMED_RESPONSE
    try:
        root = ElementTree.fromstring(payload)
    except (ElementTree.ParseError, ValueError):
        return OpenDartResponseClassification.MALFORMED_RESPONSE
    if root.tag != "result" or set(child.tag for child in root) != {"status", "message"}:
        return OpenDartResponseClassification.MALFORMED_RESPONSE
    status_node = root.find("status")
    message_node = root.find("message")
    if status_node is None or message_node is None or not isinstance(status_node.text, str):
        return OpenDartResponseClassification.MALFORMED_RESPONSE
    if not isinstance(message_node.text, str):
        return OpenDartResponseClassification.MALFORMED_RESPONSE
    if status_node.text == OpenDartProviderStatus.FILE_ABSENT.value:
        return OpenDartResponseClassification.FILE_ABSENT
    if status_node.text == OpenDartProviderStatus.REQUEST_LIMIT.value:
        return OpenDartResponseClassification.REQUEST_LIMIT
    if status_node.text not in {
        OpenDartProviderStatus.SUCCESS.value,
        OpenDartProviderStatus.NO_DATA.value,
    }:
        return OpenDartResponseClassification.UNKNOWN_PROVIDER_STATUS
    return OpenDartResponseClassification.MALFORMED_RESPONSE


def _safe_member_path(name: str, *, is_directory: bool) -> str | None:
    if not name or "\x00" in name or "\\" in name or name.startswith("/") or name.startswith("//"):
        return None
    if _DRIVE_PATH_RE.match(name):
        return None
    if name.endswith("/") and not is_directory:
        return None
    raw_parts = name.split("/")
    if is_directory and raw_parts[-1] == "":
        raw_parts = raw_parts[:-1]
    if any(part in {"", ".", ".."} for part in raw_parts):
        return None
    normalized_parts = tuple(unicodedata.normalize("NFC", part) for part in raw_parts)
    normalized = PurePosixPath(*normalized_parts)
    if normalized.is_absolute() or not normalized.parts:
        return None
    return normalized.as_posix()


def _archive_safety_reason(payload: bytes) -> str | None:
    """Inspect a ZIP entirely in memory and return only a symbolic failure."""

    try:
        archive = zipfile.ZipFile(io.BytesIO(payload), mode="r")
    except (zipfile.BadZipFile, OSError, ValueError, zipfile.LargeZipFile):
        return "INVALID_ZIP"
    try:
        with archive:
            members = archive.infolist()
            if not members or not any(not member.is_dir() for member in members):
                return "EMPTY_ARCHIVE"
            if len(members) > ZIP_MAX_MEMBERS:
                return "ZIP_MEMBER_COUNT_LIMIT"
            normalized_names: set[str] = set()
            declared_total = 0
            for member in members:
                normalized_name = _safe_member_path(
                    member.orig_filename,
                    is_directory=member.is_dir(),
                )
                if normalized_name is None:
                    return "UNSAFE_MEMBER_PATH"
                if normalized_name in normalized_names:
                    return "DUPLICATE_NORMALIZED_MEMBER"
                normalized_names.add(normalized_name)
                if (member.external_attr >> 16) & 0o170000 == stat.S_IFLNK:
                    return "SYMLINK_MEMBER"
                if member.flag_bits & 0x41:
                    return "ENCRYPTED_MEMBER"
                if member.file_size < 0 or member.file_size > ZIP_MAX_MEMBER_UNCOMPRESSED_BYTES:
                    return "ZIP_MEMBER_SIZE_LIMIT"
                if member.compress_size < 0:
                    return "INVALID_ZIP"
                declared_total += member.file_size
                if declared_total > ZIP_MAX_TOTAL_UNCOMPRESSED_BYTES:
                    return "ZIP_TOTAL_SIZE_LIMIT"

            actual_total = 0
            for member in members:
                member_bytes = bytearray()
                try:
                    with archive.open(member, mode="r") as content:
                        while True:
                            room = ZIP_MAX_MEMBER_UNCOMPRESSED_BYTES + 1 - len(member_bytes)
                            chunk = content.read(min(64 * 1024, max(room, 1)))
                            if not chunk:
                                break
                            member_bytes.extend(chunk)
                            actual_total += len(chunk)
                            if len(member_bytes) > ZIP_MAX_MEMBER_UNCOMPRESSED_BYTES:
                                return "ZIP_MEMBER_SIZE_LIMIT"
                            if actual_total > ZIP_MAX_TOTAL_UNCOMPRESSED_BYTES:
                                return "ZIP_TOTAL_SIZE_LIMIT"
                except (
                    zipfile.BadZipFile,
                    RuntimeError,
                    OSError,
                    EOFError,
                    ValueError,
                    NotImplementedError,
                    zlib.error,
                ):
                    return "INVALID_ZIP"
                if len(member_bytes) != member.file_size:
                    return "INVALID_ZIP"
                if not member.is_dir() and zipfile.is_zipfile(io.BytesIO(member_bytes)):
                    return "NESTED_ARCHIVE"
            return None
    except (zipfile.BadZipFile, OSError, ValueError):
        return "INVALID_ZIP"


def _content_classification(payload: bytes) -> OpenDartResponseClassification:
    if not payload:
        return OpenDartResponseClassification.MALFORMED_RESPONSE
    provider_error = _xml_error_classification(payload)
    if provider_error is not None:
        return provider_error
    if len(payload) > CONTENT_MAX_RESPONSE_BYTES:
        return OpenDartResponseClassification.OVERSIZED_RESPONSE
    if _archive_safety_reason(payload) is None:
        return OpenDartResponseClassification.VALID_CONTENT
    return OpenDartResponseClassification.MALFORMED_RESPONSE


@dataclass(frozen=True, slots=True)
class OpenDartContentValidationRule:
    """One immutable P2-07 rule bound to one exact receipt content request."""

    rule_id: str
    request: SanitizedRequestIdentity
    rule_version: str = OPENDART_RULE_VERSION

    def __post_init__(self) -> None:
        if self.rule_id not in OPENDART_CONTENT_VALIDATION_RULE_IDS:
            raise ValueError("unsupported OpenDART content rule")
        if self.rule_version != OPENDART_RULE_VERSION:
            raise ValueError("OpenDART rule version must be p2-07-v1")
        parameters = {item.name: item.value for item in self.request.parameters}
        try:
            kind = OpenDartContentKind(parameters["content_kind"])
            canonical_request = opendart_content_request_identity(
                rcept_no=parameters["rcept_no"],
                content_kind=kind,
                reprt_code=parameters.get("reprt_code"),
            )
        except (KeyError, OpenDartRequestError, ValueError):
            raise ValueError("content rule requires a bounded OpenDART request") from None
        if canonical_request != self.request:
            raise ValueError("content rule request identity is not canonical")

    def evaluate(self, subject: ValidationSubject) -> ValidationRuleResult:
        if self.rule_id == "opendart.content_request_binding":
            if (
                subject.capture.resource.source_key != OPENDART_SOURCE_KEY
                or subject.capture.resource.resource_key != self.request.resource.resource_key
                or subject.capture.request_sha256 != canonical_sha256(self.request)
            ):
                return ValidationRuleResult(
                    severity=ValidationSeverity.CRITICAL,
                    disposition=ValidationDisposition.REJECTED,
                    reason_code="REQUEST-BINDING-MISMATCH",
                )
            return _valid_rule_result()
        if self.rule_id == "opendart.content_nonempty":
            if not subject.payload:
                return ValidationRuleResult(
                    severity=ValidationSeverity.ERROR,
                    disposition=ValidationDisposition.REJECTED,
                    reason_code="EMPTY-CONTENT",
                )
            return _valid_rule_result()
        if self.rule_id == "opendart.content_container":
            classification = _xml_error_classification(subject.payload)
            if classification is OpenDartResponseClassification.FILE_ABSENT:
                reason = "FILE_ABSENT"
            elif classification is OpenDartResponseClassification.REQUEST_LIMIT:
                reason = "REQUEST_LIMIT"
            elif classification is OpenDartResponseClassification.UNKNOWN_PROVIDER_STATUS:
                reason = "UNKNOWN_PROVIDER_STATUS"
            elif classification is not None:
                reason = "MALFORMED_RESPONSE"
            elif len(subject.payload) > CONTENT_MAX_RESPONSE_BYTES:
                reason = "OVERSIZED_RESPONSE"
            elif not zipfile.is_zipfile(io.BytesIO(subject.payload)):
                reason = "INVALID_CONTENT_CONTAINER"
            else:
                return _valid_rule_result()
            return ValidationRuleResult(
                severity=ValidationSeverity.CRITICAL,
                disposition=ValidationDisposition.REJECTED,
                reason_code=reason.replace("_", "-"),
            )
        archive_reason = _archive_safety_reason(subject.payload)
        if archive_reason is None:
            return _valid_rule_result()
        return ValidationRuleResult(
            severity=ValidationSeverity.ERROR,
            disposition=ValidationDisposition.REJECTED,
            reason_code=archive_reason.replace("_", "-"),
        )


def opendart_content_validation_rules(
    request: SanitizedRequestIdentity,
) -> tuple[OpenDartContentValidationRule, ...]:
    if not isinstance(request, SanitizedRequestIdentity):
        raise TypeError("request must be a SanitizedRequestIdentity")
    return tuple(
        OpenDartContentValidationRule(rule_id, request)
        for rule_id in OPENDART_CONTENT_VALIDATION_RULE_IDS
    )


def _utc_now() -> datetime:
    """Private trusted UTC clock for fetch timestamps and authoritative reads."""

    return datetime.now(UTC)


def _require_aware(value: datetime, *, field_name: str) -> None:
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError(f"{field_name} must be timezone-aware")


def _read_authoritative_capture(
    *,
    engine: Engine,
    store: TemporaryLocalArtifactStore,
    capture_id: UUID,
    request: SanitizedRequestIdentity,
    expected_run_id: UUID | None = None,
    connection: Connection | None = None,
) -> ValidationSubject:
    """Reload lineage, recheck current provenance rights, and verified-read bytes.

    No caller-supplied rights time or arbitrary request hash is accepted. The
    only accepted request is rebuilt by this module from the original query.
    """

    if not isinstance(engine, Engine):
        raise TypeError("engine must be a SQLAlchemy Engine")
    if not isinstance(store, TemporaryLocalArtifactStore):
        raise TypeError("store must be a TemporaryLocalArtifactStore")
    operation_at = _utc_now()
    _require_aware(operation_at, field_name="operation_at")
    capture, policy = _load_authoritative_capture_lineage(
        engine=engine,
        capture_id=capture_id,
        request=request,
        expected_run_id=expected_run_id,
        connection=connection,
    )
    if operation_at < capture.fetched_at:
        raise OpenDartLineageError("authoritative read time precedes capture time")
    decision = evaluate_rights(
        policy,
        as_of=operation_at,
        purpose=OPENDART_PROVENANCE_PURPOSE,
        storage=OPENDART_PROVENANCE_STORAGE,
    )
    if decision is not RightsDecisionCode.ELIGIBLE:
        raise ValidationRightsDeniedError(decision)
    try:
        payload = store.read(capture.artifact)
    except Exception:
        # Never include store exception text in a typed result or adapter error.
        raise OpenDartLineageError("authoritative raw artifact verification failed") from None
    return ValidationSubject(capture=capture, payload=payload)


def _load_authoritative_capture_lineage(
    *,
    engine: Engine,
    capture_id: UUID,
    request: SanitizedRequestIdentity,
    expected_run_id: UUID | None = None,
    connection: Connection | None = None,
) -> tuple[ArtifactCaptureRef, RightsPolicy]:
    """Load persisted capture lineage and require exact source request binding."""

    if not isinstance(engine, Engine):
        raise TypeError("engine must be a SQLAlchemy Engine")
    try:
        if connection is None:
            with engine.connect() as active_connection:
                capture, policy = _load_capture_and_policy(active_connection, capture_id)
        else:
            capture, policy = _load_capture_and_policy(connection, capture_id)
    except ValidationLineageError:
        raise OpenDartLineageError("authoritative capture lineage is unavailable") from None
    expected_request_hash = canonical_sha256(request)
    if (
        capture.resource.source_key != OPENDART_SOURCE_KEY
        or capture.resource.resource_key != request.resource.resource_key
        or capture.request_sha256 != expected_request_hash
        or capture.run.request_set_sha256 != request_set_sha256((request,))
        or capture.source_revision is not None
        or (expected_run_id is not None and capture.run.run_id != expected_run_id)
    ):
        raise OpenDartLineageError("authoritative capture request binding mismatch")
    return capture, policy


def _require_authoritative_capture_binding(
    *,
    engine: Engine,
    capture_id: UUID,
    request: SanitizedRequestIdentity,
    connection: Connection | None = None,
) -> ArtifactCaptureRef:
    """Check persisted request/capture binding before exact validation replay."""

    capture, _policy = _load_authoritative_capture_lineage(
        engine=engine,
        capture_id=capture_id,
        request=request,
        connection=connection,
    )
    return capture


def _discovery_provenance(
    *,
    subject: ValidationSubject,
    query: _DiscoveryQuery,
    parsed: OpenDartParsedSearch,
    validation: ValidationReport,
) -> OpenDartDiscoveryProvenance:
    return OpenDartDiscoveryProvenance(
        capture_id=subject.capture.capture_id,
        run_id=subject.capture.run.run_id,
        policy_version=subject.capture.run.policy.policy_version,
        request_sha256=subject.capture.request_sha256,
        classification=parsed.classification,
        corp_code=query.corp_code,
        bgn_de=query.bgn_de,
        end_de=query.end_de,
        pblntf_detail_ty=query.pblntf_detail_ty,
        receipts=parsed.receipts,
        fetched_at=subject.capture.fetched_at,
        source_revision=None,
        evaluation_token=validation.evaluation_token,
        validation_rule_set_fingerprint=validation.rule_set_fingerprint,
    )


def discover_opendart_receipts(
    *,
    engine: Engine,
    store: TemporaryLocalArtifactStore,
    transport: OpenDartTransport,
    run_id: UUID,
    capture_id: UUID,
    corp_code: str,
    bgn_de: date,
    end_de: date,
    pblntf_detail_ty: str,
    evaluation_token: UUID | None = None,
) -> OpenDartDiscoveryOutcome:
    """Attempt one bounded synthetic receipt search and preserve validation evidence."""

    if not isinstance(transport, OpenDartTransport):
        raise TypeError("transport must implement OpenDartTransport.fetch")
    if not isinstance(run_id, UUID) or not isinstance(capture_id, UUID):
        raise TypeError("run_id and capture_id must be UUID values")
    query = _discovery_query(corp_code, bgn_de, end_de, pblntf_detail_ty)
    request = opendart_discovery_request_identity(
        corp_code=corp_code,
        bgn_de=bgn_de,
        end_de=end_de,
        pblntf_detail_ty=pblntf_detail_ty,
    )
    rules = opendart_search_validation_rules(
        corp_code=corp_code,
        bgn_de=bgn_de,
        end_de=end_de,
        pblntf_detail_ty=pblntf_detail_ty,
    )
    token = uuid4() if evaluation_token is None else evaluation_token
    if not isinstance(token, UUID):
        raise TypeError("evaluation_token must be a UUID")
    request_set = (request,)

    preflight_capture_rights(
        engine=engine,
        run_id=run_id,
        request=request,
        request_set=request_set,
        purpose=OPENDART_CAPTURE_PURPOSE,
        storage=OPENDART_CAPTURE_STORAGE,
    )
    try:
        response = transport.fetch(request)
    except Exception:
        return OpenDartDiscoveryOutcome(
            request, token, OpenDartResponseClassification.TRANSPORT_FAILURE, None, None, None, 1
        )
    if not isinstance(response, OpenDartTransportResponse):
        return OpenDartDiscoveryOutcome(
            request, token, OpenDartResponseClassification.TRANSPORT_FAILURE, None, None, None, 1
        )
    if len(response.body) > SEARCH_MAX_RESPONSE_BYTES:
        return OpenDartDiscoveryOutcome(
            request, token, OpenDartResponseClassification.OVERSIZED_RESPONSE, None, None, None, 1
        )

    fetched_at = _utc_now()
    _require_aware(fetched_at, field_name="fetched_at")
    capture = capture_raw_artifact(
        engine=engine,
        store=store,
        run_id=run_id,
        capture_id=capture_id,
        request=request,
        request_set=request_set,
        payload=response.body,
        fetched_at=fetched_at,
        purpose=OPENDART_CAPTURE_PURPOSE,
        storage=OPENDART_CAPTURE_STORAGE,
        source_revision=None,
        artifact_format="json",
    )
    validation = validate_capture(
        engine=engine,
        store=store,
        capture_id=capture_id,
        evaluation_token=token,
        rules=rules,
    )
    parsed = parse_opendart_search_response(
        response.body,
        corp_code=corp_code,
        bgn_de=bgn_de,
        end_de=end_de,
        pblntf_detail_ty=pblntf_detail_ty,
    )
    provenance: OpenDartDiscoveryProvenance | None = None
    if (
        validation.aggregate_disposition is ValidationDisposition.VALID
        and parsed.classification
        in {OpenDartResponseClassification.VALID_RECEIPTS, OpenDartResponseClassification.NO_DATA}
    ):
        authoritative = _read_authoritative_capture(
            engine=engine,
            store=store,
            capture_id=capture_id,
            request=request,
            expected_run_id=run_id,
        )
        authoritative_parse = parse_opendart_search_response(
            authoritative.payload,
            corp_code=corp_code,
            bgn_de=bgn_de,
            end_de=end_de,
            pblntf_detail_ty=pblntf_detail_ty,
        )
        if authoritative_parse != parsed:
            raise OpenDartLineageError("authoritative discovery replay changed")
        provenance = _discovery_provenance(
            subject=authoritative,
            query=query,
            parsed=authoritative_parse,
            validation=validation,
        )
    return OpenDartDiscoveryOutcome(
        request=request,
        evaluation_token=token,
        classification=parsed.classification,
        capture=capture,
        validation=validation,
        provenance=provenance,
        transport_attempts=1,
    )


def _prior_content_drift_exists(
    engine: Engine,
    *,
    capture: ArtifactCaptureRef,
    connection: Connection | None = None,
) -> bool:
    expected_rule_ids = set(OPENDART_CONTENT_VALIDATION_RULE_IDS)
    transaction = engine.connect() if connection is None else nullcontext(connection)
    with transaction as active_connection:
        rows = active_connection.execute(
            select(
                artifact_captures.c.content_sha256,
                artifact_captures.c.content_length,
                validation_findings.c.capture_id,
                validation_findings.c.rule_id,
                validation_findings.c.disposition,
                validation_findings.c.evaluated_at,
            )
            .select_from(
                artifact_captures.join(
                    validation_findings,
                    (artifact_captures.c.capture_id == validation_findings.c.capture_id)
                    & (artifact_captures.c.content_sha256 == validation_findings.c.content_sha256)
                    & (artifact_captures.c.content_length == validation_findings.c.content_length),
                )
            )
            .where(
                artifact_captures.c.source_key == capture.resource.source_key,
                artifact_captures.c.resource_key == capture.resource.resource_key,
                artifact_captures.c.request_sha256 == capture.request_sha256,
                artifact_captures.c.capture_id != capture.capture_id,
                validation_findings.c.rule_version == OPENDART_RULE_VERSION,
                validation_findings.c.rule_id.in_(OPENDART_CONTENT_VALIDATION_RULE_IDS),
            )
        ).all()

    # All configured findings from one validation call share evaluated_at.
    # The existing append-only schema has no separate evaluation header, so use
    # that cohort and require every exact P2-07 content rule to be VALID.
    findings_by_evaluation: dict[tuple[UUID, datetime], dict[str, set[str]]] = {}
    artifact_by_capture: dict[UUID, tuple[str, int]] = {}
    for row in rows:
        artifact_by_capture[row.capture_id] = (row.content_sha256, row.content_length)
        evaluation_key = (row.capture_id, row.evaluated_at)
        rule_dispositions = findings_by_evaluation.setdefault(evaluation_key, {})
        rule_dispositions.setdefault(row.rule_id, set()).add(row.disposition)

    valid_baseline_ids = {
        capture_id
        for (capture_id, _evaluated_at), rule_dispositions in findings_by_evaluation.items()
        if set(rule_dispositions) == expected_rule_ids
        and all(
            dispositions == {ValidationDisposition.VALID.value}
            for dispositions in rule_dispositions.values()
        )
    }
    return any(
        artifact_by_capture[capture_id]
        != (capture.artifact.content_sha256, capture.artifact.content_length)
        for capture_id in valid_baseline_ids
    )


def fetch_opendart_receipt_content(
    *,
    engine: Engine,
    store: TemporaryLocalArtifactStore,
    transport: OpenDartTransport,
    discovery_capture_id: UUID,
    discovery_corp_code: str,
    discovery_bgn_de: date,
    discovery_end_de: date,
    discovery_pblntf_detail_ty: str,
    discovery_evaluation_token: UUID,
    content_run_id: UUID,
    content_capture_id: UUID,
    rcept_no: str,
    content_kind: OpenDartContentKind,
    reprt_code: str | None = None,
    content_evaluation_token: UUID | None = None,
) -> OpenDartContentOutcome:
    """Fetch content only after rights-aware discovery replay proves the receipt."""

    if not isinstance(transport, OpenDartTransport):
        raise TypeError("transport must implement OpenDartTransport.fetch")
    if not isinstance(discovery_capture_id, UUID):
        raise TypeError("discovery_capture_id must be a UUID")
    if not isinstance(content_run_id, UUID) or not isinstance(content_capture_id, UUID):
        raise TypeError("content_run_id and content_capture_id must be UUID values")
    if not isinstance(discovery_evaluation_token, UUID):
        raise TypeError("discovery_evaluation_token must be a UUID")

    discovery_query = _discovery_query(
        discovery_corp_code,
        discovery_bgn_de,
        discovery_end_de,
        discovery_pblntf_detail_ty,
    )
    discovery_request = opendart_discovery_request_identity(
        corp_code=discovery_corp_code,
        bgn_de=discovery_bgn_de,
        end_de=discovery_end_de,
        pblntf_detail_ty=discovery_pblntf_detail_ty,
    )
    discovery_rules = opendart_search_validation_rules(
        corp_code=discovery_corp_code,
        bgn_de=discovery_bgn_de,
        end_de=discovery_end_de,
        pblntf_detail_ty=discovery_pblntf_detail_ty,
    )
    discovery_capture = _require_authoritative_capture_binding(
        engine=engine,
        capture_id=discovery_capture_id,
        request=discovery_request,
    )
    discovery_report = validate_capture(
        engine=engine,
        store=store,
        capture_id=discovery_capture_id,
        evaluation_token=discovery_evaluation_token,
        rules=discovery_rules,
    )
    if discovery_report.aggregate_disposition is not ValidationDisposition.VALID:
        raise OpenDartLineageError("discovery validation is not usable")
    # Re-read through the authoritative helper after exact P2-07 validation replay.
    discovery_subject = _read_authoritative_capture(
        engine=engine,
        store=store,
        capture_id=discovery_capture_id,
        request=discovery_request,
        expected_run_id=discovery_capture.run.run_id,
    )
    discovered = parse_opendart_search_response(
        discovery_subject.payload,
        corp_code=discovery_query.corp_code,
        bgn_de=discovery_query.bgn_de,
        end_de=discovery_query.end_de,
        pblntf_detail_ty=discovery_query.pblntf_detail_ty.value,
    )
    if discovered.classification not in {
        OpenDartResponseClassification.VALID_RECEIPTS,
        OpenDartResponseClassification.NO_DATA,
    }:
        raise OpenDartLineageError("discovery response is not complete and usable")
    if not any(receipt.rcept_no == rcept_no for receipt in discovered.receipts):
        raise OpenDartReceiptNotDiscoveredError("rcept_no is absent from authoritative discovery")
    content_query = _content_query(rcept_no, content_kind, reprt_code)
    content_request = opendart_content_request_identity(
        rcept_no=content_query.rcept_no,
        content_kind=content_query.content_kind,
        reprt_code=content_query.reprt_code,
    )
    if content_run_id == discovery_subject.capture.run.run_id:
        raise OpenDartLineageError("discovery and content require separate immutable runs")

    token = uuid4() if content_evaluation_token is None else content_evaluation_token
    if not isinstance(token, UUID):
        raise TypeError("content_evaluation_token must be a UUID")
    request_set = (content_request,)
    preflight_capture_rights(
        engine=engine,
        run_id=content_run_id,
        request=content_request,
        request_set=request_set,
        purpose=OPENDART_CAPTURE_PURPOSE,
        storage=OPENDART_CAPTURE_STORAGE,
    )
    try:
        response = transport.fetch(content_request)
    except Exception:
        return OpenDartContentOutcome(
            content_request,
            token,
            OpenDartResponseClassification.TRANSPORT_FAILURE,
            None,
            None,
            None,
            1,
        )
    if not isinstance(response, OpenDartTransportResponse):
        return OpenDartContentOutcome(
            content_request,
            token,
            OpenDartResponseClassification.TRANSPORT_FAILURE,
            None,
            None,
            None,
            1,
        )
    if len(response.body) > CONTENT_MAX_RESPONSE_BYTES:
        return OpenDartContentOutcome(
            content_request,
            token,
            OpenDartResponseClassification.OVERSIZED_RESPONSE,
            None,
            None,
            None,
            1,
        )

    fetched_at = _utc_now()
    _require_aware(fetched_at, field_name="fetched_at")
    capture = capture_raw_artifact(
        engine=engine,
        store=store,
        run_id=content_run_id,
        capture_id=content_capture_id,
        request=content_request,
        request_set=request_set,
        payload=response.body,
        fetched_at=fetched_at,
        purpose=OPENDART_CAPTURE_PURPOSE,
        storage=OPENDART_CAPTURE_STORAGE,
        source_revision=None,
        artifact_format="zip_or_xml",
    )
    content_rules = opendart_content_validation_rules(content_request)
    content_report = validate_capture(
        engine=engine,
        store=store,
        capture_id=content_capture_id,
        evaluation_token=token,
        rules=content_rules,
    )
    classification = _content_classification(response.body)
    provenance: OpenDartContentProvenance | None = None
    if content_report.aggregate_disposition is ValidationDisposition.VALID:
        authoritative = _read_authoritative_capture(
            engine=engine,
            store=store,
            capture_id=content_capture_id,
            request=content_request,
            expected_run_id=content_run_id,
        )
        authoritative_classification = _content_classification(authoritative.payload)
        if authoritative_classification is not OpenDartResponseClassification.VALID_CONTENT:
            raise OpenDartLineageError("authoritative content replay changed")
        if _prior_content_drift_exists(engine, capture=authoritative.capture):
            classification = OpenDartResponseClassification.RECEIPT_CONTENT_DRIFT
        else:
            provenance = OpenDartContentProvenance(
                discovery_capture_id=discovery_subject.capture.capture_id,
                discovery_request_sha256=discovery_subject.capture.request_sha256,
                discovery_policy_version=discovery_subject.capture.run.policy.policy_version,
                discovery_evaluation_token=discovery_report.evaluation_token,
                discovery_rule_set_fingerprint=discovery_report.rule_set_fingerprint,
                content_capture_id=authoritative.capture.capture_id,
                content_policy_version=authoritative.capture.run.policy.policy_version,
                rcept_no=content_query.rcept_no,
                content_kind=content_query.content_kind,
                reprt_code=content_query.reprt_code,
                request_sha256=authoritative.capture.request_sha256,
                content_sha256=authoritative.capture.artifact.content_sha256,
                content_length=authoritative.capture.artifact.content_length,
                fetched_at=authoritative.capture.fetched_at,
                source_revision=None,
                evaluation_token=content_report.evaluation_token,
                validation_rule_set_fingerprint=content_report.rule_set_fingerprint,
            )
    return OpenDartContentOutcome(
        request=content_request,
        evaluation_token=token,
        classification=classification,
        capture=capture,
        validation=content_report,
        provenance=provenance,
        transport_attempts=1,
    )


def read_opendart_financial_authority(
    *,
    engine: Engine,
    store: TemporaryLocalArtifactStore,
    discovery_capture_id: UUID,
    discovery_corp_code: str,
    discovery_bgn_de: date,
    discovery_end_de: date,
    discovery_pblntf_detail_ty: str,
    discovery_evaluation_token: UUID,
    rcept_no: str,
    reprt_code: str,
    content_capture_id: UUID,
    content_evaluation_token: UUID,
    connection: Connection | None = None,
) -> OpenDartFinancialAuthority:
    """Replay P2-07 authority for one discovered FINANCIAL_XBRL capture.

    The caller supplies only database identifiers and the original bounded
    query fields. Bytes, receipt models, validation reports, and provenance
    objects are always rederived from persisted P2-07 evidence.
    """

    if not isinstance(discovery_capture_id, UUID) or not isinstance(content_capture_id, UUID):
        raise TypeError("capture identifiers must be UUID values")
    if not isinstance(discovery_evaluation_token, UUID) or not isinstance(
        content_evaluation_token, UUID
    ):
        raise TypeError("validation evaluation tokens must be UUID values")
    if connection is not None and not isinstance(connection, Connection):
        raise TypeError("connection must be a SQLAlchemy Connection")

    discovery_query = _discovery_query(
        discovery_corp_code,
        discovery_bgn_de,
        discovery_end_de,
        discovery_pblntf_detail_ty,
    )
    discovery_request = opendart_discovery_request_identity(
        corp_code=discovery_corp_code,
        bgn_de=discovery_bgn_de,
        end_de=discovery_end_de,
        pblntf_detail_ty=discovery_pblntf_detail_ty,
    )
    discovery_capture = _require_authoritative_capture_binding(
        engine=engine,
        capture_id=discovery_capture_id,
        request=discovery_request,
        connection=connection,
    )
    discovery_validation = validate_capture(
        engine=engine,
        store=store,
        capture_id=discovery_capture_id,
        evaluation_token=discovery_evaluation_token,
        rules=opendart_search_validation_rules(
            corp_code=discovery_corp_code,
            bgn_de=discovery_bgn_de,
            end_de=discovery_end_de,
            pblntf_detail_ty=discovery_pblntf_detail_ty,
        ),
        connection=connection,
    )
    if (
        discovery_validation.aggregate_disposition is not ValidationDisposition.VALID
        or discovery_validation.capture_id != discovery_capture.capture_id
        or discovery_validation.artifact != discovery_capture.artifact
    ):
        raise OpenDartLineageError("discovery validation is not usable")
    discovery_subject = _read_authoritative_capture(
        engine=engine,
        store=store,
        capture_id=discovery_capture_id,
        request=discovery_request,
        expected_run_id=discovery_capture.run.run_id,
        connection=connection,
    )
    parsed_discovery = parse_opendart_search_response(
        discovery_subject.payload,
        corp_code=discovery_query.corp_code,
        bgn_de=discovery_query.bgn_de,
        end_de=discovery_query.end_de,
        pblntf_detail_ty=discovery_query.pblntf_detail_ty.value,
    )
    if parsed_discovery.classification is not OpenDartResponseClassification.VALID_RECEIPTS:
        raise OpenDartLineageError("discovery response does not contain usable receipts")
    matches = tuple(
        receipt for receipt in parsed_discovery.receipts if receipt.rcept_no == rcept_no
    )
    if not matches:
        raise OpenDartReceiptNotDiscoveredError("rcept_no is absent from authoritative discovery")
    if len(matches) != 1:
        raise OpenDartLineageError("authoritative discovery contains an ambiguous receipt")
    receipt = matches[0]

    content_request = opendart_content_request_identity(
        rcept_no=rcept_no,
        content_kind=OpenDartContentKind.FINANCIAL_XBRL,
        reprt_code=reprt_code,
    )
    content_capture = _require_authoritative_capture_binding(
        engine=engine,
        capture_id=content_capture_id,
        request=content_request,
        connection=connection,
    )
    if content_capture.run.run_id == discovery_subject.capture.run.run_id:
        raise OpenDartLineageError("discovery and content require separate immutable runs")
    content_validation = validate_capture(
        engine=engine,
        store=store,
        capture_id=content_capture_id,
        evaluation_token=content_evaluation_token,
        rules=opendart_content_validation_rules(content_request),
        connection=connection,
    )
    if (
        content_validation.aggregate_disposition is not ValidationDisposition.VALID
        or content_validation.capture_id != content_capture.capture_id
        or content_validation.artifact != content_capture.artifact
    ):
        raise OpenDartLineageError("content validation is not usable")
    content_subject = _read_authoritative_capture(
        engine=engine,
        store=store,
        capture_id=content_capture_id,
        request=content_request,
        expected_run_id=content_capture.run.run_id,
        connection=connection,
    )
    if (
        _content_classification(content_subject.payload)
        is not OpenDartResponseClassification.VALID_CONTENT
    ):
        raise OpenDartLineageError("authoritative financial content is not structurally valid")
    if _prior_content_drift_exists(engine, capture=content_subject.capture, connection=connection):
        raise OpenDartLineageError("receipt financial content drift was detected")

    return OpenDartFinancialAuthority(
        receipt=receipt,
        discovery_capture=discovery_subject.capture,
        content_subject=content_subject,
        reprt_code=reprt_code,
        discovery_request=discovery_request,
        discovery_validation=discovery_validation,
        content_request=content_request,
        content_validation=content_validation,
    )


__all__ = [
    "CONTENT_MAX_RESPONSE_BYTES",
    "OPENDART_CAPTURE_PURPOSE",
    "OPENDART_CAPTURE_STORAGE",
    "OPENDART_CONTENT_VALIDATION_RULE_IDS",
    "OPENDART_LAST_REPRT_AT",
    "OPENDART_OPERATION_CONTENT",
    "OPENDART_OPERATION_SEARCH",
    "OPENDART_PAGE_COUNT",
    "OPENDART_PAGE_NO",
    "OPENDART_PROVENANCE_PURPOSE",
    "OPENDART_PROVENANCE_STORAGE",
    "OPENDART_RESOURCE_KEYS",
    "OPENDART_RCEPT_NO_INTERNAL_CONTRACT",
    "OPENDART_RCEPT_NO_WIRE_SPEC_DEBT",
    "OPENDART_RULE_VERSION",
    "OPENDART_SEARCH_VALIDATION_RULE_IDS",
    "OPENDART_SOURCE_KEY",
    "OPENDART_WITHDRAWAL_CHAIN",
    "OPENDART_WITHDRAWAL_EVIDENCE_DEBT",
    "OpenDartContentKind",
    "OpenDartContentOutcome",
    "OpenDartContentProvenance",
    "OpenDartContentValidationRule",
    "OpenDartFinancialAuthority",
    "OpenDartDetailType",
    "OpenDartDiscoveryOutcome",
    "OpenDartDiscoveryProvenance",
    "OpenDartError",
    "OpenDartLineageError",
    "OpenDartReceipt",
    "OpenDartReceiptNotDiscoveredError",
    "OpenDartRequestError",
    "OpenDartResourceKey",
    "OpenDartResponseClassification",
    "OpenDartSearchValidationRule",
    "OpenDartTransport",
    "OpenDartTransportResponse",
    "SEARCH_MAX_RECEIPTS",
    "SEARCH_MAX_RESPONSE_BYTES",
    "ZIP_MAX_MEMBERS",
    "ZIP_MAX_MEMBER_UNCOMPRESSED_BYTES",
    "ZIP_MAX_TOTAL_UNCOMPRESSED_BYTES",
    "discover_opendart_receipts",
    "fetch_opendart_receipt_content",
    "opendart_content_request_identity",
    "opendart_content_validation_rules",
    "opendart_discovery_request_identity",
    "opendart_search_validation_rules",
    "parse_opendart_search_response",
    "read_opendart_financial_authority",
]
