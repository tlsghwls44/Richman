"""Stable, allowlisted Phase 12A runtime identity and observations."""

from enum import StrEnum
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from core import __version__

SCOPE: Literal["DISABLED_SYNTHETIC_FOUNDATION"] = "DISABLED_SYNTHETIC_FOUNDATION"
EXPECTED_REVISION = "0013_phase12a_worker_operations"


class WorkerState(StrEnum):
    DISABLED = "DISABLED"
    STARTING = "STARTING"
    RECOVERING = "RECOVERING"
    READY = "READY"
    DEGRADED = "DEGRADED"
    STOPPING = "STOPPING"
    FAILED = "FAILED"


class EventType(StrEnum):
    START_REQUESTED = "START_REQUESTED"
    CONFIG_VALIDATED = "CONFIG_VALIDATED"
    LEASE_ACQUIRED = "LEASE_ACQUIRED"
    LEASE_CONFLICT = "LEASE_CONFLICT"
    RECOVERY_STARTED = "RECOVERY_STARTED"
    RECOVERY_COMPLETED = "RECOVERY_COMPLETED"
    RECOVERY_BLOCKED = "RECOVERY_BLOCKED"
    HEARTBEAT_STALE = "HEARTBEAT_STALE"
    LEASE_RENEW_FAILED = "LEASE_RENEW_FAILED"
    STATE_CHANGED = "STATE_CHANGED"
    SHUTDOWN_REQUESTED = "SHUTDOWN_REQUESTED"
    LEASE_RELEASED = "LEASE_RELEASED"
    FAILED = "FAILED"


class SafeModel(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", hide_input_in_errors=True)


class RecoverySummary(SafeModel):
    complete: bool = False
    order_count: int = Field(default=0, ge=0)
    replayed_order_count: int = Field(default=0, ge=0)
    event_count: int = Field(default=0, ge=0)
    unknown_order_count: int = Field(default=0, ge=0)
    submitting_order_count: int = Field(default=0, ge=0)
    attempt_count: int = Field(default=0, ge=0)
    unfinished_attempt_count: int = Field(default=0, ge=0)
    consumed_ready_attempt_count: int = Field(default=0, ge=0)
    attempt_inconsistency_count: int = Field(default=0, ge=0)
    reconciliation_mismatch_count: int = Field(default=0, ge=0)
    authority_error_count: int = Field(default=0, ge=0)
    budget_exceeded: bool = False
    authority_unavailable: bool = False

    @property
    def safe(self) -> bool:
        return (
            self.complete
            and self.replayed_order_count == self.order_count
            and not any(
                (
                    self.unknown_order_count,
                    self.submitting_order_count,
                    self.unfinished_attempt_count,
                    self.consumed_ready_attempt_count,
                    self.attempt_inconsistency_count,
                    self.reconciliation_mismatch_count,
                    self.authority_error_count,
                    self.budget_exceeded,
                    self.authority_unavailable,
                )
            )
        )


class RuntimeIdentity(SafeModel):
    component: Literal["richman-worker"] = "richman-worker"
    application_version: str = __version__
    deployment_sha: str = Field(pattern=r"^(UNKNOWN|[0-9a-f]{40})$")
    environment: str = Field(pattern=r"^(LOCAL|DEVELOPMENT)$")
    operational_scope: Literal["DISABLED_SYNTHETIC_FOUNDATION"] = SCOPE
    expected_schema_revision: str = EXPECTED_REVISION
    package_identity: Literal["richman"] = "richman"
    build_identity: str = "UNAVAILABLE"
    source_git_sha: str = Field(default="UNKNOWN", pattern=r"^(UNKNOWN|[0-9a-f]{40})$")
    build_id: str = "UNAVAILABLE"
    manifest_digest: str = "UNAVAILABLE"
    bundle_digest: str = "UNAVAILABLE"
    wheel_digest: str = "UNAVAILABLE"
    expected_migration_revision: str = EXPECTED_REVISION
    receipt_verification_status: Literal["UNVERIFIED", "VERIFIED"] = "UNVERIFIED"
    ntp_status: Literal["NOT_VERIFIED"] = "NOT_VERIFIED"
    trading_enabled: Literal[False] = False
    live_trading_enabled: Literal[False] = False
    broker_connectivity: Literal["NOT_AVAILABLE"] = "NOT_AVAILABLE"


class WorkerStatus(RuntimeIdentity):
    state: WorkerState = WorkerState.DISABLED
    worker_instance: UUID | None = None
    generation: int | None = None
    owner_status: Literal["NONE", "CURRENT", "RELEASED", "STALE", "UNAVAILABLE"] = "NONE"
    ownership_valid: bool = False
    heartbeat_age: float | None = None
    heartbeat_fresh: bool = False
    db_timestamp: str | None = None
    progress_at: str | None = None
    last_completed_check_at: str | None = None
    current_schema_revision: str | None = None
    recovery: RecoverySummary = RecoverySummary()


class MetricObservation(SafeModel):
    """Values only: instance/order IDs never become metric labels."""

    worker_up: bool
    worker_state: WorkerState
    heartbeat_age: float | None
    ownership_valid: bool
    recovery_complete: bool
    recovery_order_count: int
    unknown_order_count: int
    authority_error_count: int

    @classmethod
    def from_status(cls, status: WorkerStatus) -> "MetricObservation":
        return cls(
            worker_up=status.ownership_valid and status.heartbeat_fresh,
            worker_state=status.state,
            heartbeat_age=status.heartbeat_age,
            ownership_valid=status.ownership_valid,
            recovery_complete=status.recovery.complete,
            recovery_order_count=status.recovery.order_count,
            unknown_order_count=status.recovery.unknown_order_count,
            authority_error_count=status.recovery.authority_error_count,
        )
