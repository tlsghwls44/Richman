"""Bounded immutable contracts; unknown values are never manufactured zeros."""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timedelta
from enum import StrEnum
from typing import Annotated, Literal, Self

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, model_validator

from core.operations.contracts import SCOPE, EventType, RecoverySummary, WorkerState

SNAPSHOT_MAX_BYTES = 16 * 1024
OBSERVATION_STALE_SECONDS = 30
Environment = Literal["LOCAL", "DEVELOPMENT"]
Fingerprint = Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]
Count = Annotated[int, Field(ge=0, le=2**63 - 1)]


def utc(value: datetime) -> datetime:
    if value.utcoffset() != timedelta(0):
        raise ValueError("UTC_REQUIRED")
    return value


Utc = Annotated[datetime, AfterValidator(utc)]


class Record(BaseModel):
    model_config = ConfigDict(
        frozen=True, extra="forbid", hide_input_in_errors=True, strict=True, allow_inf_nan=False
    )


def canonical(value: Record, limit: int) -> bytes:
    # Also defend serialization boundaries against unchecked model_copy/model_construct.
    checked = type(value).model_validate_json(value.model_dump_json(warnings=False))
    data = (
        json.dumps(checked.model_dump(mode="json"), sort_keys=True, separators=(",", ":")) + "\n"
    ).encode()
    if len(data) > limit:
        raise ValueError("SIZE_LIMIT")
    return data


def fingerprint(*parts: str) -> str:
    return hashlib.sha256(json.dumps(parts, separators=(",", ":")).encode()).hexdigest()


class Availability(StrEnum):
    AVAILABLE = "AVAILABLE"
    UNAVAILABLE = "UNAVAILABLE"
    STALE = "STALE"


class ObservationReason(StrEnum):
    OK = "OK"
    NOT_ATTEMPTED = "NOT_ATTEMPTED"
    DB_UNAVAILABLE = "DB_UNAVAILABLE"
    DB_TIMEOUT = "DB_TIMEOUT"
    BUDGET_EXCEEDED = "BUDGET_EXCEEDED"
    SCHEMA_OR_BINDING_INCOMPATIBLE = "SCHEMA_OR_BINDING_INCOMPATIBLE"
    RELEASE_IDENTITY_INVALID = "RELEASE_IDENTITY_INVALID"
    CLOCK_INVALID = "CLOCK_INVALID"
    EVIDENCE_INVALID = "EVIDENCE_INVALID"


class OwnerStatus(StrEnum):
    NONE = "NONE"
    CURRENT = "CURRENT"
    RELEASED = "RELEASED"
    EXPIRED = "EXPIRED"
    UNAVAILABLE = "UNAVAILABLE"


class RecoveryCounts(Record):
    order_count: Count
    replayed_order_count: Count
    event_count: Count
    unknown_order_count: Count
    submitting_order_count: Count
    attempt_count: Count
    unfinished_attempt_count: Count
    consumed_ready_attempt_count: Count
    attempt_inconsistency_count: Count
    reconciliation_mismatch_count: Count
    authority_error_count: Count

    @property
    def unsafe(self) -> bool:
        return any(
            (
                self.submitting_order_count,
                self.unfinished_attempt_count,
                self.consumed_ready_attempt_count,
                self.attempt_inconsistency_count,
                self.reconciliation_mismatch_count,
            )
        )

    @classmethod
    def from_summary(cls, summary: RecoverySummary) -> RecoveryCounts:
        return cls.model_validate({k: getattr(summary, k) for k in cls.model_fields})


class AuditFact(Record):
    event: EventType
    at: Utc
    # No raw audit/instance identifiers. Contender conflicts are never owner epochs.
    current_owner: bool
    evidence_key: Fingerprint


