"""W/P/C authority, deterministic Gauges, strict allowlists and missing-value semantics."""

import json
from datetime import timedelta
from pathlib import Path
from uuid import uuid4

import pytest
from pydantic import ValidationError

from core.observability.contracts import Availability as A
from core.observability.contracts import ObservationReason as R
from core.observability.contracts import ObservationSnapshot, ObserverEventType, canonical
from core.observability.metrics import FAMILIES, render
from core.operations.contracts import MetricObservation, RecoverySummary, WorkerState
from tests.observability_support import NOW, evidence, snapshot


def test_exact_golden_metric_bytes_and_compatibility() -> None:
    actual = render(snapshot())
    # Git may check text fixtures out as CRLF on Windows; the wire bytes must be LF.
    expected = (Path(__file__).parent / "fixtures/observability_ready.prom").read_text(
        encoding="utf-8"
    )
    assert actual == expected.encode("utf-8")
    assert actual == render(snapshot())
    assert actual.endswith(b"\n") and b"\r" not in actual
    assert len(FAMILIES) == actual.count(b"# TYPE") == actual.count(b"# HELP") == 17
    samples = [line for line in actual.decode().splitlines() if not line.startswith("#")]
    assert all(len(line.split()) == 2 for line in samples)
    assert "worker_up" in MetricObservation.model_fields
    assert b"richman_worker_up" not in actual
    assert b"00000000-0000" not in actual
    assert snapshot().scope_fingerprint.encode() not in actual
    assert all('environment="DEVELOPMENT"' in line for line in samples)
    state = [line for line in samples if line.startswith("richman_worker_state{")]
    assert len(state) == 7
    assert [line.rsplit(" ", 1)[1] for line in state] == ["0", "0", "0", "1", "0", "0", "0"]


@pytest.mark.parametrize("state", list(WorkerState))
def test_seven_state_order_one_hot(state: WorkerState) -> None:
    s = snapshot(evidence(state=state))
    lines = [
        line for line in render(s).decode().splitlines() if line.startswith("richman_worker_state{")
    ]
    assert len(lines) == 7
    for line, expected in zip(lines, WorkerState, strict=True):
        assert f'state="{expected.value}"' in line
        assert line.endswith(" 1" if expected == state else " 0")


@pytest.mark.parametrize("environment", ["PRODUCTION", "PAPER", "local", "SECRET_CANARY"])
def test_invalid_environment_never_rendered(environment: str) -> None:
    with pytest.raises(ValidationError) as error:
        render(snapshot(environment=environment))
    assert "SECRET_CANARY" not in str(error.value)


def test_frozen_forbid_utc_size_and_canary_contract() -> None:
    s = snapshot()
    with pytest.raises(ValidationError):
        s.trading_enabled = True
    data = s.model_dump(mode="json")
    data["raw_payload"] = "SECRET_CANARY_DATABASE_PASSWORD"
    with pytest.raises(ValidationError) as error:
        ObservationSnapshot.model_validate_json(json.dumps(data))
    assert "SECRET_CANARY_DATABASE_PASSWORD" not in str(error.value)
    with pytest.raises(ValidationError):
        snapshot(observed_at=NOW.replace(tzinfo=None)).to_bytes()
    with pytest.raises(ValueError, match="SIZE_LIMIT"):
        canonical(s, 1)
    assert len(s.to_bytes()) < 16 * 1024
    assert len(ObserverEventType) == 10


@pytest.mark.parametrize("unavailable", [A.UNAVAILABLE, A.STALE])
def test_unavailable_state_and_counts_are_omitted_not_zero(unavailable: A) -> None:
    s = snapshot(
        worker_availability=unavailable,
        recovery_availability=unavailable,
        counts=None,
        completed_at=None,
        current_fresh_progress=False,
    )
    data = render(s)
    for suffix in (
        "state",
        "recovery_summary_timestamp_seconds",
        "recovery_order_count",
        "recovery_event_count",
        "unknown_order_count",
        "submitting_order_count",
        "authority_error_count",
    ):
        assert f"richman_worker_{suffix}{{".encode() not in data
    assert b'richman_worker_recovery_summary_available{environment="DEVELOPMENT"} 0\n' in data
    assert b'richman_worker_unknown_order_count{environment="DEVELOPMENT"} 0\n' in render(
        snapshot()
    )


def test_completed_marker_preserved_unknown_hold_is_qualified() -> None:
    recovery = RecoverySummary(
        complete=False, order_count=1, replayed_order_count=1, event_count=3, unknown_order_count=1
    )
    s = snapshot(evidence(state=WorkerState.DEGRADED, summary=recovery))
    assert s.recovery_availability == A.AVAILABLE and s.counts.unknown_order_count == 1
    assert s.recovery_complete is False and s.ownership_valid and s.heartbeat_fresh
    assert b'richman_worker_recovery_complete{environment="DEVELOPMENT"} 0\n' in render(s)


