"""Immutable public alert bodies and separate delivery-attempt metadata."""

from __future__ import annotations

from enum import StrEnum
from typing import Literal, Protocol, Self
from uuid import UUID

from pydantic import Field, model_validator

from core.observability.contracts import Environment, Fingerprint, Record, Utc, canonical
from core.operations.contracts import SCOPE

EVENT_MAX_BYTES = 4 * 1024


class AlertReason(StrEnum):
    UNKNOWN_PRESENT = "UNKNOWN_PRESENT"
    RECOVERY_UNSAFE = "RECOVERY_UNSAFE"
    RECOVERY_AUTHORITY_UNAVAILABLE = "RECOVERY_AUTHORITY_UNAVAILABLE"
    LEASE_CONFLICT = "LEASE_CONFLICT"
    OWNERSHIP_LOST = "OWNERSHIP_LOST"
    HEARTBEAT_STALE = "HEARTBEAT_STALE"
    DB_UNAVAILABLE = "DB_UNAVAILABLE"
    RECOVERY_INCOMPLETE = "RECOVERY_INCOMPLETE"
    WORKER_FAILED = "WORKER_FAILED"
    SCHEMA_OR_BINDING_INCOMPATIBLE = "SCHEMA_OR_BINDING_INCOMPATIBLE"
    RELEASE_IDENTITY_INVALID = "RELEASE_IDENTITY_INVALID"
    METRICS_EXPORT_FAILED = "METRICS_EXPORT_FAILED"
    OBSERVATION_STALE = "OBSERVATION_STALE"
    CLOCK_INVALID = "CLOCK_INVALID"


class Severity(StrEnum):
    CRITICAL = "CRITICAL"
    ERROR = "ERROR"
    WARNING = "WARNING"


class Component(StrEnum):
    WORKER = "richman-worker"
    OBSERVER = "richman-observe"
    EXPORTER = "richman-metrics"


SEVERITIES = {
    reason: Severity.CRITICAL if index < 5 else Severity.ERROR if index < 12 else Severity.WARNING
    for index, reason in enumerate(AlertReason)
}
COMPONENTS = {
    reason: Component.EXPORTER
    if reason == AlertReason.METRICS_EXPORT_FAILED
    else Component.OBSERVER
    if reason
    in {
        AlertReason.DB_UNAVAILABLE,
        AlertReason.SCHEMA_OR_BINDING_INCOMPATIBLE,
        AlertReason.RELEASE_IDENTITY_INVALID,
        AlertReason.OBSERVATION_STALE,
        AlertReason.CLOCK_INVALID,
    }
    else Component.WORKER
    for reason in AlertReason
}


def dedup_key(environment: Environment, reason: AlertReason) -> str:
    return "|".join((COMPONENTS[reason].value, environment, SCOPE, reason.value))


class Transition(StrEnum):
    OPEN = "OPEN"
    REMINDER = "REMINDER"
    RESOLVED = "RESOLVED"


class Decision(StrEnum):
    ACTIVE = "ACTIVE"
    CLEAR = "CLEAR"
    UNKNOWN = "UNKNOWN"


class AlertEvent(Record):
    schema_version: Literal[1] = 1
    event_id: UUID
    severity: Severity
    component: Component
    environment: Environment
    scope_category: Literal["DISABLED_SYNTHETIC_FOUNDATION"] = SCOPE
    reason_code: AlertReason
    summary: AlertReason
    transition: Transition
    first_occurrence_at: Utc
    latest_occurrence_at: Utc
    occurrence_count: int = Field(ge=1, le=2**63 - 1)
    resolved: bool
    dedup_key: str = Field(max_length=200)
    cooldown_until: Utc

    @model_validator(mode="after")
    def canonical_contract(self) -> Self:
        if (
            self.severity != SEVERITIES[self.reason_code]
            or self.component != COMPONENTS[self.reason_code]
            or self.summary != self.reason_code
            or self.dedup_key != dedup_key(self.environment, self.reason_code)
            or self.resolved != (self.transition == Transition.RESOLVED)
            or self.first_occurrence_at > self.latest_occurrence_at
        ):
            raise ValueError("INVALID_ALERT_CONTRACT")
        return self

    def to_bytes(self) -> bytes:
        return canonical(self, EVENT_MAX_BYTES)


class DeliveryCode(StrEnum):
    DELIVERED = "DELIVERED"
    RETRYABLE_FAILURE = "RETRYABLE_FAILURE"
    REJECTED = "REJECTED"
    AMBIGUOUS = "AMBIGUOUS"


class DeliveryRequest(Record):
    event: AlertEvent
    attempt: int = Field(ge=1, le=3)
    due_at: Utc
    attempted_at: Utc


class DeliveryResult(Record):
    code: DeliveryCode


class NotificationAdapter(Protocol):
    def deliver(self, request: DeliveryRequest) -> DeliveryResult: ...


class RuleDecision(Record):
    reason: AlertReason
    decision: Decision
    evidence_at: Utc | None = None
    evidence_key: Fingerprint | None = None
    epoch_fingerprint: Fingerprint | None = None
    generation: int | None = Field(default=None, ge=1)


class IncidentEvidence(Record):
    latest_at: Utc
    epoch_fingerprint: Fingerprint | None = None
    generation: int | None = Field(default=None, ge=1)
