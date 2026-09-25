"""Persist exact-pinned immutable Phase 3 Universe and ResearchRun inputs."""

import sqlalchemy as sa
from alembic import op

revision = "0005_phase3_universe"
down_revision = "0004_p2_09_runtime"
branch_labels = None
depends_on = None

SCHEMA = "market_data"


def upgrade() -> None:
    """Create append-only Universe decisions and exact ResearchRun input pins."""

    op.create_table(
        "universe_snapshots",
        sa.Column("universe_id", sa.Text(), nullable=False),
        sa.Column("universe_version", sa.Text(), nullable=False),
        sa.Column("as_of_date", sa.Date(), nullable=False),
        sa.Column("source_dataset_id", sa.Text(), nullable=False),
        sa.Column("source_dataset_version", sa.Text(), nullable=False),
        sa.Column("source_manifest_sha256", sa.Text(), nullable=False),
        sa.Column("source_materialization_sha256", sa.Text(), nullable=False),
        sa.Column("selected_markets", sa.ARRAY(sa.Text()), nullable=False),
        sa.Column("rule_version", sa.Text(), nullable=False),
        sa.Column("rule_config_sha256", sa.Text(), nullable=False),
        sa.Column("rule_config", sa.LargeBinary(), nullable=False),
        sa.Column("canonical_definition", sa.LargeBinary(), nullable=False),
        sa.Column("universe_sha256", sa.Text(), nullable=False),
        sa.Column("included_count", sa.BigInteger(), nullable=False),
        sa.Column("excluded_count", sa.BigInteger(), nullable=False),
        sa.Column("publication_state", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("published_at", sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint(
            "universe_id", "universe_version", "as_of_date", name="pk_universe_snapshots"
        ),
        sa.UniqueConstraint("universe_sha256", name="uq_universe_snapshots_sha256"),
        sa.UniqueConstraint(
            "universe_id",
            "universe_version",
            "as_of_date",
            "source_dataset_id",
            "source_dataset_version",
            "source_manifest_sha256",
            "universe_sha256",
            name="uq_universe_snapshots_exact_dataset_pin",
        ),
        sa.ForeignKeyConstraint(
            ["source_dataset_id", "source_dataset_version"],
            [
                "market_data.dataset_versions.dataset_id",
                "market_data.dataset_versions.dataset_version",
            ],
            name="fk_universe_snapshots_dataset_version",
            ondelete="RESTRICT",
        ),
        sa.CheckConstraint(
            "btrim(universe_id) <> ''", name="ck_universe_snapshots_universe_id_nonempty"
        ),
        sa.CheckConstraint(
            "btrim(universe_version) <> ''",
            name="ck_universe_snapshots_universe_version_nonempty",
        ),
        sa.CheckConstraint(
            "source_manifest_sha256 ~ '^[0-9a-f]{64}$'",
            name="ck_universe_snapshots_manifest_sha256",
        ),
        sa.CheckConstraint(
            "source_materialization_sha256 ~ '^[0-9a-f]{64}$'",
            name="ck_universe_snapshots_materialization_sha256",
        ),
        sa.CheckConstraint(
            "rule_config_sha256 ~ '^[0-9a-f]{64}$'",
            name="ck_universe_snapshots_rule_config_sha256",
        ),
        sa.CheckConstraint(
            "octet_length(rule_config) > 0 AND octet_length(canonical_definition) > 0",
            name="ck_universe_snapshots_canonical_bytes_nonempty",
        ),
        sa.CheckConstraint(
            "universe_sha256 ~ '^[0-9a-f]{64}$'",
            name="ck_universe_snapshots_universe_sha256",
        ),
        sa.CheckConstraint(
            "cardinality(selected_markets) > 0",
            name="ck_universe_snapshots_selected_markets",
        ),
        sa.CheckConstraint(
            "included_count >= 0 AND excluded_count >= 0",
            name="ck_universe_snapshots_membership_counts",
        ),
        sa.CheckConstraint(
            "(publication_state = 'DRAFT' AND published_at IS NULL) OR "
            "(publication_state = 'PUBLISHED' AND published_at IS NOT NULL)",
            name="ck_universe_snapshots_publication_state",
        ),
        schema=SCHEMA,
    )
    op.create_index(
        "ix_universe_snapshots_source_pin",
        "universe_snapshots",
        ["source_dataset_id", "source_dataset_version", "source_manifest_sha256"],
        schema=SCHEMA,
    )

    op.create_table(
        "universe_membership_decisions",
        sa.Column("universe_id", sa.Text(), nullable=False),
        sa.Column("universe_version", sa.Text(), nullable=False),
        sa.Column("as_of_date", sa.Date(), nullable=False),
        sa.Column("market", sa.Text(), nullable=False),
        sa.Column("short_code", sa.Text(), nullable=False),
        sa.Column("standard_code", sa.Text(), nullable=True),
        sa.Column("status", sa.Text(), nullable=False),
        sa.Column("reason_codes", sa.ARRAY(sa.Text()), nullable=False),
        sa.Column("decision_sha256", sa.Text(), nullable=False),
        sa.Column("evidence_sha256", sa.Text(), nullable=False),
        sa.Column("canonical_evidence", sa.LargeBinary(), nullable=False),
        sa.PrimaryKeyConstraint(
            "universe_id",
            "universe_version",
            "as_of_date",
            "market",
            "short_code",
            name="pk_universe_membership_decisions",
        ),
        sa.ForeignKeyConstraint(
            ["universe_id", "universe_version", "as_of_date"],
            [
                "market_data.universe_snapshots.universe_id",
                "market_data.universe_snapshots.universe_version",
                "market_data.universe_snapshots.as_of_date",
            ],
            name="fk_universe_membership_decisions_snapshot",
            ondelete="RESTRICT",
        ),
        sa.CheckConstraint("btrim(market) <> ''", name="ck_universe_membership_market_nonempty"),
        sa.CheckConstraint(
            "btrim(short_code) <> ''", name="ck_universe_membership_short_code_nonempty"
        ),
        sa.CheckConstraint(
            "standard_code IS NULL OR btrim(standard_code) <> ''",
            name="ck_universe_membership_standard_code_nonempty",
        ),
        sa.CheckConstraint(
            "status IN ('INCLUDED', 'EXCLUDED')", name="ck_universe_membership_status"
        ),
        sa.CheckConstraint(
            "cardinality(reason_codes) > 0", name="ck_universe_membership_reason_codes"
        ),
        sa.CheckConstraint(
            "decision_sha256 ~ '^[0-9a-f]{64}$' AND evidence_sha256 ~ '^[0-9a-f]{64}$'",
            name="ck_universe_membership_hashes",
        ),
        sa.CheckConstraint(
            "octet_length(canonical_evidence) > 0",
            name="ck_universe_membership_evidence_nonempty",
        ),
        schema=SCHEMA,
    )
    op.create_index(
        "ix_universe_membership_status_market",
        "universe_membership_decisions",
        ["status", "market"],
        schema=SCHEMA,
    )

    op.create_table(
        "research_run_input_pins",
        sa.Column("research_run_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("dataset_id", sa.Text(), nullable=False),
        sa.Column("dataset_version", sa.Text(), nullable=False),
        sa.Column("manifest_sha256", sa.Text(), nullable=False),
        sa.Column("universe_id", sa.Text(), nullable=False),
        sa.Column("universe_version", sa.Text(), nullable=False),
        sa.Column("as_of_date", sa.Date(), nullable=False),
        sa.Column("universe_sha256", sa.Text(), nullable=False),
        sa.Column("code_git_sha", sa.Text(), nullable=False),
        sa.Column("research_config_version", sa.Text(), nullable=False),
        sa.Column("research_config_sha256", sa.Text(), nullable=False),
        sa.Column("input_pin_sha256", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("research_run_id", name="pk_research_run_input_pins"),
        sa.UniqueConstraint("input_pin_sha256", name="uq_research_run_input_pins_sha256"),
        sa.ForeignKeyConstraint(
            ["dataset_id", "dataset_version"],
            [
                "market_data.dataset_versions.dataset_id",
                "market_data.dataset_versions.dataset_version",
            ],
            name="fk_research_run_input_pins_dataset_version",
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
            name="fk_research_run_input_pins_universe_exact_dataset_pin",
            ondelete="RESTRICT",
        ),
        sa.CheckConstraint(
            "manifest_sha256 ~ '^[0-9a-f]{64}$' AND universe_sha256 ~ '^[0-9a-f]{64}$'",
            name="ck_research_run_input_pins_source_hashes",
        ),
        sa.CheckConstraint(
            "code_git_sha ~ '^[0-9a-f]{40}$'",
            name="ck_research_run_input_pins_code_git_sha",
        ),
        sa.CheckConstraint(
            "research_config_sha256 ~ '^[0-9a-f]{64}$' AND input_pin_sha256 ~ '^[0-9a-f]{64}$'",
            name="ck_research_run_input_pins_config_hashes",
        ),
        sa.CheckConstraint(
            "btrim(research_config_version) <> ''",
            name="ck_research_run_input_pins_config_version_nonempty",
        ),
        schema=SCHEMA,
    )

    op.execute(
        """
        CREATE FUNCTION market_data.reject_published_universe_snapshot_mutation()
        RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            IF TG_OP = 'INSERT' THEN
                IF NEW.publication_state <> 'DRAFT' OR NEW.published_at IS NOT NULL THEN
                    RAISE EXCEPTION 'universe snapshots must be inserted as drafts';
                END IF;
                RETURN NEW;
            END IF;
            IF OLD.publication_state = 'PUBLISHED' THEN
                RAISE EXCEPTION 'published universe snapshots are immutable';
            END IF;
            IF TG_OP = 'DELETE' THEN
                RETURN OLD;
            END IF;
            IF NEW.publication_state <> 'PUBLISHED'
               OR NEW.published_at IS NULL
               OR (to_jsonb(NEW) - 'publication_state' - 'published_at')
                  <> (to_jsonb(OLD) - 'publication_state' - 'published_at') THEN
                RAISE EXCEPTION 'universe snapshot draft may only be published';
            END IF;
            RETURN NEW;
        END;
        $$
        """
    )
    op.execute(
        """
        CREATE FUNCTION market_data.reject_published_universe_decision_mutation()
        RETURNS trigger LANGUAGE plpgsql AS $$
        DECLARE
            old_state TEXT;
            new_state TEXT;
        BEGIN
            IF TG_OP <> 'INSERT' THEN
                SELECT publication_state INTO old_state
                  FROM market_data.universe_snapshots
                 WHERE universe_id = OLD.universe_id
                   AND universe_version = OLD.universe_version
                   AND as_of_date = OLD.as_of_date;
                IF old_state = 'PUBLISHED' THEN
                    RAISE EXCEPTION 'published universe decisions are immutable';
                END IF;
            END IF;
            IF TG_OP <> 'DELETE' THEN
                SELECT publication_state INTO new_state
                  FROM market_data.universe_snapshots
                 WHERE universe_id = NEW.universe_id
                   AND universe_version = NEW.universe_version
                   AND as_of_date = NEW.as_of_date;
                IF new_state <> 'DRAFT' THEN
                    RAISE EXCEPTION 'universe decisions require a draft snapshot';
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
        CREATE FUNCTION market_data.reject_research_run_pin_mutation()
        RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            RAISE EXCEPTION 'ResearchRun input pins are immutable';
            RETURN NULL;
        END;
        $$
        """
    )
    op.execute(
        """
        CREATE TRIGGER trg_universe_snapshots_immutable_published
        BEFORE INSERT OR UPDATE OR DELETE ON market_data.universe_snapshots
        FOR EACH ROW EXECUTE FUNCTION market_data.reject_published_universe_snapshot_mutation()
        """
    )
    op.execute(
        """
        CREATE TRIGGER trg_universe_membership_immutable_published
        BEFORE INSERT OR UPDATE OR DELETE ON market_data.universe_membership_decisions
        FOR EACH ROW EXECUTE FUNCTION market_data.reject_published_universe_decision_mutation()
        """
    )
    op.execute(
        """
        CREATE TRIGGER trg_research_run_input_pins_immutable
        BEFORE UPDATE OR DELETE ON market_data.research_run_input_pins
        FOR EACH ROW EXECUTE FUNCTION market_data.reject_research_run_pin_mutation()
        """
    )
    for table in (
        "universe_snapshots",
        "universe_membership_decisions",
        "research_run_input_pins",
    ):
        op.execute(f"REVOKE ALL PRIVILEGES ON market_data.{table} FROM PUBLIC")
        op.execute(f"ALTER TABLE market_data.{table} ENABLE ROW LEVEL SECURITY")


def downgrade() -> None:
    """Refuse to delete immutable Phase 3 identities once published."""

    op.execute(
        """
        DO $$
        BEGIN
            IF EXISTS (SELECT 1 FROM market_data.universe_snapshots)
               OR EXISTS (SELECT 1 FROM market_data.research_run_input_pins) THEN
                RAISE EXCEPTION 'cannot downgrade while Phase 3 records exist';
            END IF;
        END;
        $$
        """
    )
    op.execute(
        "DROP TRIGGER trg_research_run_input_pins_immutable ON market_data.research_run_input_pins"
    )
    op.execute(
        "DROP TRIGGER trg_universe_membership_immutable_published "
        "ON market_data.universe_membership_decisions"
    )
    op.execute(
        "DROP TRIGGER trg_universe_snapshots_immutable_published ON market_data.universe_snapshots"
    )
    op.execute("DROP FUNCTION market_data.reject_research_run_pin_mutation()")
    op.execute("DROP FUNCTION market_data.reject_published_universe_decision_mutation()")
    op.execute("DROP FUNCTION market_data.reject_published_universe_snapshot_mutation()")
    op.drop_table("research_run_input_pins", schema=SCHEMA)
    op.drop_index(
        "ix_universe_membership_status_market",
        table_name="universe_membership_decisions",
        schema=SCHEMA,
    )
    op.drop_table("universe_membership_decisions", schema=SCHEMA)
    op.drop_index(
        "ix_universe_snapshots_source_pin", table_name="universe_snapshots", schema=SCHEMA
    )
    op.drop_table("universe_snapshots", schema=SCHEMA)
