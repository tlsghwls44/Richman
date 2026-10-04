"""Bounded SELECT-only observer, independent of Worker and recovery inspectors."""

from __future__ import annotations

import time
from collections.abc import Callable, Mapping
from datetime import UTC, datetime, timedelta
from typing import Any, cast

from sqlalchemy import Engine, and_, create_engine, func, or_, select
from sqlalchemy.engine import make_url
from sqlalchemy.exc import ProgrammingError, SQLAlchemyError
from sqlalchemy.pool import NullPool

from core.observability.contracts import (
    AuditFact,
    Environment,
    ObservationReason,
    ObservationSnapshot,
    fingerprint,
)
from core.observability.qualification import (
    DurableEvidence,
    LeaseEvidence,
    ProgressEvidence,
    qualify,
)
from core.operations.config import WorkerSettings
from core.operations.contracts import EXPECTED_REVISION, EventType, RecoverySummary, WorkerState
from core.operations.schema import worker_audit as audit
from core.operations.schema import worker_leases as lease
from core.operations.schema import worker_progress as progress

CONNECT_TIMEOUT_SECONDS = 3
STATEMENT_TIMEOUT_MS = 3000
OBSERVATION_BUDGET_SECONDS = 10


def observer_engine(settings: WorkerSettings) -> Engine:
    settings.require_runtime()
    assert settings.database_url is not None
    return create_engine(
        make_url(settings.database_url.get_secret_value()).set(drivername="postgresql+psycopg"),
        hide_parameters=True,
        poolclass=NullPool,
        connect_args={
            "connect_timeout": CONNECT_TIMEOUT_SECONDS,
            "options": "-c statement_timeout=3000 -c default_transaction_read_only=on",
        },
    )


def scope_binding(settings: WorkerSettings) -> str:
    return fingerprint(
        settings.app_env.value,
        str(settings.worker_runtime_scope),
        settings.worker_database_name or "",
        settings.worker_scope,
    )


def _utc_row(row: Mapping[str, Any]) -> dict[str, Any]:
    return {k: v.astimezone(UTC) if isinstance(v, datetime) else v for k, v in row.items()}


class ObservationBudgetError(Exception):
    pass


class ObservationClockError(Exception):
    pass


