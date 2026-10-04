"""Fake-clock lifecycle, crash-window and restart tests; no retry sleeps."""

import json
from datetime import timedelta
from pathlib import Path
from uuid import uuid4

import pytest

from core.notifications.adapters import InMemoryNotificationAdapter, LocalFileNotificationAdapter
from core.notifications.contracts import AlertReason as R
from core.notifications.contracts import DeliveryCode, Transition
from core.notifications.engine import AlertEngine
from core.notifications.journal import AlertJournal, JournalState
from core.observability.contracts import ObserverEventType, fingerprint
from core.observability.files import SecureDirectory
from core.operations.contracts import EventType, WorkerState
from services.observability.cli import publish_once
from tests.observability_support import Clock, evidence, snapshot
from tests.test_observability_alerts import fact, unknown


def read_state(path: Path) -> JournalState:
    return JournalState.model_validate_json((path / "alerts.json").read_bytes())


def make_engine(tmp_path, *, failures=0):
    clock = Clock()
    adapter = InMemoryNotificationAdapter(failures)
    events = []
    engine = AlertEngine(
        AlertJournal(tmp_path / "state"), adapter, emit=events.append, monotonic=clock.monotonic
    )
    return engine, adapter, clock, events


def test_open_cooldown_aggregation_reminder_resolution_and_recurrence(tmp_path):
    engine, adapter, clock, events = make_engine(tmp_path)
    first = unknown()
    assert engine.once(first, now=clock.now)
    assert len(adapter.requests) == 1
    assert adapter.requests[0].event.transition == Transition.OPEN
    assert engine.once(first, now=clock.now)  # exact snapshot replay
    assert len(adapter.requests) == 1
    clock.advance(5)
    assert engine.once(unknown(clock.now), now=clock.now)
    state = read_state(tmp_path / "state")
    assert state.lifecycles[0].occurrence_count == 2
    assert len(adapter.requests) == 1
    clock.advance(55)
    assert engine.once(unknown(clock.now), now=clock.now)
    assert [r.event.transition for r in adapter.requests] == [Transition.OPEN, Transition.REMINDER]
    assert adapter.requests[-1].event.occurrence_count == 3
    clock.advance(1)
    clear = snapshot(at=clock.now)
    assert engine.once(clear, now=clock.now)
    assert adapter.requests[-1].event.transition == Transition.RESOLVED
    assert engine.once(clear, now=clock.now)
    assert len(adapter.requests) == 3
    clock.advance(1)
    assert engine.once(unknown(clock.now), now=clock.now)
    assert adapter.requests[-1].event.transition == Transition.OPEN
    assert adapter.requests[-1].event.occurrence_count == 1
    assert len({r.event.event_id for r in adapter.requests}) == 4
    assert sum(e.event == ObserverEventType.ALERT_RESOLVED for e in events) == 1


@pytest.mark.parametrize("failures,expected_attempts", [(0, 1), (1, 2), (2, 3), (3, 3), (100, 3)])
def test_retry_due_one_two_seconds_three_attempts_no_fourth(tmp_path, failures, expected_attempts):
    engine, adapter, clock, _ = make_engine(tmp_path, failures=failures)
    s = unknown()
    assert engine.once(s, now=clock.now)
    body = adapter.requests[0].event.to_bytes()
    assert engine.once(s, now=clock.now)
    assert len(adapter.requests) == 1
    clock.advance(0.999)
    assert engine.once(s, now=clock.now)
    assert len(adapter.requests) == 1
    clock.advance(0.001)
    assert engine.once(s, now=clock.now)
    assert len(adapter.requests) == min(expected_attempts, 2)
    clock.advance(1.999)
    assert engine.once(s, now=clock.now)
    assert len(adapter.requests) == min(expected_attempts, 2)
    clock.advance(0.001)
    assert engine.once(s, now=clock.now)
    assert len(adapter.requests) == expected_attempts
    clock.advance(1)
    assert engine.once(s, now=clock.now)
    assert len(adapter.requests) == expected_attempts
    assert all(r.event.to_bytes() == body for r in adapter.requests)
    assert [r.attempt for r in adapter.requests] == list(range(1, expected_attempts + 1))
    state = read_state(tmp_path / "state")
    assert state.pending == ()
    assert len(state.last_delivery[0].attempts) == expected_attempts


