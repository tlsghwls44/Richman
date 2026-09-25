"""Persist immutable exact-ResearchRun raw Phase 4 factor snapshots."""

import sqlalchemy as sa
from alembic import op

revision = "0006_phase4_factors"
down_revision = "0005_phase3_universe"
branch_labels = None
depends_on = None

SCHEMA = "market_data"


def upgrade() -> None:
    """Add exact binding keys, immutable factor snapshots, and raw observations."""

    op.create_unique_constraint(
        "uq_research_run_input_pins_exact_binding",
        "research_run_input_pins",
        [
            "research_run_id",
            "input_pin_sha256",
            "dataset_id",
            "dataset_version",
            "manifest_sha256",
            "universe_id",
            "universe_version",
            "as_of_date",
            "universe_sha256",
        ],
        schema=SCHEMA,
    )
    op.create_unique_constraint(
        "uq_universe_membership_decisions_exact_evidence",
        "universe_membership_decisions",
        [
            "universe_id",
            "universe_version",
            "as_of_date",
            "market",
            "short_code",
            "decision_sha256",
            "evidence_sha256",
        ],
        schema=SCHEMA,
    )
    op.create_table(
        "factor_snapshots",
        sa.Column("factor_snapshot_sha256", sa.Text(), nullable=False),
        sa.Column("factor_set_id", sa.Text(), nullable=False),
        sa.Column("factor_set_version", sa.Text(), nullable=False),
        sa.Column("factor_contract_version", sa.Text(), nullable=False),
        sa.Column("research_run_id", sa.Uuid(), nullable=False),
        sa.Column("input_pin_sha256", sa.Text(), nullable=False),
        sa.Column("dataset_id", sa.Text(), nullable=False),
        sa.Column("dataset_version", sa.Text(), nullable=False),
        sa.Column("manifest_sha256", sa.Text(), nullable=False),
        sa.Column("universe_id", sa.Text(), nullable=False),
        sa.Column("universe_version", sa.Text(), nullable=False),
        sa.Column("as_of_date", sa.Date(), nullable=False),
        sa.Column("universe_sha256", sa.Text(), nullable=False),
        sa.Column("factor_set_sha256", sa.Text(), nullable=False),
        sa.Column("canonical_factor_set", sa.LargeBinary(), nullable=False),
        sa.Column("observation_count", sa.BigInteger(), nullable=False),
        sa.Column("publication_state", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("published_at", sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("factor_snapshot_sha256", name="pk_factor_snapshots"),
        sa.UniqueConstraint(
            "research_run_id",
            "factor_set_id",
            "factor_set_version",
            name="uq_factor_snapshots_run_factor_set",
        ),
        sa.UniqueConstraint(
            "factor_snapshot_sha256",
            "research_run_id",
            "input_pin_sha256",
            "universe_id",
            "universe_version",
            "as_of_date",
            "universe_sha256",
            name="uq_factor_snapshots_exact_observation_binding",
        ),
        sa.ForeignKeyConstraint(
            [
                "research_run_id",
                "input_pin_sha256",
                "dataset_id",
                "dataset_version",
                "manifest_sha256",
                "universe_id",
                "universe_version",
                "as_of_date",
                "universe_sha256",
            ],
            [
                "market_data.research_run_input_pins.research_run_id",
                "market_data.research_run_input_pins.input_pin_sha256",
                "market_data.research_run_input_pins.dataset_id",
                "market_data.research_run_input_pins.dataset_version",
                "market_data.research_run_input_pins.manifest_sha256",
                "market_data.research_run_input_pins.universe_id",
                "market_data.research_run_input_pins.universe_version",
                "market_data.research_run_input_pins.as_of_date",
                "market_data.research_run_input_pins.universe_sha256",
            ],
            name="fk_factor_snapshots_exact_research_run_binding",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            [
                "universe_id",
                "universe_version",
                "as_of_date",
                "dataset_id",
                "dataset_version",
                "manifest_sha256",
                "universe_sha256",
            ],
            [
                "market_data.universe_snapshots.universe_id",
                "market_data.universe_snapshots.universe_version",
                "market_data.universe_snapshots.as_of_date",
                "market_data.universe_snapshots.source_dataset_id",
                "market_data.universe_snapshots.source_dataset_version",
                "market_data.universe_snapshots.source_manifest_sha256",
                "market_data.universe_snapshots.universe_sha256",
            ],
            name="fk_factor_snapshots_exact_universe_binding",
            ondelete="RESTRICT",
        ),
        sa.CheckConstraint(
            "btrim(factor_set_id) <> '' AND btrim(factor_set_version) <> ''",
            name="ck_factor_snapshots_factor_set_identity",
        ),
        sa.CheckConstraint(
            "factor_contract_version = 'p4-raw-factor-v1'",
            name="ck_factor_snapshots_contract_version",
        ),
        sa.CheckConstraint(
            "input_pin_sha256 ~ '^[0-9a-f]{64}$' AND manifest_sha256 ~ '^[0-9a-f]{64}$' "
            "AND universe_sha256 ~ '^[0-9a-f]{64}$' AND factor_set_sha256 ~ '^[0-9a-f]{64}$' "
            "AND factor_snapshot_sha256 ~ '^[0-9a-f]{64}$'",
            name="ck_factor_snapshots_hashes",
        ),
        sa.CheckConstraint(
            "octet_length(canonical_factor_set) > 0",
            name="ck_factor_snapshots_factor_set_nonempty",
        ),
        sa.CheckConstraint("observation_count >= 0", name="ck_factor_snapshots_observation_count"),
        sa.CheckConstraint(
            "(publication_state = 'DRAFT' AND published_at IS NULL) OR "
            "(publication_state = 'PUBLISHED' AND published_at IS NOT NULL)",
            name="ck_factor_snapshots_publication_state",
        ),
        schema=SCHEMA,
    )
    op.create_table(
        "factor_observations",
        sa.Column("factor_snapshot_sha256", sa.Text(), nullable=False),
        sa.Column("research_run_id", sa.Uuid(), nullable=False),
        sa.Column("input_pin_sha256", sa.Text(), nullable=False),
        sa.Column("universe_id", sa.Text(), nullable=False),
        sa.Column("universe_version", sa.Text(), nullable=False),
        sa.Column("as_of_date", sa.Date(), nullable=False),
        sa.Column("universe_sha256", sa.Text(), nullable=False),
        sa.Column("market", sa.Text(), nullable=False),
        sa.Column("short_code", sa.Text(), nullable=False),
        sa.Column("standard_code", sa.Text(), nullable=True),
        sa.Column("factor_id", sa.Text(), nullable=False),
        sa.Column("factor_version", sa.Text(), nullable=False),
        sa.Column("factor_definition_sha256", sa.Text(), nullable=False),
        sa.Column("source_metric", sa.Text(), nullable=False),
        sa.Column("raw_value_integer", sa.Text(), nullable=False),
        sa.Column("universe_decision_sha256", sa.Text(), nullable=False),
        sa.Column("source_evidence_sha256", sa.Text(), nullable=False),
        sa.Column("observation_sha256", sa.Text(), nullable=False),
        sa.Column("canonical_observation", sa.LargeBinary(), nullable=False),
        sa.PrimaryKeyConstraint(
            "factor_snapshot_sha256",
            "market",
            "short_code",
            "factor_id",
            "factor_version",
            name="pk_factor_observations",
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
            name="fk_factor_observations_exact_snapshot_binding",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            [
                "universe_id",
                "universe_version",
                "as_of_date",
                "market",
                "short_code",
                "universe_decision_sha256",
                "source_evidence_sha256",
            ],
            [
                "market_data.universe_membership_decisions.universe_id",
                "market_data.universe_membership_decisions.universe_version",
                "market_data.universe_membership_decisions.as_of_date",
                "market_data.universe_membership_decisions.market",
                "market_data.universe_membership_decisions.short_code",
                "market_data.universe_membership_decisions.decision_sha256",
                "market_data.universe_membership_decisions.evidence_sha256",
            ],
            name="fk_factor_observations_exact_universe_evidence",
            ondelete="RESTRICT",
        ),
        sa.CheckConstraint(
            "btrim(market) <> '' AND btrim(short_code) <> '' "
            "AND (standard_code IS NULL OR btrim(standard_code) <> '')",
            name="ck_factor_observations_security_identity",
        ),
        sa.CheckConstraint(
            "factor_id IN ('SIZE_MARKET_CAP_RAW', 'LIQUIDITY_TRADING_VALUE_RAW', "
            "'ACTIVITY_VOLUME_RAW')",
            name="ck_factor_observations_factor_id",
        ),
        sa.CheckConstraint(
            "source_metric IN ('MARKET_CAP', 'TRADING_VALUE', 'VOLUME')",
            name="ck_factor_observations_source_metric",
        ),
        sa.CheckConstraint(
            "(factor_id = 'SIZE_MARKET_CAP_RAW' AND source_metric = 'MARKET_CAP') OR "
            "(factor_id = 'LIQUIDITY_TRADING_VALUE_RAW' AND source_metric = 'TRADING_VALUE') OR "
            "(factor_id = 'ACTIVITY_VOLUME_RAW' AND source_metric = 'VOLUME')",
            name="ck_factor_observations_factor_source_pair",
        ),
        sa.CheckConstraint(
            "raw_value_integer ~ '^(0|[1-9][0-9]*)$'",
            name="ck_factor_observations_raw_value_integer",
        ),
        sa.CheckConstraint(
            "input_pin_sha256 ~ '^[0-9a-f]{64}$' AND universe_sha256 ~ '^[0-9a-f]{64}$' "
            "AND factor_definition_sha256 ~ '^[0-9a-f]{64}$' "
            "AND universe_decision_sha256 ~ '^[0-9a-f]{64}$' "
            "AND source_evidence_sha256 ~ '^[0-9a-f]{64}$' "
            "AND observation_sha256 ~ '^[0-9a-f]{64}$'",
            name="ck_factor_observations_hashes",
        ),
        sa.CheckConstraint(
            "octet_length(canonical_observation) > 0",
            name="ck_factor_observations_canonical_nonempty",
        ),
        schema=SCHEMA,
    )
    op.create_index(
        "ix_factor_observations_security_factor",
        "factor_observations",
        ["market", "short_code", "factor_id"],
        schema=SCHEMA,
    )

    op.execute(
        """
        CREATE FUNCTION market_data.reject_published_factor_snapshot_mutation()
        RETURNS trigger LANGUAGE plpgsql AS $$
        DECLARE
            stored_observation_count BIGINT;
        BEGIN
            IF TG_OP = 'INSERT' THEN
                IF NEW.publication_state <> 'DRAFT' OR NEW.published_at IS NOT NULL THEN
                    RAISE EXCEPTION 'factor snapshots must be inserted as drafts';
                END IF;
                RETURN NEW;
            END IF;
            IF OLD.publication_state = 'PUBLISHED' THEN
                RAISE EXCEPTION 'published factor snapshots are immutable';
            END IF;
            IF TG_OP = 'DELETE' THEN
                RETURN OLD;
            END IF;
            IF NEW.publication_state <> 'PUBLISHED'
               OR NEW.published_at IS NULL
               OR (to_jsonb(NEW) - 'publication_state' - 'published_at')
                  <> (to_jsonb(OLD) - 'publication_state' - 'published_at') THEN
                RAISE EXCEPTION 'factor snapshot draft may only be published';
            END IF;
            SELECT count(*) INTO stored_observation_count
              FROM market_data.factor_observations
             WHERE factor_snapshot_sha256 = NEW.factor_snapshot_sha256;
            IF stored_observation_count <> NEW.observation_count THEN
                RAISE EXCEPTION 'factor snapshot observation count is incomplete';
            END IF;
            RETURN NEW;
        END;
        $$
        """
    )
    op.execute(
        """
        CREATE FUNCTION market_data.reject_published_factor_observation_mutation()
        RETURNS trigger LANGUAGE plpgsql AS $$
        DECLARE
            old_state TEXT;
            new_state TEXT;
        BEGIN
            IF TG_OP <> 'INSERT' THEN
                SELECT publication_state INTO old_state
                  FROM market_data.factor_snapshots
                 WHERE factor_snapshot_sha256 = OLD.factor_snapshot_sha256
                 FOR UPDATE;
                IF old_state = 'PUBLISHED' THEN
                    RAISE EXCEPTION 'published factor observations are immutable';
                END IF;
            END IF;
            IF TG_OP <> 'DELETE' THEN
                SELECT publication_state INTO new_state
                  FROM market_data.factor_snapshots
                 WHERE factor_snapshot_sha256 = NEW.factor_snapshot_sha256
                 FOR UPDATE;
                IF new_state <> 'DRAFT' THEN
                    RAISE EXCEPTION 'factor observations require a draft snapshot';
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
        CREATE TRIGGER trg_factor_snapshots_immutable_published
        BEFORE INSERT OR UPDATE OR DELETE ON market_data.factor_snapshots
        FOR EACH ROW EXECUTE FUNCTION market_data.reject_published_factor_snapshot_mutation()
        """
    )
    op.execute(
        """
        CREATE TRIGGER trg_factor_observations_immutable_published
        BEFORE INSERT OR UPDATE OR DELETE ON market_data.factor_observations
        FOR EACH ROW EXECUTE FUNCTION market_data.reject_published_factor_observation_mutation()
        """
    )
    for table in ("factor_snapshots", "factor_observations"):
        op.execute(f"REVOKE ALL PRIVILEGES ON market_data.{table} FROM PUBLIC")
        op.execute(f"ALTER TABLE market_data.{table} ENABLE ROW LEVEL SECURITY")


def downgrade() -> None:
    """Refuse to remove Phase 4 identities after publication."""

    op.execute(
        """
        DO $$
        BEGIN
            IF EXISTS (SELECT 1 FROM market_data.factor_snapshots)
               OR EXISTS (SELECT 1 FROM market_data.factor_observations) THEN
                RAISE EXCEPTION 'cannot downgrade while Phase 4 factor records exist';
            END IF;
        END;
        $$
        """
    )
    op.execute(
        "DROP TRIGGER trg_factor_observations_immutable_published "
        "ON market_data.factor_observations"
    )
    op.execute(
        "DROP TRIGGER trg_factor_snapshots_immutable_published ON market_data.factor_snapshots"
    )
    op.execute("DROP FUNCTION market_data.reject_published_factor_observation_mutation()")
    op.execute("DROP FUNCTION market_data.reject_published_factor_snapshot_mutation()")
    op.drop_index(
        "ix_factor_observations_security_factor",
        table_name="factor_observations",
        schema=SCHEMA,
    )
    op.drop_table("factor_observations", schema=SCHEMA)
    op.drop_table("factor_snapshots", schema=SCHEMA)
    op.drop_constraint(
        "uq_universe_membership_decisions_exact_evidence",
        "universe_membership_decisions",
        schema=SCHEMA,
        type_="unique",
    )
    op.drop_constraint(
        "uq_research_run_input_pins_exact_binding",
        "research_run_input_pins",
        schema=SCHEMA,
        type_="unique",
    )
