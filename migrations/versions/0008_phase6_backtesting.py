"""Persist immutable bounded Phase 6 backtest runs, steps, and fills."""

import sqlalchemy as sa
from alembic import op

revision = "0008_phase6_backtesting"
down_revision = "0007_phase5_ranking"
branch_labels = None
depends_on = None

SCHEMA = "market_data"


def upgrade() -> None:
    """Create exact Backtest publication tables and append-only guards."""

    op.create_table(
        "backtest_runs",
        sa.Column("backtest_result_sha256", sa.Text(), nullable=False),
        sa.Column("backtest_id", sa.Text(), nullable=False),
        sa.Column("backtest_version", sa.Text(), nullable=False),
        sa.Column("definition_sha256", sa.Text(), nullable=False),
        sa.Column("canonical_definition", sa.LargeBinary(), nullable=False),
        sa.Column("ranking_sequence_sha256", sa.Text(), nullable=False),
        sa.Column("canonical_ranking_sequence", sa.LargeBinary(), nullable=False),
        sa.Column("result_grade", sa.Text(), nullable=False),
        sa.Column("step_count", sa.BigInteger(), nullable=False),
        sa.Column("canonical_result", sa.LargeBinary(), nullable=False),
        sa.Column("overall_metrics_sha256", sa.Text(), nullable=False),
        sa.Column("is_metrics_sha256", sa.Text(), nullable=False),
        sa.Column("oos_metrics_sha256", sa.Text(), nullable=False),
        sa.Column("publication_state", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("published_at", sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("backtest_result_sha256", name="pk_backtest_runs"),
        sa.UniqueConstraint(
            "backtest_id", "backtest_version", name="uq_backtest_runs_logical_identity"
        ),
        sa.CheckConstraint(
            "backtest_result_sha256 ~ '^[0-9a-f]{64}$' "
            "AND definition_sha256 ~ '^[0-9a-f]{64}$' "
            "AND ranking_sequence_sha256 ~ '^[0-9a-f]{64}$' "
            "AND overall_metrics_sha256 ~ '^[0-9a-f]{64}$' "
            "AND is_metrics_sha256 ~ '^[0-9a-f]{64}$' "
            "AND oos_metrics_sha256 ~ '^[0-9a-f]{64}$'",
            name="ck_backtest_runs_hashes",
        ),
        sa.CheckConstraint(
            "btrim(backtest_id) <> '' AND btrim(backtest_version) <> ''",
            name="ck_backtest_runs_identity",
        ),
        sa.CheckConstraint(
            "result_grade = 'BOUNDED_SYNTHETIC_BACKTEST'",
            name="ck_backtest_runs_restricted_grade",
        ),
        sa.CheckConstraint("step_count >= 2", name="ck_backtest_runs_step_count"),
        sa.CheckConstraint(
            "octet_length(canonical_definition) > 0 "
            "AND octet_length(canonical_ranking_sequence) > 0 "
            "AND octet_length(canonical_result) > 0",
            name="ck_backtest_runs_canonical_bytes",
        ),
        sa.CheckConstraint(
            "(publication_state = 'DRAFT' AND published_at IS NULL) OR "
            "(publication_state = 'PUBLISHED' AND published_at IS NOT NULL)",
            name="ck_backtest_runs_publication_state",
        ),
        schema=SCHEMA,
    )
    op.create_table(
        "backtest_steps",
        sa.Column("backtest_result_sha256", sa.Text(), nullable=False),
        sa.Column("step_index", sa.BigInteger(), nullable=False),
        sa.Column("signal_ranking_snapshot_sha256", sa.Text(), nullable=False),
        sa.Column("signal_date", sa.Date(), nullable=False),
        sa.Column("execution_ranking_snapshot_sha256", sa.Text(), nullable=False),
        sa.Column("execution_date", sa.Date(), nullable=False),
        sa.Column("split", sa.Text(), nullable=False),
        sa.Column("execution_research_run_id", sa.Uuid(), nullable=False),
        sa.Column("execution_input_pin_sha256", sa.Text(), nullable=False),
        sa.Column("execution_dataset_id", sa.Text(), nullable=False),
        sa.Column("execution_dataset_version", sa.Text(), nullable=False),
        sa.Column("execution_manifest_sha256", sa.Text(), nullable=False),
        sa.Column("execution_materialization_sha256", sa.Text(), nullable=False),
        sa.Column("selected_count", sa.BigInteger(), nullable=False),
        sa.Column("fill_count", sa.BigInteger(), nullable=False),
        sa.Column("gross_numerator", sa.Text(), nullable=False),
        sa.Column("gross_denominator", sa.Text(), nullable=False),
        sa.Column("cost_numerator", sa.Text(), nullable=False),
        sa.Column("cost_denominator", sa.Text(), nullable=False),
        sa.Column("net_numerator", sa.Text(), nullable=False),
        sa.Column("net_denominator", sa.Text(), nullable=False),
        sa.Column("equity_before_numerator", sa.Text(), nullable=False),
        sa.Column("equity_before_denominator", sa.Text(), nullable=False),
        sa.Column("equity_after_numerator", sa.Text(), nullable=False),
        sa.Column("equity_after_denominator", sa.Text(), nullable=False),
        sa.Column("cumulative_numerator", sa.Text(), nullable=False),
        sa.Column("cumulative_denominator", sa.Text(), nullable=False),
        sa.Column("peak_numerator", sa.Text(), nullable=False),
        sa.Column("peak_denominator", sa.Text(), nullable=False),
        sa.Column("drawdown_numerator", sa.Text(), nullable=False),
        sa.Column("drawdown_denominator", sa.Text(), nullable=False),
        sa.Column("step_sha256", sa.Text(), nullable=False),
        sa.Column("canonical_step", sa.LargeBinary(), nullable=False),
        sa.PrimaryKeyConstraint("backtest_result_sha256", "step_index", name="pk_backtest_steps"),
        sa.ForeignKeyConstraint(
            ["backtest_result_sha256"],
            ["market_data.backtest_runs.backtest_result_sha256"],
            name="fk_backtest_steps_run",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["signal_ranking_snapshot_sha256"],
            ["market_data.ranking_snapshots.ranking_snapshot_sha256"],
            name="fk_backtest_steps_signal_ranking",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["execution_ranking_snapshot_sha256"],
            ["market_data.ranking_snapshots.ranking_snapshot_sha256"],
            name="fk_backtest_steps_execution_ranking",
            ondelete="RESTRICT",
        ),
        sa.CheckConstraint(
            "step_index > 0 AND signal_date < execution_date", name="ck_backtest_steps_order"
        ),
        sa.CheckConstraint(
            "split IN ('IN_SAMPLE', 'OUT_OF_SAMPLE')", name="ck_backtest_steps_split"
        ),
        sa.CheckConstraint(
            "btrim(execution_dataset_id) <> '' AND btrim(execution_dataset_version) <> ''",
            name="ck_backtest_steps_dataset_identity",
        ),
        sa.CheckConstraint(
            "execution_input_pin_sha256 ~ '^[0-9a-f]{64}$' "
            "AND execution_manifest_sha256 ~ '^[0-9a-f]{64}$' "
            "AND execution_materialization_sha256 ~ '^[0-9a-f]{64}$' "
            "AND step_sha256 ~ '^[0-9a-f]{64}$'",
            name="ck_backtest_steps_hashes",
        ),
        sa.CheckConstraint(
            "selected_count > 0 AND fill_count = selected_count",
            name="ck_backtest_steps_fill_counts",
        ),
        sa.CheckConstraint(
            "gross_denominator ~ '^[1-9][0-9]*$' "
            "AND cost_denominator ~ '^[1-9][0-9]*$' "
            "AND net_denominator ~ '^[1-9][0-9]*$' "
            "AND equity_before_denominator ~ '^[1-9][0-9]*$' "
            "AND equity_after_denominator ~ '^[1-9][0-9]*$' "
            "AND cumulative_denominator ~ '^[1-9][0-9]*$' "
            "AND peak_denominator ~ '^[1-9][0-9]*$' "
            "AND drawdown_denominator ~ '^[1-9][0-9]*$'",
            name="ck_backtest_steps_rational_denominators",
        ),
        sa.CheckConstraint("octet_length(canonical_step) > 0", name="ck_backtest_steps_canonical"),
        schema=SCHEMA,
    )
    op.create_table(
        "backtest_fills",
        sa.Column("backtest_result_sha256", sa.Text(), nullable=False),
        sa.Column("step_index", sa.BigInteger(), nullable=False),
        sa.Column("signal_ranking_snapshot_sha256", sa.Text(), nullable=False),
        sa.Column("market", sa.Text(), nullable=False),
        sa.Column("short_code", sa.Text(), nullable=False),
        sa.Column("signal_rank", sa.BigInteger(), nullable=False),
        sa.Column("target_weight_numerator", sa.Text(), nullable=False),
        sa.Column("target_weight_denominator", sa.Text(), nullable=False),
        sa.Column("entry_open", sa.Text(), nullable=False),
        sa.Column("exit_close", sa.Text(), nullable=False),
        sa.Column("entry_cost_bps", sa.Text(), nullable=False),
        sa.Column("exit_cost_bps", sa.Text(), nullable=False),
        sa.Column("price_evidence_sha256", sa.Text(), nullable=False),
        sa.Column("gross_numerator", sa.Text(), nullable=False),
        sa.Column("gross_denominator", sa.Text(), nullable=False),
        sa.Column("cost_numerator", sa.Text(), nullable=False),
        sa.Column("cost_denominator", sa.Text(), nullable=False),
        sa.Column("net_numerator", sa.Text(), nullable=False),
        sa.Column("net_denominator", sa.Text(), nullable=False),
        sa.Column("fill_sha256", sa.Text(), nullable=False),
        sa.Column("canonical_fill", sa.LargeBinary(), nullable=False),
        sa.PrimaryKeyConstraint(
            "backtest_result_sha256",
            "step_index",
            "market",
            "short_code",
            name="pk_backtest_fills",
        ),
        sa.ForeignKeyConstraint(
            ["backtest_result_sha256", "step_index"],
            [
                "market_data.backtest_steps.backtest_result_sha256",
                "market_data.backtest_steps.step_index",
            ],
            name="fk_backtest_fills_step",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["signal_ranking_snapshot_sha256", "market", "short_code"],
            [
                "market_data.ranking_entries.ranking_snapshot_sha256",
                "market_data.ranking_entries.market",
                "market_data.ranking_entries.short_code",
            ],
            name="fk_backtest_fills_signal_ranking_entry",
            ondelete="RESTRICT",
        ),
        sa.CheckConstraint(
            "btrim(market) <> '' AND btrim(short_code) <> '' AND signal_rank > 0",
            name="ck_backtest_fills_security_identity",
        ),
        sa.CheckConstraint(
            "target_weight_numerator ~ '^[1-9][0-9]*$' "
            "AND target_weight_denominator ~ '^[1-9][0-9]*$' "
            "AND entry_open ~ '^[1-9][0-9]*$' AND exit_close ~ '^[1-9][0-9]*$'",
            name="ck_backtest_fills_positive_exact_values",
        ),
        sa.CheckConstraint(
            "entry_cost_bps ~ '^(0|[1-9][0-9]*)$' AND exit_cost_bps ~ '^(0|[1-9][0-9]*)$'",
            name="ck_backtest_fills_costs",
        ),
        sa.CheckConstraint(
            "price_evidence_sha256 ~ '^[0-9a-f]{64}$' AND fill_sha256 ~ '^[0-9a-f]{64}$'",
            name="ck_backtest_fills_hashes",
        ),
        sa.CheckConstraint(
            "gross_denominator ~ '^[1-9][0-9]*$' "
            "AND cost_denominator ~ '^[1-9][0-9]*$' "
            "AND net_denominator ~ '^[1-9][0-9]*$'",
            name="ck_backtest_fills_rational_denominators",
        ),
        sa.CheckConstraint("octet_length(canonical_fill) > 0", name="ck_backtest_fills_canonical"),
        schema=SCHEMA,
    )
    op.create_index(
        "ix_backtest_steps_execution_date",
        "backtest_steps",
        ["execution_date", "split"],
        schema=SCHEMA,
    )
    op.create_index(
        "ix_backtest_fills_signal_security",
        "backtest_fills",
        ["signal_ranking_snapshot_sha256", "market", "short_code"],
        schema=SCHEMA,
    )

    op.execute(
        """
        CREATE FUNCTION market_data.reject_published_backtest_run_mutation()
        RETURNS trigger LANGUAGE plpgsql AS $$
        DECLARE
            actual_steps BIGINT;
            expected_fills BIGINT;
            actual_fills BIGINT;
            first_step BIGINT;
            last_step BIGINT;
        BEGIN
            IF TG_OP = 'INSERT' THEN
                IF NEW.publication_state <> 'DRAFT' OR NEW.published_at IS NOT NULL THEN
                    RAISE EXCEPTION 'backtest runs must be inserted as drafts';
                END IF;
                RETURN NEW;
            END IF;
            IF OLD.publication_state = 'PUBLISHED' THEN
                RAISE EXCEPTION 'published backtest runs are immutable';
            END IF;
            IF TG_OP = 'DELETE' THEN
                RETURN OLD;
            END IF;
            IF NEW.publication_state <> 'PUBLISHED'
               OR NEW.published_at IS NULL
               OR (to_jsonb(NEW) - 'publication_state' - 'published_at')
                  <> (to_jsonb(OLD) - 'publication_state' - 'published_at') THEN
                RAISE EXCEPTION 'backtest draft may only be published';
            END IF;
            SELECT count(*), coalesce(sum(fill_count), 0), min(step_index), max(step_index)
              INTO actual_steps, expected_fills, first_step, last_step
              FROM market_data.backtest_steps
             WHERE backtest_result_sha256 = NEW.backtest_result_sha256;
            SELECT count(*) INTO actual_fills
              FROM market_data.backtest_fills
             WHERE backtest_result_sha256 = NEW.backtest_result_sha256;
            IF actual_steps <> NEW.step_count
               OR first_step <> 1
               OR last_step <> NEW.step_count
               OR actual_fills <> expected_fills THEN
                RAISE EXCEPTION 'backtest publication requires complete ordered steps and fills';
            END IF;
            RETURN NEW;
        END;
        $$
        """
    )
    op.execute(
        """
        CREATE FUNCTION market_data.reject_published_backtest_child_mutation()
        RETURNS trigger LANGUAGE plpgsql AS $$
        DECLARE
            old_state TEXT;
            new_state TEXT;
        BEGIN
            IF TG_OP <> 'INSERT' THEN
                SELECT publication_state INTO old_state
                  FROM market_data.backtest_runs
                 WHERE backtest_result_sha256 = OLD.backtest_result_sha256
                 FOR UPDATE;
                IF old_state = 'PUBLISHED' THEN
                    RAISE EXCEPTION 'published backtest steps and fills are immutable';
                END IF;
            END IF;
            IF TG_OP <> 'DELETE' THEN
                SELECT publication_state INTO new_state
                  FROM market_data.backtest_runs
                 WHERE backtest_result_sha256 = NEW.backtest_result_sha256
                 FOR UPDATE;
                IF new_state <> 'DRAFT' THEN
                    RAISE EXCEPTION 'backtest children require a draft run';
                END IF;
            END IF;
            IF TG_OP = 'DELETE' THEN
                RETURN OLD;
            END IF;
            RETURN NEW;
        END;
        $$
        """
    )
    op.execute(
        """
        CREATE TRIGGER trg_backtest_runs_immutable_published
        BEFORE INSERT OR UPDATE OR DELETE ON market_data.backtest_runs
        FOR EACH ROW EXECUTE FUNCTION market_data.reject_published_backtest_run_mutation()
        """
    )
    for table in ("backtest_steps", "backtest_fills"):
        op.execute(
            f"""
            CREATE TRIGGER trg_{table}_immutable_published
            BEFORE INSERT OR UPDATE OR DELETE ON market_data.{table}
            FOR EACH ROW EXECUTE FUNCTION market_data.reject_published_backtest_child_mutation()
            """
        )
    for table in ("backtest_runs", "backtest_steps", "backtest_fills"):
        op.execute(f"REVOKE ALL PRIVILEGES ON market_data.{table} FROM PUBLIC")
        op.execute(f"ALTER TABLE market_data.{table} ENABLE ROW LEVEL SECURITY")


def downgrade() -> None:
    """Keep immutable Backtest identities once a publication exists."""

    op.execute(
        """
        DO $$
        BEGIN
            IF EXISTS (SELECT 1 FROM market_data.backtest_fills)
               OR EXISTS (SELECT 1 FROM market_data.backtest_steps)
               OR EXISTS (SELECT 1 FROM market_data.backtest_runs) THEN
                RAISE EXCEPTION 'cannot downgrade while Phase 6 backtest records exist';
            END IF;
        END;
        $$
        """
    )
    for table in ("backtest_steps", "backtest_fills"):
        op.execute(f"DROP TRIGGER trg_{table}_immutable_published ON market_data.{table}")
    op.execute("DROP TRIGGER trg_backtest_runs_immutable_published ON market_data.backtest_runs")
    op.execute("DROP FUNCTION market_data.reject_published_backtest_child_mutation()")
    op.execute("DROP FUNCTION market_data.reject_published_backtest_run_mutation()")
    op.drop_index("ix_backtest_fills_signal_security", table_name="backtest_fills", schema=SCHEMA)
    op.drop_index("ix_backtest_steps_execution_date", table_name="backtest_steps", schema=SCHEMA)
    op.drop_table("backtest_fills", schema=SCHEMA)
    op.drop_table("backtest_steps", schema=SCHEMA)
    op.drop_table("backtest_runs", schema=SCHEMA)