def test_restart_preserves_pending_attempts_active_cooldown_and_resolution(tmp_path):
    engine, adapter, clock, _ = make_engine(tmp_path, failures=1)
    assert engine.once(unknown(), now=clock.now)
    first_id = adapter.requests[0].event.event_id
    restarted = AlertEngine(AlertJournal(tmp_path / "state"), adapter, monotonic=clock.monotonic)
    clock.advance(1)
    assert restarted.once(unknown(), now=clock.now)
    assert adapter.requests[-1].attempt == 2
    assert adapter.requests[-1].event.event_id == first_id
    clock.advance(5)
    assert restarted.once(unknown(clock.now), now=clock.now)
    assert len(adapter.requests) == 2
    clock.advance(1)
    assert restarted.once(snapshot(at=clock.now), now=clock.now)
    assert adapter.requests[-1].event.transition == Transition.RESOLVED
    state = read_state(tmp_path / "state")
    assert not state.lifecycles[0].active and state.lifecycles[0].last_resolved_at is not None


def test_unknown_decision_never_resolves_and_audit_replay_does_not_increment(tmp_path):
    engine, adapter, clock, _ = make_engine(tmp_path)
    assert engine.once(unknown(), now=clock.now)
    clock.advance(1)
    assert engine.once(
        snapshot(evidence(at=clock.now, state=WorkerState.RECOVERING), at=clock.now), now=clock.now
    )
    assert len(adapter.requests) == 1 and read_state(tmp_path / "state").lifecycles[0].active
    conflict = fact(EventType.LEASE_CONFLICT, owner=False)
    for seconds in (1, 1):
        clock.advance(seconds)
        assert engine.once(
            snapshot(evidence(at=clock.now, audit=(conflict,)), at=clock.now), now=clock.now
        )
    state = read_state(tmp_path / "state")
    slot = next(s for s in state.lifecycles if s.reason == R.LEASE_CONFLICT)
    assert slot.occurrence_count == 1


@pytest.mark.parametrize("bad", ["corrupt", "schema", "scope", "extra", "capacity"])
def test_invalid_journal_fails_closed_without_reset_and_metrics_continue(tmp_path, bad):
    engine, adapter, clock, events = make_engine(tmp_path)
    assert engine.once(unknown(), now=clock.now)
    path = tmp_path / "state/alerts.json"
    value = json.loads(path.read_bytes())
    if bad == "schema":
        value["schema_version"] = 2
    elif bad == "scope":
        value["scope_fingerprint"] = fingerprint("wrong")
    elif bad == "extra":
        value["raw_exception"] = "SECRET_CANARY"
    elif bad == "capacity":
        value["lifecycles"] *= 17
    raw = b"{SECRET_CANARY" if bad == "corrupt" else json.dumps(value).encode()
    path.write_bytes(raw)
    clock.advance(1)
    code = publish_once(
        unknown(clock.now),
        metrics_directory=tmp_path / "metrics",
        alert_engine=engine,
        now=clock.now,
        emit=events.append,
    )
    assert code == 3
    assert (tmp_path / "metrics/richman.prom").is_file()
    assert path.read_bytes() == raw and len(adapter.requests) == 1
    assert events[-1].event == ObserverEventType.ALERT_JOURNAL_FAILED
    assert "SECRET_CANARY" not in "".join(e.model_dump_json() for e in events)


def test_lock_conflict_no_second_writer(tmp_path):
    engine, adapter, clock, events = make_engine(tmp_path)
    with SecureDirectory(tmp_path / "state", 0o700) as directory, directory.lock():
        assert not engine.once(unknown(), now=clock.now)
    assert not adapter.requests
    assert events[-1].event == ObserverEventType.ALERT_JOURNAL_FAILED
    assert engine.once(unknown(), now=clock.now)


def test_pre_dispatch_journal_write_and_ambiguous_crash_consumes_attempt(tmp_path):
    clock = Clock()
    delivered = []

    class CrashAdapter:
        def deliver(self, request):
            state = read_state(tmp_path / "state")
            assert state.pending[0].attempts[-1].result == DeliveryCode.AMBIGUOUS
            assert state.pending[0].attempts[-1].number == request.attempt
            delivered.append(request)
            raise KeyboardInterrupt  # process termination, deliberately not an adapter exception

    engine = AlertEngine(
        AlertJournal(tmp_path / "state"), CrashAdapter(), monotonic=clock.monotonic
    )
    with pytest.raises(KeyboardInterrupt):
        engine.once(unknown(), now=clock.now)
    adapter = InMemoryNotificationAdapter()
    restarted = AlertEngine(AlertJournal(tmp_path / "state"), adapter, monotonic=clock.monotonic)
    assert restarted.once(unknown(), now=clock.now)
    assert adapter.requests == []
    clock.advance(1)
    assert restarted.once(unknown(), now=clock.now)
    assert adapter.requests[0].attempt == 2
    assert adapter.requests[0].event == delivered[0].event


