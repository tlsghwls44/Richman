"""Independent progress-driven Worker; there is no Broker execution dependency."""

import math
import time
from collections.abc import Callable
from threading import Event
from typing import Protocol
from uuid import UUID, uuid4

from core.operations.config import WorkerSettings
from core.operations.contracts import EventType, RecoverySummary, WorkerState
from core.operations.logging import WorkerLogger
from core.operations.store import Ownership, SchemaMismatch


class Store(Protocol):
    def validate(self) -> str: ...
    def acquire(self, instance: UUID) -> Ownership | None: ...
    def renew(self, owner: Ownership, state: WorkerState, recovery: RecoverySummary) -> bool: ...
    def release(self, owner: Ownership) -> bool: ...
    def mark_non_ready(self, owner: Ownership, state: WorkerState) -> None: ...
    def audit(
        self, instance: UUID, generation: int | None, state: WorkerState, event: EventType
    ) -> None: ...


class Inspector(Protocol):
    def inspect(self) -> RecoverySummary: ...


class Worker:
    def __init__(
        self,
        settings: WorkerSettings,
        store: Store,
        inspector: Inspector,
        *,
        monotonic: Callable[[], float] = time.monotonic,
        stop: Event | None = None,
        logger: WorkerLogger | None = None,
    ) -> None:
        settings.require_runtime()
        self.settings, self.store, self.inspector = settings, store, inspector
        self.monotonic = monotonic
        self.stop = stop if stop is not None else Event()
        self.logger = logger if logger is not None else WorkerLogger(settings.identity())
        self.instance = uuid4()
        self.owner: Ownership | None = None
        self.state = WorkerState.DISABLED
        self.recovery = RecoverySummary()
        self._last_clock: float | None = None
        self._started = False
        self._ownership_lost = False

    def _emit(self, event: EventType) -> None:
        generation = self.owner.generation if self.owner else None
        self.logger.emit(event, self.state, self.instance, generation)
        self.store.audit(self.instance, generation, self.state, event)

    def _state(self, state: WorkerState) -> None:
        if state != self.state:
            self.state = state
            if self.owner is not None and state in {
                WorkerState.DEGRADED,
                WorkerState.FAILED,
                WorkerState.STOPPING,
            }:
                self.store.mark_non_ready(self.owner, state)
            self._emit(EventType.STATE_CHANGED)

    def _clock(self) -> float:
        now = self.monotonic()
        if not math.isfinite(now) or (self._last_clock is not None and now < self._last_clock):
            raise TimeoutError("Monotonic clock anomaly")
        self._last_clock = now
        return now

    def step(self) -> None:
        """One bounded checkpoint, suitable for finite deterministic tests."""
        if self.stop.is_set() or self.state in {WorkerState.FAILED, WorkerState.STOPPING}:
            return
        try:
            now = self._clock()
            # Validate schema before trying to persist lifecycle evidence: an
            # older schema may not contain the operations audit table at all.
            self.store.validate()
            if not self._started:
                self._state(WorkerState.STARTING)
                self._emit(EventType.START_REQUESTED)
                self._emit(EventType.CONFIG_VALIDATED)
                self._started = True
            if self._ownership_lost:
                self._state(WorkerState.DEGRADED)
                return
            if self.owner is None:
                self.owner = self.store.acquire(self.instance)
                if self.owner is None:
                    self._state(WorkerState.DEGRADED)
                    self._emit(EventType.LEASE_CONFLICT)
                    return
                self._emit(EventType.LEASE_ACQUIRED)
            # READY is removed before every inspection and before any possible
            # reconnect. Renewal does not restore READY without fresh recovery.
            self._state(WorkerState.RECOVERING)
            self.recovery = RecoverySummary()
            if not self.store.renew(self.owner, self.state, self.recovery):
                self._lost()
                return
            self._emit(EventType.RECOVERY_STARTED)
            self.recovery = self.inspector.inspect()
            end = self._clock()
            if end - now >= self.settings.heartbeat_stale_threshold:
                self._state(WorkerState.DEGRADED)
                self._emit(EventType.HEARTBEAT_STALE)
                self._ownership_lost = True
                return
            if self.recovery.authority_error_count:
                # Audit availability must never turn a hard authority failure
                # into a recoverable classification.
                self.state = WorkerState.FAILED
                self._safe_failure_event(EventType.STATE_CHANGED)
                self._safe_failure_event(EventType.FAILED)
                return
            target = WorkerState.READY if self.recovery.safe else WorkerState.DEGRADED
            if not self.store.renew(self.owner, target, self.recovery):
                self._lost()
                return
            self._state(target)
            self._emit(
                EventType.RECOVERY_COMPLETED if self.recovery.safe else EventType.RECOVERY_BLOCKED
            )
        except SchemaMismatch:
            self.state = WorkerState.FAILED
            self._safe_failure_event(EventType.FAILED)
        except Exception:
            # Never emit arbitrary exception text or provider/database payloads.
            self.state = WorkerState.DEGRADED
            self.recovery = RecoverySummary()
            self._safe_failure_event(EventType.RECOVERY_BLOCKED)

    def _safe_failure_event(self, event: EventType) -> None:
        if self.owner is not None:
            try:
                self.store.mark_non_ready(self.owner, self.state)
            except Exception:
                pass
        try:
            self._emit(event)
        except Exception:
            pass

    def _lost(self) -> None:
        self._ownership_lost = True
        self.recovery = RecoverySummary()
        self._state(WorkerState.DEGRADED)
        self._emit(EventType.LEASE_RENEW_FAILED)

    def run(self, *, max_iterations: int | None = None) -> WorkerState:
        if max_iterations is not None and max_iterations < 1:
            raise ValueError("Positive finite iteration count required")
        iterations = 0
        try:
            while not self.stop.is_set():
                started = self._clock()
                self.step()
                iterations += 1
                if self.state == WorkerState.FAILED or (
                    max_iterations is not None and iterations >= max_iterations
                ):
                    break
                remaining = self.settings.heartbeat_interval - (self._clock() - started)
                # Always yield, including slow checks; stop wakes the same wait.
                self.stop.wait(max(0.01, remaining))
        except Exception:
            self.state = WorkerState.DEGRADED
            self._safe_failure_event(EventType.RECOVERY_BLOCKED)
            return self.state
        if self.state == WorkerState.FAILED:
            return self.state  # Unclean/failed authority never releases ownership.
        return self.shutdown()

    def shutdown(self) -> WorkerState:
        # No more operational work occurs once STOPPING is entered. Conditional
        # release can never release another generation; DB timeouts bound I/O.
        self.stop.set()
        try:
            self._state(WorkerState.STOPPING)
            self._emit(EventType.SHUTDOWN_REQUESTED)
            if self.owner is not None and self._ownership_lost:
                self.state = WorkerState.DEGRADED
                self._safe_failure_event(EventType.LEASE_RENEW_FAILED)
                return self.state
            if self.owner is not None and not self._ownership_lost:
                if not self.store.release(self.owner):
                    self.state = WorkerState.DEGRADED
                    return self.state
                self.logger.emit(
                    EventType.LEASE_RELEASED,
                    WorkerState.DISABLED,
                    self.instance,
                    self.owner.generation,
                )
            self.state = WorkerState.DISABLED
        except Exception:
            self.state = WorkerState.DEGRADED
            self._safe_failure_event(EventType.RECOVERY_BLOCKED)
        return self.state
