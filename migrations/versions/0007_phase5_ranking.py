"""Persist immutable exact FactorSnapshot ranking publications."""

import sqlalchemy as sa
from alembic import op

revision = "0007_phase5_ranking"
down_revision = "0006_phase4_factors"
branch_labels = None
depends_on = None

SCHEMA = "market_data"


def upgrade() -> None:
    """Create exact FactorSnapshot bindings and append-only Ranking records."""

    op.create_unique_constraint(
        "uq_factor_snapshots_sha_factor_set_sha256",
        "factor_snapshots",
        ["factor_snapshot_sha256", "factor_set_sha256"],
        schema=SCHEMA,
    )
    op.create_unique_constraint(
        "uq_factor_observations_exact_sha256",
        "factor_observations",
        [
            "factor_snapshot_sha256",
            "market",
            "short_code",
            "factor_id",
            "factor_version",
            "observation_sha256",
        ],
        schema=SCHEMA,
    )
    op.create_table(
        "ranking_snapshots",
        sa.Column("ranking_snapshot_sha256", sa.Text(), nullable=False),
        sa.Column("research_run_id", sa.Uuid(), nullable=False),
        sa.Column("input_pin_sha256", sa.Text(), nullable=False),
        sa.Column("factor_snapshot_sha256", sa.Text(), nullable=False),
        sa.Column("dataset_id", sa.Text(), nullable=False),
        sa.Column("dataset_version", sa.Text(), nullable=False),
        sa.Column("manifest_sha256", sa.Text(), nullable=False),
        sa.Column("universe_id", sa.Text(), nullable=False),
        sa.Column("universe_version", sa.Text(), nullable=False),
        sa.Column("as_of_date", sa.Date(), nullable=False),
        sa.Column("universe_sha256", sa.Text(), nullable=False),
        sa.Column("factor_set_id", sa.Text(), nullable=False),
        sa.Column("factor_set_version", sa.Text(), nullable=False),
        sa.Column("factor_set_sha256", sa.Text(), nullable=False),
        sa.Column("ranking_id", sa.Text(), nullable=False),
        sa.Column("ranking_version", sa.Text(), nullable=False),
        sa.Column("ranking_definition_sha256", sa.Text(), nullable=False),
        sa.Column("canonical_ranking_definition", sa.LargeBinary(), nullable=False),
        sa.Column("entry_count", sa.BigInteger(), nullable=False),
        sa.Column("publication_state", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("published_at", sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("ranking_snapshot_sha256", name="pk_ranking_snapshots"),
        sa.UniqueConstraint(
            "research_run_id",
            "ranking_id",
            "ranking_version",
            name="uq_ranking_snapshots_run_definition",
        ),
        sa.UniqueConstraint(
            "ranking_snapshot_sha256",
            "factor_snapshot_sha256",
            name="uq_ranking_snapshots_exact_factor_snapshot",
        ),
        sa.ForeignKeyConstraint(
            ["factor_snapshot_sha256", "factor_set_sha256"],
            [
                "market_data.factor_snapshots.factor_snapshot_sha256",
                "market_data.factor_snapshots.factor_set_sha256",
            ],
            name="fk_ranking_snapshots_exact_factor_set",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            [
                "factor_snapshot_sha256",
                "research_run_id",
                "input_pin_sha256",
                "universe_id",
                "universe_version",
                "as_of_date",
                "universe_sha256",
            ],
            [
                "market_data.factor_snapshots.factor_snapshot_sha256",
                "market_data.factor_snapshots.research_run_id",
                "market_data.factor_snapshots.input_pin_sha256",
                "market_data.factor_snapshots.universe_id",
                "market_data.factor_snapshots.universe_version",
                "market_data.factor_snapshots.as_of_date",
                "market_data.factor_snapshots.universe_sha256",
            ],
            name="fk_ranking_snapshots_exact_run_universe_pin",
            ondelete="RESTRICT",
        ),
        sa.CheckConstraint(
            "ranking_snapshot_sha256 ~ '^[0-9a-f]{64}$' "
            "AND input_pin_sha256 ~ '^[0-9a-f]{64}$' "
            "AND factor_snapshot_sha256 ~ '^[0-9a-f]{64}$' "
            "AND manifest_sha256 ~ '^[0-9a-f]{64}$' "
            "AND universe_sha256 ~ '^[0-9a-f]{64}$' "
            "AND factor_set_sha256 ~ '^[0-9a-f]{64}$' "
            "AND ranking_definition_sha256 ~ '^[0-9a-f]{64}$'",
            name="ck_ranking_snapshots_hashes",
        ),
        sa.CheckConstraint(
            "btrim(factor_set_id) <> '' AND btrim(factor_set_version) <> '' "
            "AND btrim(ranking_id) <> '' AND btrim(ranking_version) <> ''",
            name="ck_ranking_snapshots_definition_identity",
        ),
        sa.CheckConstraint(
            "octet_length(canonical_ranking_definition) > 0",
            name="ck_ranking_snapshots_definition_nonempty",
        ),
        sa.CheckConstraint("entry_count > 0", name="ck_ranking_snapshots_entry_count"),
        sa.CheckConstraint(
            "(publication_state = 'DRAFT' AND published_at IS NULL) OR "
            "(publication_state = 'PUBLISHED' AND published_at IS NOT NULL)",
            name="ck_ranking_snapshots_publication_state",
        ),
        schema=SCHEMA,
    )
    op.create_table(
        "ranking_entries",
        sa.Column("ranking_snapshot_sha256", sa.Text(), nullable=False),
        sa.Column("factor_snapshot_sha256", sa.Text(), nullable=False),
        sa.Column("market", sa.Text(), nullable=False),
        sa.Column("short_code", sa.Text(), nullable=False),
        sa.Column("standard_code", sa.Text(), nullable=True),
        sa.Column("rank", sa.BigInteger(), nullable=False),
        sa.Column("composite_numerator", sa.Text(), nullable=False),
        sa.Column("composite_denominator", sa.Text(), nullable=False),
        sa.Column("entry_sha256", sa.Text(), nullable=False),
        sa.Column("canonical_entry", sa.LargeBinary(), nullable=False),
        sa.PrimaryKeyConstraint(
            "ranking_snapshot_sha256", "market", "short_code", name="pk_ranking_entries"
        ),
        sa.UniqueConstraint(
            "ranking_snapshot_sha256",
            "factor_snapshot_sha256",
            "market",
            "short_code",
            name="uq_ranking_entries_exact_factor_identity",
        ),
        sa.ForeignKeyConstraint(
            ["ranking_snapshot_sha256", "factor_snapshot_sha256"],
            [
                "market_data.ranking_snapshots.ranking_snapshot_sha256",
                "market_data.ranking_snapshots.factor_snapshot_sha256",
            ],
            name="fk_ranking_entries_exact_snapshot",
            ondelete="RESTRICT",
        ),
        sa.CheckConstraint(
            "btrim(market) <> '' AND btrim(short_code) <> '' "
            "AND (standard_code IS NULL OR btrim(standard_code) <> '')",
            name="ck_ranking_entries_security_identity",
        ),
        sa.CheckConstraint("rank > 0", name="ck_ranking_entries_rank"),
        sa.CheckConstraint(
            "composite_numerator ~ '^(0|[1-9][0-9]*)$' AND composite_denominator ~ '^[1-9][0-9]*$'",
            name="ck_ranking_entries_exact_score",
        ),
        sa.CheckConstraint("entry_sha256 ~ '^[0-9a-f]{64}$'", name="ck_ranking_entries_sha256"),
        sa.CheckConstraint(
            "octet_length(canonical_entry) > 0",
            name="ck_ranking_entries_canonical",
        ),
        schema=SCHEMA,
    )
    op.create_table(
        "ranking_factor_contributions",
        sa.Column("ranking_snapshot_sha256", sa.Text(), nullable=False),
        sa.Column("factor_snapshot_sha256", sa.Text(), nullable=False),
        sa.Column("market", sa.Text(), nullable=False),
        sa.Column("short_code", sa.Text(), nullable=False),
        sa.Column("factor_id", sa.Text(), nullable=False),
        sa.Column("factor_version", sa.Text(), nullable=False),
        sa.Column("factor_definition_sha256", sa.Text(), nullable=False),
        sa.Column("raw_value_integer", sa.Text(), nullable=False),
        sa.Column("normalized_numerator", sa.Text(), nullable=False),
        sa.Column("normalized_denominator", sa.Text(), nullable=False),
        sa.Column("direction", sa.Text(), nullable=False),
        sa.Column("weight_integer", sa.Text(), nullable=False),
        sa.Column("contribution_numerator", sa.Text(), nullable=False),
        sa.Column("contribution_denominator", sa.Text(), nullable=False),
        sa.Column("source_factor_observation_sha256", sa.Text(), nullable=False),
        sa.Column("contribution_sha256", sa.Text(), nullable=False),
        sa.Column("canonical_contribution", sa.LargeBinary(), nullable=False),
        sa.PrimaryKeyConstraint(
            "ranking_snapshot_sha256",
            "market",
            "short_code",
            "factor_id",
            "factor_version",
            name="pk_ranking_factor_contributions",
        ),
        sa.ForeignKeyConstraint(
            ["ranking_snapshot_sha256", "factor_snapshot_sha256", "market", "short_code"],
            [
                "market_data.ranking_entries.ranking_snapshot_sha256",
                "market_data.ranking_entries.factor_snapshot_sha256",
                "market_data.ranking_entries.market",
                "market_data.ranking_entries.short_code",
            ],
            name="fk_ranking_factor_contributions_entry",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            [
                "factor_snapshot_sha256",
                "market",
                "short_code",
                "factor_id",
                "factor_version",
                "source_factor_observation_sha256",
            ],
            [
                "market_data.factor_observations.factor_snapshot_sha256",
                "market_data.factor_observations.market",
                "market_data.factor_observations.short_code",
                "market_data.factor_observations.factor_id",
                "market_data.factor_observations.factor_version",
                "market_data.factor_observations.observation_sha256",
            ],
            name="fk_ranking_factor_contributions_source_observation",
            ondelete="RESTRICT",
        ),
        sa.CheckConstraint(
            "btrim(market) <> '' AND btrim(short_code) <> '' AND btrim(factor_version) <> ''",
            name="ck_ranking_factor_contributions_identity",
        ),
        sa.CheckConstraint(
            "factor_id IN ('SIZE_MARKET_CAP_RAW', 'LIQUIDITY_TRADING_VALUE_RAW', "
            "'ACTIVITY_VOLUME_RAW') AND direction = 'HIGHER_IS_BETTER'",
            name="ck_ranking_factor_contributions_policy",
        ),
        sa.CheckConstraint(
            "raw_value_integer ~ '^(0|[1-9][0-9]*)$' "
            "AND normalized_numerator ~ '^(0|[1-9][0-9]*)$' "
            "AND normalized_denominator ~ '^[1-9][0-9]*$' "
            "AND weight_integer ~ '^[1-9][0-9]*$' "
            "AND contribution_numerator ~ '^(0|[1-9][0-9]*)$' "
            "AND contribution_denominator ~ '^[1-9][0-9]*$'",
            name="ck_ranking_factor_contributions_exact_values",
        ),
        sa.CheckConstraint(
            "factor_definition_sha256 ~ '^[0-9a-f]{64}$' "
            "AND source_factor_observation_sha256 ~ '^[0-9a-f]{64}$' "
            "AND contribution_sha256 ~ '^[0-9a-f]{64}$'",
            name="ck_ranking_factor_contributions_hashes",
        ),
        sa.CheckConstraint(
            "octet_length(canonical_contribution) > 0",
            name="ck_ranking_factor_contributions_canonical",
        ),
        schema=SCHEMA,
    )
    op.create_index(
        "ix_ranking_entries_rank",
        "ranking_entries",
        ["ranking_snapshot_sha256", "rank"],
        schema=SCHEMA,
    )

    op.execute(
        """
        CREATE FUNCTION market_data.reject_published_ranking_snapshot_mutation()
        RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            IF TG_OP = 'INSERT' THEN
                IF NEW.publication_state <> 'DRAFT' OR NEW.published_at IS NOT NULL THEN
                    RAISE EXCEPTION 'ranking snapshots must be inserted as drafts';
                END IF;
                RETURN NEW;
            END IF;
            IF OLD.publication_state = 'PUBLISHED' THEN
                RAISE EXCEPTION 'published ranking snapshots are immutable';
            END IF;
            IF TG_OP = 'DELETE' THEN
                RETURN OLD;
            END IF;
            IF NEW.publication_state <> 'PUBLISHED'
               OR NEW.published_at IS NULL
               OR (to_jsonb(NEW) - 'publication_state' - 'published_at')
                  <> (to_jsonb(OLD) - 'publication_state' - 'published_at') THEN
                RAISE EXCEPTION 'ranking snapshot draft may only be published';
            END IF;
            RETURN NEW;
        END;
        $$
        """
    )
    op.execute(
        """
        CREATE FUNCTION market_data.reject_published_ranking_child_mutation()
        RETURNS trigger LANGUAGE plpgsql AS $$
        DECLARE
            old_state TEXT;
            new_state TEXT;
        BEGIN
            IF TG_OP <> 'INSERT' THEN
                SELECT publication_state INTO old_state
                  FROM market_data.ranking_snapshots
                 WHERE ranking_snapshot_sha256 = OLD.ranking_snapshot_sha256
                 FOR UPDATE;
                IF old_state = 'PUBLISHED' THEN
                    RAISE EXCEPTION 'published ranking entries and contributions are immutable';
                END IF;
            END IF;
            IF TG_OP <> 'DELETE' THEN
                SELECT publication_state INTO new_state
                  FROM market_data.ranking_snapshots
                 WHERE ranking_snapshot_sha256 = NEW.ranking_snapshot_sha256
                 FOR UPDATE;
                IF new_state <> 'DRAFT' THEN
                    RAISE EXCEPTION 'ranking children require a draft snapshot';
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
        CREATE TRIGGER trg_ranking_snapshots_immutable_published
        BEFORE INSERT OR UPDATE OR DELETE ON market_data.ranking_snapshots
        FOR EACH ROW EXECUTE FUNCTION market_data.reject_published_ranking_snapshot_mutation()
        """
    )
    for table in ("ranking_entries", "ranking_factor_contributions"):
        op.execute(
            f"""
            CREATE TRIGGER trg_{table}_immutable_published
            BEFORE INSERT OR UPDATE OR DELETE ON market_data.{table}
            FOR EACH ROW EXECUTE FUNCTION market_data.reject_published_ranking_child_mutation()
            """
        )
    for table in ("ranking_snapshots", "ranking_entries", "ranking_factor_contributions"):
        op.execute(f"REVOKE ALL PRIVILEGES ON market_data.{table} FROM PUBLIC")
        op.execute(f"ALTER TABLE market_data.{table} ENABLE ROW LEVEL SECURITY")


def downgrade() -> None:
    """Keep immutable Ranking identities once any publication exists."""

    op.execute(
        """
        DO $$
        BEGIN
            IF EXISTS (SELECT 1 FROM market_data.ranking_factor_contributions)
               OR EXISTS (SELECT 1 FROM market_data.ranking_entries)
               OR EXISTS (SELECT 1 FROM market_data.ranking_snapshots) THEN
                RAISE EXCEPTION 'cannot downgrade while Phase 5 ranking records exist';
            END IF;
        END;
        $$
        """
    )
    for table in ("ranking_factor_contributions", "ranking_entries"):
        op.execute(f"DROP TRIGGER trg_{table}_immutable_published ON market_data.{table}")
    op.execute(
        "DROP TRIGGER trg_ranking_snapshots_immutable_published ON market_data.ranking_snapshots"
    )
    op.execute("DROP FUNCTION market_data.reject_published_ranking_child_mutation()")
    op.execute("DROP FUNCTION market_data.reject_published_ranking_snapshot_mutation()")
    op.drop_index("ix_ranking_entries_rank", table_name="ranking_entries", schema=SCHEMA)
    op.drop_table("ranking_factor_contributions", schema=SCHEMA)
    op.drop_table("ranking_entries", schema=SCHEMA)
    op.drop_table("ranking_snapshots", schema=SCHEMA)
    op.drop_constraint(
        "uq_factor_snapshots_sha_factor_set_sha256",
        "factor_snapshots",
        schema=SCHEMA,
        type_="unique",
    )
    op.drop_constraint(
        "uq_factor_observations_exact_sha256",
        "factor_observations",
        schema=SCHEMA,
        type_="unique",
    )
