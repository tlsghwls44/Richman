"""Every rule, conservative clearance, exact severity map and bounded public bodies."""

from datetime import timedelta
from uuid import uuid4

import pytest
from pydantic import ValidationError

from core.notifications.contracts import (
    COMPONENTS,
    SEVERITIES,
    AlertEvent,
    IncidentEvidence,
    Severity,
    Transition,
    dedup_key,
)
from core.notifications.contracts import (
    AlertReason as R,
)
from core.notifications.contracts import (
    Decision as D,
)
from core.notifications.evaluation import evaluate
from core.observability.contracts import (
    AuditFact,
    ObservationReason,
    ObservationSnapshot,
    fingerprint,
)
from core.observability.metrics import render
from core.operations.contracts import EventType, RecoverySummary, WorkerState
from tests.observability_support import NOW, SCOPE, evidence, snapshot


def blank(**changes):
    return ObservationSnapshot(
        environment="DEVELOPMENT", observed_at=NOW, scope_fingerprint=SCOPE, **changes
    )


def unknown(at=NOW):
    return snapshot(
        evidence(
            at=at,
            state=WorkerState.DEGRADED,
            summary=RecoverySummary(
                order_count=1, replayed_order_count=1, event_count=3, unknown_order_count=1
            ),
        ),
        at=at,
    )


def fact(event, *, at=NOW, owner=True):
    return AuditFact(
        event=event,
        at=at,
        current_owner=owner,
        evidence_key=fingerprint(event.value, at.isoformat()),
    )


def decisions(s, **kwargs):
    return {d.reason: d for d in evaluate(s, now=kwargs.pop("now", NOW), **kwargs)}


def active_case(reason):
    if reason == R.UNKNOWN_PRESENT:
        return unknown(), {}
    if reason == R.RECOVERY_UNSAFE:
        return snapshot(
            evidence(
                state=WorkerState.DEGRADED,
                summary=RecoverySummary(
                    order_count=1, replayed_order_count=1, event_count=1, submitting_order_count=1
                ),
            )
        ), {}
    if reason in {R.RECOVERY_AUTHORITY_UNAVAILABLE, R.RECOVERY_INCOMPLETE}:
        summary = (
            RecoverySummary(authority_unavailable=True)
            if reason == R.RECOVERY_AUTHORITY_UNAVAILABLE
            else RecoverySummary(budget_exceeded=True)
        )
        return snapshot(evidence(state=WorkerState.DEGRADED, summary=summary)), {}
    if reason == R.LEASE_CONFLICT:
        return snapshot(evidence(audit=(fact(EventType.LEASE_CONFLICT, owner=False),))), {}
    if reason == R.OWNERSHIP_LOST:
        raw = evidence()
        return snapshot(
            raw.model_copy(update={"lease": raw.lease.model_copy(update={"expires_at": NOW})})
        ), {}
    if reason == R.HEARTBEAT_STALE:
        raw = evidence()
        at = NOW + timedelta(seconds=15)
        return snapshot(raw.model_copy(update={"db_at": at}), at=at), {"now": at}
    if reason == R.DB_UNAVAILABLE:
        return blank(
            db_attempted=True,
            db_success=False,
            db_duration_seconds=3.0,
            reason=ObservationReason.DB_TIMEOUT,
        ), {}
    if reason == R.WORKER_FAILED:
        return snapshot(evidence(state=WorkerState.FAILED)), {}
    if reason == R.SCHEMA_OR_BINDING_INCOMPATIBLE:
        return blank(
            db_attempted=True,
            db_success=True,
            reason=ObservationReason.SCHEMA_OR_BINDING_INCOMPATIBLE,
        ), {}
    if reason == R.RELEASE_IDENTITY_INVALID:
        return blank(
            reason=ObservationReason.RELEASE_IDENTITY_INVALID, release_identity_valid=False
        ), {}
    if reason == R.METRICS_EXPORT_FAILED:
        return snapshot(), {"metrics_success": False}
    if reason == R.OBSERVATION_STALE:
        return snapshot(), {"now": NOW + timedelta(seconds=30)}
    return blank(reason=ObservationReason.CLOCK_INVALID), {}


@pytest.mark.parametrize("reason", list(R))
def test_all_fourteen_rules_active_and_clear(reason):
    s, options = active_case(reason)
    assert decisions(s, **options)[reason].decision == D.ACTIVE
    assert decisions(snapshot(), metrics_success=True)[reason].decision == D.CLEAR


