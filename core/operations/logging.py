"""Allowlisted JSON events; no message, exception, payload or credential fields."""

import json
import sys
from datetime import UTC, datetime
from typing import Literal, TextIO
from uuid import UUID

from pydantic import Field

from core.operations.contracts import EventType, RuntimeIdentity, SafeModel, WorkerState


class LogRecord(SafeModel):
    timestamp: datetime
    level: Literal["INFO", "WARNING", "ERROR"]
    component: Literal["richman-worker"] = "richman-worker"
    environment: str = Field(pattern=r"^(LOCAL|DEVELOPMENT)$")
    event_type: EventType
    deployment_sha: str = Field(pattern=r"^[0-9a-f]{40}$")
    worker_instance: UUID
    generation: int | None
    operational_state: WorkerState


class WorkerLogger:
    def __init__(self, identity: RuntimeIdentity, stream: TextIO | None = None) -> None:
        self.identity = identity
        self.stream = stream

    def emit(
        self, event: EventType, state: WorkerState, instance: UUID, generation: int | None
    ) -> None:
        record = LogRecord(
            timestamp=datetime.now(UTC),
            level="ERROR"
            if state == WorkerState.FAILED
            else "WARNING"
            if state == WorkerState.DEGRADED
            else "INFO",
            environment=self.identity.environment,
            event_type=event,
            deployment_sha=self.identity.deployment_sha,
            worker_instance=instance,
            generation=generation,
            operational_state=state,
        )
        print(
            json.dumps(record.model_dump(mode="json"), separators=(",", ":")),
            file=self.stream if self.stream is not None else sys.stderr,
            flush=True,
        )
