"""Synthetic-only KRX bounded adapter over the documented success contract.

The adapter deliberately has no real HTTP implementation. A caller injects a
transport that returns a synthetic ``KrxTransportResponse``. The parser only
understands the documented JSON success envelope::

    {"OutBlock_1": [{...}, ...]}

Undocumented provider error bodies are never decoded into fields, codes, or
messages. A non-success HTTP status is classified from the transport outcome;
an HTTP 200 response that is not the pinned success envelope fails closed.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from enum import StrEnum
from types import MappingProxyType
from typing import Protocol, cast, runtime_checkable
from uuid import UUID, uuid4

from sqlalchemy.engine import Engine

from core.market_data.artifact_store import TemporaryLocalArtifactStore
from core.market_data.capture import (
    CaptureResult,
    capture_raw_artifact,
    preflight_capture_rights,
)
from core.market_data.contracts import (
    RequestParameter,
    SanitizedRequestIdentity,
    SourceResource,
    ValidationDisposition,
    ValidationSeverity,
)
from core.market_data.validation import (
    SYNTHETIC_VALIDATION_STORAGE,
    ValidationReport,
    ValidationRuleResult,
    ValidationSubject,
    validate_capture,
)

KRX_SOURCE_KEY = "krx_open_api"
KRX_RULE_VERSION = "p2-05-v1"
KRX_CAPTURE_PURPOSE = "synthetic_fixture_capture"
KRX_CAPTURE_STORAGE = SYNTHETIC_VALIDATION_STORAGE
KRX_SUCCESS_ROW_CONTAINER = "OutBlock_1"
KRX_REQUEST_PARAMETER = "requested_business_date"
KRX_OPERATION = "fetch_business_date_snapshot"
KRX_MAX_ATTEMPTS = 2
KRX_MAX_RESPONSE_BYTES = 1_048_576
KRX_MAX_ROWS = 10_000
_RETRYABLE_HTTP_STATUSES = frozenset({429, 502, 503, 504})

P2_05_SERVICE_SPEC_PIN = "PASS_BOUNDED_TO_DOCUMENTED_SUCCESS_CONTRACT"
KRX_PROVIDER_ERROR_ENVELOPE = "DEFERRED_UNDOCUMENTED"

KRX_SERVICE_SPEC_SOURCE_URLS: Mapping[str, str] = MappingProxyType(
    {
        "kospi_daily_trading": (
            "https://openapi.krx.co.kr/contents/OPP/USES/service/"
            "OPPUSES002_S2.cmd?BO_ID=JvJFzlAENzZlPBDNGAWC"
        ),
        "kosdaq_daily_trading": (
            "https://openapi.krx.co.kr/contents/OPP/USES/service/"
            "OPPUSES002_S2.cmd?BO_ID=hZjGpkllgCBCWqeTsYFj"
        ),
        "kospi_security_master": (
            "https://openapi.krx.co.kr/contents/OPP/USES/service/"
            "OPPUSES002_S2.cmd?BO_ID=PiwgMdTwmsenXhmqqxuj"
        ),
        "kosdaq_security_master": (
            "https://openapi.krx.co.kr/contents/OPP/USES/service/"
            "OPPUSES002_S2.cmd?BO_ID=CifLHplnUFMgpHIMMPXs"
        ),
    }
)


class KrxResourceKey(StrEnum):
    """The only four KRX resources admitted by this bounded adapter."""

    KOSPI_SECURITY_MASTER = "kospi_security_master"
    KOSDAQ_SECURITY_MASTER = "kosdaq_security_master"
    KOSPI_DAILY_TRADING = "kospi_daily_trading"
    KOSDAQ_DAILY_TRADING = "kosdaq_daily_trading"


class KrxResponseClassification(StrEnum):
    """Transport and documented-success parser outcomes."""

    TRANSPORT_FAILURE = "TRANSPORT_FAILURE"
    HTTP_NON_SUCCESS = "HTTP_NON_SUCCESS"
    MALFORMED_RESPONSE = "MALFORMED_RESPONSE"
    MISSING_SUCCESS_ROW_CONTAINER = "MISSING_SUCCESS_ROW_CONTAINER"
    EMPTY_SUCCESS_RESULT = "EMPTY_SUCCESS_RESULT"
    VALID_SUCCESS_RESULT = "VALID_SUCCESS_RESULT"
    UNKNOWN_RESPONSE_ENVELOPE = "UNKNOWN_RESPONSE_ENVELOPE"


@dataclass(frozen=True, slots=True)
class KrxServiceSpec:
    """Pinned fields from one official KRX service development spec."""

    resource_key: str
    api_id: str
    documented_fields: tuple[str, ...]
    identifier_field: str
    request_date_field: str | None
    detail_url: str


_DAILY_FIELDS = (
    "BAS_DD",
    "ISU_CD",
    "ISU_NM",
    "MKT_NM",
    "SECT_TP_NM",
    "TDD_CLSPRC",
    "CMPPREVDD_PRC",
    "FLUC_RT",
    "TDD_OPNPRC",
    "TDD_HGPRC",
    "TDD_LWPRC",
    "ACC_TRDVOL",
    "ACC_TRDVAL",
    "MKTCAP",
    "LIST_SHRS",
)
_MASTER_FIELDS = (
    "ISU_CD",
    "ISU_SRT_CD",
    "ISU_NM",
    "ISU_ABBRV",
    "ISU_ENG_NM",
    "LIST_DD",
    "MKT_TP_NM",
    "SECUGRP_NM",
    "SECT_TP_NM",
    "KIND_STKCERT_TP_NM",
    "PARVAL",
    "LIST_SHRS",
)

KRX_SERVICE_SPECS: Mapping[str, KrxServiceSpec] = MappingProxyType(
    {
        KrxResourceKey.KOSPI_SECURITY_MASTER.value: KrxServiceSpec(
            resource_key=KrxResourceKey.KOSPI_SECURITY_MASTER.value,
            api_id="stk_isu_base_info",
            documented_fields=_MASTER_FIELDS,
            identifier_field="ISU_SRT_CD",
            request_date_field=None,
            detail_url=KRX_SERVICE_SPEC_SOURCE_URLS[KrxResourceKey.KOSPI_SECURITY_MASTER.value],
        ),
        KrxResourceKey.KOSDAQ_SECURITY_MASTER.value: KrxServiceSpec(
            resource_key=KrxResourceKey.KOSDAQ_SECURITY_MASTER.value,
            api_id="ksq_isu_base_info",
            documented_fields=_MASTER_FIELDS,
            identifier_field="ISU_SRT_CD",
            request_date_field=None,
            detail_url=KRX_SERVICE_SPEC_SOURCE_URLS[KrxResourceKey.KOSDAQ_SECURITY_MASTER.value],
        ),
        KrxResourceKey.KOSPI_DAILY_TRADING.value: KrxServiceSpec(
            resource_key=KrxResourceKey.KOSPI_DAILY_TRADING.value,
            api_id="stk_bydd_trd",
            documented_fields=_DAILY_FIELDS,
            identifier_field="ISU_CD",
            request_date_field="BAS_DD",
            detail_url=KRX_SERVICE_SPEC_SOURCE_URLS[KrxResourceKey.KOSPI_DAILY_TRADING.value],
        ),
        KrxResourceKey.KOSDAQ_DAILY_TRADING.value: KrxServiceSpec(
            resource_key=KrxResourceKey.KOSDAQ_DAILY_TRADING.value,
            api_id="ksq_bydd_trd",
            documented_fields=_DAILY_FIELDS,
            identifier_field="ISU_CD",
            request_date_field="BAS_DD",
            detail_url=KRX_SERVICE_SPEC_SOURCE_URLS[KrxResourceKey.KOSDAQ_DAILY_TRADING.value],
        ),
    }
)

KRX_RESOURCE_KEYS = tuple(KRX_SERVICE_SPECS)


@dataclass(frozen=True, slots=True)
class KrxTransportResponse:
    """Synthetic transport outcome; no provider error body is interpreted."""

    status_code: int
    body: bytes = field(repr=False)

    def __post_init__(self) -> None:
        if isinstance(self.status_code, bool) or not isinstance(self.status_code, int):
            raise TypeError("status_code must be an integer")
        if self.status_code < 100 or self.status_code > 599:
            raise ValueError("status_code must be a valid HTTP status code")
        if not isinstance(self.body, bytes):
            raise TypeError("body must be bytes")


@runtime_checkable
class KrxTransport(Protocol):
    """Injected transport boundary used by synthetic tests only."""

    def fetch(self, request: SanitizedRequestIdentity) -> KrxTransportResponse:
        """Return one injected response for the sanitized request identity."""


@dataclass(frozen=True, slots=True)
class KrxParsedResponse:
    """Pure structural parse result with provider bytes intentionally omitted."""

    resource_key: str
    business_date: date
    classification: KrxResponseClassification
    rows: tuple[Mapping[str, str], ...] = field(repr=False)


@dataclass(frozen=True, slots=True)
class KrxFetchResult:
    """Bounded fetch/capture/validation outcome without error-body details."""

    request: SanitizedRequestIdentity
    classification: KrxResponseClassification
    attempts: int
    http_status: int | None
    parsed: KrxParsedResponse | None
    capture: CaptureResult | None
    validation: ValidationReport | None


def _utc_now() -> datetime:
    """Return the private trusted UTC clock for transport completion timestamps."""

    return datetime.now(UTC)


def _require_aware(value: datetime, *, field_name: str) -> None:
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError(f"{field_name} must be timezone-aware")


def _require_resource_spec(resource_key: str) -> KrxServiceSpec:
    if not isinstance(resource_key, str):
        raise TypeError("resource_key must be a string")
    try:
        return KRX_SERVICE_SPECS[resource_key]
    except KeyError:
        raise ValueError("unsupported KRX resource") from None


def _require_business_date(business_date: date) -> date:
    if isinstance(business_date, datetime) or not isinstance(business_date, date):
        raise TypeError("business_date must be a date, not a datetime or string")
    return business_date


def krx_request_identity(
    resource_key: str,
    business_date: date,
) -> SanitizedRequestIdentity:
    """Build one deterministic sanitized request for one service and date."""

    _require_resource_spec(resource_key)
    checked_date = _require_business_date(business_date)
    return SanitizedRequestIdentity(
        resource=SourceResource(source_key=KRX_SOURCE_KEY, resource_key=resource_key),
        operation=KRX_OPERATION,
        parameters=(
            RequestParameter(
                name=KRX_REQUEST_PARAMETER,
                value=checked_date.isoformat(),
            ),
        ),
    )


build_krx_request = krx_request_identity


def _parse_json_success_envelope(
    payload: bytes,
    *,
    resource_key: str,
    business_date: date,
) -> KrxParsedResponse:
    spec = _require_resource_spec(resource_key)
    checked_date = _require_business_date(business_date)

    if len(payload) > KRX_MAX_RESPONSE_BYTES:
        return KrxParsedResponse(
            resource_key=resource_key,
            business_date=checked_date,
            classification=KrxResponseClassification.MALFORMED_RESPONSE,
            rows=(),
        )

    try:
        decoded = payload.decode("utf-8")
        document_object = cast(object, json.loads(decoded))
    except (UnicodeDecodeError, json.JSONDecodeError):
        return KrxParsedResponse(
            resource_key=resource_key,
            business_date=checked_date,
            classification=KrxResponseClassification.MALFORMED_RESPONSE,
            rows=(),
        )

    if not isinstance(document_object, dict):
        return KrxParsedResponse(
            resource_key=resource_key,
            business_date=checked_date,
            classification=KrxResponseClassification.UNKNOWN_RESPONSE_ENVELOPE,
            rows=(),
        )

    document = cast(dict[object, object], document_object)
    if KRX_SUCCESS_ROW_CONTAINER not in document:
        classification = (
            KrxResponseClassification.MISSING_SUCCESS_ROW_CONTAINER
            if not document
            else KrxResponseClassification.UNKNOWN_RESPONSE_ENVELOPE
        )
        return KrxParsedResponse(
            resource_key=resource_key,
            business_date=checked_date,
            classification=classification,
            rows=(),
        )
    if set(document) != {KRX_SUCCESS_ROW_CONTAINER}:
        return KrxParsedResponse(
            resource_key=resource_key,
            business_date=checked_date,
            classification=KrxResponseClassification.UNKNOWN_RESPONSE_ENVELOPE,
            rows=(),
        )

    container = document[KRX_SUCCESS_ROW_CONTAINER]
    if not isinstance(container, list):
        return KrxParsedResponse(
            resource_key=resource_key,
            business_date=checked_date,
            classification=KrxResponseClassification.MISSING_SUCCESS_ROW_CONTAINER,
            rows=(),
        )
    if len(container) > KRX_MAX_ROWS:
        return KrxParsedResponse(
            resource_key=resource_key,
            business_date=checked_date,
            classification=KrxResponseClassification.MALFORMED_RESPONSE,
            rows=(),
        )

    rows: list[Mapping[str, str]] = []
    for item in container:
        if not isinstance(item, dict):
            return KrxParsedResponse(
                resource_key=resource_key,
                business_date=checked_date,
                classification=KrxResponseClassification.MALFORMED_RESPONSE,
                rows=(),
            )
        row_object = cast(dict[object, object], item)
        if not all(
            isinstance(key, str) and isinstance(value, str) for key, value in row_object.items()
        ):
            return KrxParsedResponse(
                resource_key=resource_key,
                business_date=checked_date,
                classification=KrxResponseClassification.MALFORMED_RESPONSE,
                rows=(),
            )
        row = {cast(str, key): cast(str, value) for key, value in row_object.items()}
        rows.append(MappingProxyType(row))

    classification = (
        KrxResponseClassification.EMPTY_SUCCESS_RESULT
        if not rows
        else KrxResponseClassification.VALID_SUCCESS_RESULT
    )
    return KrxParsedResponse(
        resource_key=spec.resource_key,
        business_date=checked_date,
        classification=classification,
        rows=tuple(rows),
    )


def parse_krx_response(
    payload: bytes,
    *,
    resource_key: str,
    business_date: date,
) -> KrxParsedResponse:
    """Parse only the documented KRX success envelope without normalization."""

    if not isinstance(payload, bytes):
        raise TypeError("payload must be bytes")
    return _parse_json_success_envelope(
        payload,
        resource_key=resource_key,
        business_date=business_date,
    )


parse_krx_payload = parse_krx_response
parse_krx_success = parse_krx_response


def _valid_result() -> ValidationRuleResult:
    return ValidationRuleResult(
        severity=ValidationSeverity.INFO,
        disposition=ValidationDisposition.VALID,
        reason_code="VALID_SUCCESS_RESULT",
    )


def _invalid_response_result(parsed: KrxParsedResponse) -> ValidationRuleResult:
    if parsed.classification is KrxResponseClassification.EMPTY_SUCCESS_RESULT:
        return ValidationRuleResult(
            severity=ValidationSeverity.WARNING,
            disposition=ValidationDisposition.QUARANTINED,
            reason_code=parsed.classification.value,
        )
    return ValidationRuleResult(
        severity=ValidationSeverity.CRITICAL,
        disposition=ValidationDisposition.REJECTED,
        reason_code=parsed.classification.value,
    )


def _non_success_rule_result(parsed: KrxParsedResponse) -> ValidationRuleResult:
    if parsed.classification is KrxResponseClassification.EMPTY_SUCCESS_RESULT:
        return _valid_result()
    return ValidationRuleResult(
        severity=ValidationSeverity.CRITICAL,
        disposition=ValidationDisposition.REJECTED,
        reason_code=parsed.classification.value,
    )


@dataclass(frozen=True, slots=True)
class KrxValidationRule:
    """One of the five source-specific structural P2-04 rules."""

    rule_id: str
    resource_key: str
    business_date: date
    rule_version: str = KRX_RULE_VERSION

    def __post_init__(self) -> None:
        _require_resource_spec(self.resource_key)
        _require_business_date(self.business_date)
        if self.rule_id not in KRX_VALIDATION_RULE_IDS:
            raise ValueError("unsupported KRX validation rule")
        if self.rule_version != KRX_RULE_VERSION:
            raise ValueError("KRX validation rule version must be p2-05-v1")

    def evaluate(self, subject: ValidationSubject) -> ValidationRuleResult:
        if (
            subject.capture.resource.source_key != KRX_SOURCE_KEY
            or subject.capture.resource.resource_key != self.resource_key
        ):
            return ValidationRuleResult(
                severity=ValidationSeverity.CRITICAL,
                disposition=ValidationDisposition.REJECTED,
                reason_code="UNEXPECTED_RESOURCE",
            )

        parsed = parse_krx_response(
            subject.payload,
            resource_key=self.resource_key,
            business_date=self.business_date,
        )
        if self.rule_id == "krx.response_envelope":
            if parsed.classification is KrxResponseClassification.VALID_SUCCESS_RESULT:
                return _valid_result()
            return _invalid_response_result(parsed)
        if parsed.classification is not KrxResponseClassification.VALID_SUCCESS_RESULT:
            return _non_success_rule_result(parsed)

        spec = _require_resource_spec(self.resource_key)
        if self.rule_id == "krx.required_fields":
            if any(
                any(field_name not in row for field_name in spec.documented_fields)
                for row in parsed.rows
            ):
                return ValidationRuleResult(
                    severity=ValidationSeverity.ERROR,
                    disposition=ValidationDisposition.REJECTED,
                    reason_code="MISSING_REQUIRED_FIELD",
                )
            return _valid_result()

        if self.rule_id == "krx.request_date_match":
            if spec.request_date_field is None:
                return _valid_result()
            expected_date = self.business_date.strftime("%Y%m%d")
            if any(
                spec.request_date_field in row and row[spec.request_date_field] != expected_date
                for row in parsed.rows
            ):
                return ValidationRuleResult(
                    severity=ValidationSeverity.ERROR,
                    disposition=ValidationDisposition.REJECTED,
                    reason_code="REQUEST_DATE_MISMATCH",
                )
            return _valid_result()

        if self.rule_id == "krx.identifier_present":
            if any(
                spec.identifier_field not in row or row[spec.identifier_field] == ""
                for row in parsed.rows
            ):
                return ValidationRuleResult(
                    severity=ValidationSeverity.ERROR,
                    disposition=ValidationDisposition.REJECTED,
                    reason_code="IDENTIFIER_NOT_PRESENT",
                )
            return _valid_result()

        identifiers = [
            row[spec.identifier_field]
            for row in parsed.rows
            if spec.identifier_field in row and row[spec.identifier_field] != ""
        ]
        if len(identifiers) != len(set(identifiers)):
            return ValidationRuleResult(
                severity=ValidationSeverity.ERROR,
                disposition=ValidationDisposition.REJECTED,
                reason_code="DUPLICATE_IDENTIFIER",
            )
        return _valid_result()


KRX_VALIDATION_RULE_IDS = (
    "krx.response_envelope",
    "krx.required_fields",
    "krx.request_date_match",
    "krx.identifier_present",
    "krx.duplicate_identifier",
)


def krx_validation_rules(
    resource_key: str,
    business_date: date,
) -> tuple[KrxValidationRule, ...]:
    """Return the fixed P2-05 structural rule set for one service/date."""

    _require_resource_spec(resource_key)
    checked_date = _require_business_date(business_date)
    return tuple(
        KrxValidationRule(
            rule_id=rule_id,
            resource_key=resource_key,
            business_date=checked_date,
        )
        for rule_id in KRX_VALIDATION_RULE_IDS
    )


def _empty_result(
    request: SanitizedRequestIdentity,
    *,
    classification: KrxResponseClassification,
    attempts: int,
    http_status: int | None = None,
) -> KrxFetchResult:
    return KrxFetchResult(
        request=request,
        classification=classification,
        attempts=attempts,
        http_status=http_status,
        parsed=None,
        capture=None,
        validation=None,
    )


def capture_krx_resource(
    *,
    engine: Engine,
    store: TemporaryLocalArtifactStore,
    transport: KrxTransport,
    run_id: UUID,
    capture_id: UUID,
    resource_key: str,
    business_date: date,
    evaluation_token: UUID | None = None,
) -> KrxFetchResult:
    """Fetch one synthetic fixture with rights-gated bounded retries and capture."""

    if not isinstance(transport, KrxTransport):
        raise TypeError("transport must implement KrxTransport.fetch")
    if not isinstance(run_id, UUID):
        raise TypeError("run_id must be a UUID")
    if not isinstance(capture_id, UUID):
        raise TypeError("capture_id must be a UUID")

    request = krx_request_identity(resource_key, business_date)
    request_set = (request,)
    configured_rules = krx_validation_rules(resource_key, business_date)
    token = uuid4() if evaluation_token is None else evaluation_token
    if not isinstance(token, UUID):
        raise TypeError("evaluation_token must be a UUID")

    for attempt in range(1, KRX_MAX_ATTEMPTS + 1):
        preflight_capture_rights(
            engine=engine,
            run_id=run_id,
            request=request,
            request_set=request_set,
            purpose=KRX_CAPTURE_PURPOSE,
            storage=KRX_CAPTURE_STORAGE,
        )
        try:
            response = transport.fetch(request)
        except (TimeoutError, ConnectionResetError):
            if attempt < KRX_MAX_ATTEMPTS:
                continue
            return _empty_result(
                request,
                classification=KrxResponseClassification.TRANSPORT_FAILURE,
                attempts=attempt,
            )
        except Exception:
            return _empty_result(
                request,
                classification=KrxResponseClassification.TRANSPORT_FAILURE,
                attempts=attempt,
            )

        if not isinstance(response, KrxTransportResponse):
            return _empty_result(
                request,
                classification=KrxResponseClassification.TRANSPORT_FAILURE,
                attempts=attempt,
            )

        if response.status_code != 200:
            if response.status_code in _RETRYABLE_HTTP_STATUSES and attempt < KRX_MAX_ATTEMPTS:
                continue
            return _empty_result(
                request,
                classification=KrxResponseClassification.HTTP_NON_SUCCESS,
                attempts=attempt,
                http_status=response.status_code,
            )

        fetched_at = _utc_now()
        _require_aware(fetched_at, field_name="fetched_at")
        parsed = parse_krx_response(
            response.body,
            resource_key=resource_key,
            business_date=business_date,
        )
        capture = capture_raw_artifact(
            engine=engine,
            store=store,
            run_id=run_id,
            capture_id=capture_id,
            request=request,
            request_set=request_set,
            payload=response.body,
            fetched_at=fetched_at,
            purpose=KRX_CAPTURE_PURPOSE,
            storage=KRX_CAPTURE_STORAGE,
            source_revision=None,
            artifact_format="json",
        )
        validation = validate_capture(
            engine=engine,
            store=store,
            capture_id=capture.capture.capture_id,
            evaluation_token=token,
            rules=configured_rules,
        )
        return KrxFetchResult(
            request=request,
            classification=parsed.classification,
            attempts=attempt,
            http_status=response.status_code,
            parsed=parsed,
            capture=capture,
            validation=validation,
        )

    return _empty_result(
        request,
        classification=KrxResponseClassification.TRANSPORT_FAILURE,
        attempts=KRX_MAX_ATTEMPTS,
    )


fetch_krx_resource = capture_krx_resource


__all__ = [
    "KRX_CAPTURE_PURPOSE",
    "KRX_CAPTURE_STORAGE",
    "KRX_MAX_ATTEMPTS",
    "KRX_MAX_RESPONSE_BYTES",
    "KRX_MAX_ROWS",
    "KRX_OPERATION",
    "KRX_PROVIDER_ERROR_ENVELOPE",
    "KRX_REQUEST_PARAMETER",
    "KRX_RESOURCE_KEYS",
    "KRX_RULE_VERSION",
    "KRX_SERVICE_SPECS",
    "KRX_SERVICE_SPEC_SOURCE_URLS",
    "KRX_SOURCE_KEY",
    "KRX_SUCCESS_ROW_CONTAINER",
    "KRX_VALIDATION_RULE_IDS",
    "P2_05_SERVICE_SPEC_PIN",
    "KrxFetchResult",
    "KrxParsedResponse",
    "KrxResourceKey",
    "KrxResponseClassification",
    "KrxServiceSpec",
    "KrxStructuralValidationRule",
    "KrxTransport",
    "KrxTransportResponse",
    "KrxValidationRule",
    "build_krx_request",
    "capture_krx_resource",
    "fetch_krx_resource",
    "krx_request_identity",
    "krx_validation_rules",
    "parse_krx_payload",
    "parse_krx_response",
    "parse_krx_success",
]


# Public alias retained for callers that name the rule by its structural role.
KrxStructuralValidationRule = KrxValidationRule
