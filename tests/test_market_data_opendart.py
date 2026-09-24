from __future__ import annotations

import inspect
import io
import json
import os
import stat
import warnings
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import cast
from uuid import UUID, uuid4
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

import pytest
from alembic import command
from alembic.config import Config
from pydantic import ValidationError
from sqlalchemy import Engine, func, select
from sqlalchemy.engine import make_url

from core.config import Settings
from core.database import create_database_engine
from core.market_data import (
    CONTENT_MAX_RESPONSE_BYTES,
    OPENDART_CAPTURE_PURPOSE,
    OPENDART_CAPTURE_STORAGE,
    OPENDART_CONTENT_VALIDATION_RULE_IDS,
    OPENDART_LAST_REPRT_AT,
    OPENDART_PAGE_COUNT,
    OPENDART_PAGE_NO,
    OPENDART_PROVENANCE_PURPOSE,
    OPENDART_RCEPT_NO_INTERNAL_CONTRACT,
    OPENDART_RCEPT_NO_WIRE_SPEC_DEBT,
    OPENDART_RESOURCE_KEYS,
    OPENDART_RULE_VERSION,
    OPENDART_SEARCH_VALIDATION_RULE_IDS,
    OPENDART_SOURCE_KEY,
    OPENDART_WITHDRAWAL_CHAIN,
    OPENDART_WITHDRAWAL_EVIDENCE_DEBT,
    SEARCH_MAX_RECEIPTS,
    SEARCH_MAX_RESPONSE_BYTES,
    ZIP_MAX_MEMBER_UNCOMPRESSED_BYTES,
    ZIP_MAX_MEMBERS,
    ZIP_MAX_TOTAL_UNCOMPRESSED_BYTES,
    CaptureRightsDeniedError,
    OpenDartContentKind,
    OpenDartContentProvenance,
    OpenDartDiscoveryOutcome,
    OpenDartLineageError,
    OpenDartProviderStatus,
    OpenDartReceipt,
    OpenDartReceiptNotDiscoveredError,
    OpenDartRequestError,
    OpenDartResponseClassification,
    OpenDartTransportResponse,
    TemporaryLocalArtifactStore,
    ValidationDisposition,
    ValidationRightsDeniedError,
    discover_opendart_receipts,
    fetch_opendart_receipt_content,
    opendart_content_request_identity,
    opendart_discovery_request_identity,
    parse_opendart_search_response,
    read_opendart_financial_authority,
)
from core.market_data.canonical import canonical_sha256, raw_artifact_identity
from core.market_data.capture import (
    capture_raw_artifact,
)
from core.market_data.capture import (
    request_set_sha256 as compute_request_set_sha256,
)
from core.market_data.opendart import _archive_safety_reason, _search_document
from core.market_data.persistence import (
    artifact_captures,
    data_source_policy_versions,
    ingestion_runs,
    raw_artifacts,
    validation_findings,
)

ROOT = Path(__file__).resolve().parents[1]
RUN_STARTED_AT = datetime(2026, 9, 20, 1, 0, tzinfo=UTC)
FETCHED_AT = datetime(2026, 9, 20, 1, 1, tzinfo=UTC)
OPERATION_AT = datetime(2026, 9, 20, 1, 2, tzinfo=UTC)
QUERY_CORP_CODE = "00001234"
QUERY_BEGIN = date(2026, 9, 1)
QUERY_END = date(2026, 9, 20)
QUERY_DETAIL = "A001"
SYNTHETIC_PROVIDER_MESSAGE = "SYNTHETIC_PROVIDER_MESSAGE_PRIVATE"


@dataclass
class FakeOpenDartTransport:
    outcomes: list[object]
    calls: list[object] = field(default_factory=list)

    def fetch(self, request):  # type: ignore[no-untyped-def]
        self.calls.append(request)
        outcome = self.outcomes.pop(0)
        if isinstance(outcome, BaseException):
            raise outcome
        return cast(OpenDartTransportResponse, outcome)


