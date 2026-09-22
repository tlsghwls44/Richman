from __future__ import annotations

import inspect
import json
import os
from dataclasses import dataclass, field
from dataclasses import fields as dataclass_fields
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import cast
from uuid import UUID, uuid4

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import Engine, func, select
from sqlalchemy.engine import make_url

from core.config import Settings
from core.database import create_database_engine
from core.market_data import (
    KRX_CAPTURE_PURPOSE,
    KRX_CAPTURE_STORAGE,
    KRX_MAX_ATTEMPTS,
    KRX_MAX_RESPONSE_BYTES,
    KRX_MAX_ROWS,
    KRX_PROVIDER_ERROR_ENVELOPE,
    KRX_RESOURCE_KEYS,
    KRX_RULE_VERSION,
    KRX_SERVICE_SPECS,
    KRX_SOURCE_KEY,
    KRX_SUCCESS_ROW_CONTAINER,
    KRX_VALIDATION_RULE_IDS,
    P2_05_SERVICE_SPEC_PIN,
    CaptureRightsDeniedError,
    KrxFetchResult,
    KrxParsedResponse,
    KrxResponseClassification,
    KrxTransportResponse,
    TemporaryLocalArtifactStore,
    ValidationDisposition,
    ValidationSeverity,
    ValidationSubject,
    build_krx_request,
    capture_krx_resource,
    krx_request_identity,
    krx_validation_rules,
    parse_krx_response,
    preflight_capture_rights,
    raw_artifact_identity,
    request_set_sha256,
)
from core.market_data.canonical import canonical_sha256
from core.market_data.contracts import (
    ArtifactCaptureRef,
    IngestionRunIdentity,
    SourcePolicyRef,
    SourceResource,
)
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
BUSINESS_DATE = date(2026, 9, 20)
BUSINESS_DATE_TEXT = "20260920"


@dataclass
class FakeKrxTransport:
    outcomes: list[object]
    calls: list[object] = field(default_factory=list)

    def fetch(self, request):  # type: ignore[no-untyped-def]
        self.calls.append(request)
        outcome = self.outcomes.pop(0)
        if isinstance(outcome, BaseException):
            raise outcome
        return cast(KrxTransportResponse, outcome)


def _disposable_test_dsn() -> str | None:
    dsn = os.environ.get("TEST_DATABASE_URL")
    if dsn is None:
        return None
    host = (make_url(dsn).host or "").casefold()
    if "supabase.co" in host:
        raise RuntimeError("P2-05 tests must not target a shared Supabase project")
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


