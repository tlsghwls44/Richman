"""Persist bounded Trading Core batches and event-sourced OMS records."""

import sqlalchemy as sa
from alembic import op

revision = "0011_phase9_trading_core"
down_revision = "0010_phase8_portfolio"
branch_labels = None
depends_on = None

SCHEMA = "market_data"


def upgrade() -> None:
    """Add exact Portfolio-linked Trading Core, OMS event, and reconciliation records."""

    op.create_unique_constraint(
        "uq_portfolio_rebalance_deltas_exact_delta",
        "portfolio_rebalance_deltas",
        ["portfolio_snapshot_sha256", "market", "short_code", "delta_sha256"],
        schema=SCHEMA,
    )
    op.create_table(
        "trading_batches",
        sa.Column("batch_sha256", sa.Text(), nullable=False),
        sa.Column("portfolio_snapshot_sha256", sa.Text(), nullable=False),
        sa.Column("definition_sha256", sa.Text(), nullable=False),
        sa.Column("status", sa.Text(), nullable=False),
        sa.Column("result_grade", sa.Text(), nullable=False),
        sa.Column("intent_count", sa.BigInteger(), nullable=False),
        sa.Column("risk_decision_count", sa.BigInteger(), nullable=False),
        sa.Column("oms_order_count", sa.BigInteger(), nullable=False),
        sa.Column("canonical_batch", sa.LargeBinary(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("batch_sha256", name="pk_trading_batches"),
        sa.UniqueConstraint(
            "portfolio_snapshot_sha256",
            "definition_sha256",
            name="uq_trading_batches_portfolio_definition",
        ),
        sa.UniqueConstraint(
            "batch_sha256", "portfolio_snapshot_sha256", name="uq_trading_batches_exact_portfolio"
        ),
        sa.ForeignKeyConstraint(
            ["portfolio_snapshot_sha256"],
            ["market_data.portfolio_snapshots.portfolio_snapshot_sha256"],
            name="fk_trading_batches_portfolio",
            ondelete="RESTRICT",
        ),
        sa.CheckConstraint(
            "batch_sha256 ~ '^[0-9a-f]{64}$' AND definition_sha256 ~ '^[0-9a-f]{64}$'",
            name="ck_trading_batches_hashes",
        ),
        sa.CheckConstraint(
            "status IN ('READY', 'RISK_BLOCKED', 'NO_ACTION') "
            "AND result_grade = 'BOUNDED_TRADING_CORE_SIMULATION'",
            name="ck_trading_batches_status_grade",
        ),
        sa.CheckConstraint(
            "intent_count >= 0 AND risk_decision_count >= 0 AND oms_order_count >= 0 "
            "AND ((status = 'NO_ACTION' AND intent_count = 0 AND risk_decision_count = 0 "
            "AND oms_order_count = 0) OR (status = 'RISK_BLOCKED' AND intent_count > 0 "
            "AND risk_decision_count = intent_count AND oms_order_count = 0) OR "
            "(status = 'READY' AND intent_count > 0 AND risk_decision_count = intent_count "
            "AND oms_order_count = intent_count))",
            name="ck_trading_batches_atomic_shape",
        ),
        sa.CheckConstraint(
            "octet_length(canonical_batch) > 0", name="ck_trading_batches_canonical"
        ),
        schema=SCHEMA,
    )
    op.create_table(
        "trading_intents",
        sa.Column("intent_sha256", sa.Text(), nullable=False),
        sa.Column("batch_sha256", sa.Text(), nullable=False),
        sa.Column("portfolio_snapshot_sha256", sa.Text(), nullable=False),
        sa.Column("portfolio_delta_sha256", sa.Text(), nullable=False),
        sa.Column("market", sa.Text(), nullable=False),
        sa.Column("short_code", sa.Text(), nullable=False),
        sa.Column("current_quantity", sa.Text(), nullable=False),
        sa.Column("target_quantity", sa.Text(), nullable=False),
        sa.Column("quantity_delta", sa.Text(), nullable=False),
        sa.Column("side", sa.Text(), nullable=False),
        sa.Column("quantity", sa.Text(), nullable=False),
        sa.Column("reference_close_krw", sa.Text(), nullable=False),
        sa.Column("reference_notional_krw", sa.Text(), nullable=False),
        sa.Column("result_grade", sa.Text(), nullable=False),
        sa.Column("canonical_intent", sa.LargeBinary(), nullable=False),
        sa.PrimaryKeyConstraint("intent_sha256", "batch_sha256", name="pk_trading_intents"),
        sa.UniqueConstraint(
            "intent_sha256",
            "batch_sha256",
            "portfolio_snapshot_sha256",
            name="uq_trading_intents_exact_portfolio",
        ),
        sa.UniqueConstraint(
            "batch_sha256", "market", "short_code", name="uq_trading_intents_security"
        ),
        sa.ForeignKeyConstraint(
            ["batch_sha256", "portfolio_snapshot_sha256"],
            [
                "market_data.trading_batches.batch_sha256",
                "market_data.trading_batches.portfolio_snapshot_sha256",
            ],
            name="fk_trading_intents_batch_portfolio",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["portfolio_snapshot_sha256", "market", "short_code", "portfolio_delta_sha256"],
            [
                "market_data.portfolio_rebalance_deltas.portfolio_snapshot_sha256",
                "market_data.portfolio_rebalance_deltas.market",
                "market_data.portfolio_rebalance_deltas.short_code",
                "market_data.portfolio_rebalance_deltas.delta_sha256",
            ],
            name="fk_trading_intents_exact_portfolio_delta",
            ondelete="RESTRICT",
        ),
        sa.CheckConstraint(
            "intent_sha256 ~ '^[0-9a-f]{64}$' AND portfolio_delta_sha256 ~ '^[0-9a-f]{64}$'",
            name="ck_trading_intents_hashes",
        ),
        sa.CheckConstraint(
            "market IN ('KOSPI', 'KOSDAQ') AND btrim(short_code) <> '' "
            "AND side IN ('BUY', 'SELL') AND result_grade = 'BOUNDED_TRADING_CORE_SIMULATION'",
            name="ck_trading_intents_identity_grade",
        ),
        sa.CheckConstraint(
            "current_quantity ~ '^(0|[1-9][0-9]*)$' "
            "AND target_quantity ~ '^(0|[1-9][0-9]*)$' "
            "AND quantity_delta ~ '^(0|[1-9][0-9]*|-[1-9][0-9]*)$' "
            "AND quantity ~ '^[1-9][0-9]*$' "
            "AND reference_close_krw ~ '^[1-9][0-9]*$' "
            "AND reference_notional_krw ~ '^[1-9][0-9]*$' "
            "AND ((side = 'BUY' AND quantity_delta ~ '^[1-9][0-9]*$') OR "
            "(side = 'SELL' AND quantity_delta ~ '^-[1-9][0-9]*$' "
            "AND current_quantity::numeric >= quantity::numeric)) "
            "AND quantity::numeric = abs(quantity_delta::numeric) "
            "AND target_quantity::numeric - current_quantity::numeric = quantity_delta::numeric "
            "AND reference_notional_krw::numeric = quantity::numeric "
            "* reference_close_krw::numeric",
            name="ck_trading_intents_exact_transition",
        ),
        sa.CheckConstraint(
            "octet_length(canonical_intent) > 0", name="ck_trading_intents_canonical"
        ),
        schema=SCHEMA,
    )
    op.create_table(
        "trading_risk_decisions",
        sa.Column("decision_sha256", sa.Text(), nullable=False),
        sa.Column("intent_sha256", sa.Text(), nullable=False),
        sa.Column("batch_sha256", sa.Text(), nullable=False),
        sa.Column("disposition", sa.Text(), nullable=False),
        sa.Column("reason_codes", sa.LargeBinary(), nullable=False),
        sa.Column("risk_policy_version", sa.Text(), nullable=False),
        sa.Column("checked_reference_notional_krw", sa.Text(), nullable=False),
        sa.Column("batch_reference_notional_krw", sa.Text(), nullable=False),
        sa.Column("batch_intent_count", sa.BigInteger(), nullable=False),
        sa.Column("canonical_decision", sa.LargeBinary(), nullable=False),
        sa.PrimaryKeyConstraint(
            "decision_sha256", "batch_sha256", name="pk_trading_risk_decisions"
        ),
        sa.UniqueConstraint(
            "intent_sha256",
            "batch_sha256",
            name="uq_trading_risk_decisions_exact_intent_batch",
        ),
        sa.ForeignKeyConstraint(
            ["intent_sha256", "batch_sha256"],
            [
                "market_data.trading_intents.intent_sha256",
                "market_data.trading_intents.batch_sha256",
            ],
            name="fk_trading_risk_decisions_exact_intent",
            ondelete="RESTRICT",
        ),
        sa.CheckConstraint(
            "decision_sha256 ~ '^[0-9a-f]{64}$' AND disposition IN ('PASS', 'BLOCKED') "
            "AND risk_policy_version = 'BOUNDED_REFERENCE_NOTIONAL_RISK_V1'",
            name="ck_trading_risk_decisions_policy",
        ),
        sa.CheckConstraint(
            "checked_reference_notional_krw ~ '^(0|[1-9][0-9]*)$' "
            "AND batch_reference_notional_krw ~ '^(0|[1-9][0-9]*)$' AND batch_intent_count > 0",
            name="ck_trading_risk_decisions_exact_values",
        ),
        sa.CheckConstraint(
            "octet_length(reason_codes) > 0 AND octet_length(canonical_decision) > 0",
            name="ck_trading_risk_decisions_canonical",
        ),
        schema=SCHEMA,
    )
    op.create_table(
        "oms_orders",
        sa.Column("order_sha256", sa.Text(), nullable=False),
        sa.Column("batch_sha256", sa.Text(), nullable=False),
        sa.Column("intent_sha256", sa.Text(), nullable=False),
        sa.Column("portfolio_snapshot_sha256", sa.Text(), nullable=False),
        sa.Column("market", sa.Text(), nullable=False),
        sa.Column("short_code", sa.Text(), nullable=False),
        sa.Column("side", sa.Text(), nullable=False),
        sa.Column("requested_quantity", sa.Text(), nullable=False),
        sa.Column("reference_close_krw", sa.Text(), nullable=False),
        sa.Column("reference_notional_krw", sa.Text(), nullable=False),
        sa.Column("result_grade", sa.Text(), nullable=False),
        sa.Column("canonical_order", sa.LargeBinary(), nullable=False),
        sa.PrimaryKeyConstraint("order_sha256", name="pk_oms_orders"),
        sa.UniqueConstraint(
            "intent_sha256", "batch_sha256", name="uq_oms_orders_exact_intent_batch"
        ),
        sa.ForeignKeyConstraint(
            ["intent_sha256", "batch_sha256", "portfolio_snapshot_sha256"],
            [
                "market_data.trading_intents.intent_sha256",
                "market_data.trading_intents.batch_sha256",
                "market_data.trading_intents.portfolio_snapshot_sha256",
            ],
            name="fk_oms_orders_exact_approved_intent",
            ondelete="RESTRICT",
        ),
        sa.CheckConstraint(
            "order_sha256 ~ '^[0-9a-f]{64}$' AND market IN ('KOSPI', 'KOSDAQ') "
            "AND btrim(short_code) <> '' AND side IN ('BUY', 'SELL') "
            "AND result_grade = 'BOUNDED_TRADING_CORE_SIMULATION'",
            name="ck_oms_orders_identity_grade",
        ),
        sa.CheckConstraint(
            "requested_quantity ~ '^[1-9][0-9]*$' "
            "AND reference_close_krw ~ '^[1-9][0-9]*$' "
            "AND reference_notional_krw ~ '^[1-9][0-9]*$' "
            "AND reference_notional_krw::numeric = requested_quantity::numeric "
            "* reference_close_krw::numeric",
            name="ck_oms_orders_exact_values",
        ),
        sa.CheckConstraint("octet_length(canonical_order) > 0", name="ck_oms_orders_canonical"),
        schema=SCHEMA,
    )
    op.create_table(
        "oms_events",
        sa.Column("order_sha256", sa.Text(), nullable=False),
        sa.Column("event_index", sa.BigInteger(), nullable=False),
        sa.Column("source_system", sa.Text(), nullable=False),
        sa.Column("source_event_id", sa.Text(), nullable=False),
        sa.Column("event_type", sa.Text(), nullable=False),
        sa.Column("external_order_id", sa.Text(), nullable=True),
        sa.Column("reason_code", sa.Text(), nullable=True),
        sa.Column("cumulative_filled_quantity", sa.Text(), nullable=False),
        sa.Column("cumulative_fill_notional_krw", sa.Text(), nullable=False),
        sa.Column("resulting_state", sa.Text(), nullable=False),
        sa.Column("event_sha256", sa.Text(), nullable=False),
        sa.Column("canonical_event", sa.LargeBinary(), nullable=False),
        sa.PrimaryKeyConstraint("order_sha256", "event_index", name="pk_oms_events"),
        sa.UniqueConstraint("order_sha256", "source_event_id", name="uq_oms_events_source_event"),
        sa.ForeignKeyConstraint(
            ["order_sha256"],
            ["market_data.oms_orders.order_sha256"],
            name="fk_oms_events_order",
            ondelete="RESTRICT",
        ),
        sa.CheckConstraint(
            "event_index > 0 AND btrim(source_system) <> '' AND btrim(source_event_id) <> '' "
            "AND event_type IN ('SUBMISSION_STARTED', 'ACKNOWLEDGED', 'FILL_UPDATE', "
            "'CANCEL_REQUESTED', 'CANCELLED', 'REJECTED', 'SUBMISSION_UNKNOWN', "
            "'RECONCILIATION_RESOLVED') "
            "AND resulting_state IN ('READY', 'SUBMITTING', 'ACKNOWLEDGED', 'PARTIALLY_FILLED', "
            "'FILLED', 'CANCEL_PENDING', 'CANCELLED', 'REJECTED', 'UNKNOWN') "
            "AND event_sha256 ~ '^[0-9a-f]{64}$'",
            name="ck_oms_events_identity_state",
        ),
        sa.CheckConstraint(
            "cumulative_filled_quantity ~ '^(0|[1-9][0-9]*)$' "
            "AND cumulative_fill_notional_krw ~ '^(0|[1-9][0-9]*)$' "
            "AND ((cumulative_filled_quantity = '0' AND cumulative_fill_notional_krw = '0') OR "
            "(cumulative_filled_quantity <> '0' AND cumulative_fill_notional_krw <> '0')) "
            "AND cumulative_fill_notional_krw::numeric >= cumulative_filled_quantity::numeric",
            name="ck_oms_events_exact_fills",
        ),
        sa.CheckConstraint("octet_length(canonical_event) > 0", name="ck_oms_events_canonical"),
        schema=SCHEMA,
    )
    op.create_index(
        "ix_oms_events_order_index",
        "oms_events",
        ["order_sha256", "event_index"],
        schema=SCHEMA,
    )
    op.create_table(
        "reconciliation_runs",
        sa.Column("reconciliation_run_sha256", sa.Text(), nullable=False),
        sa.Column("reconciliation_input_sha256", sa.Text(), nullable=False),
        sa.Column("reconciliation_policy_version", sa.Text(), nullable=False),
        sa.Column("finding_count", sa.BigInteger(), nullable=False),
        sa.Column("canonical_input", sa.LargeBinary(), nullable=False),
        sa.Column("canonical_run", sa.LargeBinary(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("reconciliation_run_sha256", name="pk_reconciliation_runs"),
        sa.CheckConstraint(
            "reconciliation_run_sha256 ~ '^[0-9a-f]{64}$' "
            "AND reconciliation_input_sha256 ~ '^[0-9a-f]{64}$' "
            "AND reconciliation_policy_version = 'ORDER_RECONCILIATION_V1' AND finding_count >= 0",
            name="ck_reconciliation_runs_identity_policy",
        ),
        sa.CheckConstraint(
            "octet_length(canonical_input) > 0 AND octet_length(canonical_run) > 0",
            name="ck_reconciliation_runs_canonical",
        ),
        schema=SCHEMA,
    )
    op.create_table(
        "reconciliation_findings",
        sa.Column("reconciliation_run_sha256", sa.Text(), nullable=False),
        sa.Column("finding_index", sa.BigInteger(), nullable=False),
        sa.Column("order_sha256", sa.Text(), nullable=True),
        sa.Column("finding_type", sa.Text(), nullable=False),
        sa.Column("external_order_id", sa.Text(), nullable=True),
        sa.Column("canonical_finding", sa.LargeBinary(), nullable=False),
        sa.PrimaryKeyConstraint(
            "reconciliation_run_sha256", "finding_index", name="pk_reconciliation_findings"
        ),
        sa.ForeignKeyConstraint(
            ["reconciliation_run_sha256"],
            ["market_data.reconciliation_runs.reconciliation_run_sha256"],
            name="fk_reconciliation_findings_run",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["order_sha256"],
            ["market_data.oms_orders.order_sha256"],
            name="fk_reconciliation_findings_order",
            ondelete="RESTRICT",
        ),
        sa.CheckConstraint(
            "finding_index > 0 AND finding_type IN ('MATCHED', 'EXTERNAL_MISSING', "
            "'EXTERNAL_ORPHAN', "
            "'STATE_MISMATCH', 'QUANTITY_MISMATCH', 'FILL_MISMATCH', 'UNKNOWN_UNRESOLVED', "
            "'UNKNOWN_RESOLVED') AND ((finding_type = 'EXTERNAL_ORPHAN' AND order_sha256 IS NULL) "
            "OR (finding_type <> 'EXTERNAL_ORPHAN' AND order_sha256 IS NOT NULL))",
            name="ck_reconciliation_findings_type_identity",
        ),
        sa.CheckConstraint(
            "octet_length(canonical_finding) > 0", name="ck_reconciliation_findings_canonical"
        ),
        schema=SCHEMA,
    )
    op.execute(
        """
        CREATE FUNCTION market_data.reject_trading_record_mutation()
        RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            RAISE EXCEPTION 'Phase 9 Trading Core records are immutable and append-only';
        END;
        $$
        """
    )
    for table_name in (
        "reconciliation_findings",
        "reconciliation_runs",
        "oms_events",
        "oms_orders",
        "trading_risk_decisions",
        "trading_intents",
        "trading_batches",
    ):
        op.execute(
            f"CREATE TRIGGER trg_{table_name}_immutable BEFORE UPDATE OR DELETE "
            f"ON market_data.{table_name} FOR EACH ROW "
            "EXECUTE FUNCTION market_data.reject_trading_record_mutation()"
        )
        op.execute(f"REVOKE ALL PRIVILEGES ON market_data.{table_name} FROM PUBLIC")
        op.execute(f"ALTER TABLE market_data.{table_name} ENABLE ROW LEVEL SECURITY")


def downgrade() -> None:
    """Refuse to remove Trading Core authority after any records have been published."""

    op.execute(
        """
        DO $$
        BEGIN
            IF EXISTS (SELECT 1 FROM market_data.reconciliation_findings)
               OR EXISTS (SELECT 1 FROM market_data.reconciliation_runs)
               OR EXISTS (SELECT 1 FROM market_data.oms_events)
               OR EXISTS (SELECT 1 FROM market_data.oms_orders)
               OR EXISTS (SELECT 1 FROM market_data.trading_risk_decisions)
               OR EXISTS (SELECT 1 FROM market_data.trading_intents)
               OR EXISTS (SELECT 1 FROM market_data.trading_batches) THEN
                RAISE EXCEPTION 'cannot downgrade while Phase 9 Trading Core records exist';
            END IF;
        END;
        $$
        """
    )
    for table_name in (
        "reconciliation_findings",
        "reconciliation_runs",
        "oms_events",
        "oms_orders",
        "trading_risk_decisions",
        "trading_intents",
        "trading_batches",
    ):
        op.execute(f"DROP TRIGGER trg_{table_name}_immutable ON market_data.{table_name}")
        op.drop_table(table_name, schema=SCHEMA)
    op.execute("DROP FUNCTION market_data.reject_trading_record_mutation()")
    op.drop_constraint(
        "uq_portfolio_rebalance_deltas_exact_delta",
        "portfolio_rebalance_deltas",
        schema=SCHEMA,
        type_="unique",
    )
