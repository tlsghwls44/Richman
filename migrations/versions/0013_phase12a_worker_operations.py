"""Add private disabled Worker operations; never alter Trading/OMS records."""

import sqlalchemy as sa
from alembic import op

revision = "0013_phase12a_worker_operations"
down_revision = "0012_phase10_kis_paper_adapter"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("CREATE SCHEMA operations")
    op.execute("REVOKE ALL ON SCHEMA operations FROM PUBLIC")
    op.create_table(
        "worker_audit",
        sa.Column("audit_id", sa.UUID(), nullable=False),
        sa.Column("environment", sa.Text(), nullable=False),
        sa.Column("runtime_scope", sa.UUID(), nullable=False),
        sa.Column("worker_instance", sa.UUID(), nullable=False),
        sa.Column("deployment_sha", sa.Text(), nullable=False),
        sa.Column("generation", sa.BigInteger(), nullable=True),
        sa.Column("state", sa.Text(), nullable=False),
        sa.Column("event_type", sa.Text(), nullable=False),
        sa.Column(
            "recorded_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("clock_timestamp()"),
            nullable=False,
        ),
        sa.CheckConstraint("deployment_sha ~ '^[0-9a-f]{40}$'", name="ck_worker_audit_sha"),
        sa.CheckConstraint(
            "environment IN ('LOCAL', 'DEVELOPMENT')", name="ck_worker_audit_environment"
        ),
        sa.CheckConstraint(
            "event_type IN ('START_REQUESTED','CONFIG_VALIDATED','LEASE_ACQUIRED',"
            "'LEASE_CONFLICT','RECOVERY_STARTED','RECOVERY_COMPLETED','RECOVERY_BLOCKED',"
            "'HEARTBEAT_STALE','LEASE_RENEW_FAILED','STATE_CHANGED','SHUTDOWN_REQUESTED',"
            "'LEASE_RELEASED','FAILED')",
            name="ck_worker_audit_event",
        ),
        sa.CheckConstraint(
            "state IN ('DISABLED','STARTING','RECOVERING','READY','DEGRADED','STOPPING','FAILED')",
            name="ck_worker_audit_state",
        ),
        sa.CheckConstraint(
            "generation IS NULL OR generation > 0", name="ck_worker_audit_generation"
        ),
        sa.PrimaryKeyConstraint("audit_id"),
        schema="operations",
    )
    op.create_table(
        "worker_leases",
        sa.Column("environment", sa.Text(), nullable=False),
        sa.Column("runtime_scope", sa.UUID(), nullable=False),
        sa.Column("foundation_scope", sa.Text(), nullable=False),
        sa.Column("worker_instance", sa.UUID(), nullable=False),
        sa.Column("host_reference", sa.UUID(), nullable=False),
        sa.Column("deployment_sha", sa.Text(), nullable=False),
        sa.Column("generation", sa.BigInteger(), nullable=False),
        sa.Column("acquired_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_db_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("released_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("deployment_sha ~ '^[0-9a-f]{40}$'", name="ck_worker_leases_sha"),
        sa.CheckConstraint(
            "environment IN ('LOCAL', 'DEVELOPMENT')", name="ck_worker_leases_environment"
        ),
        sa.CheckConstraint(
            "foundation_scope = 'DISABLED_SYNTHETIC_FOUNDATION'", name="ck_worker_leases_scope"
        ),
        sa.CheckConstraint(
            "expires_at > acquired_at AND last_db_at >= acquired_at "
            "AND (released_at IS NULL OR released_at >= acquired_at)",
            name="ck_worker_leases_timing",
        ),
        sa.CheckConstraint("generation > 0", name="ck_worker_leases_generation"),
        sa.PrimaryKeyConstraint("environment", "runtime_scope", name="pk_worker_leases"),
        schema="operations",
    )
    op.create_table(
        "worker_progress",
        sa.Column("environment", sa.Text(), nullable=False),
        sa.Column("runtime_scope", sa.UUID(), nullable=False),
        sa.Column("worker_instance", sa.UUID(), nullable=False),
        sa.Column("generation", sa.BigInteger(), nullable=False),
        sa.Column("state", sa.Text(), nullable=False),
        sa.Column("trading_enabled", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("progress_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_completed_check_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("complete", sa.Boolean(), nullable=False),
        sa.Column("order_count", sa.BigInteger(), nullable=False),
        sa.Column("replayed_order_count", sa.BigInteger(), nullable=False),
        sa.Column("event_count", sa.BigInteger(), nullable=False),
        sa.Column("unknown_order_count", sa.BigInteger(), nullable=False),
        sa.Column("submitting_order_count", sa.BigInteger(), nullable=False),
        sa.Column("attempt_count", sa.BigInteger(), nullable=False),
        sa.Column("unfinished_attempt_count", sa.BigInteger(), nullable=False),
        sa.Column("consumed_ready_attempt_count", sa.BigInteger(), nullable=False),
        sa.Column("attempt_inconsistency_count", sa.BigInteger(), nullable=False),
        sa.Column("reconciliation_mismatch_count", sa.BigInteger(), nullable=False),
        sa.Column("authority_error_count", sa.BigInteger(), nullable=False),
        sa.Column("budget_exceeded", sa.Boolean(), nullable=False),
        sa.Column("authority_unavailable", sa.Boolean(), nullable=False),
        sa.CheckConstraint(
            "state IN ('DISABLED','STARTING','RECOVERING','READY','DEGRADED','STOPPING','FAILED')",
            name="ck_worker_progress_state",
        ),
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
            "order_count >= 0 AND replayed_order_count >= 0 AND event_count >= 0 "
            "AND unknown_order_count >= 0 AND submitting_order_count >= 0 "
            "AND attempt_count >= 0 AND unfinished_attempt_count >= 0 "
            "AND consumed_ready_attempt_count >= 0 AND attempt_inconsistency_count >= 0 "
            "AND reconciliation_mismatch_count >= 0 AND authority_error_count >= 0",
            name="ck_worker_progress_counts",
        ),
        sa.ForeignKeyConstraint(
            ["environment", "runtime_scope"],
            ["operations.worker_leases.environment", "operations.worker_leases.runtime_scope"],
            name="fk_worker_progress_lease",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("environment", "runtime_scope", name="pk_worker_progress"),
        schema="operations",
    )

    op.execute("""
        CREATE FUNCTION operations.reject_evidence_mutation()
        RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            RAISE EXCEPTION 'Worker operational evidence is protected';
        END;
        $$
    """)
    op.execute("REVOKE ALL ON FUNCTION operations.reject_evidence_mutation() FROM PUBLIC")
    op.execute("""
        CREATE TRIGGER trg_worker_audit_append_only
        BEFORE UPDATE OR DELETE OR TRUNCATE ON operations.worker_audit
        FOR EACH STATEMENT EXECUTE FUNCTION operations.reject_evidence_mutation()
    """)
    op.execute("""
        CREATE TRIGGER trg_worker_leases_no_delete
        BEFORE DELETE OR TRUNCATE ON operations.worker_leases
        FOR EACH STATEMENT EXECUTE FUNCTION operations.reject_evidence_mutation()
    """)
    for name in ("worker_leases", "worker_progress", "worker_audit"):
        op.execute(f"REVOKE ALL ON operations.{name} FROM PUBLIC")
        op.execute(f"ALTER TABLE operations.{name} ENABLE ROW LEVEL SECURITY")


def downgrade() -> None:
    op.execute("""
        DO $$
        BEGIN
            IF EXISTS (SELECT 1 FROM operations.worker_leases)
               OR EXISTS (SELECT 1 FROM operations.worker_progress)
               OR EXISTS (SELECT 1 FROM operations.worker_audit) THEN
                RAISE EXCEPTION 'cannot downgrade while Worker operational evidence exists';
            END IF;
        END;
        $$
    """)
    for name in ("worker_progress", "worker_audit", "worker_leases"):
        op.drop_table(name, schema="operations")
    op.execute("DROP FUNCTION operations.reject_evidence_mutation()")
    op.execute("DROP SCHEMA operations")