def test_three_ambiguous_dispatches_never_get_fourth(tmp_path):
    clock = Clock()

    class Crash:
        def deliver(self, _request):
            raise KeyboardInterrupt

    for delay in (0, 1, 2):
        clock.advance(delay)
        engine = AlertEngine(AlertJournal(tmp_path / "state"), Crash(), monotonic=clock.monotonic)
        with pytest.raises(KeyboardInterrupt):
            engine.once(unknown(), now=clock.now)
    adapter = InMemoryNotificationAdapter()
    restarted = AlertEngine(AlertJournal(tmp_path / "state"), adapter, monotonic=clock.monotonic)
    clock.advance(1)
    assert restarted.once(unknown(), now=clock.now)
    assert not adapter.requests and not read_state(tmp_path / "state").pending
    assert len(read_state(tmp_path / "state").last_delivery[0].attempts) == 3


@pytest.mark.parametrize("kind", ["utc", "monotonic", "restart_utc"])
def test_clock_rollback_blocks_early_retry_and_clear(tmp_path, kind):
    engine, adapter, clock, events = make_engine(tmp_path, failures=3)
    assert engine.once(unknown(), now=clock.now)
    before = (tmp_path / "state/alerts.json").read_bytes()
    if kind == "monotonic":
        clock.mono -= 1
        clock.now += timedelta(seconds=1)
    else:
        clock.now -= timedelta(seconds=1)
    if kind == "restart_utc":
        engine = AlertEngine(
            AlertJournal(tmp_path / "state"), adapter, emit=events.append, monotonic=clock.monotonic
        )
    assert not engine.once(snapshot(at=clock.now), now=clock.now)
    assert len(adapter.requests) == 1 and (tmp_path / "state/alerts.json").read_bytes() == before
    assert events[-1].event == ObserverEventType.CLOCK_INVALID


def test_live_utc_forward_jump_does_not_make_retry_early(tmp_path):
    engine, adapter, clock, _ = make_engine(tmp_path, failures=1)
    assert engine.once(unknown(), now=clock.now)
    clock.now += timedelta(seconds=10)
    assert engine.once(unknown(), now=clock.now)
    assert len(adapter.requests) == 1
    clock.mono += 1
    assert engine.once(unknown(), now=clock.now)
    assert len(adapter.requests) == 2


def test_epoch_fence_rejects_old_generation_and_same_generation_other_owner(tmp_path):
    engine, adapter, clock, _ = make_engine(tmp_path)
    s = unknown().model_copy(update={"generation": 2, "epoch_fingerprint": fingerprint("current")})
    assert engine.once(s, now=clock.now)
    clock.advance(1)
    before = (tmp_path / "state/alerts.json").read_bytes()
    assert not engine.once(unknown(clock.now), now=clock.now)
    assert not engine.once(unknown(clock.now).model_copy(update={"generation": 2}), now=clock.now)
    assert len(adapter.requests) == 1 and (tmp_path / "state/alerts.json").read_bytes() == before


def test_local_file_idempotency_conflicting_bytes_and_record_limit(tmp_path):
    engine, memory, clock, _ = make_engine(tmp_path)
    assert engine.once(unknown(), now=clock.now)
    request = memory.requests[0]
    adapter = LocalFileNotificationAdapter(tmp_path / "sink")
    assert adapter.deliver(request).code == DeliveryCode.DELIVERED
    path = tmp_path / "sink/notifications.json"
    original = path.read_bytes()
    assert adapter.deliver(request).code == DeliveryCode.DELIVERED
    assert path.read_bytes() == original
    conflict = request.model_copy(
        update={"event": request.event.model_copy(update={"occurrence_count": 2})}
    )
    assert adapter.deliver(conflict).code == DeliveryCode.REJECTED
    for _ in range(63):
        unique = request.model_copy(
            update={"event": request.event.model_copy(update={"event_id": uuid4()})}
        )
        assert adapter.deliver(unique).code == DeliveryCode.DELIVERED
    full = path.read_bytes()
    extra = request.model_copy(
        update={"event": request.event.model_copy(update={"event_id": uuid4()})}
    )
    assert adapter.deliver(extra).code == DeliveryCode.REJECTED
    assert path.read_bytes() == full and len(json.loads(full)["events"]) == 64
    path.write_bytes(b"X" * (256 * 1024 + 1))
    assert adapter.deliver(request).code == DeliveryCode.REJECTED


