"""Synthetic P2-04 validation tests against disposable PostgreSQL only."""

from __future__ import annotations

import inspect as python_inspect
import os
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, fields
from datetime import UTC, datetime, timedelta
from pathlib import Path
from threading import Barrier
from typing import cast
from uuid import UUID, uuid4

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import Engine, func, select
from sqlalchemy.engine import Connection, make_url

import core.market_data.validation as validation_module
from core.config import Settings
from core.database import create_database_engine
from core.market_data import (
    SYNTHETIC_VALIDATION_PURPOSE,
    SYNTHETIC_VALIDATION_STORAGE,
    PartialExistingEvaluationError,
    RequestParameter,
    SanitizedRequestIdentity,
    SourceResource,
    TemporaryLocalArtifactStore,
    ValidationConfigurationError,
    ValidationConflictError,
    ValidationDisposition,
    ValidationFinding,
    ValidationLineageError,
    ValidationReport,
    ValidationRightsDeniedError,
    ValidationRuleResult,
    ValidationSeverity,
    ValidationSubject,
    capture_raw_artifact,
    request_set_sha256,
    validate_capture,
    validation_rule_set_fingerprint,
)
from core.market_data.persistence import (
    artifact_captures,
    data_source_policy_versions,
    ingestion_runs,
    validation_findings,
)

ROOT = Path(__file__).resolve().parents[1]
RUN_STARTED_AT = datetime(2026, 9, 20, 1, 0, tzinfo=UTC)
FETCHED_AT = datetime(2026, 9, 20, 1, 1, tzinfo=UTC)
OPERATION_AT = datetime(2026, 9, 20, 1, 2, tzinfo=UTC)
CAPTURE_PURPOSE = "synthetic_fixture_research"
PAYLOAD = b"SYNTHETIC_VALIDATION_PAYLOAD"


def _disposable_test_dsn() -> str | None:
    dsn = os.environ.get("TEST_DATABASE_URL")
    if dsn is None:
        return None
    host = (make_url(dsn).host or "").casefold()
    if "supabase" in host:
        raise RuntimeError("P2-04 tests must not target a shared Supabase project")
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
    monkeypatch.setattr("core.market_data.validation._utc_now", lambda: OPERATION_AT)


class CountingStore(TemporaryLocalArtifactStore):
    def __init__(self, root: Path) -> None:
        super().__init__(root)
        self.read_count = 0

    def read(self, identity):  # type: ignore[no-untyped-def]
        self.read_count += 1
        return super().read(identity)


@dataclass(frozen=True)
class SyntheticRule:
    rule_id: str
    rule_version: str
    result: ValidationRuleResult
    calls: list[bytes]
    barrier: Barrier | None = None

    def evaluate(self, subject: ValidationSubject) -> ValidationRuleResult:
        self.calls.append(subject.payload)
        if self.barrier is not None:
            self.barrier.wait(timeout=10)
        return self.result


@dataclass(frozen=True)
class RaisingRule:
    rule_id: str
    rule_version: str
    calls: list[bytes]

    def evaluate(self, subject: ValidationSubject) -> ValidationRuleResult:
        self.calls.append(subject.payload)
        raise RuntimeError("TEST_ONLY_EXCEPTION_MARKER_SYNTHETIC_PAYLOAD")


@dataclass(frozen=True)
class InvalidRule:
    rule_id: str
    rule_version: str
    calls: list[bytes]
    value: object

    def evaluate(self, subject: ValidationSubject) -> ValidationRuleResult:
        self.calls.append(subject.payload)
        return cast(ValidationRuleResult, self.value)


def _result(
    disposition: ValidationDisposition,
    *,
    severity: ValidationSeverity = ValidationSeverity.INFO,
    reason_code: str | None = None,
) -> ValidationRuleResult:
    return ValidationRuleResult(
        severity=severity,
        disposition=disposition,
        reason_code=reason_code or f"SYNTHETIC_{disposition.value}",
    )


def _rule(
    rule_id: str,
    disposition: ValidationDisposition = ValidationDisposition.VALID,
    *,
    rule_version: str = "v1",
    severity: ValidationSeverity = ValidationSeverity.INFO,
    calls: list[bytes] | None = None,
    barrier: Barrier | None = None,
) -> SyntheticRule:
    return SyntheticRule(
        rule_id=rule_id,
        rule_version=rule_version,
        result=_result(disposition, severity=severity),
        calls=[] if calls is None else calls,
        barrier=barrier,
    )


def _request(source_key: str) -> SanitizedRequestIdentity:
    return SanitizedRequestIdentity(
        resource=SourceResource(source_key=source_key, resource_key="synthetic.daily"),
        operation="synthetic.capture",
        parameters=(RequestParameter(name="session_date", value="20260920"),),
    )


