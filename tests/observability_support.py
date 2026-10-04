"""Deterministic persisted-evidence fixtures, never financial reconstruction."""

from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID

from core.observability.contracts import fingerprint
from core.observability.qualification import (
    DurableEvidence,
    LeaseEvidence,
    ProgressEvidence,
    qualify,
)
from core.operations.contracts import RecoverySummary, WorkerState

NOW = datetime(2026, 10, 4, 6, 0, tzinfo=UTC)
SHA = "a" * 40
INSTANCE = UUID("00000000-0000-4000-8000-000000000001")
SCOPE = fingerprint("DEVELOPMENT", "test-synthetic-scope", "test-database")


def evidence(
    *,
    at: datetime = NOW,
    state: WorkerState = WorkerState.READY,
    summary: RecoverySummary | None = None,
    **changes: Any,
) -> DurableEvidence:
    completed = state in {WorkerState.READY, WorkerState.DEGRADED}
    lease = LeaseEvidence(
        worker_instance=INSTANCE,
        generation=1,
        deployment_sha=SHA,
        foundation_scope="DISABLED_SYNTHETIC_FOUNDATION",
        acquired_at=NOW - timedelta(seconds=10),
        expires_at=at + timedelta(seconds=30),
        last_db_at=at - timedelta(seconds=1),
        released_at=None,
    )
    progress = ProgressEvidence(
        worker_instance=INSTANCE,
        generation=1,
        state=state,
        trading_enabled=False,
        progress_at=at - timedelta(seconds=1),
        last_completed_check_at=at - timedelta(seconds=1) if completed else None,
        recovery=summary
        if summary is not None
        else RecoverySummary(complete=state == WorkerState.READY),
    )
    return DurableEvidence(db_at=at, lease=lease, progress=progress).model_copy(update=changes)


def snapshot(raw: DurableEvidence | None = None, *, at: datetime = NOW, **changes: Any) -> Any:
    return qualify(
        raw or evidence(at=at),
        environment="DEVELOPMENT",
        scope_fingerprint=SCOPE,
        deployment_sha=SHA,
        observed_at=at,
        duration=0.125,
    ).model_copy(update=changes)


class Clock:
    def __init__(self) -> None:
        self.now = NOW
        self.mono = 100.0

    def advance(self, seconds: float) -> None:
        self.now += timedelta(seconds=seconds)
        self.mono += seconds

    def monotonic(self) -> float:
        return self.mono
