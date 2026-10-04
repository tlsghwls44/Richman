"""Durable dedup, cooldown, resolution and three attempts across `once` calls."""

from __future__ import annotations

import time
from collections.abc import Callable
from datetime import datetime, timedelta
from uuid import uuid4

from core.notifications.contracts import (
    COMPONENTS,
    SEVERITIES,
    AlertEvent,
    AlertReason,
    Decision,
    DeliveryCode,
    DeliveryRequest,
    IncidentEvidence,
    NotificationAdapter,
    Transition,
    dedup_key,
)
from core.notifications.evaluation import evaluate
from core.notifications.journal import (
    PENDING_CAPACITY,
    AlertJournal,
    AttemptRecord,
    JournalSession,
    JournalState,
    Lifecycle,
    PendingEvent,
    ResolvedSummary,
)
from core.observability.contracts import (
    ObservationSnapshot,
    ObserverEvent,
    ObserverEventType,
    utc,
)
from core.observability.files import FileCode, LocalFileError

COOLDOWN_SECONDS = 60
MAX_ATTEMPTS = 3
RETRY_DELAYS = (1, 2)


class AlertEngine:
    def __init__(
        self,
        journal: AlertJournal,
        adapter: NotificationAdapter,
        *,
        emit: Callable[[ObserverEvent], None] = lambda _event: None,
        monotonic: Callable[[], float] = time.monotonic,
    ) -> None:
        self.journal, self.adapter, self.emit = journal, adapter, emit
        self.monotonic = monotonic
        self._last_mono: float | None = None
        self._last_utc: datetime | None = None
        self._deadlines: dict[tuple[str, datetime], float] = {}

    def _emit(self, event: ObserverEventType, now: datetime, uncertain: bool = False) -> None:
        self.emit(ObserverEvent(event=event, at=now, durability_uncertain=uncertain))

    def _due(self, key: str, deadline: datetime, now: datetime, mono: float) -> bool:
        identity = (key, deadline)
        if identity not in self._deadlines:
            self._deadlines[identity] = mono + max(0.0, (deadline - now).total_seconds())
        return now >= deadline and mono >= self._deadlines[identity]

    def once(
        self, snapshot: ObservationSnapshot, *, now: datetime, metrics_success: bool | None = None
    ) -> bool:
        snapshot.to_bytes()
        utc(now)
        mono = self.monotonic()
        live_invalid = (self._last_mono is not None and mono < self._last_mono) or (
            self._last_utc is not None and now < self._last_utc
        )
        self._last_mono = max(mono, self._last_mono or mono)
        self._last_utc = max(now, self._last_utc or now)
        try:
            initial = JournalState(
                environment=snapshot.environment,
                scope_fingerprint=snapshot.scope_fingerprint,
                last_clock_at=now,
            )
            with self.journal.open(initial) as session:
                state = session.state
                if live_invalid or now < state.last_clock_at or snapshot.observed_at > now:
                    self._emit(ObserverEventType.CLOCK_INVALID, now)
                    return False
                if (
                    snapshot.binding_checked
                    and snapshot.generation is not None
                    and state.generation is not None
                ):
                    if snapshot.generation < state.generation or (
                        snapshot.generation == state.generation
                        and snapshot.epoch_fingerprint != state.current_epoch
                    ):
                        raise LocalFileError(FileCode.INVALID_STATE)
                    if snapshot.generation > state.generation and (
                        snapshot.acquired_at is None
                        or state.acquired_at is None
                        or snapshot.acquired_at <= state.acquired_at
                    ):
                        raise LocalFileError(FileCode.INVALID_STATE)
                if state.last_observed_at is None or snapshot.observed_at > state.last_observed_at:
                    state = self._evaluate(state, snapshot, now, mono, metrics_success)
                state = state.model_copy(update={"last_clock_at": now})
                previous_ids = {p.event.event_id for p in session.state.pending}
                session.save(state)
                for pending in state.pending:
                    if (
                        pending.event.event_id not in previous_ids
                        and pending.event.transition == Transition.RESOLVED
                    ):
                        self._emit(ObserverEventType.ALERT_RESOLVED, now)
                self._dispatch(session, now, mono)
            # Keep only live persisted deadlines; bound long-lived in-memory state too.
            current = session.state
            live = {(str(p.event.event_id), p.due_at) for p in current.pending}
            live.update((s.reason.value, s.cooldown_until) for s in current.lifecycles if s.active)
            self._deadlines = {k: v for k, v in self._deadlines.items() if k in live}
            return True
        except LocalFileError as exc:
            self._emit(ObserverEventType.ALERT_JOURNAL_FAILED, now, exc.durability_uncertain)
            return False
        except ValueError:
            self._emit(ObserverEventType.ALERT_JOURNAL_FAILED, now)
            return False

    def _evaluate(
        self,
        state: JournalState,
        snapshot: ObservationSnapshot,
        now: datetime,
        mono: float,
        metrics_success: bool | None,
    ) -> JournalState:
        slots = {slot.reason: slot for slot in state.lifecycles}
        incidents = {
            reason: IncidentEvidence(
                latest_at=slot.latest_at,
                epoch_fingerprint=slot.epoch_fingerprint,
                generation=slot.generation,
            )
            for reason, slot in slots.items()
            if slot.active
        }
        decisions = evaluate(
            snapshot, now=now, incidents=incidents, metrics_success=metrics_success
        )
        self._emit(ObserverEventType.ALERT_EVALUATED, now)
        if any(
            d.reason == AlertReason.CLOCK_INVALID and d.decision == Decision.ACTIVE
            for d in decisions
        ):
            self._emit(ObserverEventType.CLOCK_INVALID, now)
        pending = list(state.pending)
        for decision in decisions:
            if decision.decision == Decision.UNKNOWN:
                continue
            reason = decision.reason
            slot = slots.get(reason)
            at, key = decision.evidence_at, decision.evidence_key
            assert at is not None and key is not None
            transition: Transition | None = None
            if decision.decision == Decision.ACTIVE:
                if slot is None or not slot.active:
                    # Old/replayed evidence cannot reopen a resolved lifecycle.
                    if slot is not None and (
                        at <= (slot.last_resolved_at or slot.latest_at)
                        or key == slot.last_evidence_key
                    ):
                        continue
                    slot = Lifecycle(
                        reason=reason,
                        lifecycle_id=uuid4(),
                        active=True,
                        first_at=at,
                        latest_at=at,
                        occurrence_count=1,
                        cooldown_until=now + timedelta(seconds=COOLDOWN_SECONDS),
                        last_evidence_key=key,
                        epoch_fingerprint=decision.epoch_fingerprint,
                        generation=decision.generation,
                        last_resolved_at=slot.last_resolved_at if slot else None,
                        last_resolved=slot.last_resolved if slot else None,
                    )
                    transition = Transition.OPEN
                elif key != slot.last_evidence_key and at >= slot.latest_at:
                    slot = slot.model_copy(
                        update={
                            "latest_at": at,
                            "occurrence_count": slot.occurrence_count + 1,
                            "last_evidence_key": key,
                            "epoch_fingerprint": decision.epoch_fingerprint
                            or slot.epoch_fingerprint,
                            "generation": decision.generation or slot.generation,
                        }
                    )
                    if self._due(reason.value, slot.cooldown_until, now, mono) and not any(
                        p.event.reason_code == reason for p in pending
                    ):
                        transition = Transition.REMINDER
                        slot = slot.model_copy(
                            update={"cooldown_until": now + timedelta(seconds=COOLDOWN_SECONDS)}
                        )
            elif slot is not None and slot.active and at > slot.latest_at:
                transition = Transition.RESOLVED
                slot = slot.model_copy(
                    update={
                        "active": False,
                        "last_resolved_at": at,
                        "latest_at": at,
                        "last_evidence_key": key,
                        "last_resolved": ResolvedSummary(
                            lifecycle_id=slot.lifecycle_id,
                            first_at=slot.first_at,
                            resolved_at=at,
                            occurrence_count=slot.occurrence_count,
                        ),
                    }
                )
            if slot is None:
                continue
            slots[reason] = slot
            self._due(reason.value, slot.cooldown_until, now, mono)
            if transition is not None:
                if len(pending) >= PENDING_CAPACITY:
                    raise LocalFileError(FileCode.CAPACITY_EXCEEDED)
                event = AlertEvent(
                    event_id=uuid4(),
                    severity=SEVERITIES[reason],
                    component=COMPONENTS[reason],
                    environment=snapshot.environment,
                    reason_code=reason,
                    summary=reason,
                    transition=transition,
                    first_occurrence_at=slot.first_at,
                    latest_occurrence_at=slot.latest_at,
                    occurrence_count=slot.occurrence_count,
                    resolved=not slot.active,
                    dedup_key=dedup_key(snapshot.environment, reason),
                    cooldown_until=slot.cooldown_until,
                )
                pending.append(PendingEvent(event=event, due_at=now))
        updates: dict[str, object] = {
            "last_observed_at": snapshot.observed_at,
            "lifecycles": tuple(slots[r] for r in AlertReason if r in slots),
            "pending": tuple(pending),
        }
        if (
            snapshot.binding_checked
            and snapshot.generation is not None
            and snapshot.generation != state.generation
        ):
            updates.update(
                current_epoch=snapshot.epoch_fingerprint,
                prior_epoch=state.current_epoch,
                generation=snapshot.generation,
                acquired_at=snapshot.acquired_at,
            )
        return state.model_copy(update=updates)

    def _dispatch(self, session: JournalSession, now: datetime, mono: float) -> None:
        attempted: set[object] = set()
        blocked: set[AlertReason] = set()
        # A stable list bounds this invocation; retries always require another call.
        for original in tuple(session.state.pending):
            if original.event.reason_code in blocked or original.event.event_id in attempted:
                continue
            item = next(
                (p for p in session.state.pending if p.event.event_id == original.event.event_id),
                None,
            )
            if item is None:
                continue
            if item.terminal or (len(item.attempts) >= MAX_ATTEMPTS):
                self._finish(session, item.model_copy(update={"terminal": True}))
                continue
            if not self._due(str(item.event.event_id), item.due_at, now, mono):
                blocked.add(item.event.reason_code)
                continue
            number = len(item.attempts) + 1
            delay = RETRY_DELAYS[number - 1] if number < MAX_ATTEMPTS else 0
            attempt = AttemptRecord(number=number, attempted_at=now, result=DeliveryCode.AMBIGUOUS)
            recorded = item.model_copy(
                update={
                    "attempts": (*item.attempts, attempt),
                    "due_at": now + timedelta(seconds=delay),
                }
            )
            # This durable write MUST precede the side effect, including attempt 3.
            self._replace(session, recorded)
            self._due(str(item.event.event_id), recorded.due_at, now, mono)
            self._emit(ObserverEventType.ALERT_DELIVERY_ATTEMPTED, now)
            attempted.add(item.event.event_id)
            try:
                result = self.adapter.deliver(
                    DeliveryRequest(
                        event=item.event, attempt=number, due_at=item.due_at, attempted_at=now
                    )
                )
                code = result.code
                if not isinstance(code, DeliveryCode):
                    code = DeliveryCode.REJECTED
            except Exception:
                code = DeliveryCode.RETRYABLE_FAILURE
            completed = recorded.model_copy(
                update={
                    "attempts": (
                        *recorded.attempts[:-1],
                        attempt.model_copy(update={"result": code}),
                    ),
                    "terminal": code == DeliveryCode.DELIVERED or number == MAX_ATTEMPTS,
                }
            )
            self._emit(
                ObserverEventType.ALERT_DELIVERY_SUCCEEDED
                if code == DeliveryCode.DELIVERED
                else ObserverEventType.ALERT_DELIVERY_FAILED,
                now,
            )
            if completed.terminal:
                self._finish(session, completed)
            else:
                self._replace(session, completed)
                blocked.add(item.event.reason_code)

    @staticmethod
    def _replace(session: JournalSession, item: PendingEvent) -> None:
        session.save(
            session.state.model_copy(
                update={
                    "pending": tuple(
                        item if p.event.event_id == item.event.event_id else p
                        for p in session.state.pending
                    )
                }
            )
        )

    @staticmethod
    def _finish(session: JournalSession, item: PendingEvent) -> None:
        results = {p.event.reason_code: p for p in session.state.last_delivery}
        results[item.event.reason_code] = item
        session.save(
            session.state.model_copy(
                update={
                    "pending": tuple(
                        p for p in session.state.pending if p.event.event_id != item.event.event_id
                    ),
                    "last_delivery": tuple(results[r] for r in AlertReason if r in results),
                }
            )
        )
