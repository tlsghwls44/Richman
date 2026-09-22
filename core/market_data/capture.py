"""Bounded raw artifact capture using P2-01 contracts and P2-02 metadata."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as postgresql_insert
from sqlalchemy.engine import Connection, Engine

from core.market_data.artifact_store import StoredArtifact, TemporaryLocalArtifactStore
from core.market_data.canonical import canonical_sha256, raw_artifact_identity
from core.market_data.contracts import (
    ArtifactCaptureRef,
    IngestionRunIdentity,
    LicenseStatus,
    RightsDecisionCode,
    RightsPolicy,
    SanitizedRequestIdentity,
    SourcePolicyRef,
    evaluate_rights,
)
from core.market_data.persistence import (
    artifact_captures,
    data_source_policy_versions,
    ingestion_runs,
    raw_artifacts,
)


class CaptureError(RuntimeError):
    """Base error for bounded raw capture."""


class CaptureLineageError(CaptureError):
    """Raised when run, policy, request-set, or source lineage is unresolved."""


class CaptureConflictError(CaptureError):
    """Raised when an existing capture ID identifies different metadata."""


class CaptureRightsDeniedError(CaptureError):
    """Raised before storage when the source policy denies capture."""

    def __init__(self, decision: RightsDecisionCode) -> None:
        self.decision = decision
        super().__init__(f"capture denied by rights policy: {decision.value}")


@dataclass(frozen=True, slots=True)
class CaptureResult:
    """Committed capture lineage plus its derived physical object key."""

    capture: ArtifactCaptureRef
    object_key: str
    raw_object_created: bool
    capture_created: bool


@dataclass(frozen=True, slots=True)
class CapturePreflight:
    """Authoritative, write-free capture context approved for one network attempt."""

    run: IngestionRunIdentity
    policy: RightsPolicy
    request: SanitizedRequestIdentity
    request_set: tuple[SanitizedRequestIdentity, ...]
    request_sha256: str
    request_set_sha256: str
    rights_checked_at: datetime


def request_set_sha256(requests: Sequence[SanitizedRequestIdentity]) -> str:
    """Hash a non-empty, order-independent set of sanitized requests."""

    request_items = tuple(requests)
    if not request_items:
        raise ValueError("request set must not be empty")
    if not all(isinstance(item, SanitizedRequestIdentity) for item in request_items):
        raise TypeError("request set items must be SanitizedRequestIdentity values")
    request_hashes = tuple(sorted({canonical_sha256(item) for item in request_items}))
    return canonical_sha256(request_hashes)


def _utc_now() -> datetime:
    """Return the trusted operation clock used for storage-right evaluation."""

    return datetime.now(UTC)


def preflight_capture_rights(
    *,
    engine: Engine,
    run_id: UUID,
    request: SanitizedRequestIdentity,
    request_set: Sequence[SanitizedRequestIdentity],
    purpose: str,
    storage: str,
    fetched_at: datetime | None = None,
) -> CapturePreflight:
    """Perform a write-free current-rights check before a network attempt.

    The helper reads and validates the authoritative ingestion run, policy,
    request-set membership, request-set source lineage, and optional capture
    chronology. It does not access the artifact store or perform database
    writes. ``capture_raw_artifact`` repeats the current-rights check after
    the network boundary.
    """

    if not isinstance(engine, Engine):
        raise TypeError("engine must be a SQLAlchemy Engine")
    if not isinstance(request, SanitizedRequestIdentity):
        raise TypeError("request must be a SanitizedRequestIdentity")
    if fetched_at is not None:
        _require_aware(fetched_at, field_name="fetched_at")

    requests = tuple(request_set)
    computed_request_set_sha256 = request_set_sha256(requests)
    current_request_sha256 = canonical_sha256(request)
    member_hashes = {canonical_sha256(item) for item in requests}
    if current_request_sha256 not in member_hashes:
        raise CaptureLineageError("current request is not a member of the request set")

    rights_checked_at = _utc_now()
    _require_aware(rights_checked_at, field_name="rights_checked_at")
    if fetched_at is not None and rights_checked_at < fetched_at:
        raise CaptureLineageError("rights_checked_at must not precede fetched_at")

    with engine.connect() as connection:
        run, policy = _load_run_and_policy(connection, run_id)
        _validate_capture_lineage(
            run=run,
            request=request,
            request_set=requests,
            computed_request_set_sha256=computed_request_set_sha256,
            fetched_at=fetched_at,
        )
        decision = evaluate_rights(
            policy,
            as_of=rights_checked_at,
            purpose=purpose,
            storage=storage,
        )
        if decision is not RightsDecisionCode.ELIGIBLE:
            raise CaptureRightsDeniedError(decision)

    return CapturePreflight(
        run=run,
        policy=policy,
        request=request,
        request_set=requests,
        request_sha256=current_request_sha256,
        request_set_sha256=computed_request_set_sha256,
        rights_checked_at=rights_checked_at,
    )


def capture_raw_artifact(
    *,
    engine: Engine,
    store: TemporaryLocalArtifactStore,
    run_id: UUID,
    capture_id: UUID,
    request: SanitizedRequestIdentity,
    request_set: Sequence[SanitizedRequestIdentity],
    payload: bytes,
    fetched_at: datetime,
    purpose: str,
    storage: str,
    source_revision: str | None,
    artifact_format: str,
) -> CaptureResult:
    """Capture synthetic bytes after authoritative lineage and rights checks.

    The filesystem object is installed before metadata writes. A database
    failure may therefore leave an untrusted content-addressed orphan, but it
    can never commit capture lineage pointing to an object that was not stored
    and verified first.
    """

    if not isinstance(engine, Engine):
        raise TypeError("engine must be a SQLAlchemy Engine")
    if not isinstance(store, TemporaryLocalArtifactStore):
        raise TypeError("store must be a TemporaryLocalArtifactStore")
    if not isinstance(request, SanitizedRequestIdentity):
        raise TypeError("request must be a SanitizedRequestIdentity")
    _require_aware(fetched_at, field_name="fetched_at")
    rights_checked_at = _utc_now()
    _require_aware(rights_checked_at, field_name="rights_checked_at")
    if rights_checked_at < fetched_at:
        raise CaptureLineageError("rights_checked_at must not precede fetched_at")

    requests = tuple(request_set)
    computed_request_set_sha256 = request_set_sha256(requests)
    current_request_sha256 = canonical_sha256(request)
    member_hashes = {canonical_sha256(item) for item in requests}
    if current_request_sha256 not in member_hashes:
        raise CaptureLineageError("current request is not a member of the request set")

    with engine.begin() as connection:
        run, policy = _load_run_and_policy(connection, run_id)
        _validate_capture_lineage(
            run=run,
            request=request,
            request_set=requests,
            computed_request_set_sha256=computed_request_set_sha256,
            fetched_at=fetched_at,
        )

        decision = evaluate_rights(
            policy,
            as_of=rights_checked_at,
            purpose=purpose,
            storage=storage,
        )
        if decision is not RightsDecisionCode.ELIGIBLE:
            raise CaptureRightsDeniedError(decision)

        artifact = raw_artifact_identity(payload)
        capture = ArtifactCaptureRef(
            capture_id=capture_id,
            run=run,
            resource=request.resource,
            request_sha256=current_request_sha256,
            artifact=artifact,
            fetched_at=fetched_at,
            source_revision=source_revision,
            artifact_format=artifact_format,
        )

        stored = store.put(payload)
        if stored.identity != artifact:
            raise CaptureLineageError("stored artifact identity does not match captured payload")

        _upsert_raw_artifact(connection, stored)
        capture_created = _insert_or_verify_capture(connection, capture)

    return CaptureResult(
        capture=capture,
        object_key=stored.object_key,
        raw_object_created=stored.created,
        capture_created=capture_created,
    )


def _require_aware(value: datetime, *, field_name: str) -> None:
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError(f"{field_name} must be timezone-aware")


def _validate_capture_lineage(
    *,
    run: IngestionRunIdentity,
    request: SanitizedRequestIdentity,
    request_set: Sequence[SanitizedRequestIdentity],
    computed_request_set_sha256: str,
    fetched_at: datetime | None,
) -> None:
    """Validate lineage against the authoritative persisted run and policy."""

    if any(item.resource.source_key != run.policy.source_key for item in request_set):
        raise CaptureLineageError(
            "every request in the request set must match ingestion run source"
        )
    if request.resource.source_key != run.policy.source_key:
        raise CaptureLineageError("request source does not match ingestion run source")
    if computed_request_set_sha256 != run.request_set_sha256:
        raise CaptureLineageError("request set hash does not match ingestion run")
    if fetched_at is not None and fetched_at < run.started_at:
        raise CaptureLineageError("fetched_at must not precede ingestion run start")


def _load_run_and_policy(
    connection: Connection,
    run_id: UUID,
) -> tuple[IngestionRunIdentity, RightsPolicy]:
    statement = (
        select(
            ingestion_runs.c.run_id,
            ingestion_runs.c.source_key,
            ingestion_runs.c.policy_version,
            ingestion_runs.c.started_at,
            ingestion_runs.c.request_set_sha256,
            data_source_policy_versions.c.license_status,
            data_source_policy_versions.c.valid_from,
            data_source_policy_versions.c.valid_until,
            data_source_policy_versions.c.permitted_purposes,
            data_source_policy_versions.c.permitted_storage,
            data_source_policy_versions.c.retention_class,
            data_source_policy_versions.c.purge_dependency,
        )
        .select_from(
            ingestion_runs.join(
                data_source_policy_versions,
                (ingestion_runs.c.source_key == data_source_policy_versions.c.source_key)
                & (ingestion_runs.c.policy_version == data_source_policy_versions.c.policy_version),
            )
        )
        .where(ingestion_runs.c.run_id == run_id)
    )
    row = connection.execute(statement).mappings().one_or_none()
    if row is None:
        raise CaptureLineageError("ingestion run or source policy does not exist")

    policy_ref = SourcePolicyRef(
        source_key=row["source_key"],
        policy_version=row["policy_version"],
    )
    run = IngestionRunIdentity(
        run_id=row["run_id"],
        policy=policy_ref,
        started_at=row["started_at"],
        request_set_sha256=row["request_set_sha256"],
    )
    policy = RightsPolicy(
        policy=policy_ref,
        license_status=LicenseStatus(row["license_status"]),
        valid_from=row["valid_from"],
        valid_until=row["valid_until"],
        permitted_purposes=tuple(row["permitted_purposes"]),
        permitted_storage=tuple(row["permitted_storage"]),
        retention_class=row["retention_class"],
        purge_dependency=row["purge_dependency"],
    )
    return run, policy


def _upsert_raw_artifact(connection: Connection, stored: StoredArtifact) -> None:
    identity = stored.identity
    statement = postgresql_insert(raw_artifacts).values(
        content_sha256=identity.content_sha256,
        content_length=identity.content_length,
    )
    connection.execute(
        statement.on_conflict_do_nothing(
            index_elements=[raw_artifacts.c.content_sha256, raw_artifacts.c.content_length]
        )
    )
    exists = connection.execute(
        select(raw_artifacts.c.content_sha256).where(
            raw_artifacts.c.content_sha256 == identity.content_sha256,
            raw_artifacts.c.content_length == identity.content_length,
        )
    ).scalar_one_or_none()
    if exists is None:
        raise CaptureLineageError("raw artifact identity was not persisted")


def _insert_or_verify_capture(connection: Connection, capture: ArtifactCaptureRef) -> bool:
    values = {
        "capture_id": capture.capture_id,
        "run_id": capture.run.run_id,
        "source_key": capture.resource.source_key,
        "resource_key": capture.resource.resource_key,
        "request_sha256": capture.request_sha256,
        "content_sha256": capture.artifact.content_sha256,
        "content_length": capture.artifact.content_length,
        "fetched_at": capture.fetched_at,
        "source_revision": capture.source_revision,
        "artifact_format": capture.artifact_format,
    }
    statement = postgresql_insert(artifact_captures).values(**values)
    inserted = connection.execute(
        statement.on_conflict_do_nothing(index_elements=[artifact_captures.c.capture_id]).returning(
            artifact_captures.c.capture_id
        )
    ).scalar_one_or_none()
    if inserted is not None:
        return True

    existing = (
        connection.execute(
            select(artifact_captures).where(artifact_captures.c.capture_id == capture.capture_id)
        )
        .mappings()
        .one()
    )
    if any(existing[field] != expected for field, expected in values.items()):
        raise CaptureConflictError("capture_id already identifies different lineage")
    return False


__all__ = [
    "CaptureConflictError",
    "CaptureError",
    "CaptureLineageError",
    "CapturePreflight",
    "CaptureResult",
    "CaptureRightsDeniedError",
    "capture_raw_artifact",
    "preflight_capture_rights",
    "request_set_sha256",
]