@pytest.mark.parametrize(
    "change",
    [
        "recovering",
        "partial",
        "old_generation",
        "other_instance",
        "expired",
        "released",
        "absent",
        "stale",
        "old_checkpoint",
        "budget",
        "authority",
        "authority_error",
        "missing_membership",
    ],
)
def test_unqualified_checkpoint_never_exposes_counts(change: str) -> None:
    raw = evidence()
    p, lease = raw.progress, raw.lease
    assert p and lease
    if change == "recovering":
        raw = evidence(state=WorkerState.RECOVERING)
    elif change == "partial":
        raw = raw.model_copy(
            update={"progress": p.model_copy(update={"last_completed_check_at": None})}
        )
    elif change in {"old_generation", "other_instance"}:
        raw = raw.model_copy(
            update={
                "progress": p.model_copy(
                    update={"generation": 2}
                    if change == "old_generation"
                    else {"worker_instance": uuid4()}
                )
            }
        )
    elif change == "expired":
        raw = raw.model_copy(update={"lease": lease.model_copy(update={"expires_at": NOW})})
    elif change == "released":
        raw = raw.model_copy(update={"lease": lease.model_copy(update={"released_at": NOW})})
    elif change == "absent":
        raw = evidence(lease=None, progress=None)
    elif change == "stale":
        raw = raw.model_copy(update={"db_at": NOW + timedelta(seconds=15)})
    elif change == "old_checkpoint":
        raw = raw.model_copy(
            update={
                "progress": p.model_copy(
                    update={"last_completed_check_at": p.progress_at - timedelta(seconds=1)}
                )
            }
        )
    else:
        updates = (
            {"budget_exceeded": True}
            if change == "budget"
            else {"authority_unavailable": True}
            if change == "authority"
            else {"authority_error_count": 1}
            if change == "authority_error"
            else {"order_count": 1}
        )
        raw = raw.model_copy(
            update={
                "progress": p.model_copy(update={"recovery": p.recovery.model_copy(update=updates)})
            }
        )
    s = snapshot(raw, at=raw.db_at)
    assert s.recovery_availability != A.AVAILABLE and s.counts is None
    assert b"richman_worker_unknown_order_count{" not in render(s)


@pytest.mark.parametrize(
    "field",
    ["db_at", "progress_at", "acquired_at", "last_db_at", "released_at", "last_completed_check_at"],
)
def test_future_and_invalid_chronology_fail_qualification(field: str) -> None:
    raw = evidence()
    if field == "db_at":
        raw = raw.model_copy(update={field: NOW + timedelta(seconds=1)})
    elif field in {"progress_at", "last_completed_check_at"}:
        raw = raw.model_copy(
            update={"progress": raw.progress.model_copy(update={field: NOW + timedelta(seconds=1)})}
        )
    else:
        raw = raw.model_copy(
            update={"lease": raw.lease.model_copy(update={field: NOW + timedelta(seconds=1)})}
        )
    s = snapshot(raw)
    assert s.reason == R.CLOCK_INVALID and s.counts is None


def test_stale_heartbeat_differs_from_expired_ownership() -> None:
    raw = evidence()
    raw = raw.model_copy(update={"db_at": NOW + timedelta(seconds=15)})
    s = snapshot(raw, at=raw.db_at)
    assert s.worker_availability == A.STALE
    assert s.heartbeat_age_seconds == 16 and s.heartbeat_fresh is False
    assert s.ownership_valid is True
    assert b"richman_worker_state{" not in render(s)


def test_missed_ready_milestone_does_not_reconstruct_metrics() -> None:
    raw = evidence(
        state=WorkerState.RECOVERING,
        ready_changed_at=NOW - timedelta(seconds=3),
        ready_completed_at=NOW - timedelta(seconds=2),
    )
    s = snapshot(raw)
    assert s.ready_milestone_at == NOW - timedelta(seconds=2)
    assert s.counts is None and s.recovery_complete is False
    assert b"richman_worker_unknown_order_count{" not in render(s)
    bad = snapshot(raw.model_copy(update={"unsafe_at": NOW - timedelta(seconds=1)}))
    assert bad.ready_milestone_at is None


@pytest.mark.parametrize(
    "field,value", [("deployment_sha", "b" * 40), ("foundation_scope", "WRONG")]
)
def test_deployment_binding_rejection_separate_from_db_success(field: str, value: str) -> None:
    raw = evidence()
    s = snapshot(raw.model_copy(update={"lease": raw.lease.model_copy(update={field: value})}))
    assert s.db_success and not s.binding_checked
    assert s.reason == R.SCHEMA_OR_BINDING_INCOMPATIBLE
