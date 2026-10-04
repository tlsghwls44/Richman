"""Deterministic tri-state evaluation. Absence never clears UNKNOWN authority."""

from __future__ import annotations

from datetime import datetime

from core.notifications.contracts import AlertReason as R
from core.notifications.contracts import Decision as D
from core.notifications.contracts import IncidentEvidence, RuleDecision
from core.observability.contracts import (
    OBSERVATION_STALE_SECONDS,
    Availability,
    ObservationReason,
    ObservationSnapshot,
    OwnerStatus,
    fingerprint,
    utc,
)
from core.operations.contracts import EventType, WorkerState


def evaluate(
    snapshot: ObservationSnapshot,
    *,
    now: datetime,
    incidents: dict[R, IncidentEvidence] | None = None,
    metrics_success: bool | None = None,
    clock_invalid: bool = False,
) -> tuple[RuleDecision, ...]:
    snapshot.to_bytes()
    utc(now)
    incidents = incidents or {}
    s = snapshot
    age = (now - s.observed_at).total_seconds()
    invalid = clock_invalid or age < 0 or s.reason == ObservationReason.CLOCK_INVALID
    stale = age >= OBSERVATION_STALE_SECONDS
    result: dict[R, RuleDecision] = {
        reason: RuleDecision(reason=reason, decision=D.UNKNOWN) for reason in R
    }

    def set_rule(
        reason: R, decision: D, at: datetime | None = None, key: str | None = None
    ) -> None:
        stamp = at or s.observed_at
        result[reason] = RuleDecision(
            reason=reason,
            decision=decision,
            evidence_at=stamp,
            evidence_key=key
            or fingerprint(
                reason.value,
                stamp.isoformat(),
                s.observed_at.isoformat(),
                s.epoch_fingerprint or "",
            ),
            epoch_fingerprint=s.epoch_fingerprint,
            generation=s.generation,
        )

    if invalid:
        set_rule(R.CLOCK_INVALID, D.ACTIVE)
    elif s.binding_checked and s.db_success:
        set_rule(R.CLOCK_INVALID, D.CLEAR)
    if not invalid:
        set_rule(R.OBSERVATION_STALE, D.ACTIVE if stale else D.CLEAR)
    if metrics_success is not None:
        set_rule(R.METRICS_EXPORT_FAILED, D.CLEAR if metrics_success else D.ACTIVE, now)
    if invalid or stale:
        return tuple(result[reason] for reason in R)
    if s.db_attempted and s.db_success is not None:
        set_rule(R.DB_UNAVAILABLE, D.CLEAR if s.db_success else D.ACTIVE)
    if s.reason == ObservationReason.SCHEMA_OR_BINDING_INCOMPATIBLE:
        set_rule(R.SCHEMA_OR_BINDING_INCOMPATIBLE, D.ACTIVE)
    elif s.binding_checked:
        set_rule(R.SCHEMA_OR_BINDING_INCOMPATIBLE, D.CLEAR)
    if s.release_identity_valid is not None:
        set_rule(R.RELEASE_IDENTITY_INVALID, D.CLEAR if s.release_identity_valid else D.ACTIVE)
    if not s.binding_checked:
        return tuple(result[reason] for reason in R)

    audit = {fact.event: fact for fact in s.audit if fact.current_owner}
    conflicts = [
        fact
        for fact in s.audit
        if fact.event == EventType.LEASE_CONFLICT
        and s.db_at is not None
        and 0 <= (s.db_at - fact.at).total_seconds() <= 300
    ]
    if conflicts:
        fact = max(conflicts, key=lambda item: item.at)
        set_rule(R.LEASE_CONFLICT, D.ACTIVE, fact.at, fact.evidence_key)
    else:
        set_rule(R.LEASE_CONFLICT, D.CLEAR)

    counts = s.counts if s.recovery_availability == Availability.AVAILABLE else None
    safe_at = (
        s.completed_at
        if counts is not None
        and s.recovery_complete
        and s.persisted_state == WorkerState.READY
        and (
            s.unsafe_audit_at is None
            or (s.completed_at is not None and s.unsafe_audit_at < s.completed_at)
        )
        and not (
            counts.unknown_order_count
            or counts.unsafe
            or counts.authority_error_count
            or s.budget_exceeded
            or s.authority_unavailable
        )
        else s.ready_milestone_at
    )

    def newer_recovery(reason: R, *, later_epoch: bool = False) -> bool:
        incident = incidents.get(reason)
        if safe_at is None or not s.current_fresh_progress:
            return False
        if incident is None:
            return True
        if safe_at <= incident.latest_at:
            return False
        if later_epoch:
            return bool(
                s.acquired_at is not None
                and s.acquired_at > incident.latest_at
                and s.generation is not None
                and incident.generation is not None
                and s.generation > incident.generation
                and s.epoch_fingerprint != incident.epoch_fingerprint
            )
        return True

    def released_after(reason: R) -> bool:
        incident = incidents.get(reason)
        return bool(
            s.owner_status == OwnerStatus.RELEASED
            and s.released_at is not None
            and (
                incident is None
                or (
                    s.epoch_fingerprint == incident.epoch_fingerprint
                    and s.released_at > incident.latest_at
                )
            )
        )

    for reason, active in (
        (R.UNKNOWN_PRESENT, bool(counts and counts.unknown_order_count > 0)),
        (R.RECOVERY_UNSAFE, bool(counts and counts.unsafe)),
    ):
        if active:
            set_rule(reason, D.ACTIVE, s.completed_at)
        elif newer_recovery(reason):
            set_rule(reason, D.CLEAR, safe_at)

    if s.current_fresh_progress and s.authority_unavailable is True:
        set_rule(R.RECOVERY_AUTHORITY_UNAVAILABLE, D.ACTIVE, s.progress_at)
    elif newer_recovery(R.RECOVERY_AUTHORITY_UNAVAILABLE):
        set_rule(R.RECOVERY_AUTHORITY_UNAVAILABLE, D.CLEAR, safe_at)

    renew_failed = audit.get(EventType.LEASE_RENEW_FAILED)
    if s.owner_status == OwnerStatus.EXPIRED:
        set_rule(R.OWNERSHIP_LOST, D.ACTIVE)
    elif renew_failed is not None and not (
        s.released_at is not None and s.released_at > renew_failed.at
    ):
        set_rule(R.OWNERSHIP_LOST, D.ACTIVE, renew_failed.at, renew_failed.evidence_key)
    elif released_after(R.OWNERSHIP_LOST) or newer_recovery(R.OWNERSHIP_LOST, later_epoch=True):
        set_rule(R.OWNERSHIP_LOST, D.CLEAR, s.released_at or safe_at)
    elif R.OWNERSHIP_LOST not in incidents and s.owner_status in {
        OwnerStatus.NONE,
        OwnerStatus.CURRENT,
        OwnerStatus.RELEASED,
    }:
        set_rule(R.OWNERSHIP_LOST, D.CLEAR)

    heartbeat_incident = incidents.get(R.HEARTBEAT_STALE)
    if (
        s.owner_status not in {OwnerStatus.NONE, OwnerStatus.RELEASED}
        and s.progress_qualified
        and s.heartbeat_fresh is False
    ):
        set_rule(R.HEARTBEAT_STALE, D.ACTIVE, s.progress_at)
    elif (
        released_after(R.HEARTBEAT_STALE)
        or (
            s.current_fresh_progress
            and (
                heartbeat_incident is None
                or (
                    s.epoch_fingerprint == heartbeat_incident.epoch_fingerprint
                    and s.progress_at is not None
                    and s.progress_at > heartbeat_incident.latest_at
                )
            )
        )
        or newer_recovery(R.HEARTBEAT_STALE, later_epoch=True)
    ):
        set_rule(R.HEARTBEAT_STALE, D.CLEAR, s.released_at or s.progress_at)
    elif heartbeat_incident is None and s.owner_status in {OwnerStatus.NONE, OwnerStatus.RELEASED}:
        set_rule(R.HEARTBEAT_STALE, D.CLEAR)

    blocked = audit.get(EventType.RECOVERY_BLOCKED)
    incomplete = s.current_fresh_progress and (
        s.budget_exceeded is True
        or (
            blocked is not None
            and s.persisted_state == WorkerState.DEGRADED
            and s.progress_at is not None
            and blocked.at >= s.progress_at
            and counts is None
        )
    )
    if incomplete:
        set_rule(R.RECOVERY_INCOMPLETE, D.ACTIVE, blocked.at if blocked else s.progress_at)
    elif newer_recovery(R.RECOVERY_INCOMPLETE):
        set_rule(R.RECOVERY_INCOMPLETE, D.CLEAR, safe_at)
    failed = audit.get(EventType.FAILED)
    if (
        s.progress_qualified
        and s.owner_status != OwnerStatus.RELEASED
        and s.persisted_state == WorkerState.FAILED
    ):
        set_rule(R.WORKER_FAILED, D.ACTIVE, s.progress_at)
    elif failed is not None and (safe_at is None or safe_at <= failed.at):
        set_rule(R.WORKER_FAILED, D.ACTIVE, failed.at, failed.evidence_key)
    elif newer_recovery(R.WORKER_FAILED):
        set_rule(R.WORKER_FAILED, D.CLEAR, safe_at)
    return tuple(result[reason] for reason in R)