@pytest.fixture(autouse=True)
def fixed_opendart_clocks(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("core.market_data.capture._utc_now", lambda: OPERATION_AT)
    monkeypatch.setattr("core.market_data.validation._utc_now", lambda: OPERATION_AT)
    monkeypatch.setattr("core.market_data.opendart._utc_now", lambda: FETCHED_AT)


def _disposable_test_dsn() -> str | None:
    dsn = os.environ.get("TEST_DATABASE_URL")
    if dsn is None:
        return None
    host = (make_url(dsn).host or "").casefold()
    if "supabase.co" in host:
        raise RuntimeError("P2-07 tests must not target a shared Supabase project")
    return dsn


@pytest.fixture
def database_engine(monkeypatch: pytest.MonkeyPatch) -> Engine:
    dsn = _disposable_test_dsn()
    if dsn is None:
        pytest.skip("Set TEST_DATABASE_URL to a disposable non-production PostgreSQL database")
    monkeypatch.setenv("DATABASE_URL", dsn)
    monkeypatch.setenv("APP_ENV", "DEVELOPMENT")
    engine = create_database_engine(Settings())
    assert engine is not None
    command.upgrade(Config(str(ROOT / "alembic.ini")), "head")
    try:
        yield engine
    finally:
        engine.dispose()


def _json_bytes(document: object) -> bytes:
    return json.dumps(document, ensure_ascii=False, separators=(",", ":")).encode("utf-8")


def _receipt(
    *,
    rcept_no: str = "00000000000042",
    rcept_dt: str = "20260920",
    corp_code: str = QUERY_CORP_CODE,
    report_nm: str = "Synthetic annual filing",
    rm: str | None = None,
) -> dict[str, str]:
    row = {
        "corp_code": corp_code,
        "corp_name": "Synthetic Research Company",
        "stock_code": "",
        "corp_cls": "Y",
        "report_nm": report_nm,
        "rcept_no": rcept_no,
        "flr_nm": "Synthetic filer",
        "rcept_dt": rcept_dt,
    }
    if rm is not None:
        row["rm"] = rm
    return row


def _search_payload(
    rows: list[dict[str, str]],
    *,
    total_count: int | None = None,
    page_no: int = OPENDART_PAGE_NO,
    page_count: int = OPENDART_PAGE_COUNT,
    total_page: int = 1,
) -> bytes:
    return _json_bytes(
        {
            "status": "000",
            "message": "SYNTHETIC_SUCCESS_MESSAGE",
            "page_no": page_no,
            "page_count": page_count,
            "total_count": len(rows) if total_count is None else total_count,
            "total_page": total_page,
            "list": rows,
        }
    )


def _search_request(
    *,
    corp_code: str = QUERY_CORP_CODE,
    bgn_de: date = QUERY_BEGIN,
    end_de: date = QUERY_END,
    detail: str = QUERY_DETAIL,
):
    return opendart_discovery_request_identity(
        corp_code=corp_code,
        bgn_de=bgn_de,
        end_de=end_de,
        pblntf_detail_ty=detail,
    )


def _zip_bytes(entries: list[tuple[str, bytes | ZipInfo]]) -> bytes:
    buffer = io.BytesIO()
    with ZipFile(buffer, mode="w", compression=ZIP_DEFLATED) as archive:
        for name, content in entries:
            if isinstance(content, ZipInfo):
                archive.writestr(content, b"SYNTHETIC_MEMBER")
            else:
                member = ZipInfo(name, date_time=(2026, 9, 20, 1, 0, 0))
                member.compress_type = ZIP_DEFLATED
                archive.writestr(member, content)
    return buffer.getvalue()


def _safe_document_zip(content: bytes = b"<synthetic-document />") -> bytes:
    return _zip_bytes([("document.xml", content)])


def _new_receipt_number() -> str:
    return f"{uuid4().int % 100_000_000_000_000:014d}"


def _run_id(
    engine: Engine,
    request,
    *,
    valid_until: datetime | None = OPERATION_AT + timedelta(days=1),
    permitted_purposes: tuple[str, ...] | None = None,
) -> UUID:
    run_id = uuid4()
    policy_version = f"synthetic.p2-07.{uuid4().hex}"
    purposes = permitted_purposes or (
        OPENDART_CAPTURE_PURPOSE,
        "synthetic_fixture_validation",
        OPENDART_PROVENANCE_PURPOSE,
        "synthetic_unrelated_purpose",
    )
    with engine.begin() as connection:
        connection.execute(
            data_source_policy_versions.insert(),
            {
                "source_key": request.resource.source_key,
                "policy_version": policy_version,
                "license_status": "ACTIVE",
                "valid_from": RUN_STARTED_AT - timedelta(days=1),
                "valid_until": valid_until,
                "permitted_purposes": list(purposes),
                "permitted_storage": [OPENDART_CAPTURE_STORAGE],
                "retention_class": "synthetic.temporary",
                "purge_dependency": "synthetic.test_end",
                "created_at": RUN_STARTED_AT,
            },
        )
        connection.execute(
            ingestion_runs.insert(),
            {
                "run_id": run_id,
                "source_key": request.resource.source_key,
                "policy_version": policy_version,
                "started_at": RUN_STARTED_AT,
                "request_set_sha256": compute_request_set_sha256((request,)),
            },
        )
    return run_id


def _capture_counts(engine: Engine, *, capture_id: UUID) -> tuple[int, int, int]:
    with engine.connect() as connection:
        capture_count = connection.execute(
            select(func.count())
            .select_from(artifact_captures)
            .where(artifact_captures.c.capture_id == capture_id)
        ).scalar_one()
        raw_count = connection.execute(
            select(func.count())
            .select_from(
                artifact_captures.join(
                    raw_artifacts,
                    (artifact_captures.c.content_sha256 == raw_artifacts.c.content_sha256)
                    & (artifact_captures.c.content_length == raw_artifacts.c.content_length),
                )
            )
            .where(artifact_captures.c.capture_id == capture_id)
        ).scalar_one()
        finding_count = connection.execute(
            select(func.count())
            .select_from(validation_findings)
            .where(validation_findings.c.capture_id == capture_id)
        ).scalar_one()
    return capture_count, raw_count, finding_count


def _discover(
    engine: Engine,
    store: TemporaryLocalArtifactStore,
    payload: bytes,
    *,
    query_request=None,
    query: tuple[str, date, date, str] = (
        QUERY_CORP_CODE,
        QUERY_BEGIN,
        QUERY_END,
        QUERY_DETAIL,
    ),
    evaluation_token: UUID | None = None,
) -> tuple[OpenDartDiscoveryOutcome, UUID, UUID]:
    corp_code, bgn_de, end_de, detail = query
    request = query_request or _search_request(
        corp_code=corp_code, bgn_de=bgn_de, end_de=end_de, detail=detail
    )
    run_id = _run_id(engine, request)
    capture_id = uuid4()
    transport = FakeOpenDartTransport([OpenDartTransportResponse(payload)])
    result = discover_opendart_receipts(
        engine=engine,
        store=store,
        transport=transport,
        run_id=run_id,
        capture_id=capture_id,
        corp_code=corp_code,
        bgn_de=bgn_de,
        end_de=end_de,
        pblntf_detail_ty=detail,
        evaluation_token=evaluation_token,
    )
    assert len(transport.calls) == 1
    return result, run_id, capture_id


def _content_run(
    engine: Engine,
    *,
    rcept_no: str = "00000000000042",
    content_kind: OpenDartContentKind = OpenDartContentKind.DISCLOSURE_DOCUMENT,
    reprt_code: str | None = None,
) -> tuple[UUID, object]:
    request = opendart_content_request_identity(
        rcept_no=rcept_no,
        content_kind=content_kind,
        reprt_code=reprt_code,
    )
    return _run_id(engine, request), request


def _fetch_content(
    engine: Engine,
    store: TemporaryLocalArtifactStore,
    discovery: OpenDartDiscoveryOutcome,
    content_run_id: UUID,
    content_body: bytes,
    *,
    rcept_no: str = "00000000000042",
    content_kind: OpenDartContentKind = OpenDartContentKind.DISCLOSURE_DOCUMENT,
    reprt_code: str | None = None,
    content_capture_id: UUID | None = None,
) -> tuple[object, FakeOpenDartTransport]:
    transport = FakeOpenDartTransport([OpenDartTransportResponse(content_body)])
    result = fetch_opendart_receipt_content(
        engine=engine,
        store=store,
        transport=transport,
        discovery_capture_id=cast(UUID, discovery.capture.capture.capture_id),
        discovery_corp_code=QUERY_CORP_CODE,
        discovery_bgn_de=QUERY_BEGIN,
        discovery_end_de=QUERY_END,
        discovery_pblntf_detail_ty=QUERY_DETAIL,
        discovery_evaluation_token=discovery.evaluation_token,
        content_run_id=content_run_id,
        content_capture_id=content_capture_id or uuid4(),
        rcept_no=rcept_no,
        content_kind=content_kind,
        reprt_code=reprt_code,
    )
    return result, transport


def test_public_surface_is_credential_free_and_fixed_to_one_page() -> None:
    signature = inspect.signature(discover_opendart_receipts)
    assert tuple(signature.parameters) == (
        "engine",
        "store",
        "transport",
        "run_id",
        "capture_id",
        "corp_code",
        "bgn_de",
        "end_de",
        "pblntf_detail_ty",
        "evaluation_token",
    )
    assert all("key" not in name.casefold() for name in signature.parameters)
    content_signature = inspect.signature(fetch_opendart_receipt_content)
    assert all(
        name not in content_signature.parameters
        for name in ("api_key", "headers", "raw_url", "fetched_at", "purpose", "storage")
    )
    request = _search_request()
    values = {parameter.name: parameter.value for parameter in request.parameters}
    assert values == {
        "corp_code": QUERY_CORP_CODE,
        "bgn_de": "20260901",
        "end_de": "20260920",
        "last_reprt_at": "N",
        "pblntf_detail_ty": "A001",
        "page_no": "1",
        "page_count": "100",
    }
    assert len(request.parameters) == 7
    assert request.resource.source_key == "opendart_open_api"
    assert request.resource.resource_key == "disclosure_receipt_search"
    assert OPENDART_RESOURCE_KEYS == (
        "disclosure_receipt_search",
        "original_disclosure_document",
        "receipt_financial_xbrl",
    )
    assert not any("corpcode" in resource.casefold() for resource in OPENDART_RESOURCE_KEYS)
    assert tuple(item.value for item in OpenDartProviderStatus) == (
        "000",
        "013",
        "014",
        "020",
    )
    assert OPENDART_SOURCE_KEY == "opendart_open_api"
    assert OPENDART_RULE_VERSION == "p2-07-v1"
    assert OPENDART_SEARCH_VALIDATION_RULE_IDS == (
        "opendart.search_envelope",
        "opendart.search_required_fields",
        "opendart.search_request_binding",
        "opendart.search_receipt_identity",
        "opendart.search_duplicate_receipt",
        "opendart.search_page_completeness",
    )
    assert OPENDART_CONTENT_VALIDATION_RULE_IDS == (
        "opendart.content_request_binding",
        "opendart.content_nonempty",
        "opendart.content_container",
        "opendart.content_archive_safety",
    )


def test_discovery_window_allows_exactly_31_inclusive_calendar_dates() -> None:
    assert _search_request(bgn_de=date(2026, 9, 1), end_de=date(2026, 10, 1))


def test_discovery_window_rejects_32_inclusive_calendar_dates() -> None:
    with pytest.raises(OpenDartRequestError):
        _search_request(bgn_de=date(2026, 9, 1), end_de=date(2026, 10, 2))


@pytest.mark.parametrize(
    ("corp_code", "bgn_de", "end_de", "detail"),
    [
        ("1234567", QUERY_BEGIN, QUERY_END, QUERY_DETAIL),
        ("123456789", QUERY_BEGIN, QUERY_END, QUERY_DETAIL),
        ("00001234", QUERY_END, QUERY_BEGIN, QUERY_DETAIL),
        ("00001234", QUERY_BEGIN, QUERY_END, "A004"),
        ("00001234", datetime(2026, 9, 1, tzinfo=UTC), QUERY_END, QUERY_DETAIL),
    ],
)
def test_discovery_query_rejects_invalid_inputs(corp_code, bgn_de, end_de, detail) -> None:  # type: ignore[no-untyped-def]
    with pytest.raises(OpenDartRequestError):
        _search_request(corp_code=corp_code, bgn_de=bgn_de, end_de=end_de, detail=detail)


def test_content_identity_requires_explicit_kind_and_report_code() -> None:
    document = opendart_content_request_identity(
        rcept_no="00000000000042",
        content_kind=OpenDartContentKind.DISCLOSURE_DOCUMENT,
    )
    assert document.resource.resource_key == "original_disclosure_document"
    assert {value.name for value in document.parameters} == {"rcept_no", "content_kind"}
    with pytest.raises(OpenDartRequestError):
        opendart_content_request_identity(
            rcept_no="00000000000042",
            content_kind=OpenDartContentKind.DISCLOSURE_DOCUMENT,
            reprt_code="11011",
        )
    with pytest.raises(OpenDartRequestError):
        opendart_content_request_identity(
            rcept_no="00000000000042",
            content_kind=OpenDartContentKind.FINANCIAL_XBRL,
        )
    xbrl = opendart_content_request_identity(
        rcept_no="00000000000042",
        content_kind=OpenDartContentKind.FINANCIAL_XBRL,
        reprt_code="11013",
    )
    assert xbrl.resource.resource_key == "receipt_financial_xbrl"
    assert {item.name: item.value for item in xbrl.parameters}["reprt_code"] == "11013"
    assert OPENDART_LAST_REPRT_AT == "N"
    assert OPENDART_PAGE_NO == 1
    assert OPENDART_PAGE_COUNT == 100


def test_search_parser_preserves_exact_receipt_fields_and_correction_like_rows() -> None:
    primary = _receipt(
        rcept_no="00000000000042",
        rcept_dt="20260920",
        rm="Synthetic correction marker; evidence only",
    )
    correction_like = _receipt(
        rcept_no="00000000000043",
        rcept_dt="20260919",
        report_nm="Synthetic correction-like report",
    )
    parsed = parse_opendart_search_response(
        _search_payload([primary, correction_like]),
        corp_code=QUERY_CORP_CODE,
        bgn_de=QUERY_BEGIN,
        end_de=QUERY_END,
        pblntf_detail_ty=QUERY_DETAIL,
    )
    assert parsed.classification is OpenDartResponseClassification.VALID_RECEIPTS
    assert len(parsed.receipts) == 2
    first, second = parsed.receipts
    assert first.rcept_no == "00000000000042"
    assert first.rcept_dt == date(2026, 9, 20)
    assert first.rcept_no[:8] != first.rcept_dt.strftime("%Y%m%d")
    assert first.rm_source_text == "Synthetic correction marker; evidence only"
    assert second.rcept_no != first.rcept_no
    assert not hasattr(first, "correction_parent")
    assert not hasattr(first, "restatement_state")
    assert not hasattr(first, "withdrawal_target")
    assert "available_at" not in OpenDartContentProvenance.model_fields
    assert "company_has_no_disclosures" not in OpenDartDiscoveryOutcome.__dataclass_fields__


@pytest.mark.parametrize(
    "overrides",
    [
        {"rcept_no": "0000000000004"},
        {"rcept_no": "000000000000420"},
        {"rcept_no": "00000000000042", "rcept_dt": "20260230"},
        {"rcept_no": "00000000000042", "rcept_dt": "20260831"},
        {"rcept_no": "00000000000042", "corp_code": "00005678"},
    ],
)
def test_invalid_receipt_identity_is_rejected(overrides: dict[str, str]) -> None:
    row = _receipt()
    row.update(overrides)
    parsed = parse_opendart_search_response(
        _search_payload([row]),
        corp_code=QUERY_CORP_CODE,
        bgn_de=QUERY_BEGIN,
        end_de=QUERY_END,
        pblntf_detail_ty=QUERY_DETAIL,
    )
    assert parsed.classification is OpenDartResponseClassification.MALFORMED_RESPONSE
    assert parsed.receipts == ()


def test_duplicate_receipt_is_rejected_and_receipt_model_is_strict_frozen() -> None:
    row = _receipt()
    parsed = parse_opendart_search_response(
        _search_payload([row, row]),
        corp_code=QUERY_CORP_CODE,
        bgn_de=QUERY_BEGIN,
        end_de=QUERY_END,
        pblntf_detail_ty=QUERY_DETAIL,
    )
    assert parsed.classification is OpenDartResponseClassification.MALFORMED_RESPONSE
    with pytest.raises((ValidationError, TypeError)):
        OpenDartReceipt.model_validate({**row, "unexpected": "SYNTHETIC"})
    with pytest.raises(ValidationError):
        OpenDartReceipt(**{**row, "rcept_no": "0000000000004"})
    receipt = OpenDartReceipt(**row)
    with pytest.raises(ValidationError):
        receipt.rcept_no = "00000000000043"  # type: ignore[misc]


def test_search_statuses_distinguish_no_data_request_limit_and_unknown() -> None:
    no_data = _json_bytes({"status": "013", "message": "SYNTHETIC_NO_DATA_MESSAGE"})
    request_limit = _json_bytes({"status": "020", "message": SYNTHETIC_PROVIDER_MESSAGE})
    unknown = _json_bytes({"status": "777", "message": SYNTHETIC_PROVIDER_MESSAGE})
    assert (
        parse_opendart_search_response(
            no_data,
            corp_code=QUERY_CORP_CODE,
            bgn_de=QUERY_BEGIN,
            end_de=QUERY_END,
            pblntf_detail_ty=QUERY_DETAIL,
        ).classification
        is OpenDartResponseClassification.NO_DATA
    )
    assert (
        parse_opendart_search_response(
            request_limit,
            corp_code=QUERY_CORP_CODE,
            bgn_de=QUERY_BEGIN,
            end_de=QUERY_END,
            pblntf_detail_ty=QUERY_DETAIL,
        ).classification
        is OpenDartResponseClassification.REQUEST_LIMIT
    )
    unknown_result = parse_opendart_search_response(
        unknown,
        corp_code=QUERY_CORP_CODE,
        bgn_de=QUERY_BEGIN,
        end_de=QUERY_END,
        pblntf_detail_ty=QUERY_DETAIL,
    )
    assert unknown_result.classification is OpenDartResponseClassification.UNKNOWN_PROVIDER_STATUS
    assert SYNTHETIC_PROVIDER_MESSAGE not in repr(unknown_result)
    assert SYNTHETIC_PROVIDER_MESSAGE not in repr(_search_document(request_limit))


def test_search_parser_is_strict_utf8_json_and_rejects_duplicate_keys() -> None:
    payloads = [b"\xff", b'{"status":"000","status":"013"}']
    for payload in payloads:
        parsed = parse_opendart_search_response(
            payload,
            corp_code=QUERY_CORP_CODE,
            bgn_de=QUERY_BEGIN,
            end_de=QUERY_END,
            pblntf_detail_ty=QUERY_DETAIL,
        )
        assert parsed.classification is OpenDartResponseClassification.MALFORMED_RESPONSE

    over_cap = _search_payload(
        [_receipt(rcept_no=f"0000000000{index:04d}") for index in range(SEARCH_MAX_RECEIPTS + 1)]
    )
    parsed_over_cap = parse_opendart_search_response(
        over_cap,
        corp_code=QUERY_CORP_CODE,
        bgn_de=QUERY_BEGIN,
        end_de=QUERY_END,
        pblntf_detail_ty=QUERY_DETAIL,
    )
    assert parsed_over_cap.classification is OpenDartResponseClassification.DISCOVERY_TRUNCATED


@pytest.mark.parametrize(
    "payload",
    [
        _search_payload([_receipt()], total_page=2),
        _search_payload([_receipt()], total_count=2),
        _search_payload([_receipt()], page_no=2),
        _search_payload([_receipt()], page_count=99),
    ],
    ids=["multi_page", "count_mismatch", "page_mismatch", "page_count_mismatch"],
)
def test_search_page_conflicts_are_truncated(payload: bytes) -> None:
    parsed = parse_opendart_search_response(
        payload,
        corp_code=QUERY_CORP_CODE,
        bgn_de=QUERY_BEGIN,
        end_de=QUERY_END,
        pblntf_detail_ty=QUERY_DETAIL,
    )
    assert parsed.classification is OpenDartResponseClassification.DISCOVERY_TRUNCATED
    assert parsed.receipts == ()


def test_transport_response_repr_omits_raw_body_and_content_has_no_financial_semantics() -> None:
    response = OpenDartTransportResponse(b"SYNTHETIC_RAW_SENTINEL")
    assert "SYNTHETIC_RAW_SENTINEL" not in repr(response)
    field_names = set(OpenDartContentProvenance.model_fields)
    assert {
        "available_at",
        "normalized_facts",
        "taxonomy_mapping",
        "financial_period",
        "restatement_state",
        "fiscal_arithmetic",
    }.isdisjoint(field_names)
    assert OPENDART_RCEPT_NO_INTERNAL_CONTRACT == "14_DIGIT_DISCOVERED_RECEIPT"
    assert OPENDART_RCEPT_NO_WIRE_SPEC_DEBT == "OPEN"
    assert OPENDART_WITHDRAWAL_CHAIN == "NOT_PROVEN"
    assert OPENDART_WITHDRAWAL_EVIDENCE_DEBT == "OPEN"


def test_opendart_module_contains_no_real_http_or_credential_client() -> None:
    source = (ROOT / "core" / "market_data" / "opendart.py").read_text(encoding="utf-8")
    for forbidden in ("import requests", "import httpx", "urllib.request", "api_key", "API_KEY"):
        assert forbidden not in source


def test_safe_document_and_xbrl_like_zip_are_accepted() -> None:
    document = _safe_document_zip()
    xbrl_like = _zip_bytes(
        [
            ("reports/instance.xml", b"<synthetic-instance />"),
            ("reports/schema.xml", b"<synthetic-schema />"),
        ]
    )
    assert _archive_safety_reason(document) is None
    assert _archive_safety_reason(xbrl_like) is None


def test_corrupt_and_empty_archives_are_rejected() -> None:
    assert _archive_safety_reason(b"SYNTHETIC_NOT_A_ZIP") == "INVALID_ZIP"
    empty = io.BytesIO()
    with ZipFile(empty, mode="w"):
        pass
    assert _archive_safety_reason(empty.getvalue()) == "EMPTY_ARCHIVE"

    crc_buffer = io.BytesIO()
    with ZipFile(crc_buffer, mode="w") as archive:
        archive.writestr("crc.xml", b"SYNTHETIC_CRC_PAYLOAD")
    damaged = bytearray(crc_buffer.getvalue())
    local_header = damaged.find(b"PK\x03\x04")
    assert local_header >= 0
    name_length = int.from_bytes(damaged[local_header + 26 : local_header + 28], "little")
    extra_length = int.from_bytes(damaged[local_header + 28 : local_header + 30], "little")
    data_offset = local_header + 30 + name_length + extra_length
    damaged[data_offset] ^= 1
    assert _archive_safety_reason(bytes(damaged)) == "INVALID_ZIP"


@pytest.mark.parametrize("name", ["../escape.xml", "/absolute.xml", "C:drive.xml", "dir\\file.xml"])
def test_unsafe_zip_member_paths_are_rejected(name: str) -> None:
    if "\\" in name:
        archive = bytearray(_zip_bytes([("dir/file.xml", b"SYNTHETIC_XML")]))
        archive = bytearray(archive.replace(b"dir/file.xml", b"dir\\file.xml"))
        payload = bytes(archive)
    else:
        payload = _zip_bytes([(name, b"SYNTHETIC_XML")])
    assert _archive_safety_reason(payload) == "UNSAFE_MEMBER_PATH"


def test_duplicate_normalized_zip_names_are_rejected() -> None:
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", UserWarning)
        archive = _zip_bytes(
            [
                ("é.xml", b"SYNTHETIC_ONE"),
                ("e\u0301.xml", b"SYNTHETIC_TWO"),
            ]
        )
    assert _archive_safety_reason(archive) == "DUPLICATE_NORMALIZED_MEMBER"


def test_symlink_and_encrypted_zip_members_are_rejected() -> None:
    link = ZipInfo("synthetic-link")
    link.create_system = 3
    link.external_attr = (stat.S_IFLNK | 0o777) << 16
    assert _archive_safety_reason(_zip_bytes([("synthetic-link", link)])) == "SYMLINK_MEMBER"

    encrypted = bytearray(_safe_document_zip())
    for signature, flag_offset in ((b"PK\x03\x04", 6), (b"PK\x01\x02", 8)):
        position = encrypted.find(signature)
        assert position >= 0
        encrypted[position + flag_offset] |= 1
    assert _archive_safety_reason(bytes(encrypted)) == "ENCRYPTED_MEMBER"


def test_nested_zip_and_decompression_caps_are_rejected() -> None:
    nested = _zip_bytes([("nested.zip", _safe_document_zip())])
    assert _archive_safety_reason(nested) == "NESTED_ARCHIVE"

    member_too_large = _zip_bytes([("large.bin", b"0" * (ZIP_MAX_MEMBER_UNCOMPRESSED_BYTES + 1))])
    assert _archive_safety_reason(member_too_large) == "ZIP_MEMBER_SIZE_LIMIT"

    total_too_large = _zip_bytes(
        [(f"part-{index}.bin", b"x" * ZIP_MAX_MEMBER_UNCOMPRESSED_BYTES) for index in range(5)]
    )
    assert _archive_safety_reason(total_too_large) == "ZIP_TOTAL_SIZE_LIMIT"
    assert ZIP_MAX_TOTAL_UNCOMPRESSED_BYTES == 32 * 1024 * 1024

    too_many = _zip_bytes([(f"member-{index}.xml", b"x") for index in range(ZIP_MAX_MEMBERS + 1)])
    assert _archive_safety_reason(too_many) == "ZIP_MEMBER_COUNT_LIMIT"


@pytest.mark.integration
def test_discovery_preflight_denial_has_no_transport_or_writes(
    database_engine: Engine, tmp_path: Path
) -> None:
    request = _search_request()
    run_id = _run_id(
        database_engine,
        request,
        permitted_purposes=("synthetic_unrelated_purpose",),
    )
    capture_id = uuid4()
    body = _search_payload([_receipt()])
    transport = FakeOpenDartTransport([OpenDartTransportResponse(body)])
    store = TemporaryLocalArtifactStore(tmp_path)

    with pytest.raises(CaptureRightsDeniedError):
        discover_opendart_receipts(
            engine=database_engine,
            store=store,
            transport=transport,
            run_id=run_id,
            capture_id=capture_id,
            corp_code=QUERY_CORP_CODE,
            bgn_de=QUERY_BEGIN,
            end_de=QUERY_END,
            pblntf_detail_ty=QUERY_DETAIL,
        )
    assert transport.calls == []
    assert not list(tmp_path.rglob("*"))
    assert _capture_counts(database_engine, capture_id=capture_id) == (0, 0, 0)


@pytest.mark.integration
def test_rights_expiry_between_transport_and_capture_stores_nothing(
    database_engine: Engine,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    request = _search_request()
    valid_until = OPERATION_AT + timedelta(seconds=5)
    run_id = _run_id(database_engine, request, valid_until=valid_until)
    capture_id = uuid4()
    body = _search_payload([_receipt()])
    transport = FakeOpenDartTransport([OpenDartTransportResponse(body)])
    clocks = iter([OPERATION_AT, OPERATION_AT + timedelta(seconds=10)])
    monkeypatch.setattr("core.market_data.capture._utc_now", lambda: next(clocks))

    with pytest.raises(CaptureRightsDeniedError):
        discover_opendart_receipts(
            engine=database_engine,
            store=TemporaryLocalArtifactStore(tmp_path),
            transport=transport,
            run_id=run_id,
            capture_id=capture_id,
            corp_code=QUERY_CORP_CODE,
            bgn_de=QUERY_BEGIN,
            end_de=QUERY_END,
            pblntf_detail_ty=QUERY_DETAIL,
        )
    assert len(transport.calls) == 1
    assert not list(tmp_path.rglob("*"))
    assert _capture_counts(database_engine, capture_id=capture_id) == (0, 0, 0)


@pytest.mark.integration
def test_search_attempts_transport_once_and_does_not_propagate_transport_message(
    database_engine: Engine, tmp_path: Path
) -> None:
    request = _search_request()
    run_id = _run_id(database_engine, request)
    transport = FakeOpenDartTransport([RuntimeError(SYNTHETIC_PROVIDER_MESSAGE)])
    outcome = discover_opendart_receipts(
        engine=database_engine,
        store=TemporaryLocalArtifactStore(tmp_path),
        transport=transport,
        run_id=run_id,
        capture_id=uuid4(),
        corp_code=QUERY_CORP_CODE,
        bgn_de=QUERY_BEGIN,
        end_de=QUERY_END,
        pblntf_detail_ty=QUERY_DETAIL,
    )
    assert len(transport.calls) == 1
    assert outcome.transport_attempts == 1
    assert outcome.classification is OpenDartResponseClassification.TRANSPORT_FAILURE
    assert outcome.capture is None
    assert SYNTHETIC_PROVIDER_MESSAGE not in repr(outcome)


@pytest.mark.integration
def test_search_capture_enforces_response_size_before_any_capture(
    database_engine: Engine, tmp_path: Path
) -> None:
    request = _search_request()
    run_id = _run_id(database_engine, request)
    capture_id = uuid4()
    body = b"x" * (SEARCH_MAX_RESPONSE_BYTES + 1)
    transport = FakeOpenDartTransport([OpenDartTransportResponse(body)])
    outcome = discover_opendart_receipts(
        engine=database_engine,
        store=TemporaryLocalArtifactStore(tmp_path),
        transport=transport,
        run_id=run_id,
        capture_id=capture_id,
        corp_code=QUERY_CORP_CODE,
        bgn_de=QUERY_BEGIN,
        end_de=QUERY_END,
        pblntf_detail_ty=QUERY_DETAIL,
    )
    assert outcome.classification is OpenDartResponseClassification.OVERSIZED_RESPONSE
    assert outcome.capture is None and outcome.validation is None
    assert len(transport.calls) == 1
    assert _capture_counts(database_engine, capture_id=capture_id) == (0, 0, 0)
    assert not list(tmp_path.rglob("*"))


@pytest.mark.integration
@pytest.mark.parametrize(
    ("payload", "classification", "disposition", "has_provenance"),
    [
        (
            _search_payload([_receipt(), _receipt(rcept_no="00000000000043")]),
            OpenDartResponseClassification.VALID_RECEIPTS,
            ValidationDisposition.VALID,
            True,
        ),
        (
            _json_bytes({"status": "013", "message": "SYNTHETIC_NO_DATA"}),
            OpenDartResponseClassification.NO_DATA,
            ValidationDisposition.VALID,
            True,
        ),
        (
            _json_bytes({"status": "020", "message": SYNTHETIC_PROVIDER_MESSAGE}),
            OpenDartResponseClassification.REQUEST_LIMIT,
            ValidationDisposition.REJECTED,
            False,
        ),
        (
            _json_bytes({"status": "777", "message": SYNTHETIC_PROVIDER_MESSAGE}),
            OpenDartResponseClassification.UNKNOWN_PROVIDER_STATUS,
            ValidationDisposition.REJECTED,
            False,
        ),
        (
            _search_payload([_receipt()], total_count=2),
            OpenDartResponseClassification.DISCOVERY_TRUNCATED,
            ValidationDisposition.QUARANTINED,
            False,
        ),
    ],
    ids=["valid_receipts", "no_data", "request_limit", "unknown_status", "truncated"],
)
def test_discovery_capture_pipeline_classifies_and_only_valid_is_usable(
    database_engine: Engine,
    tmp_path: Path,
    payload: bytes,
    classification: OpenDartResponseClassification,
    disposition: ValidationDisposition,
    has_provenance: bool,
) -> None:
    result, run_id, capture_id = _discover(
        database_engine,
        TemporaryLocalArtifactStore(tmp_path),
        payload,
        evaluation_token=uuid4(),
    )
    assert result.transport_attempts == 1
    assert result.capture is not None and result.validation is not None
    assert result.capture.capture.run.run_id == run_id
    assert result.capture.capture.capture_id == capture_id
    assert result.classification is classification
    assert result.validation.aggregate_disposition is disposition
    assert (result.provenance is not None) is has_provenance
    if result.provenance is not None:
        assert result.provenance.capture_id == capture_id
        assert result.provenance.source_revision is None
        if classification is OpenDartResponseClassification.NO_DATA:
            assert result.provenance.receipts == ()
        else:
            assert len(result.provenance.receipts) == 2
        assert result.provenance.evaluation_token == result.evaluation_token
    else:
        assert _capture_counts(database_engine, capture_id=capture_id)[0] == 1


@pytest.mark.integration
def test_documented_file_absent_search_status_is_unusable_and_message_is_hidden(
    database_engine: Engine, tmp_path: Path
) -> None:
    result, _run, capture_id = _discover(
        database_engine,
        TemporaryLocalArtifactStore(tmp_path),
        _json_bytes({"status": "014", "message": SYNTHETIC_PROVIDER_MESSAGE}),
    )
    assert result.classification is OpenDartResponseClassification.DOCUMENTED_PROVIDER_ERROR
    assert result.provenance is None
    assert result.validation is not None
    assert result.validation.aggregate_disposition is ValidationDisposition.REJECTED
    assert SYNTHETIC_PROVIDER_MESSAGE not in repr(result)
    assert _capture_counts(database_engine, capture_id=capture_id)[0] == 1


@pytest.mark.integration
def test_discovery_run_request_set_remains_singleton_and_unmodified(
    database_engine: Engine, tmp_path: Path
) -> None:
    request = _search_request()
    expected_hash = compute_request_set_sha256((request,))
    run_id = _run_id(database_engine, request)
    outcome = discover_opendart_receipts(
        engine=database_engine,
        store=TemporaryLocalArtifactStore(tmp_path),
        transport=FakeOpenDartTransport([OpenDartTransportResponse(_search_payload([_receipt()]))]),
        run_id=run_id,
        capture_id=uuid4(),
        corp_code=QUERY_CORP_CODE,
        bgn_de=QUERY_BEGIN,
        end_de=QUERY_END,
        pblntf_detail_ty=QUERY_DETAIL,
    )
    assert outcome.provenance is not None
    with database_engine.connect() as connection:
        stored = connection.execute(
            select(ingestion_runs.c.request_set_sha256).where(ingestion_runs.c.run_id == run_id)
        ).scalar_one()
    assert stored == expected_hash
    assert stored == compute_request_set_sha256((outcome.request,))


@pytest.mark.integration
def test_content_requires_authoritative_discovery_even_for_caller_receipt_object(
    database_engine: Engine, tmp_path: Path
) -> None:
    caller_receipt = OpenDartReceipt(**_receipt())
    content_run_id, _request = _content_run(database_engine, rcept_no=caller_receipt.rcept_no)
    transport = FakeOpenDartTransport([OpenDartTransportResponse(_safe_document_zip())])
    with pytest.raises(OpenDartLineageError):
        fetch_opendart_receipt_content(
            engine=database_engine,
            store=TemporaryLocalArtifactStore(tmp_path),
            transport=transport,
            discovery_capture_id=uuid4(),
            discovery_corp_code=QUERY_CORP_CODE,
            discovery_bgn_de=QUERY_BEGIN,
            discovery_end_de=QUERY_END,
            discovery_pblntf_detail_ty=QUERY_DETAIL,
            discovery_evaluation_token=uuid4(),
            content_run_id=content_run_id,
            content_capture_id=uuid4(),
            rcept_no=caller_receipt.rcept_no,
            content_kind=OpenDartContentKind.DISCLOSURE_DOCUMENT,
        )
    assert transport.calls == []


@pytest.mark.integration
def test_wrong_discovery_query_and_unselected_receipt_fail_before_content_transport(
    database_engine: Engine, tmp_path: Path
) -> None:
    store = TemporaryLocalArtifactStore(tmp_path)
    discovery, _discovery_run, _capture_id = _discover(
        database_engine, store, _search_payload([_receipt()])
    )
    content_run_id, _request = _content_run(database_engine)
    transport = FakeOpenDartTransport([OpenDartTransportResponse(_safe_document_zip())])
    with pytest.raises(OpenDartLineageError):
        fetch_opendart_receipt_content(
            engine=database_engine,
            store=store,
            transport=transport,
            discovery_capture_id=cast(UUID, discovery.capture.capture.capture_id),
            discovery_corp_code=QUERY_CORP_CODE,
            discovery_bgn_de=QUERY_BEGIN + timedelta(days=1),
            discovery_end_de=QUERY_END,
            discovery_pblntf_detail_ty=QUERY_DETAIL,
            discovery_evaluation_token=discovery.evaluation_token,
            content_run_id=content_run_id,
            content_capture_id=uuid4(),
            rcept_no="00000000000042",
            content_kind=OpenDartContentKind.DISCLOSURE_DOCUMENT,
        )
    with pytest.raises(OpenDartReceiptNotDiscoveredError):
        fetch_opendart_receipt_content(
            engine=database_engine,
            store=store,
            transport=transport,
            discovery_capture_id=cast(UUID, discovery.capture.capture.capture_id),
            discovery_corp_code=QUERY_CORP_CODE,
            discovery_bgn_de=QUERY_BEGIN,
            discovery_end_de=QUERY_END,
            discovery_pblntf_detail_ty=QUERY_DETAIL,
            discovery_evaluation_token=discovery.evaluation_token,
            content_run_id=content_run_id,
            content_capture_id=uuid4(),
            rcept_no="00000000000099",
            content_kind=OpenDartContentKind.DISCLOSURE_DOCUMENT,
        )
    assert transport.calls == []


@pytest.mark.integration
def test_content_provenance_binds_request_and_uses_a_separate_run(
    database_engine: Engine, tmp_path: Path
) -> None:
    store = TemporaryLocalArtifactStore(tmp_path)
    receipt_number = _new_receipt_number()
    discovery, discovery_run_id, _discovery_capture_id = _discover(
        database_engine, store, _search_payload([_receipt(rcept_no=receipt_number)])
    )
    content_run_id, content_request = _content_run(database_engine, rcept_no=receipt_number)
    expected_hash = canonical_sha256(content_request)
    before_hash = compute_request_set_sha256((content_request,))
    content_body = _safe_document_zip()
    content, transport = _fetch_content(
        database_engine,
        store,
        discovery,
        content_run_id,
        content_body,
        rcept_no=receipt_number,
    )
    assert len(transport.calls) == 1
    assert content.provenance is not None
    assert content.classification is OpenDartResponseClassification.VALID_CONTENT
    assert content.provenance.request_sha256 == expected_hash
    assert content.provenance.content_sha256 == raw_artifact_identity(content_body).content_sha256
    assert content.provenance.content_length == len(content_body)
    assert content.provenance.discovery_capture_id == discovery.provenance.capture_id
    assert content.provenance.content_capture_id == content.capture.capture.capture_id
    assert content.provenance.rcept_no == receipt_number
    assert content.provenance.source_revision is None
    assert content.provenance.fetched_at == FETCHED_AT
    assert discovery_run_id != content_run_id
    with database_engine.connect() as connection:
        stored_hash = connection.execute(
            select(ingestion_runs.c.request_set_sha256).where(
                ingestion_runs.c.run_id == content_run_id
            )
        ).scalar_one()
    assert stored_hash == before_hash
    assert stored_hash != compute_request_set_sha256((discovery.request,))


@pytest.mark.integration
def test_content_transport_is_not_attempted_when_discovery_capture_is_invalid(
    database_engine: Engine, tmp_path: Path
) -> None:
    store = TemporaryLocalArtifactStore(tmp_path)
    discovery, _run, _capture = _discover(
        database_engine,
        store,
        _search_payload([_receipt()], total_count=2),
    )
    content_run_id, _request = _content_run(database_engine)
    transport = FakeOpenDartTransport([OpenDartTransportResponse(_safe_document_zip())])
    with pytest.raises(OpenDartLineageError):
        fetch_opendart_receipt_content(
            engine=database_engine,
            store=store,
            transport=transport,
            discovery_capture_id=cast(UUID, discovery.capture.capture.capture_id),
            discovery_corp_code=QUERY_CORP_CODE,
            discovery_bgn_de=QUERY_BEGIN,
            discovery_end_de=QUERY_END,
            discovery_pblntf_detail_ty=QUERY_DETAIL,
            discovery_evaluation_token=discovery.evaluation_token,
            content_run_id=content_run_id,
            content_capture_id=uuid4(),
            rcept_no="00000000000042",
            content_kind=OpenDartContentKind.DISCLOSURE_DOCUMENT,
        )
    assert transport.calls == []


@pytest.mark.integration
def test_content_xml_file_absent_and_request_limit_are_captured_but_unusable(
    database_engine: Engine, tmp_path: Path
) -> None:
    store = TemporaryLocalArtifactStore(tmp_path)
    receipt_number = _new_receipt_number()
    discovery, _discovery_run, _capture = _discover(
        database_engine, store, _search_payload([_receipt(rcept_no=receipt_number)])
    )
    content_run_id, _request = _content_run(database_engine, rcept_no=receipt_number)
    absent = (
        f"<result><status>014</status><message>{SYNTHETIC_PROVIDER_MESSAGE}</message></result>"
    ).encode()
    outcome, _transport = _fetch_content(
        database_engine,
        store,
        discovery,
        content_run_id,
        absent,
        rcept_no=receipt_number,
    )
    assert outcome.classification is OpenDartResponseClassification.FILE_ABSENT
    assert outcome.capture is not None and outcome.validation is not None
    assert outcome.validation.aggregate_disposition is ValidationDisposition.REJECTED
    assert outcome.provenance is None
    assert SYNTHETIC_PROVIDER_MESSAGE not in repr(outcome)

    limit_run_id, _request = _content_run(database_engine, rcept_no=receipt_number)
    limited = (
        f"<result><status>020</status><message>{SYNTHETIC_PROVIDER_MESSAGE}</message></result>"
    ).encode()
    outcome_limit, _transport = _fetch_content(
        database_engine,
        store,
        discovery,
        limit_run_id,
        limited,
        rcept_no=receipt_number,
    )
    assert outcome_limit.classification is OpenDartResponseClassification.REQUEST_LIMIT
    assert outcome_limit.capture is not None and outcome_limit.provenance is None
    assert outcome_limit.validation is not None
    assert outcome_limit.validation.aggregate_disposition is ValidationDisposition.REJECTED
    assert _transport.calls == [outcome_limit.request]


@pytest.mark.integration
def test_content_unknown_status_and_corrupt_archive_preserve_rejected_evidence(
    database_engine: Engine, tmp_path: Path
) -> None:
    store = TemporaryLocalArtifactStore(tmp_path)
    receipt_number = _new_receipt_number()
    discovery, _discovery_run, _capture = _discover(
        database_engine, store, _search_payload([_receipt(rcept_no=receipt_number)])
    )
    unknown_run, _request = _content_run(database_engine, rcept_no=receipt_number)
    unknown_xml = (
        f"<result><status>777</status><message>{SYNTHETIC_PROVIDER_MESSAGE}</message></result>"
    ).encode()
    unknown, _transport = _fetch_content(
        database_engine,
        store,
        discovery,
        unknown_run,
        unknown_xml,
        rcept_no=receipt_number,
    )
    assert unknown.classification is OpenDartResponseClassification.UNKNOWN_PROVIDER_STATUS
    assert unknown.capture is not None and unknown.validation is not None
    assert unknown.validation.aggregate_disposition is ValidationDisposition.REJECTED
    assert unknown.provenance is None
    assert SYNTHETIC_PROVIDER_MESSAGE not in repr(unknown)

    corrupt_run, _request = _content_run(database_engine, rcept_no=receipt_number)
    corrupt = b"SYNTHETIC_CORRUPT_ZIP_CONTENT"
    invalid, _transport = _fetch_content(
        database_engine,
        store,
        discovery,
        corrupt_run,
        corrupt,
        rcept_no=receipt_number,
    )
    assert invalid.classification is OpenDartResponseClassification.MALFORMED_RESPONSE
    assert invalid.capture is not None and invalid.validation is not None
    assert invalid.validation.aggregate_disposition is ValidationDisposition.REJECTED
    assert invalid.provenance is None
    assert store.read(invalid.capture.capture.artifact) == corrupt


@pytest.mark.integration
def test_provider_error_capture_is_not_a_content_drift_baseline(
    database_engine: Engine, tmp_path: Path
) -> None:
    store = TemporaryLocalArtifactStore(tmp_path)
    receipt_number = _new_receipt_number()
    discovery, _discovery_run, _discovery_capture = _discover(
        database_engine, store, _search_payload([_receipt(rcept_no=receipt_number)])
    )
    provider_error = (
        f"<result><status>020</status><message>{SYNTHETIC_PROVIDER_MESSAGE}</message></result>"
    ).encode()
    error_run, _request = _content_run(database_engine, rcept_no=receipt_number)
    error, _ = _fetch_content(
        database_engine,
        store,
        discovery,
        error_run,
        provider_error,
        rcept_no=receipt_number,
    )
    assert error.classification is OpenDartResponseClassification.REQUEST_LIMIT
    assert error.validation is not None
    assert error.validation.aggregate_disposition is ValidationDisposition.REJECTED
    assert error.capture is not None

    valid_zip = _safe_document_zip(
        b"<synthetic-document>provider-error-recovery</synthetic-document>"
    )
    valid_run, _request = _content_run(database_engine, rcept_no=receipt_number)
    valid, _ = _fetch_content(
        database_engine,
        store,
        discovery,
        valid_run,
        valid_zip,
        rcept_no=receipt_number,
    )
    assert valid.classification is OpenDartResponseClassification.VALID_CONTENT
    assert valid.provenance is not None
    assert _capture_counts(database_engine, capture_id=error.capture.capture.capture_id) == (
        1,
        1,
        len(OPENDART_CONTENT_VALIDATION_RULE_IDS),
    )
    assert store.read(error.capture.capture.artifact) == provider_error


@pytest.mark.integration
def test_malformed_content_capture_is_not_a_content_drift_baseline(
    database_engine: Engine, tmp_path: Path
) -> None:
    store = TemporaryLocalArtifactStore(tmp_path)
    receipt_number = _new_receipt_number()
    discovery, _discovery_run, _discovery_capture = _discover(
        database_engine, store, _search_payload([_receipt(rcept_no=receipt_number)])
    )
    malformed = b"SYNTHETIC_MALFORMED_ZIP_CONTENT"
    malformed_run, _request = _content_run(database_engine, rcept_no=receipt_number)
    rejected, _ = _fetch_content(
        database_engine,
        store,
        discovery,
        malformed_run,
        malformed,
        rcept_no=receipt_number,
    )
    assert rejected.classification is OpenDartResponseClassification.MALFORMED_RESPONSE
    assert rejected.validation is not None
    assert rejected.validation.aggregate_disposition is ValidationDisposition.REJECTED
    assert rejected.capture is not None

    valid_zip = _safe_document_zip(b"<synthetic-document>malformed-recovery</synthetic-document>")
    valid_run, _request = _content_run(database_engine, rcept_no=receipt_number)
    valid, _ = _fetch_content(
        database_engine,
        store,
        discovery,
        valid_run,
        valid_zip,
        rcept_no=receipt_number,
    )
    assert valid.classification is OpenDartResponseClassification.VALID_CONTENT
    assert valid.provenance is not None
    assert _capture_counts(database_engine, capture_id=rejected.capture.capture.capture_id) == (
        1,
        1,
        len(OPENDART_CONTENT_VALIDATION_RULE_IDS),
    )
    assert store.read(rejected.capture.capture.artifact) == malformed


@pytest.mark.integration
def test_unrelated_rejected_capture_does_not_drift_from_valid_content_baseline(
    database_engine: Engine, tmp_path: Path
) -> None:
    store = TemporaryLocalArtifactStore(tmp_path)
    receipt_number = _new_receipt_number()
    discovery, _discovery_run, _discovery_capture = _discover(
        database_engine, store, _search_payload([_receipt(rcept_no=receipt_number)])
    )
    valid_zip = _safe_document_zip(b"<synthetic-document>stable</synthetic-document>")
    first_run, _request = _content_run(database_engine, rcept_no=receipt_number)
    first, _ = _fetch_content(
        database_engine,
        store,
        discovery,
        first_run,
        valid_zip,
        rcept_no=receipt_number,
    )
    assert first.provenance is not None

    error_xml = (
        f"<result><status>020</status><message>{SYNTHETIC_PROVIDER_MESSAGE}</message></result>"
    ).encode()
    error_run, _request = _content_run(database_engine, rcept_no=receipt_number)
    error, _ = _fetch_content(
        database_engine,
        store,
        discovery,
        error_run,
        error_xml,
        rcept_no=receipt_number,
    )
    assert error.validation is not None
    assert error.validation.aggregate_disposition is ValidationDisposition.REJECTED

    repeat_run, _request = _content_run(database_engine, rcept_no=receipt_number)
    repeat, _ = _fetch_content(
        database_engine,
        store,
        discovery,
        repeat_run,
        valid_zip,
        rcept_no=receipt_number,
    )
    assert repeat.classification is OpenDartResponseClassification.VALID_CONTENT
    assert repeat.provenance is not None
    assert first.capture is not None and error.capture is not None and repeat.capture is not None
    assert store.read(first.capture.capture.artifact) == valid_zip
    assert store.read(error.capture.capture.artifact) == error_xml
    assert store.read(repeat.capture.capture.artifact) == valid_zip


@pytest.mark.integration
def test_partial_content_validation_findings_are_not_a_drift_baseline(
    database_engine: Engine, tmp_path: Path
) -> None:
    store = TemporaryLocalArtifactStore(tmp_path)
    receipt_number = _new_receipt_number()
    discovery, _discovery_run, _discovery_capture = _discover(
        database_engine, store, _search_payload([_receipt(rcept_no=receipt_number)])
    )
    valid_zip = _safe_document_zip(b"<synthetic-document>partial-evaluation</synthetic-document>")
    request = opendart_content_request_identity(
        rcept_no=receipt_number,
        content_kind=OpenDartContentKind.DISCLOSURE_DOCUMENT,
    )
    partial_run = _run_id(database_engine, request)
    partial_capture_id = uuid4()
    partial_capture = capture_raw_artifact(
        engine=database_engine,
        store=store,
        run_id=partial_run,
        capture_id=partial_capture_id,
        request=request,
        request_set=(request,),
        payload=valid_zip,
        fetched_at=FETCHED_AT,
        purpose=OPENDART_CAPTURE_PURPOSE,
        storage=OPENDART_CAPTURE_STORAGE,
        source_revision=None,
        artifact_format="zip_or_xml",
    )
    with database_engine.begin() as connection:
        connection.execute(
            validation_findings.insert().values(
                finding_id=uuid4(),
                capture_id=partial_capture_id,
                content_sha256=partial_capture.capture.artifact.content_sha256,
                content_length=partial_capture.capture.artifact.content_length,
                rule_id=OPENDART_CONTENT_VALIDATION_RULE_IDS[0],
                rule_version=OPENDART_RULE_VERSION,
                severity="INFO",
                disposition=ValidationDisposition.VALID.value,
                reason_code="VALID-SOURCE-STRUCTURE",
                evaluated_at=OPERATION_AT,
            )
        )

    valid_run, _request = _content_run(database_engine, rcept_no=receipt_number)
    valid, _ = _fetch_content(
        database_engine,
        store,
        discovery,
        valid_run,
        valid_zip,
        rcept_no=receipt_number,
    )
    assert valid.classification is OpenDartResponseClassification.VALID_CONTENT
    assert valid.provenance is not None
    assert _capture_counts(database_engine, capture_id=partial_capture_id) == (1, 1, 1)
    assert store.read(partial_capture.capture.artifact) == valid_zip


@pytest.mark.integration
def test_content_preflight_denial_has_zero_transport_and_capture_writes(
    database_engine: Engine, tmp_path: Path
) -> None:
    store = TemporaryLocalArtifactStore(tmp_path)
    receipt_number = _new_receipt_number()
    discovery, _discovery_run, _capture = _discover(
        database_engine, store, _search_payload([_receipt(rcept_no=receipt_number)])
    )
    request = opendart_content_request_identity(
        rcept_no=receipt_number,
        content_kind=OpenDartContentKind.DISCLOSURE_DOCUMENT,
    )
    content_run_id = _run_id(
        database_engine,
        request,
        permitted_purposes=("synthetic_unrelated_purpose",),
    )
    capture_id = uuid4()
    transport = FakeOpenDartTransport([OpenDartTransportResponse(_safe_document_zip())])
    with pytest.raises(CaptureRightsDeniedError):
        fetch_opendart_receipt_content(
            engine=database_engine,
            store=store,
            transport=transport,
            discovery_capture_id=cast(UUID, discovery.capture.capture.capture_id),
            discovery_corp_code=QUERY_CORP_CODE,
            discovery_bgn_de=QUERY_BEGIN,
            discovery_end_de=QUERY_END,
            discovery_pblntf_detail_ty=QUERY_DETAIL,
            discovery_evaluation_token=discovery.evaluation_token,
            content_run_id=content_run_id,
            content_capture_id=capture_id,
            rcept_no=receipt_number,
            content_kind=OpenDartContentKind.DISCLOSURE_DOCUMENT,
        )
    assert transport.calls == []
    assert _capture_counts(database_engine, capture_id=capture_id) == (0, 0, 0)


@pytest.mark.integration
def test_content_raw_size_cap_fails_before_capture(database_engine: Engine, tmp_path: Path) -> None:
    store = TemporaryLocalArtifactStore(tmp_path)
    receipt_number = _new_receipt_number()
    discovery, _discovery_run, _capture = _discover(
        database_engine, store, _search_payload([_receipt(rcept_no=receipt_number)])
    )
    content_run_id, _request = _content_run(database_engine, rcept_no=receipt_number)
    content_capture_id = uuid4()
    oversize = b"x" * (CONTENT_MAX_RESPONSE_BYTES + 1)
    outcome, transport = _fetch_content(
        database_engine,
        store,
        discovery,
        content_run_id,
        oversize,
        rcept_no=receipt_number,
        content_capture_id=content_capture_id,
    )
    assert len(transport.calls) == 1
    assert outcome.classification is OpenDartResponseClassification.OVERSIZED_RESPONSE
    assert outcome.capture is None and outcome.validation is None
    assert _capture_counts(database_engine, capture_id=content_capture_id) == (0, 0, 0)


@pytest.mark.integration
def test_same_receipt_same_bytes_deduplicates_raw_but_keeps_capture_events(
    database_engine: Engine, tmp_path: Path
) -> None:
    store = TemporaryLocalArtifactStore(tmp_path)
    receipt_number = _new_receipt_number()
    discovery, _discovery_run, _discovery_capture = _discover(
        database_engine, store, _search_payload([_receipt(rcept_no=receipt_number)])
    )
    content_run_id, _request = _content_run(database_engine, rcept_no=receipt_number)
    body = _safe_document_zip(b"<synthetic-document>same</synthetic-document>")
    first, _ = _fetch_content(
        database_engine, store, discovery, content_run_id, body, rcept_no=receipt_number
    )
    second, _ = _fetch_content(
        database_engine, store, discovery, content_run_id, body, rcept_no=receipt_number
    )
    assert first.provenance is not None and second.provenance is not None
    assert first.capture.capture.capture_id != second.capture.capture.capture_id
    assert first.provenance.content_sha256 == second.provenance.content_sha256
    assert first.capture.raw_object_created is True
    assert second.capture.raw_object_created is False
    with database_engine.connect() as connection:
        captures = connection.execute(
            select(func.count())
            .select_from(artifact_captures)
            .where(artifact_captures.c.request_sha256 == first.provenance.request_sha256)
        ).scalar_one()
        raw_count = connection.execute(
            select(func.count())
            .select_from(raw_artifacts)
            .where(
                raw_artifacts.c.content_sha256 == first.provenance.content_sha256,
                raw_artifacts.c.content_length == first.provenance.content_length,
            )
        ).scalar_one()
    assert captures == 2
    assert raw_count == 1


def _read_financial_authority(
    engine: Engine,
    store: TemporaryLocalArtifactStore,
    discovery: OpenDartDiscoveryOutcome,
    content: object,
    *,
    rcept_no: str,
    reprt_code: str,
):
    content_outcome = cast(object, content)
    return read_opendart_financial_authority(
        engine=engine,
        store=store,
        discovery_capture_id=cast(UUID, discovery.capture.capture.capture_id),
        discovery_corp_code=QUERY_CORP_CODE,
        discovery_bgn_de=QUERY_BEGIN,
        discovery_end_de=QUERY_END,
        discovery_pblntf_detail_ty=QUERY_DETAIL,
        discovery_evaluation_token=discovery.evaluation_token,
        rcept_no=rcept_no,
        reprt_code=reprt_code,
        content_capture_id=cast(UUID, content_outcome.capture.capture.capture_id),
        content_evaluation_token=content_outcome.evaluation_token,
    )


@pytest.mark.integration
def test_financial_authority_replays_valid_xbrl_lineage_and_keeps_runs_separate(
    database_engine: Engine, tmp_path: Path
) -> None:
    store = TemporaryLocalArtifactStore(tmp_path)
    receipt_number = _new_receipt_number()
    discovery, discovery_run, _discovery_capture = _discover(
        database_engine,
        store,
        _search_payload([_receipt(rcept_no=receipt_number)]),
    )
    content_run, _request = _content_run(
        database_engine,
        rcept_no=receipt_number,
        content_kind=OpenDartContentKind.FINANCIAL_XBRL,
        reprt_code="11011",
    )
    content, _transport = _fetch_content(
        database_engine,
        store,
        discovery,
        content_run,
        _safe_document_zip(b"SYNTHETIC_FINANCIAL_XBRL_CONTAINER"),
        rcept_no=receipt_number,
        content_kind=OpenDartContentKind.FINANCIAL_XBRL,
        reprt_code="11011",
    )
    assert content.provenance is not None

    authority = _read_financial_authority(
        database_engine,
        store,
        discovery,
        content,
        rcept_no=receipt_number,
        reprt_code="11011",
    )
    assert authority.receipt.rcept_no == receipt_number
    assert authority.reprt_code == "11011"
    assert authority.content_subject.payload == _safe_document_zip(
        b"SYNTHETIC_FINANCIAL_XBRL_CONTAINER"
    )
    assert authority.discovery_validation.aggregate_disposition is ValidationDisposition.VALID
    assert authority.content_validation.aggregate_disposition is ValidationDisposition.VALID
    assert authority.discovery_capture.run.run_id == discovery_run
    assert authority.content_subject.capture.run.run_id == content_run
    assert authority.discovery_capture.run.run_id != authority.content_subject.capture.run.run_id
    assert "SYNTHETIC_FINANCIAL_XBRL_CONTAINER" not in repr(authority)


@pytest.mark.integration
def test_financial_authority_requires_valid_p2_07_xbrl_capture_and_rejects_document_kind(
    database_engine: Engine, tmp_path: Path
) -> None:
    store = TemporaryLocalArtifactStore(tmp_path)
    receipt_number = _new_receipt_number()
    discovery, _run, _capture = _discover(
        database_engine,
        store,
        _search_payload([_receipt(rcept_no=receipt_number)]),
    )
    invalid_run, _request = _content_run(
        database_engine,
        rcept_no=receipt_number,
        content_kind=OpenDartContentKind.FINANCIAL_XBRL,
        reprt_code="11011",
    )
    invalid, _transport = _fetch_content(
        database_engine,
        store,
        discovery,
        invalid_run,
        b"NOT_A_ZIP",
        rcept_no=receipt_number,
        content_kind=OpenDartContentKind.FINANCIAL_XBRL,
        reprt_code="11011",
    )
    assert invalid.provenance is None
    with pytest.raises(OpenDartLineageError):
        _read_financial_authority(
            database_engine,
            store,
            discovery,
            invalid,
            rcept_no=receipt_number,
            reprt_code="11011",
        )

    document_run, _request = _content_run(database_engine, rcept_no=receipt_number)
    document, _transport = _fetch_content(
        database_engine,
        store,
        discovery,
        document_run,
        _safe_document_zip(),
        rcept_no=receipt_number,
    )
    assert document.provenance is not None
    with pytest.raises(OpenDartLineageError):
        _read_financial_authority(
            database_engine,
            store,
            discovery,
            document,
            rcept_no=receipt_number,
            reprt_code="11011",
        )


@pytest.mark.integration
def test_financial_authority_rejects_receipt_content_drift(
    database_engine: Engine, tmp_path: Path
) -> None:
    store = TemporaryLocalArtifactStore(tmp_path)
    receipt_number = _new_receipt_number()
    discovery, _run, _capture = _discover(
        database_engine,
        store,
        _search_payload([_receipt(rcept_no=receipt_number)]),
    )
    first_run, _request = _content_run(
        database_engine,
        rcept_no=receipt_number,
        content_kind=OpenDartContentKind.FINANCIAL_XBRL,
        reprt_code="11011",
    )
    first, _transport = _fetch_content(
        database_engine,
        store,
        discovery,
        first_run,
        _safe_document_zip(b"SYNTHETIC_FINANCIAL_VERSION_A"),
        rcept_no=receipt_number,
        content_kind=OpenDartContentKind.FINANCIAL_XBRL,
        reprt_code="11011",
    )
    second, _transport = _fetch_content(
        database_engine,
        store,
        discovery,
        first_run,
        _safe_document_zip(b"SYNTHETIC_FINANCIAL_VERSION_B"),
        rcept_no=receipt_number,
        content_kind=OpenDartContentKind.FINANCIAL_XBRL,
        reprt_code="11011",
    )
    assert second.classification is OpenDartResponseClassification.RECEIPT_CONTENT_DRIFT
    assert first.provenance is not None
    with pytest.raises(OpenDartLineageError, match="receipt financial content drift"):
        _read_financial_authority(
            database_engine,
            store,
            discovery,
            first,
            rcept_no=receipt_number,
            reprt_code="11011",
        )


@pytest.mark.integration
def test_financial_authority_current_rights_denial_returns_no_authority(
    database_engine: Engine, tmp_path: Path
) -> None:
    store = TemporaryLocalArtifactStore(tmp_path)
    receipt_number = _new_receipt_number()
    discovery, _run, _capture = _discover(
        database_engine,
        store,
        _search_payload([_receipt(rcept_no=receipt_number)]),
    )
    content_run, _request = _content_run(
        database_engine,
        rcept_no=receipt_number,
        content_kind=OpenDartContentKind.FINANCIAL_XBRL,
        reprt_code="11011",
    )
    content, _transport = _fetch_content(
        database_engine,
        store,
        discovery,
        content_run,
        _safe_document_zip(b"SYNTHETIC_FINANCIAL_RIGHTS"),
        rcept_no=receipt_number,
        content_kind=OpenDartContentKind.FINANCIAL_XBRL,
        reprt_code="11011",
    )
    policy_version = content.capture.capture.run.policy.policy_version
    with database_engine.begin() as connection:
        connection.execute(
            data_source_policy_versions.update()
            .where(data_source_policy_versions.c.policy_version == policy_version)
            .values(permitted_purposes=["synthetic_fixture_validation", OPENDART_CAPTURE_PURPOSE])
        )

    with pytest.raises(ValidationRightsDeniedError):
        _read_financial_authority(
            database_engine,
            store,
            discovery,
            content,
            rcept_no=receipt_number,
            reprt_code="11011",
        )


def test_financial_authority_api_does_not_accept_bytes_or_caller_provenance() -> None:
    parameters = inspect.signature(read_opendart_financial_authority).parameters
    assert "payload" not in parameters
    assert "provenance" not in parameters
    assert "content_provenance" not in parameters
    assert "receipt" not in parameters


@pytest.mark.integration
def test_same_receipt_different_bytes_is_drift_without_overwrite(
    database_engine: Engine, tmp_path: Path
) -> None:
    store = TemporaryLocalArtifactStore(tmp_path)
    receipt_number = _new_receipt_number()
    discovery, _discovery_run, _discovery_capture = _discover(
        database_engine, store, _search_payload([_receipt(rcept_no=receipt_number)])
    )
    content_run_id, _request = _content_run(database_engine, rcept_no=receipt_number)
    original = _safe_document_zip(b"<synthetic-document>version-a</synthetic-document>")
    drifted = _safe_document_zip(b"<synthetic-document>version-b</synthetic-document>")
    first, _ = _fetch_content(
        database_engine, store, discovery, content_run_id, original, rcept_no=receipt_number
    )
    second, _ = _fetch_content(
        database_engine, store, discovery, content_run_id, drifted, rcept_no=receipt_number
    )
    assert first.provenance is not None
    assert second.classification is OpenDartResponseClassification.RECEIPT_CONTENT_DRIFT
    assert second.validation is not None
    assert second.validation.aggregate_disposition is ValidationDisposition.VALID
    assert second.provenance is None
    assert store.read(first.capture.capture.artifact) == original
    assert store.read(second.capture.capture.artifact) == drifted
    assert _capture_counts(database_engine, capture_id=first.capture.capture.capture_id) == (
        1,
        1,
        len(OPENDART_CONTENT_VALIDATION_RULE_IDS),
    )
    assert _capture_counts(database_engine, capture_id=second.capture.capture.capture_id) == (
        1,
        1,
        len(OPENDART_CONTENT_VALIDATION_RULE_IDS),
    )
    with database_engine.connect() as connection:
        rows = connection.execute(
            select(artifact_captures.c.content_sha256, artifact_captures.c.content_length).where(
                artifact_captures.c.request_sha256 == first.provenance.request_sha256
            )
        ).all()
    assert len(rows) == 2
    identities = {(row.content_sha256, row.content_length) for row in rows}
    assert identities == {
        (raw_artifact_identity(original).content_sha256, len(original)),
        (raw_artifact_identity(drifted).content_sha256, len(drifted)),
    }


@pytest.mark.integration
def test_content_xbrl_request_hash_includes_explicit_report_code(
    database_engine: Engine, tmp_path: Path
) -> None:
    store = TemporaryLocalArtifactStore(tmp_path)
    receipt_number = _new_receipt_number()
    discovery, _discovery_run, _capture = _discover(
        database_engine,
        store,
        _search_payload([_receipt(rcept_no=receipt_number, report_nm="Synthetic generic report")]),
    )
    content_run_id, expected_request = _content_run(
        database_engine,
        rcept_no=receipt_number,
        content_kind=OpenDartContentKind.FINANCIAL_XBRL,
        reprt_code="11014",
    )
    body = _zip_bytes([("synthetic.xml", b"<synthetic-instance />")])
    outcome, _transport = _fetch_content(
        database_engine,
        store,
        discovery,
        content_run_id,
        body,
        rcept_no=receipt_number,
        content_kind=OpenDartContentKind.FINANCIAL_XBRL,
        reprt_code="11014",
    )
    assert outcome.provenance is not None
    assert outcome.provenance.reprt_code == "11014"
    assert outcome.provenance.request_sha256 == canonical_sha256(expected_request)
    assert {item.name: item.value for item in outcome.request.parameters}["reprt_code"] == "11014"


def test_repository_fixtures_are_synthetic_only() -> None:
    source = Path(__file__).read_text(encoding="utf-8")
    assert "SYNTHETIC_" in source
    assert "api_key" not in inspect.signature(discover_opendart_receipts).parameters