@pytest.fixture(autouse=True)
def trusted_operation_clocks(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("core.market_data.capture._utc_now", lambda: OPERATION_AT)
    monkeypatch.setattr("core.market_data.krx._utc_now", lambda: OPERATION_AT)
    monkeypatch.setattr("core.market_data.validation._utc_now", lambda: OPERATION_AT)


def _json(payload: object) -> bytes:
    return json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")


def _daily_row(
    *, identifier: str = "SYN001", response_date: str = BUSINESS_DATE_TEXT
) -> dict[str, str]:
    return {
        "BAS_DD": response_date,
        "ISU_CD": identifier,
        "ISU_NM": "Synthetic Security",
        "MKT_NM": "KOSPI",
        "SECT_TP_NM": "Synthetic Sector",
        "TDD_CLSPRC": "100",
        "CMPPREVDD_PRC": "1",
        "FLUC_RT": "1.00",
        "TDD_OPNPRC": "99",
        "TDD_HGPRC": "101",
        "TDD_LWPRC": "98",
        "ACC_TRDVOL": "1000",
        "ACC_TRDVAL": "100000",
        "MKTCAP": "1000000",
        "LIST_SHRS": "10000",
    }


def _master_row(*, short_identifier: str = "SYN001") -> dict[str, str]:
    return {
        "ISU_CD": "SYNTHETIC-CODE-001",
        "ISU_SRT_CD": short_identifier,
        "ISU_NM": "Synthetic Security",
        "ISU_ABBRV": "Synthetic",
        "ISU_ENG_NM": "Synthetic Security",
        "LIST_DD": "20200102",
        "MKT_TP_NM": "KOSPI",
        "SECUGRP_NM": "Stock",
        "SECT_TP_NM": "Synthetic Sector",
        "KIND_STKCERT_TP_NM": "Common",
        "PARVAL": "5000",
        "LIST_SHRS": "10000",
    }


def _valid_daily_payload(*, response_date: str = BUSINESS_DATE_TEXT) -> bytes:
    return _json({KRX_SUCCESS_ROW_CONTAINER: [_daily_row(response_date=response_date)]})


def _valid_master_payload(*, short_identifier: str = "SYN001") -> bytes:
    return _json({KRX_SUCCESS_ROW_CONTAINER: [_master_row(short_identifier=short_identifier)]})


def _subject(resource_key: str, payload: bytes) -> ValidationSubject:
    request = krx_request_identity(resource_key, BUSINESS_DATE)
    run = IngestionRunIdentity(
        run_id=uuid4(),
        policy=SourcePolicyRef(source_key=KRX_SOURCE_KEY, policy_version="synthetic.p2-05"),
        started_at=RUN_STARTED_AT,
        request_set_sha256=request_set_sha256((request,)),
    )
    capture = ArtifactCaptureRef(
        capture_id=uuid4(),
        run=run,
        resource=SourceResource(source_key=KRX_SOURCE_KEY, resource_key=resource_key),
        request_sha256=canonical_sha256(request),
        artifact=raw_artifact_identity(payload),
        fetched_at=FETCHED_AT,
        source_revision=None,
        artifact_format="json",
    )
    return ValidationSubject(capture=capture, payload=payload)


def _insert_policy_and_run(
    engine: Engine,
    *,
    request,
    valid_until: datetime | None = OPERATION_AT + timedelta(days=1),
) -> UUID:
    run_id = uuid4()
    policy_version = f"synthetic.p2-05.{uuid4().hex}"
    with engine.begin() as connection:
        connection.execute(
            data_source_policy_versions.insert(),
            {
                "source_key": KRX_SOURCE_KEY,
                "policy_version": policy_version,
                "license_status": "ACTIVE",
                "valid_from": RUN_STARTED_AT - timedelta(days=1),
                "valid_until": valid_until,
                "permitted_purposes": [
                    KRX_CAPTURE_PURPOSE,
                    "synthetic_fixture_validation",
                ],
                "permitted_storage": [KRX_CAPTURE_STORAGE],
                "retention_class": "synthetic.temporary",
                "purge_dependency": "synthetic.test_end",
                "created_at": RUN_STARTED_AT,
            },
        )
        connection.execute(
            ingestion_runs.insert(),
            {
                "run_id": run_id,
                "source_key": KRX_SOURCE_KEY,
                "policy_version": policy_version,
                "started_at": RUN_STARTED_AT,
                "request_set_sha256": request_set_sha256((request,)),
            },
        )
    return run_id


def _counts(engine: Engine, *, capture_id: UUID, payload: bytes) -> tuple[int, int, int]:
    identity = raw_artifact_identity(payload)
    with engine.connect() as connection:
        raw_count = connection.execute(
            select(func.count())
            .select_from(raw_artifacts)
            .where(
                raw_artifacts.c.content_sha256 == identity.content_sha256,
                raw_artifacts.c.content_length == identity.content_length,
            )
        ).scalar_one()
        capture_count = connection.execute(
            select(func.count())
            .select_from(artifact_captures)
            .where(artifact_captures.c.capture_id == capture_id)
        ).scalar_one()
        finding_count = connection.execute(
            select(func.count())
            .select_from(validation_findings)
            .where(validation_findings.c.capture_id == capture_id)
        ).scalar_one()
    return raw_count, capture_count, finding_count


def _table_counts(engine: Engine) -> tuple[int, int, int]:
    with engine.connect() as connection:
        return (
            connection.execute(select(func.count()).select_from(raw_artifacts)).scalar_one(),
            connection.execute(select(func.count()).select_from(artifact_captures)).scalar_one(),
            connection.execute(select(func.count()).select_from(validation_findings)).scalar_one(),
        )


def test_service_spec_pin_and_four_service_mappings() -> None:
    assert P2_05_SERVICE_SPEC_PIN == "PASS_BOUNDED_TO_DOCUMENTED_SUCCESS_CONTRACT"
    assert KRX_PROVIDER_ERROR_ENVELOPE == "DEFERRED_UNDOCUMENTED"
    assert KRX_RESOURCE_KEYS == (
        "kospi_security_master",
        "kosdaq_security_master",
        "kospi_daily_trading",
        "kosdaq_daily_trading",
    )
    assert set(KRX_SERVICE_SPECS) == set(KRX_RESOURCE_KEYS)
    assert KRX_SERVICE_SPECS["kospi_security_master"].api_id == "stk_isu_base_info"
    assert KRX_SERVICE_SPECS["kosdaq_security_master"].api_id == "ksq_isu_base_info"
    assert KRX_SERVICE_SPECS["kospi_daily_trading"].api_id == "stk_bydd_trd"
    assert KRX_SERVICE_SPECS["kosdaq_daily_trading"].api_id == "ksq_bydd_trd"


def test_request_identity_is_deterministic_and_singleton() -> None:
    first = build_krx_request("kospi_daily_trading", BUSINESS_DATE)
    second = build_krx_request("kospi_daily_trading", BUSINESS_DATE)

    assert first == second
    assert first.resource.source_key == KRX_SOURCE_KEY
    assert first.resource.resource_key == "kospi_daily_trading"
    assert first.operation == "fetch_business_date_snapshot"
    assert first.parameters == (first.parameters[0],)
    assert first.parameters[0].name == "requested_business_date"
    assert first.parameters[0].value == BUSINESS_DATE.isoformat()
    assert "basDd" not in repr(first)
    assert BUSINESS_DATE_TEXT not in repr(first)
    assert request_set_sha256((first,)) == request_set_sha256((second,))


def test_unsupported_service_and_invalid_date_reject_before_transport() -> None:
    transport = FakeKrxTransport([KrxTransportResponse(200, _valid_daily_payload())])
    with pytest.raises(ValueError, match="unsupported KRX resource"):
        capture_krx_resource(
            engine=cast(Engine, object()),
            store=cast(TemporaryLocalArtifactStore, object()),
            transport=transport,
            run_id=uuid4(),
            capture_id=uuid4(),
            resource_key="unsupported_service",
            business_date=BUSINESS_DATE,
        )
    assert transport.calls == []

    with pytest.raises(TypeError, match="business_date"):
        capture_krx_resource(
            engine=cast(Engine, object()),
            store=cast(TemporaryLocalArtifactStore, object()),
            transport=transport,
            run_id=uuid4(),
            capture_id=uuid4(),
            resource_key="kospi_daily_trading",
            business_date=cast(date, "20260920"),
        )
    assert transport.calls == []


def test_daily_and_master_parsers_preserve_documented_rows_without_normalization() -> None:
    daily = _daily_row()
    daily["ISU_NM"] = "  Synthetic Security  "
    daily_result = parse_krx_response(
        _json({KRX_SUCCESS_ROW_CONTAINER: [daily]}),
        resource_key="kospi_daily_trading",
        business_date=BUSINESS_DATE,
    )
    master_result = parse_krx_response(
        _valid_master_payload(),
        resource_key="kospi_security_master",
        business_date=BUSINESS_DATE,
    )

    assert daily_result.classification is KrxResponseClassification.VALID_SUCCESS_RESULT
    assert daily_result.rows[0]["ISU_NM"] == "  Synthetic Security  "
    assert master_result.classification is KrxResponseClassification.VALID_SUCCESS_RESULT
    assert master_result.rows[0]["ISU_SRT_CD"] == master_result.rows[0]["ISU_SRT_CD"]
    assert master_result.rows[0]["ISU_SRT_CD"] == daily_result.rows[0]["ISU_CD"]


@pytest.mark.parametrize(
    ("payload", "expected"),
    [
        (b"{", KrxResponseClassification.MALFORMED_RESPONSE),
        (b"{}", KrxResponseClassification.MISSING_SUCCESS_ROW_CONTAINER),
        (
            _json({"synthetic_unpinned_envelope": {"marker": "fixture"}}),
            KrxResponseClassification.UNKNOWN_RESPONSE_ENVELOPE,
        ),
        (
            _json({KRX_SUCCESS_ROW_CONTAINER: [{"ISU_CD": 1}]}),
            KrxResponseClassification.MALFORMED_RESPONSE,
        ),
    ],
)
def test_success_parser_fail_closed_without_provider_error_interpretation(
    payload: bytes,
    expected: KrxResponseClassification,
) -> None:
    result = parse_krx_response(
        payload,
        resource_key="kospi_daily_trading",
        business_date=BUSINESS_DATE,
    )
    assert result.classification is expected


def test_unknown_json_envelope_fails_closed() -> None:
    result = parse_krx_response(
        _json({"synthetic_unpinned_envelope": {"marker": "fixture"}}),
        resource_key="kospi_daily_trading",
        business_date=BUSINESS_DATE,
    )
    assert result.classification is KrxResponseClassification.UNKNOWN_RESPONSE_ENVELOPE
    assert result.rows == ()


def test_empty_documented_success_result_is_distinct() -> None:
    result = parse_krx_response(
        _json({KRX_SUCCESS_ROW_CONTAINER: []}),
        resource_key="kospi_daily_trading",
        business_date=BUSINESS_DATE,
    )
    assert result.classification is KrxResponseClassification.EMPTY_SUCCESS_RESULT
    assert result.rows == ()


def test_response_and_row_safety_caps_fail_closed_without_truncation() -> None:
    oversized_response = parse_krx_response(
        b"0" * (KRX_MAX_RESPONSE_BYTES + 1),
        resource_key="kospi_daily_trading",
        business_date=BUSINESS_DATE,
    )
    assert oversized_response.classification is KrxResponseClassification.MALFORMED_RESPONSE
    assert oversized_response.rows == ()

    oversized_row_payload = _json(
        {KRX_SUCCESS_ROW_CONTAINER: [{} for _ in range(KRX_MAX_ROWS + 1)]}
    )
    assert len(oversized_row_payload) <= KRX_MAX_RESPONSE_BYTES
    oversized_rows = parse_krx_response(
        oversized_row_payload,
        resource_key="kospi_daily_trading",
        business_date=BUSINESS_DATE,
    )
    assert oversized_rows.classification is KrxResponseClassification.MALFORMED_RESPONSE
    assert oversized_rows.rows == ()


@pytest.mark.parametrize(
    ("resource_key", "payload", "rule_id", "expected_reason"),
    [
        (
            "kospi_daily_trading",
            _json({KRX_SUCCESS_ROW_CONTAINER: [{"BAS_DD": BUSINESS_DATE_TEXT}]}),
            "krx.required_fields",
            "MISSING_REQUIRED_FIELD",
        ),
        (
            "kospi_daily_trading",
            _valid_daily_payload(response_date="20260921"),
            "krx.request_date_match",
            "REQUEST_DATE_MISMATCH",
        ),
        (
            "kospi_daily_trading",
            _json(
                {
                    KRX_SUCCESS_ROW_CONTAINER: [
                        _daily_row(identifier="SYN001"),
                        _daily_row(identifier="SYN001"),
                    ]
                }
            ),
            "krx.duplicate_identifier",
            "DUPLICATE_IDENTIFIER",
        ),
        (
            "kospi_security_master",
            _json({KRX_SUCCESS_ROW_CONTAINER: [{**_master_row(), "ISU_SRT_CD": ""}]}),
            "krx.identifier_present",
            "IDENTIFIER_NOT_PRESENT",
        ),
    ],
)
def test_structural_validation_rules(
    resource_key: str,
    payload: bytes,
    rule_id: str,
    expected_reason: str,
) -> None:
    rule = next(
        item
        for item in krx_validation_rules(resource_key, BUSINESS_DATE)
        if item.rule_id == rule_id
    )
    result = rule.evaluate(_subject(resource_key, payload))
    assert rule.rule_version == KRX_RULE_VERSION
    assert result.disposition is ValidationDisposition.REJECTED
    assert result.severity is ValidationSeverity.ERROR
    assert result.reason_code == expected_reason


def test_rule_set_has_only_p2_05_rules() -> None:
    rules = krx_validation_rules("kospi_daily_trading", BUSINESS_DATE)
    assert tuple(rule.rule_id for rule in rules) == KRX_VALIDATION_RULE_IDS
    assert {rule.rule_version for rule in rules} == {"p2-05-v1"}


def test_empty_success_envelope_is_quarantined_by_response_rule() -> None:
    subject = _subject(
        "kospi_daily_trading",
        _json({KRX_SUCCESS_ROW_CONTAINER: []}),
    )
    rule = next(
        item
        for item in krx_validation_rules("kospi_daily_trading", BUSINESS_DATE)
        if item.rule_id == "krx.response_envelope"
    )
    result = rule.evaluate(subject)
    assert result.disposition is ValidationDisposition.QUARANTINED
    assert result.severity is ValidationSeverity.WARNING
    assert result.reason_code == "EMPTY_SUCCESS_RESULT"


def test_no_real_transport_or_credential_escape_hatch() -> None:
    source = (ROOT / "core" / "market_data" / "krx.py").read_text(encoding="utf-8").casefold()
    assert "urllib" not in source
    assert "httpx" not in source
    assert "auth_key" not in source
    assert "credential" not in source
    assert "data-dbg.krx" not in source
    assert "headers" not in inspect.signature(build_krx_request).parameters


def test_high_level_adapter_has_fixed_contract_and_no_raw_payload() -> None:
    parameters = inspect.signature(capture_krx_resource).parameters
    assert "rules" not in parameters
    assert "fetched_at" not in parameters
    assert "purpose" not in parameters
    assert "storage" not in parameters
    assert "max_attempts" not in parameters

    result_fields = {item.name for item in dataclass_fields(KrxFetchResult)}
    assert "payload" not in result_fields
    assert "raw_body" not in result_fields
    assert "body" not in result_fields


def test_transport_and_parsed_payloads_are_hidden_from_repr() -> None:
    request = krx_request_identity("kospi_daily_trading", BUSINESS_DATE)
    body_marker = "SYNTHETIC_BODY_REPR_MARKER"
    row_marker = "SYNTHETIC_ROW_REPR_MARKER"
    response = KrxTransportResponse(200, body_marker.encode())
    parsed = KrxParsedResponse(
        resource_key="kospi_daily_trading",
        business_date=BUSINESS_DATE,
        classification=KrxResponseClassification.VALID_SUCCESS_RESULT,
        rows=({"ISU_CD": row_marker},),
    )
    result = KrxFetchResult(
        request=request,
        classification=parsed.classification,
        attempts=1,
        http_status=200,
        parsed=parsed,
        capture=None,
        validation=None,
    )

    assert response.body == body_marker.encode()
    assert row_marker == parsed.rows[0]["ISU_CD"]
    assert body_marker not in repr(response)
    assert row_marker not in repr(parsed)
    assert row_marker not in repr(result)


@pytest.mark.integration
def test_expired_rights_means_zero_attempts_and_zero_writes(
    database_engine: Engine, tmp_path: Path
) -> None:
    request = krx_request_identity("kospi_daily_trading", BUSINESS_DATE)
    run_id = _insert_policy_and_run(
        database_engine,
        request=request,
        valid_until=OPERATION_AT,
    )
    transport = FakeKrxTransport([KrxTransportResponse(200, _valid_daily_payload())])
    capture_id = uuid4()
    payload = _valid_daily_payload()

    with pytest.raises(CaptureRightsDeniedError) as exc_info:
        capture_krx_resource(
            engine=database_engine,
            store=TemporaryLocalArtifactStore(tmp_path),
            transport=transport,
            run_id=run_id,
            capture_id=capture_id,
            resource_key="kospi_daily_trading",
            business_date=BUSINESS_DATE,
        )

    assert exc_info.value.decision.value == "EXPIRED"
    assert transport.calls == []
    assert not list(tmp_path.rglob("*"))
    assert _counts(database_engine, capture_id=capture_id, payload=payload) == (0, 0, 0)


@pytest.mark.integration
def test_preflight_is_write_free_and_validates_authoritative_lineage(
    database_engine: Engine, tmp_path: Path
) -> None:
    request = krx_request_identity("kospi_security_master", BUSINESS_DATE)
    run_id = _insert_policy_and_run(database_engine, request=request)
    before_counts = _table_counts(database_engine)
    before_files = tuple(tmp_path.rglob("*"))

    preflight = preflight_capture_rights(
        engine=database_engine,
        run_id=run_id,
        request=request,
        request_set=(request,),
        purpose=KRX_CAPTURE_PURPOSE,
        storage=KRX_CAPTURE_STORAGE,
        fetched_at=FETCHED_AT,
    )

    assert preflight.run.run_id == run_id
    assert preflight.request == request
    assert preflight.request_set == (request,)
    assert preflight.policy.policy.source_key == KRX_SOURCE_KEY
    assert _table_counts(database_engine) == before_counts
    assert tuple(tmp_path.rglob("*")) == before_files == ()


@pytest.mark.integration
def test_timeout_retry_is_bounded_and_rights_are_rechecked_before_each_retry(
    database_engine: Engine, tmp_path: Path
) -> None:
    request = krx_request_identity("kospi_daily_trading", BUSINESS_DATE)
    run_id = _insert_policy_and_run(database_engine, request=request)
    transport = FakeKrxTransport(
        [TimeoutError("SYNTHETIC_TIMEOUT"), TimeoutError("SYNTHETIC_TIMEOUT")]
    )

    result = capture_krx_resource(
        engine=database_engine,
        store=TemporaryLocalArtifactStore(tmp_path),
        transport=transport,
        run_id=run_id,
        capture_id=uuid4(),
        resource_key="kospi_daily_trading",
        business_date=BUSINESS_DATE,
    )

    assert result.classification is KrxResponseClassification.TRANSPORT_FAILURE
    assert result.attempts == 2
    assert len(transport.calls) == 2
    assert all(item == request for item in transport.calls)
    assert KRX_MAX_ATTEMPTS == 2


@pytest.mark.integration
def test_connection_reset_retry_is_bounded(database_engine: Engine, tmp_path: Path) -> None:
    request = krx_request_identity("kospi_daily_trading", BUSINESS_DATE)
    run_id = _insert_policy_and_run(database_engine, request=request)
    transport = FakeKrxTransport(
        [ConnectionResetError("SYNTHETIC_CONNECTION_RESET")] * KRX_MAX_ATTEMPTS
    )

    result = capture_krx_resource(
        engine=database_engine,
        store=TemporaryLocalArtifactStore(tmp_path),
        transport=transport,
        run_id=run_id,
        capture_id=uuid4(),
        resource_key="kospi_daily_trading",
        business_date=BUSINESS_DATE,
    )

    assert result.classification is KrxResponseClassification.TRANSPORT_FAILURE
    assert result.attempts == KRX_MAX_ATTEMPTS
    assert len(transport.calls) == KRX_MAX_ATTEMPTS


@pytest.mark.integration
def test_unexpected_transport_exception_is_not_retried(
    database_engine: Engine, tmp_path: Path
) -> None:
    request = krx_request_identity("kospi_daily_trading", BUSINESS_DATE)
    run_id = _insert_policy_and_run(database_engine, request=request)
    transport = FakeKrxTransport([RuntimeError("SYNTHETIC_UNEXPECTED_TRANSPORT")])

    result = capture_krx_resource(
        engine=database_engine,
        store=TemporaryLocalArtifactStore(tmp_path),
        transport=transport,
        run_id=run_id,
        capture_id=uuid4(),
        resource_key="kospi_daily_trading",
        business_date=BUSINESS_DATE,
    )

    assert result.classification is KrxResponseClassification.TRANSPORT_FAILURE
    assert result.attempts == 1
    assert len(transport.calls) == 1


@pytest.mark.integration
def test_rights_denial_on_retry_stops_before_second_transport_call(
    database_engine: Engine,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    request = krx_request_identity("kospi_daily_trading", BUSINESS_DATE)
    run_id = _insert_policy_and_run(
        database_engine,
        request=request,
        valid_until=OPERATION_AT + timedelta(seconds=1),
    )
    transport = FakeKrxTransport([TimeoutError("SYNTHETIC_TIMEOUT")])
    clock_values = iter((OPERATION_AT, OPERATION_AT + timedelta(seconds=2)))
    monkeypatch.setattr("core.market_data.capture._utc_now", lambda: next(clock_values))

    with pytest.raises(CaptureRightsDeniedError) as exc_info:
        capture_krx_resource(
            engine=database_engine,
            store=TemporaryLocalArtifactStore(tmp_path),
            transport=transport,
            run_id=run_id,
            capture_id=uuid4(),
            resource_key="kospi_daily_trading",
            business_date=BUSINESS_DATE,
        )

    assert exc_info.value.decision.value == "EXPIRED"
    assert len(transport.calls) == 1
    assert not list(tmp_path.rglob("*"))


@pytest.mark.integration
@pytest.mark.parametrize(
    ("status_code", "expected_attempts"),
    [
        (429, 2),
        (502, 2),
        (503, 2),
        (504, 2),
        (400, 1),
        (401, 1),
        (403, 1),
        (404, 1),
        (500, 1),
    ],
)
def test_http_retry_policy_is_transient_only(
    database_engine: Engine,
    tmp_path: Path,
    status_code: int,
    expected_attempts: int,
) -> None:
    request = krx_request_identity("kospi_daily_trading", BUSINESS_DATE)
    run_id = _insert_policy_and_run(database_engine, request=request)
    response = KrxTransportResponse(status_code, b"SYNTHETIC_HTTP_NON_SUCCESS_BODY")
    transport = FakeKrxTransport([response] * KRX_MAX_ATTEMPTS)

    result = capture_krx_resource(
        engine=database_engine,
        store=TemporaryLocalArtifactStore(tmp_path),
        transport=transport,
        run_id=run_id,
        capture_id=uuid4(),
        resource_key="kospi_daily_trading",
        business_date=BUSINESS_DATE,
    )

    assert result.classification is KrxResponseClassification.HTTP_NON_SUCCESS
    assert result.http_status == status_code
    assert result.attempts == expected_attempts
    assert len(transport.calls) == expected_attempts
    assert result.parsed is None
    assert result.capture is None
    assert "SYNTHETIC_HTTP_NON_SUCCESS_BODY" not in repr(result)
    assert not list(tmp_path.rglob("*"))


@pytest.mark.integration
def test_valid_success_is_captured_once_validated_authoritatively_and_preserved(
    database_engine: Engine, tmp_path: Path
) -> None:
    request = krx_request_identity("kospi_daily_trading", BUSINESS_DATE)
    run_id = _insert_policy_and_run(database_engine, request=request)
    capture_id = uuid4()
    payload = _valid_daily_payload()
    transport = FakeKrxTransport([KrxTransportResponse(200, payload)])
    store = TemporaryLocalArtifactStore(tmp_path)

    result = capture_krx_resource(
        engine=database_engine,
        store=store,
        transport=transport,
        run_id=run_id,
        capture_id=capture_id,
        resource_key="kospi_daily_trading",
        business_date=BUSINESS_DATE,
        evaluation_token=uuid4(),
    )

    assert result.classification is KrxResponseClassification.VALID_SUCCESS_RESULT
    assert result.attempts == 1
    assert len(transport.calls) == 1
    assert result.capture is not None
    assert result.capture.capture.fetched_at == OPERATION_AT
    assert result.capture.capture.source_revision is None
    assert result.validation is not None
    assert result.validation.aggregate_disposition is ValidationDisposition.VALID
    assert {item.rule_id for item in result.validation.findings} == set(KRX_VALIDATION_RULE_IDS)
    assert {item.rule_version for item in result.validation.findings} == {KRX_RULE_VERSION}
    assert _counts(database_engine, capture_id=capture_id, payload=payload) == (1, 1, 5)
    assert store.read(raw_artifact_identity(payload)) == payload


@pytest.mark.integration
def test_empty_success_is_captured_and_quarantined_without_losing_raw_evidence(
    database_engine: Engine, tmp_path: Path
) -> None:
    request = krx_request_identity("kospi_security_master", BUSINESS_DATE)
    run_id = _insert_policy_and_run(database_engine, request=request)
    payload = _json({KRX_SUCCESS_ROW_CONTAINER: []})
    capture_id = uuid4()
    store = TemporaryLocalArtifactStore(tmp_path)

    result = capture_krx_resource(
        engine=database_engine,
        store=store,
        transport=FakeKrxTransport([KrxTransportResponse(200, payload)]),
        run_id=run_id,
        capture_id=capture_id,
        resource_key="kospi_security_master",
        business_date=BUSINESS_DATE,
    )

    assert result.classification is KrxResponseClassification.EMPTY_SUCCESS_RESULT
    assert result.validation is not None
    assert result.validation.aggregate_disposition is ValidationDisposition.QUARANTINED
    response_finding = next(
        finding
        for finding in result.validation.findings
        if finding.rule_id == "krx.response_envelope"
    )
    assert response_finding.reason_code == "EMPTY_SUCCESS_RESULT"
    assert response_finding.disposition is ValidationDisposition.QUARANTINED
    assert store.read(raw_artifact_identity(payload)) == payload