def _create_capture(
    engine: Engine,
    store: TemporaryLocalArtifactStore,
    *,
    payload: bytes = PAYLOAD,
    valid_until: datetime | None = OPERATION_AT + timedelta(days=1),
) -> UUID:
    source_key = f"synthetic.validation.{uuid4().hex}"
    request = _request(source_key)
    request_set = (request,)
    run_id = uuid4()
    capture_id = uuid4()
    policy_version = f"synthetic.{uuid4().hex}"
    with engine.begin() as connection:
        connection.execute(
            data_source_policy_versions.insert(),
            {
                "source_key": source_key,
                "policy_version": policy_version,
                "license_status": "ACTIVE",
                "valid_from": RUN_STARTED_AT - timedelta(days=1),
                "valid_until": valid_until,
                "permitted_purposes": [
                    CAPTURE_PURPOSE,
                    SYNTHETIC_VALIDATION_PURPOSE,
                ],
                "permitted_storage": [SYNTHETIC_VALIDATION_STORAGE],
                "retention_class": "synthetic.temporary",
                "purge_dependency": "synthetic.test_end",
                "created_at": RUN_STARTED_AT,
            },
        )
        connection.execute(
            ingestion_runs.insert(),
            {
                "run_id": run_id,
                "source_key": source_key,
                "policy_version": policy_version,
                "started_at": RUN_STARTED_AT,
                "request_set_sha256": request_set_sha256(request_set),
            },
        )
    capture_raw_artifact(
        engine=engine,
        store=store,
        run_id=run_id,
        capture_id=capture_id,
        request=request,
        request_set=request_set,
        payload=payload,
        fetched_at=FETCHED_AT,
        purpose=CAPTURE_PURPOSE,
        storage=SYNTHETIC_VALIDATION_STORAGE,
        source_revision="synthetic-v1",
        artifact_format="bytes.synthetic",
    )
    return capture_id


def _finding_rows(engine: Engine, capture_id: UUID) -> list[object]:
    with engine.connect() as connection:
        return list(
            connection.execute(
                select(validation_findings)
                .where(validation_findings.c.capture_id == capture_id)
                .order_by(
                    validation_findings.c.rule_id,
                    validation_findings.c.rule_version,
                )
            ).mappings()
        )


def _capture_row(engine: Engine, capture_id: UUID) -> object:
    with engine.connect() as connection:
        return (
            connection.execute(
                select(artifact_captures).where(artifact_captures.c.capture_id == capture_id)
            )
            .mappings()
            .one()
        )


def _validate(
    engine: Engine,
    store: TemporaryLocalArtifactStore,
    capture_id: UUID,
    rules,
    *,
    token: UUID | None = None,
) -> ValidationReport:
    return validate_capture(
        engine=engine,
        store=store,
        capture_id=capture_id,
        evaluation_token=uuid4() if token is None else token,
        rules=rules,
    )


@pytest.mark.integration
def test_empty_rule_set_rejected_before_raw_read_or_write(
    database_engine: Engine, tmp_path: Path
) -> None:
    store = CountingStore(tmp_path)
    capture_id = _create_capture(database_engine, store)
    store.read_count = 0

    with pytest.raises(ValidationConfigurationError, match="must not be empty"):
        _validate(database_engine, store, capture_id, ())

    assert store.read_count == 0
    assert _finding_rows(database_engine, capture_id) == []


@pytest.mark.integration
def test_duplicate_rule_identity_rejected_before_raw_read_or_write(
    database_engine: Engine, tmp_path: Path
) -> None:
    store = CountingStore(tmp_path)
    capture_id = _create_capture(database_engine, store)
    store.read_count = 0
    rules = (_rule("synthetic.duplicate"), _rule("synthetic.duplicate"))

    with pytest.raises(ValidationConfigurationError, match="duplicate"):
        _validate(database_engine, store, capture_id, rules)

    assert store.read_count == 0
    assert _finding_rows(database_engine, capture_id) == []


@pytest.mark.parametrize("identity", [("", "v1"), ("bad identity", "v1"), ("r1", "")])
def test_rule_identity_uses_validation_finding_symbolic_domain(
    identity: tuple[str, str],
) -> None:
    rule = _rule(identity[0], rule_version=identity[1])
    with pytest.raises(ValidationConfigurationError, match="identity"):
        validation_rule_set_fingerprint((rule,))


@pytest.mark.parametrize("alias", ["latest", "LATEST", "current", "CURRENT", "head", "default"])
def test_mutable_rule_version_alias_rejected(alias: str) -> None:
    rule = _rule("synthetic.rule", rule_version=alias)
    with pytest.raises(ValidationConfigurationError, match="mutable rule version alias"):
        validation_rule_set_fingerprint((rule,))