def test_same_key_open_retry_then_resolved_order_and_no_recursive_delivery_alert(tmp_path):
    engine, adapter, clock, events = make_engine(tmp_path, failures=2)
    assert engine.once(unknown(), now=clock.now)
    clock.advance(1)
    assert engine.once(snapshot(at=clock.now), now=clock.now)
    assert all(r.event.transition == Transition.OPEN for r in adapter.requests)
    clock.advance(2)
    assert engine.once(snapshot(at=clock.now), now=clock.now)
    assert [r.event.transition for r in adapter.requests] == [Transition.OPEN] * 3 + [
        Transition.RESOLVED
    ]
    assert all(r.event.reason_code == R.UNKNOWN_PRESENT for r in adapter.requests)


def test_pending_capacity_overflow_rejects_without_eviction_or_dispatch(tmp_path):
    from core.notifications.journal import JOURNAL_MAX_BYTES, PendingEvent
    from core.observability.contracts import canonical

    engine, adapter, clock, events = make_engine(tmp_path)
    assert engine.once(unknown(), now=clock.now)
    state = read_state(tmp_path / "state")
    body = adapter.requests[0].event
    full = state.model_copy(
        update={
            "pending": tuple(
                PendingEvent(
                    event=body.model_copy(update={"event_id": uuid4()}),
                    due_at=clock.now + timedelta(seconds=100),
                )
                for _ in range(32)
            )
        }
    )
    path = tmp_path / "state/alerts.json"
    path.write_bytes(canonical(full, JOURNAL_MAX_BYTES))
    before = path.read_bytes()
    clock.advance(1)
    assert not engine.once(unknown(clock.now), now=clock.now, metrics_success=False)
    assert path.read_bytes() == before and len(adapter.requests) == 1
    assert events[-1].event == ObserverEventType.ALERT_JOURNAL_FAILED


def test_journal_pre_dispatch_write_failure_never_calls_adapter(tmp_path, monkeypatch):
    from core.observability.files import FileCode, LocalFileError

    engine, adapter, clock, events = make_engine(tmp_path)
    original = SecureDirectory.publish
    writes = 0

    def fail_attempt(self, name, *args):
        nonlocal writes
        if name == "alerts.json":
            writes += 1
            if writes == 2:
                raise LocalFileError(FileCode.WRITE_FAILED)
        return original(self, name, *args)

    monkeypatch.setattr(SecureDirectory, "publish", fail_attempt)
    assert not engine.once(unknown(), now=clock.now)
    assert adapter.requests == []
    state = read_state(tmp_path / "state")
    assert len(state.pending) == 1 and state.pending[0].attempts == ()
    assert events[-1].event == ObserverEventType.ALERT_JOURNAL_FAILED


def test_journal_post_dispatch_write_failure_retains_consumed_ambiguous_attempt(
    tmp_path, monkeypatch
):
    from core.observability.files import FileCode, LocalFileError

    engine, adapter, clock, events = make_engine(tmp_path)
    original = SecureDirectory.publish
    writes = 0

    def fail_result(self, name, *args):
        nonlocal writes
        if name == "alerts.json":
            writes += 1
            if writes == 3:
                raise LocalFileError(FileCode.WRITE_FAILED)
        return original(self, name, *args)

    monkeypatch.setattr(SecureDirectory, "publish", fail_result)
    assert not engine.once(unknown(), now=clock.now)
    assert len(adapter.requests) == 1
    state = read_state(tmp_path / "state")
    assert state.pending[0].attempts[-1].result == DeliveryCode.AMBIGUOUS


def test_resolved_summary_survives_recurrence(tmp_path):
    engine, adapter, clock, _ = make_engine(tmp_path)
    assert engine.once(unknown(), now=clock.now)
    first = read_state(tmp_path / "state").lifecycles[0]
    clock.advance(1)
    assert engine.once(snapshot(at=clock.now), now=clock.now)
    clock.advance(1)
    assert engine.once(unknown(clock.now), now=clock.now)
    slot = read_state(tmp_path / "state").lifecycles[0]
    assert slot.active and slot.lifecycle_id != first.lifecycle_id
    assert slot.last_resolved.lifecycle_id == first.lifecycle_id
    assert slot.last_resolved.occurrence_count == 1


def test_restart_cooldown_uses_persisted_deadline(tmp_path):
    engine, adapter, clock, _ = make_engine(tmp_path)
    assert engine.once(unknown(), now=clock.now)
    clock.advance(59)
    restarted = AlertEngine(AlertJournal(tmp_path / "state"), adapter, monotonic=clock.monotonic)
    assert restarted.once(unknown(clock.now), now=clock.now)
    assert len(adapter.requests) == 1
    clock.advance(1)
    assert restarted.once(unknown(clock.now), now=clock.now)
    assert adapter.requests[-1].event.transition == Transition.REMINDER