class ObservationReader:
    def __init__(
        self,
        engine: Engine,
        settings: WorkerSettings,
        *,
        monotonic: Callable[[], float] = time.monotonic,
        utc_now: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        settings.require_runtime()
        self.engine, self.settings = engine, settings
        self.monotonic, self.utc_now = monotonic, utc_now

    def observe(self) -> ObservationSnapshot:
        start = last = self.monotonic()
        initial_utc = self.utc_now()
        success: bool | None = None
        reason = ObservationReason.OK
        evidence: DurableEvidence | None = None
        settings = self.settings

        def budget() -> None:
            nonlocal last
            current = self.monotonic()
            if current < last:
                raise ObservationClockError
            last = current
            if current - start >= OBSERVATION_BUDGET_SECONDS:
                raise ObservationBudgetError

        key = {
            "environment": settings.app_env.value,
            "runtime_scope": settings.worker_runtime_scope,
        }
        try:
            with (
                self.engine.connect().execution_options(isolation_level="REPEATABLE READ") as c,
                c.begin(),
            ):
                c.exec_driver_sql("SET TRANSACTION READ ONLY")
                c.exec_driver_sql("SET LOCAL statement_timeout = 3000")
                budget()
                now, database = c.exec_driver_sql(
                    "SELECT statement_timestamp(), current_database()"
                ).one()
                now = now.astimezone(UTC)
                success = True
                budget()
                versions = (
                    c.exec_driver_sql("SELECT version_num FROM public.alembic_version")
                    .scalars()
                    .all()
                )
                budget()
                if versions != [EXPECTED_REVISION] or database != settings.worker_database_name:
                    reason = ObservationReason.SCHEMA_OR_BINDING_INCOMPATIBLE
                else:
                    row = (
                        c.execute(select(lease).where(*[lease.c[k] == v for k, v in key.items()]))
                        .mappings()
                        .one_or_none()
                    )
                    budget()
                    raw_lease = (
                        LeaseEvidence.model_validate(
                            _utc_row({k: row[k] for k in LeaseEvidence.model_fields})
                        )
                        if row
                        else None
                    )
                    raw_progress = None
                    facts: list[AuditFact] = []
                    changed = completed = unsafe = None
                    if raw_lease is not None:
                        p = (
                            c.execute(
                                select(progress).where(
                                    *[progress.c[k] == v for k, v in key.items()]
                                )
                            )
                            .mappings()
                            .one_or_none()
                        )
                        budget()
                        if p:
                            values = _utc_row(
                                {k: p[k] for k in ProgressEvidence.model_fields if k != "recovery"}
                            )
                            values["state"] = WorkerState(values["state"])
                            values["recovery"] = RecoverySummary.model_validate(
                                {k: p[k] for k in RecoverySummary.model_fields}, strict=True
                            )
                            raw_progress = ProgressEvidence.model_validate(values)
                        owner = and_(
                            *[audit.c[k] == v for k, v in key.items()],
                            audit.c.worker_instance == raw_lease.worker_instance,
                            audit.c.generation == raw_lease.generation,
                            audit.c.deployment_sha == settings.git_sha,
                            audit.c.recorded_at >= raw_lease.acquired_at,
                        )
                        rows = c.execute(
                            select(audit.c.event_type, func.max(audit.c.recorded_at))
                            .where(owner, audit.c.event_type != "LEASE_CONFLICT")
                            .group_by(audit.c.event_type)
                        ).all()
                        budget()
                        epoch = fingerprint(
                            scope_binding(settings),
                            str(raw_lease.worker_instance),
                            str(raw_lease.generation),
                        )
                        for event, at in rows:
                            stamp = at.astimezone(UTC)
                            facts.append(
                                AuditFact(
                                    event=EventType(event),
                                    at=stamp,
                                    current_owner=True,
                                    evidence_key=fingerprint(epoch, event, stamp.isoformat()),
                                )
                            )
                        changed, completed, unsafe = c.execute(
                            select(
                                func.max(audit.c.recorded_at).filter(
                                    and_(
                                        audit.c.event_type == "STATE_CHANGED",
                                        audit.c.state == "READY",
                                    )
                                ),
                                func.max(audit.c.recorded_at).filter(
                                    and_(
                                        audit.c.event_type == "RECOVERY_COMPLETED",
                                        audit.c.state == "READY",
                                    )
                                ),
                                func.max(audit.c.recorded_at).filter(
                                    or_(
                                        audit.c.state.in_(
                                            ["DEGRADED", "FAILED", "STOPPING", "DISABLED"]
                                        ),
                                        audit.c.event_type.in_(
                                            [
                                                "RECOVERY_BLOCKED",
                                                "HEARTBEAT_STALE",
                                                "LEASE_RENEW_FAILED",
                                            ]
                                        ),
                                    )
                                ),
                            ).where(owner)
                        ).one()
                        budget()
                    conflict = c.execute(
                        select(func.max(audit.c.recorded_at)).where(
                            *[audit.c[k] == v for k, v in key.items()],
                            audit.c.event_type == "LEASE_CONFLICT",
                            audit.c.deployment_sha == settings.git_sha,
                            audit.c.recorded_at >= now - timedelta(seconds=300),
                        )
                    ).scalar_one()
                    budget()
                    if conflict is not None:
                        stamp = conflict.astimezone(UTC)
                        facts.append(
                            AuditFact(
                                event=EventType.LEASE_CONFLICT,
                                at=stamp,
                                current_owner=False,
                                evidence_key=fingerprint(
                                    scope_binding(settings), "LEASE_CONFLICT", stamp.isoformat()
                                ),
                            )
                        )
                    evidence = DurableEvidence(
                        db_at=now,
                        lease=raw_lease,
                        progress=raw_progress,
                        audit=tuple(sorted(facts, key=lambda f: f.event.value)),
                        **_utc_row(
                            {
                                "ready_changed_at": changed,
                                "ready_completed_at": completed,
                                "unsafe_at": unsafe,
                            }
                        ),
                    )
            budget()
        except ObservationClockError:
            reason = ObservationReason.CLOCK_INVALID
        except ObservationBudgetError:
            success = False
            reason = ObservationReason.BUDGET_EXCEEDED
        except ProgrammingError:
            reason = (
                ObservationReason.SCHEMA_OR_BINDING_INCOMPATIBLE
                if success
                else ObservationReason.DB_UNAVAILABLE
            )
            success = success or False
        except SQLAlchemyError as exc:
            code = getattr(getattr(exc, "orig", None), "sqlstate", None)
            reason = (
                ObservationReason.DB_TIMEOUT
                if code == "57014"
                else ObservationReason.DB_UNAVAILABLE
            )
            success = False
        except (ValueError, TypeError, KeyError):
            reason = ObservationReason.EVIDENCE_INVALID
        end = self.monotonic()
        observed = self.utc_now()
        duration = end - start
        if end < last or observed < initial_utc:
            reason = ObservationReason.CLOCK_INVALID
        duration = max(0.0, min(86400.0, duration))
        if reason == ObservationReason.OK and duration >= OBSERVATION_BUDGET_SECONDS:
            reason, success = ObservationReason.BUDGET_EXCEEDED, False
        if reason == ObservationReason.OK and evidence is not None:
            return qualify(
                evidence,
                environment=cast(Environment, settings.app_env.value),
                scope_fingerprint=scope_binding(settings),
                deployment_sha=settings.git_sha,
                observed_at=observed,
                duration=duration,
                heartbeat_threshold=settings.heartbeat_stale_threshold,
            )
        return ObservationSnapshot(
            environment=cast(Environment, settings.app_env.value),
            scope_fingerprint=scope_binding(settings),
            observed_at=observed,
            db_attempted=True,
            db_success=success if success is not None else False,
            db_duration_seconds=duration,
            reason=reason,
            release_identity_valid=True,
        )