@pytest.mark.parametrize("rule_version", ["v1", "v2", "2026.09", "schema-3"])
def test_immutable_rule_versions_remain_valid(rule_version: str) -> None:
    assert validation_rule_set_fingerprint((_rule("synthetic.rule", rule_version=rule_version),))
    assert validation_rule_set_fingerprint((_rule("latest", rule_version=rule_version),))


@pytest.mark.integration
@pytest.mark.parametrize("alias", ["latest", "LATEST", "current", "CURRENT", "head", "default"])
def test_mutable_rule_version_alias_rejected_before_raw_read_or_write(
    database_engine: Engine,
    tmp_path: Path,
    alias: str,
) -> None:
    store = CountingStore(tmp_path)
    capture_id = _create_capture(database_engine, store)
    calls: list[bytes] = []
    store.read_count = 0

    with pytest.raises(ValidationConfigurationError, match="mutable rule version alias"):
        _validate(
            database_engine,
            store,
            capture_id,
            (_rule("synthetic.alias", rule_version=alias, calls=calls),),
        )

    assert store.read_count == 0
    assert calls == []
    assert _finding_rows(database_engine, capture_id) == []


@pytest.mark.integration
def test_rule_order_determines_same_fingerprint_ids_findings_and_aggregate(
    database_engine: Engine, tmp_path: Path
) -> None:
    store = CountingStore(tmp_path)
    capture_id = _create_capture(database_engine, store)
    token = uuid4()
    first_rules = (
        _rule("synthetic.z", ValidationDisposition.QUARANTINED),
        _rule("synthetic.a"),
    )
    first = _validate(database_engine, store, capture_id, first_rules, token=token)
    store.read_count = 0
    second = _validate(
        database_engine,
        store,
        capture_id,
        tuple(reversed(first_rules)),
        token=token,
    )

    assert first == second
    assert [item.rule_id for item in first.findings] == ["synthetic.a", "synthetic.z"]
    assert first.aggregate_disposition is ValidationDisposition.QUARANTINED
    assert store.read_count == 0


@pytest.mark.integration
def test_all_valid_persists_one_finding_per_rule_and_preserves_evidence(
    database_engine: Engine, tmp_path: Path
) -> None:
    store = CountingStore(tmp_path)
    capture_id = _create_capture(database_engine, store)
    before_capture = _capture_row(database_engine, capture_id)
    before_payload = store.read(
        PAYLOAD_IDENTITY := validation_module.RawArtifactIdentity(
            content_sha256=before_capture["content_sha256"],
            content_length=before_capture["content_length"],
        )
    )
    rules = (_rule("synthetic.nonempty"), _rule("synthetic.prefix"))

    report = _validate(database_engine, store, capture_id, rules)

    assert len(report.findings) == 2
    assert all(item.disposition is ValidationDisposition.VALID for item in report.findings)
    assert report.aggregate_disposition is ValidationDisposition.VALID
    assert len({item.evaluated_at for item in report.findings}) == 1
    assert _capture_row(database_engine, capture_id) == before_capture
    assert store.read(PAYLOAD_IDENTITY) == before_payload == PAYLOAD


@pytest.mark.integration
def test_mixed_valid_and_quarantined_is_logical_only(
    database_engine: Engine, tmp_path: Path
) -> None:
    store = CountingStore(tmp_path)
    capture_id = _create_capture(database_engine, store)
    before = _capture_row(database_engine, capture_id)
    path = store.object_path(
        validation_module.RawArtifactIdentity(
            content_sha256=before["content_sha256"],
            content_length=before["content_length"],
        )
    )
    bytes_before = path.read_bytes()

    report = _validate(
        database_engine,
        store,
        capture_id,
        (
            _rule("synthetic.valid"),
            _rule("synthetic.quarantine", ValidationDisposition.QUARANTINED),
        ),
    )

    assert report.aggregate_disposition is ValidationDisposition.QUARANTINED
    assert len(report.findings) == 2
    assert path.read_bytes() == bytes_before
    assert _capture_row(database_engine, capture_id) == before


@pytest.mark.integration
@pytest.mark.parametrize(
    "dispositions",
    [
        (ValidationDisposition.VALID, ValidationDisposition.REJECTED),
        (ValidationDisposition.QUARANTINED, ValidationDisposition.REJECTED),
    ],
)
def test_rejected_precedence_is_order_independent_and_preserves_raw(
    database_engine: Engine,
    tmp_path: Path,
    dispositions: tuple[ValidationDisposition, ValidationDisposition],
) -> None:
    store = CountingStore(tmp_path)
    capture_id = _create_capture(database_engine, store)
    before = _capture_row(database_engine, capture_id)
    identity = validation_module.RawArtifactIdentity(
        content_sha256=before["content_sha256"],
        content_length=before["content_length"],
    )
    rules = (
        _rule("synthetic.b", dispositions[0]),
        _rule("synthetic.a", dispositions[1]),
    )

    report = _validate(database_engine, store, capture_id, tuple(reversed(rules)))

    assert report.aggregate_disposition is ValidationDisposition.REJECTED
    assert store.read(identity) == PAYLOAD
    assert _capture_row(database_engine, capture_id) == before


