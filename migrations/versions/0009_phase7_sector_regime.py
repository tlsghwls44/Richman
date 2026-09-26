"""Persist immutable point-in-time source-sector and breadth regime results."""

import sqlalchemy as sa
from alembic import op

revision = "0009_phase7_sector_regime"
down_revision = "0008_phase6_backtesting"
branch_labels = None
depends_on = None

SCHEMA = "market_data"


def upgrade() -> None:
    """Add exact Ranking-bound Sector/Regime snapshots and append-only evidence."""

    op.create_table(
        "sector_regime_snapshots",
        sa.Column("sector_regime_snapshot_sha256", sa.Text(), nullable=False),
        sa.Column("ranking_snapshot_sha256", sa.Text(), nullable=False),
        sa.Column("research_run_id", sa.Uuid(), nullable=False),
        sa.Column("input_pin_sha256", sa.Text(), nullable=False),
        sa.Column("dataset_id", sa.Text(), nullable=False),
        sa.Column("dataset_version", sa.Text(), nullable=False),
        sa.Column("manifest_sha256", sa.Text(), nullable=False),
        sa.Column("materialization_sha256", sa.Text(), nullable=False),
        sa.Column("universe_id", sa.Text(), nullable=False),
        sa.Column("universe_version", sa.Text(), nullable=False),
        sa.Column("universe_sha256", sa.Text(), nullable=False),
        sa.Column("as_of_date", sa.Date(), nullable=False),
        sa.Column("definition_id", sa.Text(), nullable=False),
        sa.Column("definition_version", sa.Text(), nullable=False),
        sa.Column("definition_sha256", sa.Text(), nullable=False),
        sa.Column("canonical_definition", sa.LargeBinary(), nullable=False),
        sa.Column("ranking_policy_version", sa.Text(), nullable=False),
        sa.Column("sector_assignment_version", sa.Text(), nullable=False),
        sa.Column("exposure_policy_version", sa.Text(), nullable=False),
        sa.Column("max_sector_share_numerator", sa.Text(), nullable=False),
        sa.Column("max_sector_share_denominator", sa.Text(), nullable=False),
        sa.Column("breadth_policy_version", sa.Text(), nullable=False),
        sa.Column("positive_threshold_numerator", sa.Text(), nullable=False),
        sa.Column("positive_threshold_denominator", sa.Text(), nullable=False),
        sa.Column("negative_threshold_numerator", sa.Text(), nullable=False),
        sa.Column("negative_threshold_denominator", sa.Text(), nullable=False),
        sa.Column("assignment_count", sa.BigInteger(), nullable=False),
        sa.Column("exposure_count", sa.BigInteger(), nullable=False),
        sa.Column("advancing_count", sa.BigInteger(), nullable=False),
        sa.Column("unchanged_count", sa.BigInteger(), nullable=False),
        sa.Column("declining_count", sa.BigInteger(), nullable=False),
        sa.Column("net_breadth_numerator", sa.Text(), nullable=False),
        sa.Column("net_breadth_denominator", sa.Text(), nullable=False),
        sa.Column("regime_classification", sa.Text(), nullable=False),
        sa.Column("result_grade", sa.Text(), nullable=False),
        sa.Column("canonical_snapshot", sa.LargeBinary(), nullable=False),
        sa.Column("publication_state", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("published_at", sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("sector_regime_snapshot_sha256", name="pk_sector_regime_snapshots"),
        sa.UniqueConstraint(
            "ranking_snapshot_sha256",
            "definition_id",
            "definition_version",
            name="uq_sector_regime_snapshots_ranking_definition",
        ),
        sa.UniqueConstraint(
            "sector_regime_snapshot_sha256",
            "ranking_snapshot_sha256",
            "as_of_date",
            name="uq_sector_regime_snapshots_exact_ranking_date",
        ),
        sa.ForeignKeyConstraint(
            ["ranking_snapshot_sha256"],
            ["market_data.ranking_snapshots.ranking_snapshot_sha256"],
            name="fk_sector_regime_snapshots_ranking",
            ondelete="RESTRICT",
        ),
        sa.CheckConstraint(
            "sector_regime_snapshot_sha256 ~ '^[0-9a-f]{64}$' "
            "AND ranking_snapshot_sha256 ~ '^[0-9a-f]{64}$' "
            "AND input_pin_sha256 ~ '^[0-9a-f]{64}$' "
            "AND manifest_sha256 ~ '^[0-9a-f]{64}$' "
            "AND materialization_sha256 ~ '^[0-9a-f]{64}$' "
            "AND universe_sha256 ~ '^[0-9a-f]{64}$' "
            "AND definition_sha256 ~ '^[0-9a-f]{64}$'",
            name="ck_sector_regime_snapshots_hashes",
        ),
        sa.CheckConstraint(
            "btrim(dataset_id) <> '' AND btrim(dataset_version) <> '' "
            "AND btrim(universe_id) <> '' AND btrim(universe_version) <> '' "
            "AND btrim(definition_id) <> '' AND btrim(definition_version) <> ''",
            name="ck_sector_regime_snapshots_identity",
        ),
        sa.CheckConstraint(
            "ranking_policy_version = 'p5-ranking-snapshot-v1' "
            "AND sector_assignment_version = 'p7-source-sector-assignment-v1' "
            "AND exposure_policy_version = 'RANKING_MEMBER_SHARE_V1' "
            "AND breadth_policy_version = 'SOURCE_BREADTH_THRESHOLD_V1'",
            name="ck_sector_regime_snapshots_policy_versions",
        ),
        sa.CheckConstraint(
            "max_sector_share_numerator ~ '^(0|[1-9][0-9]*)$' "
            "AND max_sector_share_denominator ~ '^[1-9][0-9]*$' "
            "AND positive_threshold_numerator ~ '^(0|[1-9][0-9]*|-[1-9][0-9]*)$' "
            "AND positive_threshold_denominator ~ '^[1-9][0-9]*$' "
            "AND negative_threshold_numerator ~ '^(0|[1-9][0-9]*|-[1-9][0-9]*)$' "
            "AND negative_threshold_denominator ~ '^[1-9][0-9]*$' "
            "AND net_breadth_numerator ~ '^(0|[1-9][0-9]*|-[1-9][0-9]*)$' "
            "AND net_breadth_denominator ~ '^[1-9][0-9]*$'",
            name="ck_sector_regime_snapshots_rational_syntax",
        ),
        sa.CheckConstraint(
            "max_sector_share_numerator::numeric <= max_sector_share_denominator::numeric "
            "AND positive_threshold_numerator::numeric BETWEEN "
            "-positive_threshold_denominator::numeric AND positive_threshold_denominator::numeric "
            "AND negative_threshold_numerator::numeric BETWEEN "
            "-negative_threshold_denominator::numeric AND negative_threshold_denominator::numeric "
            "AND negative_threshold_numerator::numeric * positive_threshold_denominator::numeric "
            "< positive_threshold_numerator::numeric * negative_threshold_denominator::numeric "
            "AND net_breadth_numerator::numeric BETWEEN "
            "-net_breadth_denominator::numeric AND net_breadth_denominator::numeric",
            name="ck_sector_regime_snapshots_rational_bounds",
        ),
        sa.CheckConstraint(
            "assignment_count > 0 AND exposure_count > 0 "
            "AND advancing_count >= 0 AND unchanged_count >= 0 AND declining_count >= 0",
            name="ck_sector_regime_snapshots_counts",
        ),
        sa.CheckConstraint(
            "regime_classification IN ('POSITIVE_BREADTH', 'MIXED_BREADTH', 'NEGATIVE_BREADTH') "
            "AND result_grade = 'BOUNDED_SECTOR_REGIME_RESEARCH'",
            name="ck_sector_regime_snapshots_restricted_result",
        ),
        sa.CheckConstraint(
            "octet_length(canonical_definition) > 0 AND octet_length(canonical_snapshot) > 0",
            name="ck_sector_regime_snapshots_canonical_nonempty",
        ),
        sa.CheckConstraint(
            "(publication_state = 'DRAFT' AND published_at IS NULL) OR "
            "(publication_state = 'PUBLISHED' AND published_at IS NOT NULL)",
            name="ck_sector_regime_snapshots_publication_state",
        ),
        schema=SCHEMA,
    )
    op.create_table(
        "sector_exposures",
        sa.Column("sector_regime_snapshot_sha256", sa.Text(), nullable=False),
        sa.Column("source_sector_label", sa.Text(), nullable=False),
        sa.Column("member_count", sa.BigInteger(), nullable=False),
        sa.Column("share_numerator", sa.Text(), nullable=False),
        sa.Column("share_denominator", sa.Text(), nullable=False),
        sa.Column("threshold_numerator", sa.Text(), nullable=False),
        sa.Column("threshold_denominator", sa.Text(), nullable=False),
        sa.Column("threshold_status", sa.Text(), nullable=False),
        sa.Column("exposure_sha256", sa.Text(), nullable=False),
        sa.Column("canonical_exposure", sa.LargeBinary(), nullable=False),
        sa.PrimaryKeyConstraint(
            "sector_regime_snapshot_sha256", "source_sector_label", name="pk_sector_exposures"
        ),
        sa.ForeignKeyConstraint(
            ["sector_regime_snapshot_sha256"],
            ["market_data.sector_regime_snapshots.sector_regime_snapshot_sha256"],
            name="fk_sector_exposures_snapshot",
            ondelete="RESTRICT",
        ),
        sa.CheckConstraint(
            "btrim(source_sector_label) <> '' AND member_count > 0",
            name="ck_sector_exposures_source_and_count",
        ),
        sa.CheckConstraint(
            "share_numerator ~ '^[1-9][0-9]*$' AND share_denominator ~ '^[1-9][0-9]*$' "
            "AND threshold_numerator ~ '^(0|[1-9][0-9]*)$' "
            "AND threshold_denominator ~ '^[1-9][0-9]*$' "
            "AND share_numerator::numeric <= share_denominator::numeric "
            "AND threshold_numerator::numeric <= threshold_denominator::numeric",
            name="ck_sector_exposures_exact_shares",
        ),
        sa.CheckConstraint(
            "threshold_status IN ('AT_OR_BELOW_THRESHOLD', 'ABOVE_THRESHOLD') "
            "AND exposure_sha256 ~ '^[0-9a-f]{64}$'",
            name="ck_sector_exposures_status_hash",
        ),
        sa.CheckConstraint(
            "octet_length(canonical_exposure) > 0", name="ck_sector_exposures_canonical"
        ),
        schema=SCHEMA,
    )
    op.create_table(
        "sector_assignments",
        sa.Column("sector_regime_snapshot_sha256", sa.Text(), nullable=False),
        sa.Column("ranking_snapshot_sha256", sa.Text(), nullable=False),
        sa.Column("as_of_date", sa.Date(), nullable=False),
        sa.Column("market", sa.Text(), nullable=False),
        sa.Column("short_code", sa.Text(), nullable=False),
        sa.Column("standard_code", sa.Text(), nullable=False),
        sa.Column("source_sector_label", sa.Text(), nullable=False),
        sa.Column("ranking_entry_sha256", sa.Text(), nullable=False),
        sa.Column("master_capture_id", sa.Uuid(), nullable=False),
        sa.Column("master_content_sha256", sa.Text(), nullable=False),
        sa.Column("master_capture_identity_sha256", sa.Text(), nullable=False),
        sa.Column("master_evidence_sha256", sa.Text(), nullable=False),
        sa.Column("assignment_sha256", sa.Text(), nullable=False),
        sa.Column("canonical_assignment", sa.LargeBinary(), nullable=False),
        sa.PrimaryKeyConstraint(
            "sector_regime_snapshot_sha256", "market", "short_code", name="pk_sector_assignments"
        ),
        sa.ForeignKeyConstraint(
            ["sector_regime_snapshot_sha256", "ranking_snapshot_sha256", "as_of_date"],
            [
                "market_data.sector_regime_snapshots.sector_regime_snapshot_sha256",
                "market_data.sector_regime_snapshots.ranking_snapshot_sha256",
                "market_data.sector_regime_snapshots.as_of_date",
            ],
            name="fk_sector_assignments_snapshot_ranking_date",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["ranking_snapshot_sha256", "market", "short_code"],
            [
                "market_data.ranking_entries.ranking_snapshot_sha256",
                "market_data.ranking_entries.market",
                "market_data.ranking_entries.short_code",
            ],
            name="fk_sector_assignments_exact_ranking_entry",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["sector_regime_snapshot_sha256", "source_sector_label"],
            [
                "market_data.sector_exposures.sector_regime_snapshot_sha256",
                "market_data.sector_exposures.source_sector_label",
            ],
            name="fk_sector_assignments_exposure",
            ondelete="RESTRICT",
        ),
        sa.CheckConstraint(
            "market IN ('KOSPI', 'KOSDAQ') AND btrim(short_code) <> '' "
            "AND btrim(standard_code) <> '' AND btrim(source_sector_label) <> ''",
            name="ck_sector_assignments_identity",
        ),
        sa.CheckConstraint(
            "ranking_entry_sha256 ~ '^[0-9a-f]{64}$' "
            "AND master_content_sha256 ~ '^[0-9a-f]{64}$' "
            "AND master_capture_identity_sha256 ~ '^[0-9a-f]{64}$' "
            "AND master_evidence_sha256 ~ '^[0-9a-f]{64}$' "
            "AND assignment_sha256 ~ '^[0-9a-f]{64}$'",
            name="ck_sector_assignments_hashes",
        ),
        sa.CheckConstraint(
            "octet_length(canonical_assignment) > 0",
            name="ck_sector_assignments_canonical",
        ),
        schema=SCHEMA,
    )
    op.create_table(
        "sector_breadth_observations",
        sa.Column("sector_regime_snapshot_sha256", sa.Text(), nullable=False),
        sa.Column("ranking_snapshot_sha256", sa.Text(), nullable=False),
        sa.Column("as_of_date", sa.Date(), nullable=False),
        sa.Column("market", sa.Text(), nullable=False),
        sa.Column("short_code", sa.Text(), nullable=False),
        sa.Column("ranking_entry_sha256", sa.Text(), nullable=False),
        sa.Column("previous_day_difference", sa.Text(), nullable=False),
        sa.Column("direction", sa.Text(), nullable=False),
        sa.Column("daily_capture_id", sa.Uuid(), nullable=False),
        sa.Column("daily_content_sha256", sa.Text(), nullable=False),
        sa.Column("daily_capture_identity_sha256", sa.Text(), nullable=False),
        sa.Column("daily_evidence_sha256", sa.Text(), nullable=False),
        sa.Column("observation_sha256", sa.Text(), nullable=False),
        sa.Column("canonical_observation", sa.LargeBinary(), nullable=False),
        sa.PrimaryKeyConstraint(
            "sector_regime_snapshot_sha256",
            "market",
            "short_code",
            name="pk_sector_breadth_observations",
        ),
        sa.ForeignKeyConstraint(
            ["sector_regime_snapshot_sha256", "ranking_snapshot_sha256", "as_of_date"],
            [
                "market_data.sector_regime_snapshots.sector_regime_snapshot_sha256",
                "market_data.sector_regime_snapshots.ranking_snapshot_sha256",
                "market_data.sector_regime_snapshots.as_of_date",
            ],
            name="fk_sector_breadth_observations_snapshot_ranking_date",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["ranking_snapshot_sha256", "market", "short_code"],
            [
                "market_data.ranking_entries.ranking_snapshot_sha256",
                "market_data.ranking_entries.market",
                "market_data.ranking_entries.short_code",
            ],
            name="fk_sector_breadth_observations_exact_ranking_entry",
            ondelete="RESTRICT",
        ),
        sa.CheckConstraint(
            "market IN ('KOSPI', 'KOSDAQ') AND btrim(short_code) <> '' "
            "AND previous_day_difference ~ '^(0|[1-9][0-9]*|-[1-9][0-9]*)$' "
            "AND direction IN ('ADVANCING', 'UNCHANGED', 'DECLINING')",
            name="ck_sector_breadth_observations_source_state",
        ),
        sa.CheckConstraint(
            "ranking_entry_sha256 ~ '^[0-9a-f]{64}$' "
            "AND daily_content_sha256 ~ '^[0-9a-f]{64}$' "
            "AND daily_capture_identity_sha256 ~ '^[0-9a-f]{64}$' "
            "AND daily_evidence_sha256 ~ '^[0-9a-f]{64}$' "
            "AND observation_sha256 ~ '^[0-9a-f]{64}$'",
            name="ck_sector_breadth_observations_hashes",
        ),
        sa.CheckConstraint(
            "(direction = 'ADVANCING' AND previous_day_difference::numeric > 0) OR "
            "(direction = 'UNCHANGED' AND previous_day_difference = '0') OR "
            "(direction = 'DECLINING' AND previous_day_difference::numeric < 0)",
            name="ck_sector_breadth_observations_sign_direction",
        ),
        sa.CheckConstraint(
            "octet_length(canonical_observation) > 0",
            name="ck_sector_breadth_observations_canonical",
        ),
        schema=SCHEMA,
    )
    op.create_index(
        "ix_sector_regime_snapshots_ranking_date",
        "sector_regime_snapshots",
        ["ranking_snapshot_sha256", "as_of_date"],
        schema=SCHEMA,
    )
    op.execute(
        """
        CREATE FUNCTION market_data.guard_sector_regime_snapshot_mutation()
        RETURNS trigger LANGUAGE plpgsql AS $$
        DECLARE
            ranking_entries_count BIGINT;
            actual_assignments BIGINT;
            actual_exposures BIGINT;
            actual_breadth BIGINT;
            exposure_members BIGINT;
            bad_exposure_groups BIGINT;
            bad_exposure_policy BIGINT;
            advancing BIGINT;
            unchanged BIGINT;
            declining BIGINT;
        BEGIN
            IF TG_OP = 'INSERT' THEN
                IF NEW.publication_state <> 'DRAFT' OR NEW.published_at IS NOT NULL THEN
                    RAISE EXCEPTION 'Sector/Regime snapshots must be inserted as drafts';
                END IF;
                RETURN NEW;
            END IF;
            IF OLD.publication_state = 'PUBLISHED' THEN
                RAISE EXCEPTION 'published Sector/Regime snapshots are immutable';
            END IF;
            IF TG_OP = 'DELETE' THEN
                RETURN OLD;
            END IF;
            IF NEW.publication_state <> 'PUBLISHED'
               OR NEW.published_at IS NULL
               OR (to_jsonb(NEW) - 'publication_state' - 'published_at')
                  <> (to_jsonb(OLD) - 'publication_state' - 'published_at') THEN
                RAISE EXCEPTION 'Sector/Regime draft may only be published';
            END IF;
            SELECT entry_count INTO ranking_entries_count
              FROM market_data.ranking_snapshots
             WHERE ranking_snapshot_sha256 = NEW.ranking_snapshot_sha256
               AND publication_state = 'PUBLISHED';
            SELECT count(*) INTO actual_assignments
              FROM market_data.sector_assignments
             WHERE sector_regime_snapshot_sha256 = NEW.sector_regime_snapshot_sha256;
            SELECT count(*), coalesce(sum(member_count), 0)
              INTO actual_exposures, exposure_members
              FROM market_data.sector_exposures
             WHERE sector_regime_snapshot_sha256 = NEW.sector_regime_snapshot_sha256;
            SELECT count(*),
                   count(*) FILTER (WHERE direction = 'ADVANCING'),
                   count(*) FILTER (WHERE direction = 'UNCHANGED'),
                   count(*) FILTER (WHERE direction = 'DECLINING')
              INTO actual_breadth, advancing, unchanged, declining
              FROM market_data.sector_breadth_observations
             WHERE sector_regime_snapshot_sha256 = NEW.sector_regime_snapshot_sha256;
            SELECT count(*) INTO bad_exposure_groups
              FROM market_data.sector_exposures AS e
             WHERE e.sector_regime_snapshot_sha256 = NEW.sector_regime_snapshot_sha256
               AND e.member_count <> (
                   SELECT count(*) FROM market_data.sector_assignments AS a
                    WHERE a.sector_regime_snapshot_sha256 = e.sector_regime_snapshot_sha256
                      AND a.source_sector_label = e.source_sector_label
               );
            SELECT count(*) INTO bad_exposure_policy
              FROM market_data.sector_exposures AS e
             WHERE e.sector_regime_snapshot_sha256 = NEW.sector_regime_snapshot_sha256
               AND (e.threshold_numerator <> NEW.max_sector_share_numerator
                    OR e.threshold_denominator <> NEW.max_sector_share_denominator
                    OR e.share_numerator::numeric * NEW.assignment_count::numeric
                       <> e.member_count::numeric * e.share_denominator::numeric
                    OR e.threshold_status <> CASE
                         WHEN e.share_numerator::numeric * e.threshold_denominator::numeric
                              > e.threshold_numerator::numeric * e.share_denominator::numeric
                         THEN 'ABOVE_THRESHOLD' ELSE 'AT_OR_BELOW_THRESHOLD' END);
            IF ranking_entries_count IS NULL
               OR NEW.assignment_count <> ranking_entries_count
               OR actual_assignments <> NEW.assignment_count
               OR actual_breadth <> NEW.assignment_count
               OR advancing <> NEW.advancing_count
               OR unchanged <> NEW.unchanged_count
               OR declining <> NEW.declining_count
               OR actual_exposures <> NEW.exposure_count
               OR exposure_members <> NEW.assignment_count
               OR bad_exposure_groups <> 0
               OR bad_exposure_policy <> 0
               OR NEW.advancing_count + NEW.unchanged_count + NEW.declining_count
                    <> NEW.assignment_count
               OR NEW.net_breadth_numerator::numeric * NEW.assignment_count::numeric
                    <> (NEW.advancing_count - NEW.declining_count)::numeric
                       * NEW.net_breadth_denominator::numeric THEN
                RAISE EXCEPTION 'Sector/Regime publication requires complete exact member evidence';
            END IF;
            IF (NEW.regime_classification = 'POSITIVE_BREADTH'
                AND NEW.net_breadth_numerator::numeric * NEW.positive_threshold_denominator::numeric
                    < NEW.positive_threshold_numerator::numeric
                      * NEW.net_breadth_denominator::numeric)
               OR (NEW.regime_classification = 'NEGATIVE_BREADTH'
                AND NEW.net_breadth_numerator::numeric * NEW.negative_threshold_denominator::numeric
                    > NEW.negative_threshold_numerator::numeric
                      * NEW.net_breadth_denominator::numeric)
               OR (NEW.regime_classification = 'MIXED_BREADTH'
                AND (NEW.net_breadth_numerator::numeric
                        * NEW.positive_threshold_denominator::numeric
                        >= NEW.positive_threshold_numerator::numeric
                           * NEW.net_breadth_denominator::numeric
                     OR NEW.net_breadth_numerator::numeric
                        * NEW.negative_threshold_denominator::numeric
                        <= NEW.negative_threshold_numerator::numeric
                           * NEW.net_breadth_denominator::numeric)) THEN
                RAISE EXCEPTION
                    'Sector/Regime classification differs from exact breadth thresholds';
            END IF;
            RETURN NEW;
        END;
        $$
        """
    )
    op.execute(
        """
        CREATE FUNCTION market_data.guard_sector_regime_child_mutation()
        RETURNS trigger LANGUAGE plpgsql AS $$
        DECLARE
            old_state TEXT;
            new_state TEXT;
        BEGIN
            IF TG_OP <> 'INSERT' THEN
                SELECT publication_state INTO old_state
                  FROM market_data.sector_regime_snapshots
                 WHERE sector_regime_snapshot_sha256 = OLD.sector_regime_snapshot_sha256
                 FOR UPDATE;
                IF old_state = 'PUBLISHED' THEN
                    RAISE EXCEPTION 'published Sector/Regime child rows are immutable';
                END IF;
            END IF;
            IF TG_OP <> 'DELETE' THEN
                SELECT publication_state INTO new_state
                  FROM market_data.sector_regime_snapshots
                 WHERE sector_regime_snapshot_sha256 = NEW.sector_regime_snapshot_sha256
                 FOR UPDATE;
                IF new_state <> 'DRAFT' THEN
                    RAISE EXCEPTION 'Sector/Regime child rows require a draft snapshot';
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
        CREATE TRIGGER trg_sector_regime_snapshots_immutable_published
        BEFORE INSERT OR UPDATE OR DELETE ON market_data.sector_regime_snapshots
        FOR EACH ROW EXECUTE FUNCTION market_data.guard_sector_regime_snapshot_mutation()
        """
    )
    for table in ("sector_exposures", "sector_assignments", "sector_breadth_observations"):
        op.execute(
            f"""
            CREATE TRIGGER trg_{table}_immutable_published
            BEFORE INSERT OR UPDATE OR DELETE ON market_data.{table}
            FOR EACH ROW EXECUTE FUNCTION market_data.guard_sector_regime_child_mutation()
            """
        )
    for table in (
        "sector_regime_snapshots",
        "sector_exposures",
        "sector_assignments",
        "sector_breadth_observations",
    ):
        op.execute(f"REVOKE ALL PRIVILEGES ON market_data.{table} FROM PUBLIC")
        op.execute(f"ALTER TABLE market_data.{table} ENABLE ROW LEVEL SECURITY")


def downgrade() -> None:
    """Keep published Phase 7 identities; downgrade only when all rows are absent."""

    op.execute(
        """
        DO $$
        BEGIN
            IF EXISTS (SELECT 1 FROM market_data.sector_breadth_observations)
               OR EXISTS (SELECT 1 FROM market_data.sector_assignments)
               OR EXISTS (SELECT 1 FROM market_data.sector_exposures)
               OR EXISTS (SELECT 1 FROM market_data.sector_regime_snapshots) THEN
                RAISE EXCEPTION 'cannot downgrade while Phase 7 Sector/Regime records exist';
            END IF;
        END;
        $$
        """
    )
    for table in ("sector_exposures", "sector_assignments", "sector_breadth_observations"):
        op.execute(f"DROP TRIGGER trg_{table}_immutable_published ON market_data.{table}")
    op.execute(
        "DROP TRIGGER trg_sector_regime_snapshots_immutable_published "
        "ON market_data.sector_regime_snapshots"
    )
    op.execute("DROP FUNCTION market_data.guard_sector_regime_child_mutation()")
    op.execute("DROP FUNCTION market_data.guard_sector_regime_snapshot_mutation()")
    op.drop_index(
        "ix_sector_regime_snapshots_ranking_date",
        table_name="sector_regime_snapshots",
        schema=SCHEMA,
    )
    op.drop_table("sector_breadth_observations", schema=SCHEMA)
    op.drop_table("sector_assignments", schema=SCHEMA)
    op.drop_table("sector_exposures", schema=SCHEMA)
    op.drop_table("sector_regime_snapshots", schema=SCHEMA)