class ObservationSnapshot(Record):
    schema_version: Literal[1] = 1
    environment: Environment
    scope_category: Literal["DISABLED_SYNTHETIC_FOUNDATION"] = SCOPE
    observed_at: Utc
    db_at: Utc | None = None
    db_attempted: bool = False
    db_success: bool | None = None
    db_duration_seconds: float | None = Field(default=None, ge=0, le=86400)
    reason: ObservationReason = ObservationReason.NOT_ATTEMPTED
    binding_checked: bool = False
    release_identity_valid: bool | None = None
    worker_availability: Availability = Availability.UNAVAILABLE
    state: WorkerState | None = None
    persisted_state: WorkerState | None = None
    owner_status: OwnerStatus = OwnerStatus.UNAVAILABLE
    generation: int | None = Field(default=None, ge=1, le=2**63 - 1)
    ownership_valid: bool | None = None
    acquired_at: Utc | None = None
    released_at: Utc | None = None
    progress_at: Utc | None = None
    progress_qualified: bool = False
    heartbeat_age_seconds: float | None = Field(default=None, ge=0)
    heartbeat_fresh: bool | None = None
    current_fresh_progress: bool = False
    recovery_availability: Availability = Availability.UNAVAILABLE
    recovery_complete: bool | None = None
    completed_at: Utc | None = None
    counts: RecoveryCounts | None = None
    budget_exceeded: bool | None = None
    authority_unavailable: bool | None = None
    ready_milestone_at: Utc | None = None
    unsafe_audit_at: Utc | None = None
    audit: tuple[AuditFact, ...] = Field(default=(), max_length=16)
    # Internal fencing is hashed and excluded by explicit output projections, not labels.
    scope_fingerprint: Fingerprint
    epoch_fingerprint: Fingerprint | None = None
    trading_enabled: Literal[False] = False
    live_trading_enabled: Literal[False] = False
    ntp_status: Literal["NOT_VERIFIED"] = "NOT_VERIFIED"

    @model_validator(mode="after")
    def qualified_shape(self) -> Self:
        if not self.db_attempted and (
            self.db_success is not None or self.db_duration_seconds is not None
        ):
            raise ValueError("DB_ATTEMPT_REQUIRED")
        if self.worker_availability == Availability.AVAILABLE and (
            not self.binding_checked or self.state is None
        ):
            raise ValueError("WORKER_AUTHORITY_REQUIRED")
        if self.progress_qualified and (
            self.progress_at is None
            or self.heartbeat_age_seconds is None
            or self.epoch_fingerprint is None
        ):
            raise ValueError("PROGRESS_AUTHORITY_REQUIRED")
        if self.current_fresh_progress and not (
            self.progress_qualified and self.ownership_valid and self.heartbeat_fresh
        ):
            raise ValueError("CURRENT_FRESH_AUTHORITY_REQUIRED")
        if self.recovery_availability == Availability.AVAILABLE:
            if not (
                self.current_fresh_progress
                and self.counts is not None
                and self.completed_at is not None
                and self.acquired_at is not None
                and self.db_at is not None
                and self.progress_at is not None
                and self.acquired_at <= self.completed_at == self.progress_at <= self.db_at
                and self.persisted_state in {WorkerState.READY, WorkerState.DEGRADED}
            ):
                raise ValueError("COMPLETED_AUTHORITY_REQUIRED")
        elif self.counts is not None or self.completed_at is not None:
            raise ValueError("UNQUALIFIED_COUNTS")
        if self.ready_milestone_at is not None and not self.current_fresh_progress:
            raise ValueError("READY_AUTHORITY_REQUIRED")
        return self

    def to_bytes(self) -> bytes:
        return canonical(self, SNAPSHOT_MAX_BYTES)


class ObserverEventType(StrEnum):
    METRICS_EXPORT_STARTED = "METRICS_EXPORT_STARTED"
    METRICS_EXPORT_COMPLETED = "METRICS_EXPORT_COMPLETED"
    METRICS_EXPORT_FAILED = "METRICS_EXPORT_FAILED"
    ALERT_EVALUATED = "ALERT_EVALUATED"
    ALERT_DELIVERY_ATTEMPTED = "ALERT_DELIVERY_ATTEMPTED"
    ALERT_DELIVERY_SUCCEEDED = "ALERT_DELIVERY_SUCCEEDED"
    ALERT_DELIVERY_FAILED = "ALERT_DELIVERY_FAILED"
    ALERT_RESOLVED = "ALERT_RESOLVED"
    ALERT_JOURNAL_FAILED = "ALERT_JOURNAL_FAILED"
    CLOCK_INVALID = "CLOCK_INVALID"


class ObserverEvent(Record):
    schema_version: Literal[1] = 1
    component: Literal["richman-observe"] = "richman-observe"
    event: ObserverEventType
    at: Utc
    durability_uncertain: bool = False