@pytest.mark.integration
def test_severity_and_disposition_are_orthogonal(database_engine: Engine, tmp_path: Path) -> None:
    store = CountingStore(tmp_path)
    capture_id = _create_capture(database_engine, store)
    rule = _rule(
        "synthetic.critical_valid",
        ValidationDisposition.VALID,
        severity=ValidationSeverity.CRITICAL,
    )

    report = _validate(database_engine, store, capture_id, (rule,))

    assert report.findings[0].severity is ValidationSeverity.CRITICAL
    assert report.aggregate_disposition is ValidationDisposition.VALID


@pytest.mark.integration
def test_rule_versions_are_append_only_across_evaluations(
    database_engine: Engine, tmp_path: Path
) -> None:
    store = CountingStore(tmp_path)
    capture_id = _create_capture(database_engine, store)

    _validate(database_engine, store, capture_id, (_rule("schema_check", rule_version="v1"),))
    _validate(database_engine, store, capture_id, (_rule("schema_check", rule_version="v2"),))

    rows = _finding_rows(database_engine, capture_id)
    assert [(row["rule_id"], row["rule_version"]) for row in rows] == [
        ("schema_check", "v1"),
        ("schema_check", "v2"),
    ]


@pytest.mark.integration
def test_exact_retry_returns_original_report_without_read_execution_or_write(
    database_engine: Engine, tmp_path: Path
) -> None:
    store = CountingStore(tmp_path)
    capture_id = _create_capture(database_engine, store)
    token = uuid4()
    first_calls: list[bytes] = []
    first = _validate(
        database_engine,
        store,
        capture_id,
        (_rule("synthetic.retry", calls=first_calls),),
        token=token,
    )
    first_count = len(_finding_rows(database_engine, capture_id))
    store.read_count = 0
    retry_calls: list[bytes] = []

    retry = _validate(
        database_engine,
        store,
        capture_id,
        (_rule("synthetic.retry", calls=retry_calls),),
        token=token,
    )

    assert retry == first
    assert retry.evaluated_at == first.evaluated_at
    assert len(_finding_rows(database_engine, capture_id)) == first_count
    assert store.read_count == 0
    assert retry_calls == []


@pytest.mark.integration
def test_exact_retry_rejects_inconsistent_persisted_evaluation_timestamps(
    database_engine: Engine, tmp_path: Path
) -> None:
    store = CountingStore(tmp_path)
    capture_id = _create_capture(database_engine, store)
    token = uuid4()
    rules = (_rule("synthetic.a"), _rule("synthetic.b"))
    prepared = validation_module._prepare_rules(rules)
    fingerprint = validation_module._prepared_rule_set_fingerprint(prepared)
    capture, _ = _load_authoritative_capture(database_engine, capture_id)
    first = _expected_finding(
        capture,
        token=token,
        fingerprint=fingerprint,
        rule_id="synthetic.a",
        rule_version="v1",
    )
    second = _expected_finding(
        capture,
        token=token,
        fingerprint=fingerprint,
        rule_id="synthetic.b",
        rule_version="v1",
    ).model_copy(update={"evaluated_at": OPERATION_AT + timedelta(seconds=1)})
    _insert_finding(database_engine, first)
    _insert_finding(database_engine, second)
    store.read_count = 0

    with pytest.raises(ValidationConflictError, match="inconsistent evaluated_at"):
        _validate(database_engine, store, capture_id, rules, token=token)

    assert store.read_count == 0
    assert len(_finding_rows(database_engine, capture_id)) == 2


@pytest.mark.integration
def test_different_evaluation_tokens_create_distinct_append_only_findings(
    database_engine: Engine, tmp_path: Path
) -> None:
    store = CountingStore(tmp_path)
    capture_id = _create_capture(database_engine, store)
    rules = (_rule("synthetic.token"),)

    first = _validate(database_engine, store, capture_id, rules, token=uuid4())
    second = _validate(database_engine, store, capture_id, rules, token=uuid4())

    assert first.findings[0].finding_id != second.findings[0].finding_id
    assert len(_finding_rows(database_engine, capture_id)) == 2


