"""Atomic PostgreSQL row leases. Expiry never authorizes acquisition."""

from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import Engine, and_, insert, select, text, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.engine import Connection
from sqlalchemy.exc import ProgrammingError

from core.operations.config import WorkerSettings
from core.operations.contracts import (
    EXPECTED_REVISION,
    SCOPE,
    EventType,
    RecoverySummary,
    WorkerState,
    WorkerStatus,
)
from core.operations.schema import worker_audit
from core.operations.schema import worker_leases as lease
from core.operations.schema import worker_progress as progress


class SchemaMismatch(RuntimeError):
    """Hard schema/deployment binding rejection; never migrate automatically."""


@dataclass(frozen=True)
class Ownership:
    instance: UUID
    generation: int


class OperationsStore:
    def __init__(self, engine: Engine, settings: WorkerSettings) -> None:
        settings.require_runtime()
        self.engine = engine
        self.settings = settings

    def _key(self) -> dict[str, Any]:
        return {
            "environment": self.settings.app_env.value,
            "runtime_scope": self.settings.worker_runtime_scope,
        }

    def _where(self, owner: Ownership | None = None) -> Any:
        filters = [lease.c[name] == value for name, value in self._key().items()]
        if owner is not None:
            filters += [
                lease.c.worker_instance == owner.instance,
                lease.c.generation == owner.generation,
                lease.c.deployment_sha == self.settings.git_sha,
                lease.c.host_reference == self.settings.worker_host_reference,
            ]
        return and_(*filters)

    def validate(self) -> str:
        with self.engine.connect() as c, c.begin():
            c.exec_driver_sql("SET TRANSACTION READ ONLY")
            return self._validate(c)

    def _validate(self, c: Connection) -> str:
        try:
            rows = (
                c.exec_driver_sql("SELECT version_num FROM public.alembic_version").scalars().all()
            )
        except ProgrammingError:
            raise SchemaMismatch("Mandatory schema identity unavailable") from None
        if rows != [EXPECTED_REVISION] or (
            c.exec_driver_sql("SELECT current_database()").scalar_one()
            != self.settings.worker_database_name
        ):
            raise SchemaMismatch("Incompatible schema or database binding")
        return EXPECTED_REVISION

    def _audit(
        self,
        c: Connection,
        instance: UUID,
        generation: int | None,
        state: WorkerState,
        event: EventType,
    ) -> None:
        c.execute(
            insert(worker_audit).values(
                **self._key(),
                audit_id=uuid4(),
                worker_instance=instance,
                deployment_sha=self.settings.git_sha,
                generation=generation,
                state=state.value,
                event_type=event.value,
            )
        )

    def audit(
        self,
        instance: UUID,
        generation: int | None,
        state: WorkerState,
        event: EventType,
    ) -> None:
        with self.engine.begin() as c:
            self._audit(c, instance, generation, state, event)

    def _progress(
        self,
        c: Connection,
        owner: Ownership,
        state: WorkerState,
        recovery: RecoverySummary,
        now: datetime,
    ) -> None:
        values = dict(
            **self._key(),
            worker_instance=owner.instance,
            generation=owner.generation,
            state=state.value,
            trading_enabled=False,
            progress_at=now,
            last_completed_check_at=now if recovery.complete else None,
            **recovery.model_dump(),
        )
        stmt = pg_insert(progress).values(**values)
        c.execute(
            stmt.on_conflict_do_update(
                index_elements=[progress.c.environment, progress.c.runtime_scope],
                set_=values,
            )
        )

    def acquire(self, instance: UUID) -> Ownership | None:
        with self.engine.begin() as c:
            # statement_timestamp() is evaluated on the server. An unreleased
            # row cannot be replaced, even when expired or restored from backup.
            now = text("statement_timestamp()")
            expiry = text("statement_timestamp() + :ttl * interval '1 second'")
            stmt = pg_insert(lease).values(
                **self._key(),
                foundation_scope=SCOPE,
                worker_instance=instance,
                host_reference=self.settings.worker_host_reference,
                deployment_sha=self.settings.git_sha,
                generation=1,
                acquired_at=now,
                expires_at=expiry,
                last_db_at=now,
                released_at=None,
            )
            acquire_stmt = stmt.on_conflict_do_update(
                index_elements=[lease.c.environment, lease.c.runtime_scope],
                set_={
                    "worker_instance": instance,
                    "host_reference": self.settings.worker_host_reference,
                    "deployment_sha": self.settings.git_sha,
                    "generation": lease.c.generation + 1,
                    "acquired_at": now,
                    "expires_at": expiry,
                    "last_db_at": now,
                    "released_at": None,
                },
                where=and_(
                    lease.c.released_at.is_not(None),
                    lease.c.worker_instance != instance,
                    lease.c.last_db_at <= now,
                ),
            ).returning(lease.c.generation, lease.c.acquired_at)
            row = c.execute(acquire_stmt, {"ttl": self.settings.lease_ttl}).one_or_none()
            if row is None:
                self._audit(c, instance, None, WorkerState.DEGRADED, EventType.LEASE_CONFLICT)
                return None
            owner = Ownership(instance, row.generation)
            self._progress(c, owner, WorkerState.STARTING, RecoverySummary(), row.acquired_at)
            self._audit(
                c, instance, owner.generation, WorkerState.STARTING, EventType.LEASE_ACQUIRED
            )
            return owner

    def renew(self, owner: Ownership, state: WorkerState, recovery: RecoverySummary) -> bool:
        if state == WorkerState.READY and not recovery.safe:
            raise ValueError("READY requires complete safe recovery")
        with self.engine.begin() as c:
            now = text("statement_timestamp()")
            # Exact generation, unexpired ownership, fresh progress and no DB
            # time reversal are all part of the atomic conditional operation.
            current_progress = (
                select(progress.c.runtime_scope)
                .where(
                    *[progress.c[k] == v for k, v in self._key().items()],
                    progress.c.worker_instance == owner.instance,
                    progress.c.generation == owner.generation,
                    progress.c.progress_at <= now,
                    progress.c.progress_at
                    > text("statement_timestamp() - :stale * interval '1 second'"),
                )
                .exists()
            )
            row = c.execute(
                update(lease)
                .where(
                    self._where(owner),
                    lease.c.released_at.is_(None),
                    lease.c.expires_at > now,
                    lease.c.last_db_at <= now,
                    current_progress,
                )
                .values(
                    expires_at=text("statement_timestamp() + :ttl * interval '1 second'"),
                    last_db_at=now,
                )
                .returning(lease.c.last_db_at),
                {
                    "ttl": self.settings.lease_ttl,
                    "stale": self.settings.heartbeat_stale_threshold,
                },
            ).one_or_none()
            if row is None:
                self._audit(
                    c,
                    owner.instance,
                    owner.generation,
                    WorkerState.DEGRADED,
                    EventType.LEASE_RENEW_FAILED,
                )
                return False
            self._progress(c, owner, state, recovery, row.last_db_at)
            return True

    def release(self, owner: Ownership) -> bool:
        """Caller has stopped operational work; release only exact current owner."""
        with self.engine.begin() as c:
            now = text("statement_timestamp()")
            row = c.execute(
                update(lease)
                .where(
                    self._where(owner),
                    lease.c.released_at.is_(None),
                    lease.c.expires_at > now,
                    lease.c.last_db_at <= now,
                )
                .values(released_at=now, last_db_at=now)
                .returning(lease.c.last_db_at)
            ).one_or_none()
            if row is None:
                return False
            self._progress(c, owner, WorkerState.DISABLED, RecoverySummary(), row.last_db_at)
            self._audit(
                c, owner.instance, owner.generation, WorkerState.DISABLED, EventType.LEASE_RELEASED
            )
            return True

    def mark_non_ready(self, owner: Ownership, state: WorkerState) -> None:
        """Persist a hold without extending lease or claiming fresh progress."""
        if state not in {WorkerState.DEGRADED, WorkerState.FAILED, WorkerState.STOPPING}:
            raise ValueError("Only a non-ready hold may be recorded")
        with self.engine.begin() as c:
            exact_lease = (
                select(lease.c.runtime_scope)
                .where(self._where(owner), lease.c.released_at.is_(None))
                .exists()
            )
            c.execute(
                update(progress)
                .where(
                    *[progress.c[k] == v for k, v in self._key().items()],
                    progress.c.worker_instance == owner.instance,
                    progress.c.generation == owner.generation,
                    exact_lease,
                )
                .values(state=state.value, complete=False)
            )

    def status(self) -> WorkerStatus:
        with self.engine.connect().execution_options(isolation_level="REPEATABLE READ") as c:
            with c.begin():
                c.exec_driver_sql("SET TRANSACTION READ ONLY")
                revision = self._validate(c)
                now = c.exec_driver_sql("SELECT statement_timestamp()").scalar_one()
                row = c.execute(select(lease).where(self._where())).mappings().one_or_none()
                base = self.settings.identity().model_dump()
                base.update(
                    current_schema_revision=revision, db_timestamp=now.astimezone(UTC).isoformat()
                )
                if row is None:
                    return WorkerStatus(**base)
                p = (
                    c.execute(
                        select(progress).where(
                            *[progress.c[k] == v for k, v in self._key().items()],
                            progress.c.worker_instance == row["worker_instance"],
                            progress.c.generation == row["generation"],
                        )
                    )
                    .mappings()
                    .one_or_none()
                )
                age = (now - p["progress_at"]).total_seconds() if p is not None else None
                released = row["released_at"] is not None
                current = not released and row["expires_at"] > now and row["last_db_at"] <= now
                fresh = age is not None and 0 <= age < self.settings.heartbeat_stale_threshold
                recovery = (
                    RecoverySummary(**{k: p[k] for k in RecoverySummary.model_fields})
                    if p
                    else RecoverySummary()
                )
                state = WorkerState(p["state"]) if p else WorkerState.DEGRADED
                if not released and (
                    not current or not fresh or (state == WorkerState.READY and not recovery.safe)
                ):
                    state = WorkerState.DEGRADED
                if released:
                    state = WorkerState.DISABLED
                return WorkerStatus(
                    **{**base, "deployment_sha": row["deployment_sha"]},
                    state=state,
                    worker_instance=row["worker_instance"],
                    generation=row["generation"],
                    owner_status="RELEASED"
                    if released
                    else "CURRENT"
                    if current and fresh
                    else "STALE",
                    ownership_valid=current,
                    heartbeat_age=age,
                    heartbeat_fresh=fresh,
                    progress_at=p["progress_at"].astimezone(UTC).isoformat() if p else None,
                    last_completed_check_at=p["last_completed_check_at"].astimezone(UTC).isoformat()
                    if p and p["last_completed_check_at"]
                    else None,
                    recovery=recovery,
                )