@pytest.mark.parametrize("reason", list(R)[:12])
def test_missing_evidence_unknown_not_clear(reason):
    assert decisions(blank())[reason].decision == D.UNKNOWN


def test_exact_reason_severity_contract_and_safe_event_shape():
    assert len(R) == 14
    assert {r for r, s in SEVERITIES.items() if s == Severity.CRITICAL} == {
        R.UNKNOWN_PRESENT,
        R.RECOVERY_UNSAFE,
        R.RECOVERY_AUTHORITY_UNAVAILABLE,
        R.LEASE_CONFLICT,
        R.OWNERSHIP_LOST,
    }
    assert {r for r, s in SEVERITIES.items() if s == Severity.WARNING} == {
        R.OBSERVATION_STALE,
        R.CLOCK_INVALID,
    }
    event = AlertEvent(
        event_id=uuid4(),
        severity=Severity.CRITICAL,
        component=COMPONENTS[R.UNKNOWN_PRESENT],
        environment="DEVELOPMENT",
        reason_code=R.UNKNOWN_PRESENT,
        summary=R.UNKNOWN_PRESENT,
        transition=Transition.OPEN,
        first_occurrence_at=NOW,
        latest_occurrence_at=NOW,
        occurrence_count=1,
        resolved=False,
        dedup_key=dedup_key("DEVELOPMENT", R.UNKNOWN_PRESENT),
        cooldown_until=NOW + timedelta(seconds=60),
    )
    assert len(event.to_bytes()) < 4096
    assert (
        event.dedup_key
        == "richman-worker|DEVELOPMENT|DISABLED_SYNTHETIC_FOUNDATION|UNKNOWN_PRESENT"
    )
    assert SCOPE.encode() not in event.to_bytes()
    with pytest.raises(ValidationError):
        event.model_copy(update={"severity": Severity.ERROR}).to_bytes()
    with pytest.raises(ValidationError) as error:
        event.model_copy(update={"summary": "SECRET_CANARY_RAW_EXCEPTION"}).to_bytes()
    assert "SECRET_CANARY_RAW_EXCEPTION" not in str(error.value)


@pytest.mark.parametrize(
    "case", ["recovering", "no_lease", "released", "old_safe", "stale", "missing"]
)
def test_unknown_never_clears_without_new_safe_authority(case):
    incident = IncidentEvidence(
        latest_at=NOW, epoch_fingerprint=unknown().epoch_fingerprint, generation=1
    )
    raw = evidence()
    if case == "recovering":
        raw = evidence(state=WorkerState.RECOVERING)
    elif case == "no_lease":
        raw = evidence(lease=None, progress=None)
    elif case == "released":
        raw = raw.model_copy(update={"lease": raw.lease.model_copy(update={"released_at": NOW})})
    s = blank() if case == "missing" else snapshot(raw)
    now = NOW + timedelta(seconds=30) if case == "stale" else NOW
    assert (
        decisions(s, now=now, incidents={R.UNKNOWN_PRESENT: incident})[R.UNKNOWN_PRESENT].decision
        == D.UNKNOWN
    )


def test_new_ready_milestone_can_clear_unknown_without_count_metrics():
    at = NOW + timedelta(seconds=5)
    raw = evidence(
        at=at,
        state=WorkerState.RECOVERING,
        ready_changed_at=NOW + timedelta(seconds=1),
        ready_completed_at=NOW + timedelta(seconds=2),
    )
    s = snapshot(raw, at=at)
    incident = IncidentEvidence(latest_at=NOW, epoch_fingerprint=s.epoch_fingerprint, generation=1)
    result = decisions(s, now=at, incidents={R.UNKNOWN_PRESENT: incident})
    assert result[R.UNKNOWN_PRESENT].decision == D.CLEAR
    assert b"richman_worker_unknown_order_count{" not in render(s)
    bad = snapshot(raw.model_copy(update={"unsafe_at": NOW + timedelta(seconds=3)}), at=at)
    assert (
        decisions(bad, now=at, incidents={R.UNKNOWN_PRESENT: incident})[R.UNKNOWN_PRESENT].decision
        == D.UNKNOWN
    )


def test_recovery_unsafe_does_not_substitute_unknown_and_failed_does_not_invent_count():
    assert decisions(unknown())[R.RECOVERY_UNSAFE].decision == D.UNKNOWN
    s = snapshot(evidence(state=WorkerState.FAILED))
    assert decisions(s)[R.WORKER_FAILED].decision == D.ACTIVE
    assert s.counts is None and b"richman_worker_authority_error_count{" not in render(s)