@pytest.mark.integration
def test_rights_expired_after_capture_has_zero_validation_side_effects(
    database_engine: Engine,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    capture_clock = OPERATION_AT
    expiry = OPERATION_AT + timedelta(minutes=1)
    validation_clock = expiry
    store = CountingStore(tmp_path)
    capture_id = _create_capture(database_engine, store, valid_until=expiry)
    calls: list[bytes] = []
    store.read_count = 0
    monkeypatch.setattr("core.market_data.capture._utc_now", lambda: capture_clock)
    monkeypatch.setattr("core.market_data.validation._utc_now", lambda: validation_clock)

    with pytest.raises(ValidationRightsDeniedError) as exc_info:
        _validate(
            database_engine,
            store,
            capture_id,
            (_rule("synthetic.denied", calls=calls),),
        )

    assert exc_info.value.decision.value == "EXPIRED"
    assert store.read_count == 0
    assert calls == []
    assert _finding_rows(database_engine, capture_id) == []


@pytest.mark.integration
def test_naive_trusted_clock_fails_before_read_or_write(
    database_engine: Engine,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    store = CountingStore(tmp_path)
    capture_id = _create_capture(database_engine, store)
    store.read_count = 0
    monkeypatch.setattr(
        "core.market_data.validation._utc_now",
        lambda: datetime(2026, 9, 20, 1, 2),
    )

    with pytest.raises(ValueError, match="operation_at"):
        _validate(database_engine, store, capture_id, (_rule("synthetic.clock"),))

    assert store.read_count == 0
    assert _finding_rows(database_engine, capture_id) == []


@pytest.mark.integration
def test_missing_raw_creates_sanitized_framework_rejection(
    database_engine: Engine, tmp_path: Path
) -> None:
    store = CountingStore(tmp_path)
    capture_id = _create_capture(database_engine, store)
    capture = _capture_row(database_engine, capture_id)
    identity = validation_module.RawArtifactIdentity(
        content_sha256=capture["content_sha256"],
        content_length=capture["content_length"],
    )
    store.object_path(identity).unlink()
    calls: list[bytes] = []

    report = _validate(
        database_engine,
        store,
        capture_id,
        (_rule("synthetic.not_run", calls=calls),),
    )

    finding = report.findings[0]
    assert report.aggregate_disposition is ValidationDisposition.REJECTED
    assert len(report.findings) == 1
    assert (
        finding.rule_id,
        finding.rule_version,
        finding.severity,
        finding.disposition,
        finding.reason_code,
    ) == (
        "framework.raw_integrity",
        "p2-04-v1",
        ValidationSeverity.CRITICAL,
        ValidationDisposition.REJECTED,
        "RAW_ARTIFACT_NOT_FOUND",
    )
    assert finding.artifact == identity
    assert calls == []
    assert str(tmp_path) not in repr(report)


@pytest.mark.integration
def test_corrupt_raw_creates_sanitized_framework_rejection(
    database_engine: Engine, tmp_path: Path
) -> None:
    store = CountingStore(tmp_path)
    capture_id = _create_capture(database_engine, store)
    capture = _capture_row(database_engine, capture_id)
    identity = validation_module.RawArtifactIdentity(
        content_sha256=capture["content_sha256"],
        content_length=capture["content_length"],
    )
    store.object_path(identity).write_bytes(b"X" * identity.content_length)
    calls: list[bytes] = []

    report = _validate(
        database_engine,
        store,
        capture_id,
        (_rule("synthetic.not_run", calls=calls),),
    )

    assert report.aggregate_disposition is ValidationDisposition.REJECTED
    assert report.findings[0].reason_code == "RAW_ARTIFACT_INTEGRITY_MISMATCH"
    assert calls == []
    assert PAYLOAD.decode() not in repr(report)
    assert str(store.object_path(identity)) not in repr(report)


@pytest.mark.integration
def test_raw_integrity_exact_retry_reuses_framework_finding(
    database_engine: Engine, tmp_path: Path
) -> None:
    store = CountingStore(tmp_path)
    capture_id = _create_capture(database_engine, store)
    capture = _capture_row(database_engine, capture_id)
    identity = validation_module.RawArtifactIdentity(
        content_sha256=capture["content_sha256"],
        content_length=capture["content_length"],
    )
    store.object_path(identity).unlink()
    token = uuid4()
    calls: list[bytes] = []
    rules = (_rule("synthetic.not_run", calls=calls),)

    store.read_count = 0
    first = _validate(database_engine, store, capture_id, rules, token=token)
    first_rows = _finding_rows(database_engine, capture_id)
    assert first.aggregate_disposition is ValidationDisposition.REJECTED
    assert len(first_rows) == 1
    assert calls == []
    assert store.read_count == 1

    store.put(PAYLOAD)
    store.read_count = 0
    retry = _validate(database_engine, store, capture_id, rules, token=token)

    assert retry == first
    assert store.read_count == 0
    assert calls == []
    assert _finding_rows(database_engine, capture_id) == first_rows

    new_calls: list[bytes] = []
    store.read_count = 0
    repaired = _validate(
        database_engine,
        store,
        capture_id,
        (_rule("synthetic.not_run", calls=new_calls),),
        token=uuid4(),
    )

    assert store.read_count == 1
    assert new_calls == [PAYLOAD]
    assert repaired.aggregate_disposition is ValidationDisposition.VALID
    assert len(repaired.findings) == 1
    rows = _finding_rows(database_engine, capture_id)
    assert len(rows) == 2
    assert any(row["rule_id"] == "framework.raw_integrity" for row in rows)
    assert any(row["rule_id"] == "synthetic.not_run" for row in rows)
    assert rows[0]["finding_id"] == first_rows[0]["finding_id"]
    assert rows[0]["reason_code"] == "RAW_ARTIFACT_NOT_FOUND"


@pytest.mark.integration
def test_raw_integrity_and_configured_findings_conflict_without_mutation(
    database_engine: Engine, tmp_path: Path
) -> None:
    store = CountingStore(tmp_path)
    capture_id = _create_capture(database_engine, store)
    token = uuid4()
    rules = (_rule("synthetic.expected"),)
    prepared = validation_module._prepare_rules(rules)
    fingerprint = validation_module._prepared_rule_set_fingerprint(prepared)
    capture, _ = _load_authoritative_capture(database_engine, capture_id)
    framework = ValidationFinding(
        finding_id=validation_module._finding_id(
            evaluation_token=token,
            capture=capture,
            rule_set_fingerprint=fingerprint,
            rule_id="framework.raw_integrity",
            rule_version="p2-04-v1",
        ),
        capture_id=capture.capture_id,
        artifact=capture.artifact,
        rule_id="framework.raw_integrity",
        rule_version="p2-04-v1",
        severity=ValidationSeverity.CRITICAL,
        disposition=ValidationDisposition.REJECTED,
        reason_code="RAW_ARTIFACT_NOT_FOUND",
        evaluated_at=OPERATION_AT,
    )
    configured = _expected_finding(
        capture,
        token=token,
        fingerprint=fingerprint,
        rule_id="synthetic.expected",
        rule_version="v1",
    )
    _insert_finding(database_engine, framework)
    _insert_finding(database_engine, configured)
    before_rows = _finding_rows(database_engine, capture_id)
    store.read_count = 0
    calls: list[bytes] = []

    with pytest.raises(ValidationConflictError, match="raw-integrity and configured"):
        _validate(
            database_engine,
            store,
            capture_id,
            (_rule("synthetic.expected", calls=calls),),
            token=token,
        )

    assert _finding_rows(database_engine, capture_id) == before_rows
    assert store.read_count == 0
    assert calls == []


@pytest.mark.integration
def test_rule_exception_becomes_rejected_and_other_rules_continue(
    database_engine: Engine, tmp_path: Path
) -> None:
    store = CountingStore(tmp_path)
    capture_id = _create_capture(database_engine, store)
    raising_calls: list[bytes] = []
    valid_calls: list[bytes] = []

    report = _validate(
        database_engine,
        store,
        capture_id,
        (
            RaisingRule("synthetic.raises", "v1", raising_calls),
            _rule("synthetic.valid", calls=valid_calls),
        ),
    )

    failure = next(item for item in report.findings if item.rule_id == "synthetic.raises")
    assert failure.severity is ValidationSeverity.CRITICAL
    assert failure.disposition is ValidationDisposition.REJECTED
    assert failure.reason_code == "RULE_EXECUTION_FAILURE"
    assert report.aggregate_disposition is ValidationDisposition.REJECTED
    assert raising_calls == [PAYLOAD]
    assert valid_calls == [PAYLOAD]
    marker = "TEST_ONLY_EXCEPTION_MARKER_SYNTHETIC_PAYLOAD"
    assert marker not in repr(report)
    assert all(marker not in str(row) for row in _finding_rows(database_engine, capture_id))


@pytest.mark.integration
@pytest.mark.parametrize(
    "invalid_value",
    [
        object(),
        ValidationRuleResult(
            severity=cast(ValidationSeverity, "BROKEN"),
            disposition=ValidationDisposition.VALID,
            reason_code="SYNTHETIC_INVALID_ENUM",
        ),
        ValidationRuleResult(
            severity=ValidationSeverity.INFO,
            disposition=ValidationDisposition.VALID,
            reason_code="invalid reason with spaces",
        ),
    ],
)
def test_invalid_rule_result_becomes_rejected_and_other_rules_continue(
    database_engine: Engine, tmp_path: Path, invalid_value: object
) -> None:
    store = CountingStore(tmp_path)
    capture_id = _create_capture(database_engine, store)
    invalid_calls: list[bytes] = []
    valid_calls: list[bytes] = []

    report = _validate(
        database_engine,
        store,
        capture_id,
        (
            InvalidRule("synthetic.invalid", "v1", invalid_calls, invalid_value),
            _rule("synthetic.valid", calls=valid_calls),
        ),
    )

    failure = next(item for item in report.findings if item.rule_id == "synthetic.invalid")
    assert failure.severity is ValidationSeverity.CRITICAL
    assert failure.disposition is ValidationDisposition.REJECTED
    assert failure.reason_code == "RULE_RESULT_INVALID"
    assert report.aggregate_disposition is ValidationDisposition.REJECTED
    assert invalid_calls == [PAYLOAD]
    assert valid_calls == [PAYLOAD]


@pytest.mark.integration
def test_partial_existing_evaluation_fails_before_raw_read(
    database_engine: Engine, tmp_path: Path
) -> None:
    store = CountingStore(tmp_path)
    capture_id = _create_capture(database_engine, store)
    token = uuid4()
    rules = (_rule("synthetic.a"), _rule("synthetic.b"))
    prepared = validation_module._prepare_rules(rules)
    fingerprint = validation_module._prepared_rule_set_fingerprint(prepared)
    capture, _ = _load_authoritative_capture(database_engine, capture_id)
    first = prepared[0]
    finding = _expected_finding(
        capture,
        token=token,
        fingerprint=fingerprint,
        rule_id=first.rule_id,
        rule_version=first.rule_version,
    )
    _insert_finding(database_engine, finding)
    store.read_count = 0

    with pytest.raises(PartialExistingEvaluationError):
        _validate(database_engine, store, capture_id, rules, token=token)

    assert store.read_count == 0
    assert len(_finding_rows(database_engine, capture_id)) == 1


@pytest.mark.integration
def test_conflicting_finding_id_fails_without_overwrite(
    database_engine: Engine, tmp_path: Path
) -> None:
    store = CountingStore(tmp_path)
    capture_id = _create_capture(database_engine, store)
    token = uuid4()
    rules = (_rule("synthetic.expected"),)
    prepared = validation_module._prepare_rules(rules)
    fingerprint = validation_module._prepared_rule_set_fingerprint(prepared)
    capture, _ = _load_authoritative_capture(database_engine, capture_id)
    expected = _expected_finding(
        capture,
        token=token,
        fingerprint=fingerprint,
        rule_id="synthetic.expected",
        rule_version="v1",
    )
    conflicting = expected.model_copy(update={"rule_id": "synthetic.conflict"})
    _insert_finding(database_engine, conflicting)
    store.read_count = 0

    with pytest.raises(ValidationConflictError, match="different immutable evidence"):
        _validate(database_engine, store, capture_id, rules, token=token)

    rows = _finding_rows(database_engine, capture_id)
    assert len(rows) == 1
    assert rows[0]["rule_id"] == "synthetic.conflict"
    assert store.read_count == 0


@pytest.mark.integration
def test_database_failure_rolls_back_all_new_findings(
    database_engine: Engine,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    store = CountingStore(tmp_path)
    capture_id = _create_capture(database_engine, store)

    def fail_after_first_insert(
        connection: Connection,
        findings: tuple[ValidationFinding, ...],
    ) -> tuple[ValidationFinding, ...]:
        finding = findings[0]
        connection.execute(
            validation_findings.insert(),
            {
                "finding_id": finding.finding_id,
                "capture_id": finding.capture_id,
                "content_sha256": finding.artifact.content_sha256,
                "content_length": finding.artifact.content_length,
                "rule_id": finding.rule_id,
                "rule_version": finding.rule_version,
                "severity": finding.severity.value,
                "disposition": finding.disposition.value,
                "reason_code": finding.reason_code,
                "evaluated_at": finding.evaluated_at,
            },
        )
        raise RuntimeError("TEST_ONLY_DB_FAILURE")

    monkeypatch.setattr(validation_module, "_insert_or_verify_findings", fail_after_first_insert)

    with pytest.raises(RuntimeError, match="TEST_ONLY_DB_FAILURE"):
        _validate(
            database_engine,
            store,
            capture_id,
            (_rule("synthetic.a"), _rule("synthetic.b")),
        )

    assert _finding_rows(database_engine, capture_id) == []


@pytest.mark.integration
def test_concurrent_exact_retry_has_one_complete_finding_set(
    database_engine: Engine, tmp_path: Path
) -> None:
    store = CountingStore(tmp_path)
    capture_id = _create_capture(database_engine, store)
    token = uuid4()
    barrier = Barrier(2)
    first_rules = (_rule("synthetic.concurrent", barrier=barrier),)
    second_rules = (_rule("synthetic.concurrent", barrier=barrier),)

    with ThreadPoolExecutor(max_workers=2) as executor:
        futures = [
            executor.submit(
                _validate,
                database_engine,
                store,
                capture_id,
                rule_set,
                token=token,
            )
            for rule_set in (first_rules, second_rules)
        ]
        reports = [future.result(timeout=20) for future in futures]

    assert reports[0] == reports[1]
    assert len(_finding_rows(database_engine, capture_id)) == 1


@pytest.mark.integration
def test_missing_authoritative_capture_creates_no_finding(
    database_engine: Engine, tmp_path: Path
) -> None:
    store = CountingStore(tmp_path)
    missing_capture_id = uuid4()

    with pytest.raises(ValidationLineageError):
        _validate(database_engine, store, missing_capture_id, (_rule("synthetic.missing"),))

    with database_engine.connect() as connection:
        assert (
            connection.execute(
                select(func.count())
                .select_from(validation_findings)
                .where(validation_findings.c.capture_id == missing_capture_id)
            ).scalar_one()
            == 0
        )


def test_public_api_has_no_secret_or_lineage_escape_hatches() -> None:
    parameters = python_inspect.signature(validate_capture).parameters
    forbidden = {
        "headers",
        "cookies",
        "authorization",
        "raw_url",
        "api_key",
        "credential",
        "metadata",
        "observed_value",
        "artifact",
        "content_sha256",
        "evaluated_at",
        "rights_as_of",
        "purpose",
        "storage",
    }
    assert forbidden.isdisjoint(parameters)
    assert set(parameters) == {
        "engine",
        "store",
        "capture_id",
        "evaluation_token",
        "rules",
        "connection",
    }


def test_rule_result_report_and_schema_have_no_observed_payload_fields() -> None:
    result_fields = {item.name for item in fields(ValidationRuleResult)}
    report_fields = {item.name for item in fields(ValidationReport)}
    database_fields = set(validation_findings.c.keys())
    forbidden = {
        "observed_value",
        "observed_summary",
        "payload_excerpt",
        "details",
        "metadata",
    }
    assert result_fields == {"severity", "disposition", "reason_code"}
    assert forbidden.isdisjoint(result_fields | report_fields | database_fields)


def test_shared_supabase_test_database_is_rejected(monkeypatch: pytest.MonkeyPatch) -> None:
    for host in ("test.supabase.co", "aws-0-us-east-1.pooler.supabase.com"):
        monkeypatch.setenv(
            "TEST_DATABASE_URL",
            f"postgresql+psycopg://synthetic:synthetic@{host}/postgres",
        )
        with pytest.raises(RuntimeError, match="shared Supabase"):
            _disposable_test_dsn()


def test_only_synthetic_payloads_and_no_provider_rules_are_used() -> None:
    source = Path(__file__).read_text(encoding="utf-8")
    assert "SYNTHETIC_" in source
    assert "openapi." + "krx" not in source.casefold()
    assert "open" + "dart" not in source.casefold()


def _load_authoritative_capture(engine: Engine, capture_id: UUID):  # type: ignore[no-untyped-def]
    with engine.connect() as connection:
        return validation_module._load_capture_and_policy(connection, capture_id)


def _expected_finding(
    capture,
    *,
    token: UUID,
    fingerprint: str,
    rule_id: str,
    rule_version: str,
) -> ValidationFinding:
    return ValidationFinding(
        finding_id=validation_module._finding_id(
            evaluation_token=token,
            capture=capture,
            rule_set_fingerprint=fingerprint,
            rule_id=rule_id,
            rule_version=rule_version,
        ),
        capture_id=capture.capture_id,
        artifact=capture.artifact,
        rule_id=rule_id,
        rule_version=rule_version,
        severity=ValidationSeverity.INFO,
        disposition=ValidationDisposition.VALID,
        reason_code="SYNTHETIC_VALID",
        evaluated_at=OPERATION_AT,
    )


def _insert_finding(engine: Engine, finding: ValidationFinding) -> None:
    with engine.begin() as connection:
        connection.execute(
            validation_findings.insert(),
            {
                "finding_id": finding.finding_id,
                "capture_id": finding.capture_id,
                "content_sha256": finding.artifact.content_sha256,
                "content_length": finding.artifact.content_length,
                "rule_id": finding.rule_id,
                "rule_version": finding.rule_version,
                "severity": finding.severity.value,
                "disposition": finding.disposition.value,
                "reason_code": finding.reason_code,
                "evaluated_at": finding.evaluated_at,
            },
        )
