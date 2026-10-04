"""Pure W/P/C qualification of persisted metadata. No financial reconstruction."""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from pydantic import Field

from core.observability.contracts import (
    AuditFact,
    Availability,
    Environment,
    ObservationReason,
    ObservationSnapshot,
    OwnerStatus,
    Record,
    RecoveryCounts,
    Utc,
    fingerprint,
)
from core.operations.contracts import SCOPE, RecoverySummary, WorkerState


class LeaseEvidence(Record):
    worker_instance: UUID
    generation: int = Field(ge=1)
    deployment_sha: str = Field(pattern=r"^[0-9a-f]{40}$")
    foundation_scope: str
    acquired_at: Utc
    expires_at: Utc
    last_db_at: Utc
    released_at: Utc | None


class ProgressEvidence(Record):
    worker_instance: UUID
    generation: int = Field(ge=1)
    state: WorkerState
    trading_enabled: bool
    progress_at: Utc
    last_completed_check_at: Utc | None
    recovery: RecoverySummary


class DurableEvidence(Record):
    db_at: Utc
    lease: LeaseEvidence | None = None
    progress: ProgressEvidence | None = None
    audit: tuple[AuditFact, ...] = Field(default=(), max_length=16)
    ready_changed_at: Utc | None = None
    ready_completed_at: Utc | None = None
    unsafe_at: Utc | None = None


def qualify(
    evidence: DurableEvidence,
    *,
    environment: Environment,
    scope_fingerprint: str,
    deployment_sha: str,
    observed_at: datetime,
    duration: float,
    heartbeat_threshold: float = 15,
    release_identity_valid: bool | None = True,
) -> ObservationSnapshot:
    base = ObservationSnapshot(
        environment=environment,
        scope_fingerprint=scope_fingerprint,
        observed_at=observed_at,
        db_at=evidence.db_at,
        db_attempted=True,
        db_success=True,
        db_duration_seconds=duration,
        reason=ObservationReason.OK,
        release_identity_valid=release_identity_valid,
    )
    lease, p, now = evidence.lease, evidence.progress, evidence.db_at
    if now > observed_at or any(f.at > now for f in evidence.audit):
        return base.model_copy(update={"reason": ObservationReason.CLOCK_INVALID})
    if lease is None:
        if p is not None:
            return base.model_copy(update={"reason": ObservationReason.EVIDENCE_INVALID})
        return base.model_copy(
            update={
                "binding_checked": True,
                "worker_availability": Availability.AVAILABLE,
                "state": WorkerState.DISABLED,
                "owner_status": OwnerStatus.NONE,
                "ownership_valid": False,
                "audit": evidence.audit,
            }
        )
    if lease.deployment_sha != deployment_sha or lease.foundation_scope != SCOPE:
        return base.model_copy(update={"reason": ObservationReason.SCHEMA_OR_BINDING_INCOMPATIBLE})
    if not (
        lease.acquired_at <= lease.last_db_at <= now and lease.expires_at > lease.acquired_at
    ) or (lease.released_at is not None and not lease.acquired_at <= lease.released_at <= now):
        return base.model_copy(update={"reason": ObservationReason.CLOCK_INVALID})
    epoch = fingerprint(scope_fingerprint, str(lease.worker_instance), str(lease.generation))
    released = lease.released_at is not None
    owns = not released and now < lease.expires_at
    owner_status = (
        OwnerStatus.RELEASED if released else OwnerStatus.CURRENT if owns else OwnerStatus.EXPIRED
    )
    fields = dict(
        binding_checked=True,
        epoch_fingerprint=epoch,
        generation=lease.generation,
        owner_status=owner_status,
        ownership_valid=owns,
        acquired_at=lease.acquired_at,
        released_at=lease.released_at,
        audit=evidence.audit,
    )
    base = base.model_copy(update=fields)
    if released:
        base = base.model_copy(
            update={"worker_availability": Availability.AVAILABLE, "state": WorkerState.DISABLED}
        )
    if p is None or (p.worker_instance, p.generation) != (lease.worker_instance, lease.generation):
        return base
    if p.trading_enabled:
        return base.model_copy(update={"reason": ObservationReason.EVIDENCE_INVALID})
    if not lease.acquired_at <= p.progress_at <= lease.last_db_at <= now or (
        p.last_completed_check_at is not None
        and not lease.acquired_at <= p.last_completed_check_at <= p.progress_at
    ):
        return base.model_copy(update={"reason": ObservationReason.CLOCK_INVALID})
    age = (now - p.progress_at).total_seconds()
    fresh = age < heartbeat_threshold
    current = owns and fresh
    state = WorkerState.DISABLED if released else p.state if current else None
    if state == WorkerState.READY and not p.recovery.safe:
        state = WorkerState.DEGRADED
    availability = Availability.AVAILABLE if released or current else Availability.STALE
    base = base.model_copy(
        update={
            "progress_qualified": True,
            "progress_at": p.progress_at,
            "heartbeat_age_seconds": age,
            "heartbeat_fresh": fresh,
            "current_fresh_progress": current,
            "persisted_state": p.state,
            "state": state,
            "worker_availability": availability,
            "recovery_complete": p.recovery.complete if current else None,
            "budget_exceeded": p.recovery.budget_exceeded if current else None,
            "authority_unavailable": p.recovery.authority_unavailable if current else None,
        }
    )
    summary = p.recovery
    counts = RecoveryCounts.from_summary(summary)
    full = (
        counts.replayed_order_count == counts.order_count
        and counts.unknown_order_count + counts.submitting_order_count <= counts.order_count
        and counts.event_count >= counts.order_count
        and counts.unfinished_attempt_count <= counts.attempt_count
        and counts.consumed_ready_attempt_count <= counts.attempt_count
        and not summary.budget_exceeded
        and not summary.authority_unavailable
        and counts.authority_error_count == 0
    )
    completed = (
        current
        and p.last_completed_check_at == p.progress_at
        and full
        and (
            (p.state == WorkerState.READY and summary.safe)
            or (
                p.state == WorkerState.DEGRADED
                and not summary.safe
                and (counts.unknown_order_count > 0 or counts.unsafe)
            )
        )
    )
    if completed:
        base = base.model_copy(
            update={
                "recovery_availability": Availability.AVAILABLE,
                "completed_at": p.last_completed_check_at,
                "counts": counts,
            }
        )
    elif not current and p.last_completed_check_at is not None:
        base = base.model_copy(update={"recovery_availability": Availability.STALE})
    changed, ready, unsafe = (
        evidence.ready_changed_at,
        evidence.ready_completed_at,
        evidence.unsafe_at,
    )
    if any(t is not None and t > now for t in (changed, ready, unsafe)):
        return base.model_copy(
            update={
                "reason": ObservationReason.CLOCK_INVALID,
                "recovery_availability": Availability.UNAVAILABLE,
                "counts": None,
                "completed_at": None,
            }
        )
    base = base.model_copy(update={"unsafe_audit_at": unsafe})
    if (
        current
        and changed is not None
        and ready is not None
        and (
            lease.acquired_at <= changed <= ready <= now
            and (unsafe is None or unsafe < ready)
            and (
                (completed and summary.safe)
                or (
                    p.state == WorkerState.RECOVERING
                    and summary == RecoverySummary()
                    and p.last_completed_check_at is None
                    and ready < p.progress_at
                )
            )
        )
    ):
        base = base.model_copy(update={"ready_milestone_at": ready})
    base.to_bytes()
    return base