def test_lease_absence_clean_release_and_generation_change_are_not_incidents():
    empty = snapshot(evidence(lease=None, progress=None))
    assert all(
        decisions(empty)[r].decision != D.ACTIVE
        for r in (R.LEASE_CONFLICT, R.OWNERSHIP_LOST, R.HEARTBEAT_STALE)
    )
    raw = evidence()
    raw = raw.model_copy(
        update={
            "lease": raw.lease.model_copy(update={"generation": 2}),
            "progress": raw.progress.model_copy(update={"generation": 2}),
        }
    )
    assert decisions(snapshot(raw))[R.OWNERSHIP_LOST].decision == D.CLEAR
    raw = raw.model_copy(update={"lease": raw.lease.model_copy(update={"released_at": NOW})})
    assert decisions(snapshot(raw))[R.OWNERSHIP_LOST].decision == D.CLEAR


def test_conflict_recent_window_and_contender_epoch_separation():
    for seconds, expected in ((299, D.ACTIVE), (300, D.ACTIVE), (301, D.CLEAR)):
        s = snapshot(
            evidence(
                audit=(
                    fact(
                        EventType.LEASE_CONFLICT, at=NOW - timedelta(seconds=seconds), owner=False
                    ),
                )
            )
        )
        result = decisions(s)
        assert result[R.LEASE_CONFLICT].decision == expected
        assert result[R.OWNERSHIP_LOST].decision != D.ACTIVE


def test_stale_heartbeat_does_not_imply_ownership_lost_and_clear_needs_owner():
    stale, kwargs = active_case(R.HEARTBEAT_STALE)
    result = decisions(stale, **kwargs)
    assert result[R.OWNERSHIP_LOST].decision == D.CLEAR
    incident = IncidentEvidence(
        latest_at=NOW, epoch_fingerprint=fingerprint("other-owner"), generation=1
    )
    assert (
        decisions(snapshot(), incidents={R.HEARTBEAT_STALE: incident})[R.HEARTBEAT_STALE].decision
        == D.UNKNOWN
    )


def test_renew_failed_requires_current_owner_evidence_and_explicit_clear():
    raw = evidence(audit=(fact(EventType.LEASE_RENEW_FAILED),))
    assert decisions(snapshot(raw))[R.OWNERSHIP_LOST].decision == D.ACTIVE
    raw = evidence(audit=(fact(EventType.LEASE_RENEW_FAILED, owner=False),))
    assert decisions(snapshot(raw))[R.OWNERSHIP_LOST].decision == D.CLEAR
    current = snapshot()
    incident = IncidentEvidence(
        latest_at=NOW - timedelta(seconds=5),
        epoch_fingerprint=current.epoch_fingerprint,
        generation=1,
    )
    assert (
        decisions(current, incidents={R.OWNERSHIP_LOST: incident})[R.OWNERSHIP_LOST].decision
        == D.UNKNOWN
    )


def test_broker_inactive_has_no_rule_and_clock_invalid_prevents_clear():
    assert all("BROKER" not in r.value and "KIS" not in r.value for r in R)
    result = decisions(snapshot(), clock_invalid=True, metrics_success=True)
    assert result[R.CLOCK_INVALID].decision == D.ACTIVE
    assert result[R.UNKNOWN_PRESENT].decision == D.UNKNOWN


def test_later_unsafe_audit_prevents_old_ready_checkpoint_clear():
    s = snapshot(evidence(unsafe_at=NOW))
    incident = IncidentEvidence(
        latest_at=NOW - timedelta(seconds=2), epoch_fingerprint=s.epoch_fingerprint, generation=1
    )
    assert (
        decisions(s, incidents={R.UNKNOWN_PRESENT: incident})[R.UNKNOWN_PRESENT].decision
        == D.UNKNOWN
    )


def test_no_database_clock_evidence_does_not_clear_clock_incident():
    assert decisions(blank())[R.CLOCK_INVALID].decision == D.UNKNOWN


def test_persisted_failed_remains_authority_when_heartbeat_stale():
    raw = evidence(state=WorkerState.FAILED)
    at = NOW + timedelta(seconds=16)
    s = snapshot(raw.model_copy(update={"db_at": at}), at=at)
    assert not s.heartbeat_fresh and s.counts is None
    assert decisions(s, now=at)[R.WORKER_FAILED].decision == D.ACTIVE
