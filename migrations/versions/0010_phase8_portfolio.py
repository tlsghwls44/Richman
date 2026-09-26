"""Persist immutable integer Portfolio targets and rebalance deltas."""

import sqlalchemy as sa
from alembic import op

revision = "0010_phase8_portfolio"
down_revision = "0009_phase7_sector_regime"
branch_labels = None
depends_on = None

SCHEMA = "market_data"


def upgrade() -> None:
    """Add Ranking/Sector-bound Portfolio construction and target transitions."""

    op.create_table(
        "portfolio_snapshots",
        sa.Column("portfolio_snapshot_sha256", sa.Text(), nullable=False),
        sa.Column("portfolio_id", sa.Text(), nullable=False),
        sa.Column("portfolio_version", sa.Text(), nullable=False),
        sa.Column("as_of_date", sa.Date(), nullable=False),
        sa.Column("definition_sha256", sa.Text(), nullable=False),
        sa.Column("canonical_definition", sa.LargeBinary(), nullable=False),
        sa.Column("ranking_snapshot_sha256", sa.Text(), nullable=False),
        sa.Column("sector_regime_snapshot_sha256", sa.Text(), nullable=False),
        sa.Column("previous_portfolio_snapshot_sha256", sa.Text(), nullable=True),
        sa.Column("dataset_id", sa.Text(), nullable=False),
        sa.Column("dataset_version", sa.Text(), nullable=False),
        sa.Column("manifest_sha256", sa.Text(), nullable=False),
        sa.Column("materialization_sha256", sa.Text(), nullable=False),
        sa.Column("universe_id", sa.Text(), nullable=False),
        sa.Column("universe_version", sa.Text(), nullable=False),
        sa.Column("pretrade_equity_krw", sa.Text(), nullable=False),
        sa.Column("previous_cash_krw", sa.Text(), nullable=True),
        sa.Column("investable_budget_krw", sa.Text(), nullable=False),
        sa.Column("ending_cash_krw", sa.Text(), nullable=False),
        sa.Column("cash_weight_numerator", sa.Text(), nullable=False),
        sa.Column("cash_weight_denominator", sa.Text(), nullable=False),
        sa.Column("gross_trade_notional_krw", sa.Text(), nullable=False),
        sa.Column("turnover_numerator", sa.Text(), nullable=False),
        sa.Column("turnover_denominator", sa.Text(), nullable=False),
        sa.Column("holding_count", sa.BigInteger(), nullable=False),
        sa.Column("delta_count", sa.BigInteger(), nullable=False),
        sa.Column("result_grade", sa.Text(), nullable=False),
        sa.Column("canonical_snapshot", sa.LargeBinary(), nullable=False),
        sa.Column("publication_state", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("published_at", sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("portfolio_snapshot_sha256", name="pk_portfolio_snapshots"),
        sa.UniqueConstraint(
            "portfolio_id",
            "portfolio_version",
            "as_of_date",
            name="uq_portfolio_snapshots_logical_date",
        ),
        sa.UniqueConstraint(
            "portfolio_snapshot_sha256",
            "ranking_snapshot_sha256",
            "sector_regime_snapshot_sha256",
            name="uq_portfolio_snapshots_exact_authority",
        ),
        sa.ForeignKeyConstraint(
            ["ranking_snapshot_sha256"],
            ["market_data.ranking_snapshots.ranking_snapshot_sha256"],
            name="fk_portfolio_snapshots_ranking",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["sector_regime_snapshot_sha256", "ranking_snapshot_sha256", "as_of_date"],
            [
                "market_data.sector_regime_snapshots.sector_regime_snapshot_sha256",
                "market_data.sector_regime_snapshots.ranking_snapshot_sha256",
                "market_data.sector_regime_snapshots.as_of_date",
            ],
            name="fk_portfolio_snapshots_exact_sector_ranking_date",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["previous_portfolio_snapshot_sha256"],
            ["market_data.portfolio_snapshots.portfolio_snapshot_sha256"],
            name="fk_portfolio_snapshots_previous",
            ondelete="RESTRICT",
        ),
        sa.CheckConstraint(
            "portfolio_snapshot_sha256 ~ '^[0-9a-f]{64}$' "
            "AND definition_sha256 ~ '^[0-9a-f]{64}$' "
            "AND manifest_sha256 ~ '^[0-9a-f]{64}$' "
            "AND materialization_sha256 ~ '^[0-9a-f]{64}$'",
            name="ck_portfolio_snapshots_hashes",
        ),
        sa.CheckConstraint(
            "btrim(portfolio_id) <> '' AND btrim(portfolio_version) <> '' "
            "AND btrim(dataset_id) <> '' AND btrim(dataset_version) <> '' "
            "AND btrim(universe_id) <> '' AND btrim(universe_version) <> ''",
            name="ck_portfolio_snapshots_identity",
        ),
        sa.CheckConstraint(
            "pretrade_equity_krw ~ '^[1-9][0-9]*$' "
            "AND (previous_cash_krw IS NULL OR previous_cash_krw ~ '^(0|[1-9][0-9]*)$') "
            "AND investable_budget_krw ~ '^(0|[1-9][0-9]*)$' "
            "AND ending_cash_krw ~ '^(0|[1-9][0-9]*)$' "
            "AND gross_trade_notional_krw ~ '^(0|[1-9][0-9]*)$' "
            "AND cash_weight_numerator ~ '^(0|[1-9][0-9]*)$' "
            "AND cash_weight_denominator ~ '^[1-9][0-9]*$' "
            "AND turnover_numerator ~ '^(0|[1-9][0-9]*)$' "
            "AND turnover_denominator ~ '^[1-9][0-9]*$'",
            name="ck_portfolio_snapshots_exact_values",
        ),
        sa.CheckConstraint(
            "holding_count > 0 AND delta_count >= holding_count "
            "AND result_grade = 'BOUNDED_RESEARCH_PORTFOLIO'",
            name="ck_portfolio_snapshots_counts_grade",
        ),
        sa.CheckConstraint(
            "octet_length(canonical_definition) > 0 AND octet_length(canonical_snapshot) > 0",
            name="ck_portfolio_snapshots_canonical_nonempty",
        ),
        sa.CheckConstraint(
            "(publication_state = 'DRAFT' AND published_at IS NULL) OR "
            "(publication_state = 'PUBLISHED' AND published_at IS NOT NULL)",
            name="ck_portfolio_snapshots_publication_state",
        ),
        schema=SCHEMA,
    )
    op.create_table(
        "portfolio_holdings",
        sa.Column("portfolio_snapshot_sha256", sa.Text(), nullable=False),
        sa.Column("ranking_snapshot_sha256", sa.Text(), nullable=False),
        sa.Column("sector_regime_snapshot_sha256", sa.Text(), nullable=False),
        sa.Column("market", sa.Text(), nullable=False),
        sa.Column("short_code", sa.Text(), nullable=False),
        sa.Column("standard_code", sa.Text(), nullable=False),
        sa.Column("signal_rank", sa.BigInteger(), nullable=False),
        sa.Column("source_ranking_entry_sha256", sa.Text(), nullable=False),
        sa.Column("source_sector_label", sa.Text(), nullable=False),
        sa.Column("sector_assignment_sha256", sa.Text(), nullable=False),
        sa.Column("reference_close_krw", sa.Text(), nullable=False),
        sa.Column("daily_evidence_sha256", sa.Text(), nullable=False),
        sa.Column("target_quantity", sa.Text(), nullable=False),
        sa.Column("holding_value_krw", sa.Text(), nullable=False),
        sa.Column("realized_weight_numerator", sa.Text(), nullable=False),
        sa.Column("realized_weight_denominator", sa.Text(), nullable=False),
        sa.Column("holding_sha256", sa.Text(), nullable=False),
        sa.Column("canonical_holding", sa.LargeBinary(), nullable=False),
        sa.PrimaryKeyConstraint(
            "portfolio_snapshot_sha256", "market", "short_code", name="pk_portfolio_holdings"
        ),
        sa.ForeignKeyConstraint(
            [
                "portfolio_snapshot_sha256",
                "ranking_snapshot_sha256",
                "sector_regime_snapshot_sha256",
            ],
            [
                "market_data.portfolio_snapshots.portfolio_snapshot_sha256",
                "market_data.portfolio_snapshots.ranking_snapshot_sha256",
                "market_data.portfolio_snapshots.sector_regime_snapshot_sha256",
            ],
            name="fk_portfolio_holdings_snapshot_authority",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["ranking_snapshot_sha256", "market", "short_code"],
            [
                "market_data.ranking_entries.ranking_snapshot_sha256",
                "market_data.ranking_entries.market",
                "market_data.ranking_entries.short_code",
            ],
            name="fk_portfolio_holdings_exact_ranking_entry",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["sector_regime_snapshot_sha256", "market", "short_code"],
            [
                "market_data.sector_assignments.sector_regime_snapshot_sha256",
                "market_data.sector_assignments.market",
                "market_data.sector_assignments.short_code",
            ],
            name="fk_portfolio_holdings_exact_sector_assignment",
            ondelete="RESTRICT",
        ),
        sa.CheckConstraint(
            "market IN ('KOSPI', 'KOSDAQ') AND btrim(short_code) <> '' "
            "AND btrim(standard_code) <> '' AND btrim(source_sector_label) <> '' "
            "AND signal_rank > 0",
            name="ck_portfolio_holdings_security_identity",
        ),
        sa.CheckConstraint(
            "source_ranking_entry_sha256 ~ '^[0-9a-f]{64}$' "
            "AND sector_assignment_sha256 ~ '^[0-9a-f]{64}$' "
            "AND daily_evidence_sha256 ~ '^[0-9a-f]{64}$' "
            "AND holding_sha256 ~ '^[0-9a-f]{64}$'",
            name="ck_portfolio_holdings_hashes",
        ),
        sa.CheckConstraint(
            "reference_close_krw ~ '^[1-9][0-9]*$' "
            "AND target_quantity ~ '^[1-9][0-9]*$' "
            "AND holding_value_krw ~ '^[1-9][0-9]*$' "
            "AND realized_weight_numerator ~ '^[1-9][0-9]*$' "
            "AND realized_weight_denominator ~ '^[1-9][0-9]*$'",
            name="ck_portfolio_holdings_exact_values",
        ),
        sa.CheckConstraint(
            "octet_length(canonical_holding) > 0", name="ck_portfolio_holdings_canonical"
        ),
        schema=SCHEMA,
    )
    op.create_table(
        "portfolio_rebalance_deltas",
        sa.Column("portfolio_snapshot_sha256", sa.Text(), nullable=False),
        sa.Column("previous_portfolio_snapshot_sha256", sa.Text(), nullable=True),
        sa.Column("market", sa.Text(), nullable=False),
        sa.Column("short_code", sa.Text(), nullable=False),
        sa.Column("current_quantity", sa.Text(), nullable=False),
        sa.Column("target_quantity", sa.Text(), nullable=False),
        sa.Column("quantity_delta", sa.Text(), nullable=False),
        sa.Column("reference_close_krw", sa.Text(), nullable=False),
        sa.Column("daily_evidence_sha256", sa.Text(), nullable=False),
        sa.Column("absolute_delta_notional_krw", sa.Text(), nullable=False),
        sa.Column("delta_sha256", sa.Text(), nullable=False),
        sa.Column("canonical_delta", sa.LargeBinary(), nullable=False),
        sa.PrimaryKeyConstraint(
            "portfolio_snapshot_sha256",
            "market",
            "short_code",
            name="pk_portfolio_rebalance_deltas",
        ),
        sa.ForeignKeyConstraint(
            ["portfolio_snapshot_sha256"],
            ["market_data.portfolio_snapshots.portfolio_snapshot_sha256"],
            name="fk_portfolio_rebalance_deltas_snapshot",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["previous_portfolio_snapshot_sha256", "market", "short_code"],
            [
                "market_data.portfolio_holdings.portfolio_snapshot_sha256",
                "market_data.portfolio_holdings.market",
                "market_data.portfolio_holdings.short_code",
            ],
            name="fk_portfolio_rebalance_deltas_previous_holding",
            ondelete="RESTRICT",
        ),
        sa.CheckConstraint(
            "market IN ('KOSPI', 'KOSDAQ') AND btrim(short_code) <> ''",
            name="ck_portfolio_rebalance_deltas_identity",
        ),
        sa.CheckConstraint(
            "current_quantity ~ '^(0|[1-9][0-9]*)$' "
            "AND target_quantity ~ '^(0|[1-9][0-9]*)$' "
            "AND quantity_delta ~ '^(0|[1-9][0-9]*|-[1-9][0-9]*)$' "
            "AND reference_close_krw ~ '^[1-9][0-9]*$' "
            "AND absolute_delta_notional_krw ~ '^(0|[1-9][0-9]*)$'",
            name="ck_portfolio_rebalance_deltas_exact_values",
        ),
        sa.CheckConstraint(
            "daily_evidence_sha256 ~ '^[0-9a-f]{64}$' AND delta_sha256 ~ '^[0-9a-f]{64}$'",
            name="ck_portfolio_rebalance_deltas_hashes",
        ),
        sa.CheckConstraint(
            "octet_length(canonical_delta) > 0", name="ck_portfolio_rebalance_deltas_canonical"
        ),
        schema=SCHEMA,
    )
    op.execute(
        """
        CREATE FUNCTION market_data.reject_published_portfolio_snapshot_mutation()
        RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            IF TG_OP = 'INSERT' THEN
                IF NEW.publication_state <> 'DRAFT' OR NEW.published_at IS NOT NULL THEN
                    RAISE EXCEPTION 'portfolio snapshots must be inserted as drafts';
                END IF;
                RETURN NEW;
            END IF;
            IF OLD.publication_state = 'PUBLISHED' THEN
                RAISE EXCEPTION 'published portfolio snapshots are immutable';
            END IF;
            IF TG_OP = 'DELETE' THEN
                RETURN OLD;
            END IF;
            IF NEW.publication_state <> 'PUBLISHED'
               OR NEW.published_at IS NULL
               OR (to_jsonb(NEW) - 'publication_state' - 'published_at')
                  <> (to_jsonb(OLD) - 'publication_state' - 'published_at') THEN
                RAISE EXCEPTION 'portfolio draft may only be published';
            END IF;
            RETURN NEW;
        END;
        $$
        """
    )
    op.execute(
        """
        CREATE FUNCTION market_data.reject_published_portfolio_child_mutation()
        RETURNS trigger LANGUAGE plpgsql AS $$
        DECLARE
            old_state TEXT;
            new_state TEXT;
        BEGIN
            IF TG_OP <> 'INSERT' THEN
                SELECT publication_state INTO old_state
                  FROM market_data.portfolio_snapshots
                 WHERE portfolio_snapshot_sha256 = OLD.portfolio_snapshot_sha256
                 FOR UPDATE;
                IF old_state <> 'DRAFT' THEN
                    RAISE EXCEPTION 'published portfolio holdings and deltas are immutable';
                END IF;
            END IF;
            IF TG_OP <> 'DELETE' THEN
                SELECT publication_state INTO new_state
                  FROM market_data.portfolio_snapshots
                 WHERE portfolio_snapshot_sha256 = NEW.portfolio_snapshot_sha256
                 FOR UPDATE;
                IF new_state <> 'DRAFT' THEN
                    RAISE EXCEPTION 'portfolio children require a draft snapshot';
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
        CREATE FUNCTION market_data.require_complete_portfolio_publication()
        RETURNS trigger LANGUAGE plpgsql AS $$
        DECLARE
            actual_holdings BIGINT;
            actual_deltas BIGINT;
        BEGIN
            IF OLD.publication_state = 'DRAFT' AND NEW.publication_state = 'PUBLISHED' THEN
                SELECT count(*) INTO actual_holdings
                  FROM market_data.portfolio_holdings
                 WHERE portfolio_snapshot_sha256 = NEW.portfolio_snapshot_sha256;
                SELECT count(*) INTO actual_deltas
                  FROM market_data.portfolio_rebalance_deltas
                 WHERE portfolio_snapshot_sha256 = NEW.portfolio_snapshot_sha256;
                IF actual_holdings <> NEW.holding_count OR actual_deltas <> NEW.delta_count THEN
                    RAISE EXCEPTION 'cannot publish an incomplete portfolio snapshot';
                END IF;
            END IF;
            RETURN NEW;
        END;
        $$
        """
    )
    op.execute(
        """
        CREATE TRIGGER trg_portfolio_snapshots_immutable_published
        BEFORE INSERT OR UPDATE OR DELETE ON market_data.portfolio_snapshots
        FOR EACH ROW EXECUTE FUNCTION market_data.reject_published_portfolio_snapshot_mutation()
        """
    )
    op.execute(
        """
        CREATE TRIGGER trg_portfolio_snapshots_complete_publication
        AFTER UPDATE OF publication_state ON market_data.portfolio_snapshots
        FOR EACH ROW EXECUTE FUNCTION market_data.require_complete_portfolio_publication()
        """
    )
    for table in ("portfolio_holdings", "portfolio_rebalance_deltas"):
        op.execute(
            f"""
            CREATE TRIGGER trg_{table}_immutable_published
            BEFORE INSERT OR UPDATE OR DELETE ON market_data.{table}
            FOR EACH ROW EXECUTE FUNCTION market_data.reject_published_portfolio_child_mutation()
            """
        )
    for table in ("portfolio_snapshots", "portfolio_holdings", "portfolio_rebalance_deltas"):
        op.execute(f"REVOKE ALL PRIVILEGES ON market_data.{table} FROM PUBLIC")
        op.execute(f"ALTER TABLE market_data.{table} ENABLE ROW LEVEL SECURITY")


def downgrade() -> None:
    """Refuse to erase immutable Portfolio identity once any result exists."""

    op.execute(
        """
        DO $$
        BEGIN
            IF EXISTS (SELECT 1 FROM market_data.portfolio_rebalance_deltas)
               OR EXISTS (SELECT 1 FROM market_data.portfolio_holdings)
               OR EXISTS (SELECT 1 FROM market_data.portfolio_snapshots) THEN
                RAISE EXCEPTION 'cannot downgrade while Phase 8 Portfolio records exist';
            END IF;
        END;
        $$
        """
    )
    for table in ("portfolio_rebalance_deltas", "portfolio_holdings"):
        op.execute(f"DROP TRIGGER trg_{table}_immutable_published ON market_data.{table}")
    op.execute(
        "DROP TRIGGER trg_portfolio_snapshots_complete_publication "
        "ON market_data.portfolio_snapshots"
    )
    op.execute(
        "DROP TRIGGER trg_portfolio_snapshots_immutable_published "
        "ON market_data.portfolio_snapshots"
    )
    op.execute("DROP FUNCTION market_data.require_complete_portfolio_publication()")
    op.execute("DROP FUNCTION market_data.reject_published_portfolio_child_mutation()")
    op.execute("DROP FUNCTION market_data.reject_published_portfolio_snapshot_mutation()")
    op.drop_table("portfolio_rebalance_deltas", schema=SCHEMA)
    op.drop_table("portfolio_holdings", schema=SCHEMA)
    op.drop_table("portfolio_snapshots", schema=SCHEMA)
