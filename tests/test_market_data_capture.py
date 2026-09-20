"""Synthetic P2-03 capture tests against disposable PostgreSQL only."""

from __future__ import annotations

import inspect as python_inspect
import os
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import UUID, uuid4

import pytest
from alembic import command
from alembic.config import Config
from pydantic import ValidationError
from sqlalchemy import Engine, func, select
from sqlalchemy.engine import make_url

from core.config import Settings
from core.database import create_database_engine
from core.market_data import (
    CaptureConflictError,
    CaptureLineageError,
    CaptureRightsDeniedError,
    LicenseStatus,
    RequestParameter,
    RightsDecisionCode,
    SanitizedRequestIdentity,
    SourceResource,
    TemporaryLocalArtifactStore,
    capture_raw_artifact,
    raw_artifact_identity,
    request_set_sha256,
)
from core.market_data.canonical import canonical_sha256
from core.market_data.persistence import (
    artifact_captures,
    data_source_policy_versions,
    ingestion_runs,
    raw_artifacts,
)

ROOT = Path(__file__).resolve().parents[1]
RUN_STARTED_AT = datetime(2026, 9, 20, 1, 0, tzinfo=UTC)
FETCHED_AT = datetime(2026, 9, 20, 1, 1, tzinfo=UTC)
RIGHTS_AS_OF = datetime(2026, 9, 20, 1, 2, tzinfo=UTC)
EXPIRED_OPERATION_TIME = datetime(2026, 9, 20, 1, 2, 30, tzinfo=UTC)
PURPOSE = "synthetic_fixture_research"
STORAGE = "temporary_local_synthetic"


