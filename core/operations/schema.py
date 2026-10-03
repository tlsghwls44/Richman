"""Private operations metadata, separate from immutable financial authority."""

from typing import Any

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import UUID

from core.operations.contracts import SCOPE, EventType, RecoverySummary, WorkerState

OPERATIONS_SCHEMA = "operations"
operations_metadata = sa.MetaData(schema=OPERATIONS_SCHEMA)
ENV = "environment IN ('LOCAL', 'DEVELOPMENT')"
STATES = "state IN (" + ",".join(f"'{s.value}'" for s in WorkerState) + ")"
EVENTS = "event_type IN (" + ",".join(f"'{e.value}'" for e in EventType) + ")"


def key_columns() -> list[sa.Column[Any]]:
    return [
        sa.Column("environment", sa.Text, nullable=False),
        sa.Column("runtime_scope", UUID(as_uuid=True), nullable=False),
    ]


worker_leases = sa.Table(
    "worker_leases",
    operations_metadata,
    *key_columns(),
    sa.Column("foundation_scope", sa.Text, nullable=False),
    sa.Column("worker_instance", UUID(as_uuid=True), nullable=False),
    sa.Column("host_reference", UUID(as_uuid=True), nullable=False),
    sa.Column("deployment_sha", sa.Text, nullable=False),
    sa.Column("generation", sa.BigInteger, nullable=False),
    sa.Column("acquired_at", sa.DateTime(timezone=True), nullable=False),
    sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
    sa.Column("last_db_at", sa.DateTime(timezone=True), nullable=False),
    sa.Column("released_at", sa.DateTime(timezone=True)),
    sa.PrimaryKeyConstraint("environment", "runtime_scope", name="pk_worker_leases"),
    sa.CheckConstraint(ENV, name="ck_worker_leases_environment"),
    sa.CheckConstraint(f"foundation_scope = '{SCOPE}'", name="ck_worker_leases_scope"),
    sa.CheckConstraint("deployment_sha ~ '^[0-9a-f]{40}$'", name="ck_worker_leases_sha"),
    sa.CheckConstraint("generation > 0", name="ck_worker_leases_generation"),
    sa.CheckConstraint(
        "expires_at > acquired_at AND last_db_at >= acquired_at "
        "AND (released_at IS NULL OR released_at >= acquired_at)",
        name="ck_worker_leases_timing",
    ),
)

worker_progress = sa.Table(
    "worker_progress",
    operations_metadata,
    *key_columns(),
    sa.Column("worker_instance", UUID(as_uuid=True), nullable=False),
    sa.Column("generation", sa.BigInteger, nullable=False),
    sa.Column("state", sa.Text, nullable=False),
    sa.Column("trading_enabled", sa.Boolean, nullable=False, server_default=sa.false()),
    sa.Column("progress_at", sa.DateTime(timezone=True), nullable=False),
    sa.Column("last_completed_check_at", sa.DateTime(timezone=True)),
    *[
        sa.Column(
            name,
            sa.Boolean if isinstance(field.default, bool) else sa.BigInteger,
            nullable=False,
        )
        for name, field in RecoverySummary.model_fields.items()
    ],
    sa.PrimaryKeyConstraint("environment", "runtime_scope", name="pk_worker_progress"),
    sa.ForeignKeyConstraint(
        ["environment", "runtime_scope"],
        ["operations.worker_leases.environment", "operations.worker_leases.runtime_scope"],
        name="fk_worker_progress_lease",
        ondelete="RESTRICT",
    ),
    sa.CheckConstraint(STATES, name="ck_worker_progress_state"),
    sa.CheckConstraint(
        "NOT trading_enabled AND generation > 0", name="ck_worker_progress_disabled"
    ),
    sa.CheckConstraint(
        "state <> 'READY' OR (complete AND replayed_order_count = order_count "
        "AND unknown_order_count = 0 AND submitting_order_count = 0 "
        "AND unfinished_attempt_count = 0 AND consumed_ready_attempt_count = 0 "
        "AND attempt_inconsistency_count = 0 AND reconciliation_mismatch_count = 0 "
        "AND authority_error_count = 0 AND NOT budget_exceeded AND NOT authority_unavailable)",
        name="ck_worker_progress_ready",
    ),
    sa.CheckConstraint(
        " AND ".join(
            f"{name} >= 0"
            for name, field in RecoverySummary.model_fields.items()
            if not isinstance(field.default, bool)
        ),
        name="ck_worker_progress_counts",
    ),
)

worker_audit = sa.Table(
    "worker_audit",
    operations_metadata,
    sa.Column("audit_id", UUID(as_uuid=True), primary_key=True),
    *key_columns(),
    sa.Column("worker_instance", UUID(as_uuid=True), nullable=False),
    sa.Column("deployment_sha", sa.Text, nullable=False),
    sa.Column("generation", sa.BigInteger),
    sa.Column("state", sa.Text, nullable=False),
    sa.Column("event_type", sa.Text, nullable=False),
    sa.Column(
        "recorded_at",
        sa.DateTime(timezone=True),
        nullable=False,
        server_default=sa.text("clock_timestamp()"),
    ),
    sa.CheckConstraint(ENV, name="ck_worker_audit_environment"),
    sa.CheckConstraint(STATES, name="ck_worker_audit_state"),
    sa.CheckConstraint(EVENTS, name="ck_worker_audit_event"),
    sa.CheckConstraint("deployment_sha ~ '^[0-9a-f]{40}$'", name="ck_worker_audit_sha"),
    sa.CheckConstraint("generation IS NULL OR generation > 0", name="ck_worker_audit_generation"),
)