@pytest.fixture
def database_engine(monkeypatch: pytest.MonkeyPatch) -> Engine:
    dsn = os.environ.get("TEST_DATABASE_URL")
    if not dsn:
        pytest.skip("Set TEST_DATABASE_URL to a disposable non-production PostgreSQL database")
    host = (make_url(dsn).host or "").casefold()
    if "supabase.co" in host:
        pytest.fail("P2-03 tests must not target a shared Supabase project")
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
def trusted_capture_clock(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("core.market_data.capture._utc_now", lambda: RIGHTS_AS_OF)


def _request(source_key: str, *, date_value: str = "20260920") -> SanitizedRequestIdentity:
    return SanitizedRequestIdentity(
        resource=SourceResource(source_key=source_key, resource_key="synthetic.daily"),
        operation="synthetic.capture",
        parameters=(RequestParameter(name="session_date", value=date_value),),
    )


def _insert_policy_and_run(
    engine: Engine,
    *,
    request_set: tuple[SanitizedRequestIdentity, ...],
    license_status: LicenseStatus = LicenseStatus.ACTIVE,
    valid_from: datetime | None = RUN_STARTED_AT - timedelta(days=1),
    valid_until: datetime | None = RIGHTS_AS_OF + timedelta(days=1),
    permitted_purposes: tuple[str, ...] = (PURPOSE,),
    permitted_storage: tuple[str, ...] = (STORAGE,),
    stored_request_set_sha256: str | None = None,
) -> UUID:
    run_id = uuid4()
    source_key = request_set[0].resource.source_key
    policy_version = f"synthetic.{uuid4().hex}"
    with engine.begin() as connection:
        connection.execute(
            data_source_policy_versions.insert(),
            {
                "source_key": source_key,
                "policy_version": policy_version,
                "license_status": license_status.value,
                "valid_from": valid_from,
                "valid_until": valid_until,
                "permitted_purposes": list(permitted_purposes),
                "permitted_storage": list(permitted_storage),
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
                "request_set_sha256": stored_request_set_sha256 or request_set_sha256(request_set),
            },
        )
    return run_id


def _capture(
    engine: Engine,
    store: TemporaryLocalArtifactStore,
    *,
    run_id: UUID,
    capture_id: UUID,
    request: SanitizedRequestIdentity,
    request_set: tuple[SanitizedRequestIdentity, ...],
    payload: bytes = b"SYNTHETIC_CAPTURE_PAYLOAD",
    fetched_at: datetime = FETCHED_AT,
    purpose: str = PURPOSE,
    storage: str = STORAGE,
    source_revision: str | None = None,
    artifact_format: str = "json",
):
    return capture_raw_artifact(
        engine=engine,
        store=store,
        run_id=run_id,
        capture_id=capture_id,
        request=request,
        request_set=request_set,
        payload=payload,
        fetched_at=fetched_at,
        purpose=purpose,
        storage=storage,
        source_revision=source_revision,
        artifact_format=artifact_format,
    )


def _row_counts(engine: Engine, *, capture_id: UUID, payload: bytes) -> tuple[int, int]:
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
    return raw_count, capture_count


def test_request_set_hash_is_order_independent_and_deduplicated() -> None:
    source_key = "synthetic.request-set"
    first = _request(source_key, date_value="20260920")
    second = _request(source_key, date_value="20260921")

    assert request_set_sha256((first, second)) == request_set_sha256((second, first, first))
    assert request_set_sha256((first,)) != request_set_sha256((second,))
    assert request_set_sha256((first,)) == canonical_sha256((canonical_sha256(first),))
    with pytest.raises(ValueError, match="must not be empty"):
        request_set_sha256(())


@pytest.mark.integration
def test_same_bytes_create_one_raw_row_two_distinct_captures(
    database_engine: Engine, tmp_path
) -> None:
    source_key = f"synthetic.{uuid4().hex}"
    request = _request(source_key)
    request_set = (request,)
    run_id = _insert_policy_and_run(database_engine, request_set=request_set)
    store = TemporaryLocalArtifactStore(tmp_path)
    first_id, second_id = uuid4(), uuid4()

    first = _capture(
        database_engine,
        store,
        run_id=run_id,
        capture_id=first_id,
        request=request,
        request_set=request_set,
    )
    second = _capture(
        database_engine,
        store,
        run_id=run_id,
        capture_id=second_id,
        request=request,
        request_set=request_set,
    )

    assert first.capture.artifact == second.capture.artifact
    assert first.capture.request_sha256 == canonical_sha256(request)
    assert first.raw_object_created is True
    assert second.raw_object_created is False
    with database_engine.connect() as connection:
        assert (
            connection.execute(
                select(func.count())
                .select_from(raw_artifacts)
                .where(
                    raw_artifacts.c.content_sha256 == first.capture.artifact.content_sha256,
                    raw_artifacts.c.content_length == first.capture.artifact.content_length,
                )
            ).scalar_one()
            == 1
        )
        assert (
            connection.execute(
                select(func.count())
                .select_from(artifact_captures)
                .where(artifact_captures.c.capture_id.in_((first_id, second_id)))
            ).scalar_one()
            == 2
        )
        lineage = connection.execute(
            select(
                artifact_captures.c.run_id,
                artifact_captures.c.source_key,
                ingestion_runs.c.policy_version,
            )
            .select_from(
                artifact_captures.join(
                    ingestion_runs,
                    (artifact_captures.c.run_id == ingestion_runs.c.run_id)
                    & (artifact_captures.c.source_key == ingestion_runs.c.source_key),
                )
            )
            .where(artifact_captures.c.capture_id == first_id)
        ).one()
        assert lineage.run_id == run_id
        assert lineage.source_key == source_key
        assert lineage.policy_version
    assert len([path for path in tmp_path.rglob("*") if path.is_file()]) == 1


@pytest.mark.integration
def test_active_policy_uses_trusted_current_clock(database_engine: Engine, tmp_path) -> None:
    source_key = f"synthetic.{uuid4().hex}"
    request = _request(source_key)
    request_set = (request,)
    run_id = _insert_policy_and_run(database_engine, request_set=request_set)

    result = _capture(
        database_engine,
        TemporaryLocalArtifactStore(tmp_path),
        run_id=run_id,
        capture_id=uuid4(),
        request=request,
        request_set=request_set,
    )

    assert result.capture_created is True


@pytest.mark.integration
def test_identical_capture_retry_is_idempotent(database_engine: Engine, tmp_path) -> None:
    source_key = f"synthetic.{uuid4().hex}"
    request = _request(source_key)
    request_set = (request,)
    run_id = _insert_policy_and_run(database_engine, request_set=request_set)
    capture_id = uuid4()
    store = TemporaryLocalArtifactStore(tmp_path)

    first = _capture(
        database_engine,
        store,
        run_id=run_id,
        capture_id=capture_id,
        request=request,
        request_set=request_set,
    )
    retry = _capture(
        database_engine,
        store,
        run_id=run_id,
        capture_id=capture_id,
        request=request,
        request_set=request_set,
    )

    assert first.capture_created is True
    assert retry.capture_created is False
    assert _row_counts(
        database_engine,
        capture_id=capture_id,
        payload=b"SYNTHETIC_CAPTURE_PAYLOAD",
    ) == (1, 1)


@pytest.mark.integration
def test_conflicting_capture_rolls_back_db_and_leaves_reusable_orphan(
    database_engine: Engine, tmp_path
) -> None:
    source_key = f"synthetic.{uuid4().hex}"
    request = _request(source_key)
    request_set = (request,)
    run_id = _insert_policy_and_run(database_engine, request_set=request_set)
    capture_id = uuid4()
    store = TemporaryLocalArtifactStore(tmp_path)
    original_payload = b"SYNTHETIC_ORIGINAL"
    orphan_payload = b"SYNTHETIC_ORPHAN"
    _capture(
        database_engine,
        store,
        run_id=run_id,
        capture_id=capture_id,
        request=request,
        request_set=request_set,
        payload=original_payload,
    )

    with pytest.raises(CaptureConflictError):
        _capture(
            database_engine,
            store,
            run_id=run_id,
            capture_id=capture_id,
            request=request,
            request_set=request_set,
            payload=orphan_payload,
        )

    assert store.read(raw_artifact_identity(orphan_payload)) == orphan_payload
    assert _row_counts(database_engine, capture_id=uuid4(), payload=orphan_payload) == (0, 0)
    assert _row_counts(database_engine, capture_id=capture_id, payload=original_payload) == (1, 1)
    reused = store.put(orphan_payload)
    assert reused.created is False


@pytest.mark.integration
@pytest.mark.parametrize(
    ("status", "valid_from", "valid_until", "purpose", "storage", "expected"),
    [
        (
            LicenseStatus.INACTIVE,
            None,
            None,
            PURPOSE,
            STORAGE,
            RightsDecisionCode.LICENSE_NOT_ACTIVE,
        ),
        (
            LicenseStatus.REVOKED,
            None,
            None,
            PURPOSE,
            STORAGE,
            RightsDecisionCode.LICENSE_NOT_ACTIVE,
        ),
        (
            LicenseStatus.UNKNOWN,
            None,
            None,
            PURPOSE,
            STORAGE,
            RightsDecisionCode.LICENSE_NOT_ACTIVE,
        ),
        (
            LicenseStatus.ACTIVE,
            RIGHTS_AS_OF + timedelta(seconds=1),
            None,
            PURPOSE,
            STORAGE,
            RightsDecisionCode.NOT_YET_VALID,
        ),
        (
            LicenseStatus.ACTIVE,
            None,
            RIGHTS_AS_OF,
            PURPOSE,
            STORAGE,
            RightsDecisionCode.EXPIRED,
        ),
        (
            LicenseStatus.ACTIVE,
            None,
            None,
            "unapproved_purpose",
            STORAGE,
            RightsDecisionCode.PURPOSE_NOT_ALLOWED,
        ),
        (
            LicenseStatus.ACTIVE,
            None,
            None,
            PURPOSE,
            "unapproved_storage",
            RightsDecisionCode.STORAGE_NOT_ALLOWED,
        ),
    ],
)
def test_rights_denial_has_zero_filesystem_and_database_side_effects(
    database_engine: Engine,
    tmp_path,
    status: LicenseStatus,
    valid_from: datetime | None,
    valid_until: datetime | None,
    purpose: str,
    storage: str,
    expected: RightsDecisionCode,
) -> None:
    source_key = f"synthetic.{uuid4().hex}"
    request = _request(source_key)
    request_set = (request,)
    run_id = _insert_policy_and_run(
        database_engine,
        request_set=request_set,
        license_status=status,
        valid_from=valid_from,
        valid_until=valid_until,
    )
    capture_id = uuid4()
    payload = b"SYNTHETIC_DENIED"
    store = TemporaryLocalArtifactStore(tmp_path)

    with pytest.raises(CaptureRightsDeniedError) as exc_info:
        _capture(
            database_engine,
            store,
            run_id=run_id,
            capture_id=capture_id,
            request=request,
            request_set=request_set,
            payload=payload,
            purpose=purpose,
            storage=storage,
        )

    assert exc_info.value.decision is expected
    assert not list(tmp_path.rglob("*"))
    assert _row_counts(database_engine, capture_id=capture_id, payload=payload) == (0, 0)


@pytest.mark.integration
def test_expired_before_operation_rejects_historical_fetched_at(
    database_engine: Engine, tmp_path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("core.market_data.capture._utc_now", lambda: EXPIRED_OPERATION_TIME)
    source_key = f"synthetic.{uuid4().hex}"
    request = _request(source_key)
    request_set = (request,)
    historical_fetched_at = FETCHED_AT
    run_id = _insert_policy_and_run(
        database_engine,
        request_set=request_set,
        valid_until=historical_fetched_at + timedelta(seconds=30),
    )
    capture_id = uuid4()
    payload = f"SYNTHETIC_EXPIRED_OPERATION_{capture_id.hex}".encode()
    store = TemporaryLocalArtifactStore(tmp_path)

    with pytest.raises(CaptureRightsDeniedError) as exc_info:
        _capture(
            database_engine,
            store,
            run_id=run_id,
            capture_id=capture_id,
            request=request,
            request_set=request_set,
            fetched_at=historical_fetched_at,
            payload=payload,
        )

    assert exc_info.value.decision is RightsDecisionCode.EXPIRED
    assert not list(tmp_path.rglob("*"))
    assert _row_counts(database_engine, capture_id=capture_id, payload=payload) == (0, 0)


@pytest.mark.integration
def test_request_set_mismatch_and_nonmember_fail_before_storage(
    database_engine: Engine, tmp_path
) -> None:
    source_key = f"synthetic.{uuid4().hex}"
    current = _request(source_key, date_value="20260920")
    other = _request(source_key, date_value="20260921")
    capture_id = uuid4()
    payload = f"SYNTHETIC_REQUEST_SET_{capture_id.hex}".encode()
    store = TemporaryLocalArtifactStore(tmp_path)
    mismatched_run = _insert_policy_and_run(
        database_engine,
        request_set=(current,),
        stored_request_set_sha256="f" * 64,
    )

    with pytest.raises(CaptureLineageError, match="hash"):
        _capture(
            database_engine,
            store,
            run_id=mismatched_run,
            capture_id=capture_id,
            request=current,
            request_set=(current,),
            payload=payload,
        )
    with pytest.raises(CaptureLineageError, match="not a member"):
        _capture(
            database_engine,
            store,
            run_id=mismatched_run,
            capture_id=uuid4(),
            request=current,
            request_set=(other,),
            payload=payload,
        )

    assert not list(tmp_path.rglob("*"))
    assert _row_counts(database_engine, capture_id=capture_id, payload=payload) == (0, 0)


@pytest.mark.integration
def test_mixed_source_request_set_rejected_before_storage(
    database_engine: Engine, tmp_path
) -> None:
    source_a = f"synthetic.source_a.{uuid4().hex}"
    source_b = f"synthetic.source_b.{uuid4().hex}"
    current = _request(source_a, date_value="20260920")
    other_source = _request(source_b, date_value="20260921")
    request_set = (current, other_source)
    run_id = _insert_policy_and_run(
        database_engine,
        request_set=request_set,
        stored_request_set_sha256=request_set_sha256(request_set),
    )
    capture_id = uuid4()
    payload = f"SYNTHETIC_MIXED_SOURCE_{capture_id.hex}".encode()
    store = TemporaryLocalArtifactStore(tmp_path)

    with pytest.raises(CaptureLineageError, match="every request"):
        _capture(
            database_engine,
            store,
            run_id=run_id,
            capture_id=capture_id,
            request=current,
            request_set=request_set,
            payload=payload,
        )

    assert not list(tmp_path.rglob("*"))
    assert _row_counts(database_engine, capture_id=capture_id, payload=payload) == (0, 0)


@pytest.mark.integration
def test_source_revision_none_and_format_are_metadata_only(
    database_engine: Engine, tmp_path
) -> None:
    source_key = f"synthetic.{uuid4().hex}"
    request_marker = "TEST_ONLY_REQUEST_MARKER"
    request = _request(source_key, date_value=request_marker)
    request_set = (request,)
    run_id = _insert_policy_and_run(database_engine, request_set=request_set)
    store = TemporaryLocalArtifactStore(tmp_path)
    result = _capture(
        database_engine,
        store,
        run_id=run_id,
        capture_id=uuid4(),
        request=request,
        request_set=request_set,
        source_revision=None,
        artifact_format="vendor.json+synthetic",
    )

    assert result.capture.source_revision is None
    assert "json" not in result.object_key
    assert source_key not in result.object_key
    assert request_marker not in result.object_key
    assert not list(tmp_path.rglob(f"*{request_marker}*"))
    with database_engine.connect() as connection:
        row = connection.execute(
            select(
                artifact_captures.c.source_revision,
                artifact_captures.c.artifact_format,
            ).where(artifact_captures.c.capture_id == result.capture.capture_id)
        ).one()
    assert row.source_revision is None
    assert row.artifact_format == "vendor.json+synthetic"


@pytest.mark.integration
def test_aware_rights_and_capture_chronology_fail_closed(
    database_engine: Engine, tmp_path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source_key = f"synthetic.{uuid4().hex}"
    request = _request(source_key)
    request_set = (request,)
    run_id = _insert_policy_and_run(database_engine, request_set=request_set)
    store = TemporaryLocalArtifactStore(tmp_path)

    monkeypatch.setattr("core.market_data.capture._utc_now", lambda: datetime(2026, 9, 20, 1, 2))
    with pytest.raises(ValueError, match="rights_checked_at"):
        _capture(
            database_engine,
            store,
            run_id=run_id,
            capture_id=uuid4(),
            request=request,
            request_set=request_set,
        )

    monkeypatch.setattr(
        "core.market_data.capture._utc_now",
        lambda: FETCHED_AT - timedelta(seconds=1),
    )
    with pytest.raises(CaptureLineageError, match="rights_checked_at must not precede fetched_at"):
        _capture(
            database_engine,
            store,
            run_id=run_id,
            capture_id=uuid4(),
            request=request,
            request_set=request_set,
        )
    assert not list(tmp_path.rglob("*"))


def test_capture_interface_has_no_secret_bearing_escape_hatches() -> None:
    parameters = python_inspect.signature(capture_raw_artifact).parameters
    assert {"headers", "cookies", "raw_url", "metadata", "rights_as_of"}.isdisjoint(parameters)
    with pytest.raises(ValidationError):
        RequestParameter(name="api_key", value="TEST_ONLY_REJECTED_VALUE")
    with pytest.raises(TypeError):
        capture_raw_artifact(  # type: ignore[call-arg]
            engine=object(),
            store=object(),
            run_id=uuid4(),
            capture_id=uuid4(),
            request={},
            request_set=(),
            payload=b"SYNTHETIC",
            fetched_at=FETCHED_AT,
            purpose=PURPOSE,
            storage=STORAGE,
            source_revision=None,
            artifact_format="json",
            headers={"Authorization": "TEST_ONLY_REJECTED_VALUE"},
        )


def test_only_synthetic_payload_markers_are_used() -> None:
    source = Path(__file__).read_text(encoding="utf-8")
    assert "SYNTHETIC_" in source
    assert "openapi." + "krx" not in source.casefold()
    assert "open" + "dart" not in source.casefold()
