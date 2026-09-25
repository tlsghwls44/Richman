"""Extend the dataset registry for immutable P2-09 publication authority."""

from alembic import op

revision = "0004_p2_09_runtime"
down_revision = "0003_market_data_metadata"
branch_labels = None
depends_on = None

SCHEMA = "market_data"


def upgrade() -> None:
    """Add P2-09 metadata and append-only guards without changing P2-01 rows."""

    op.drop_constraint(
        "ck_dataset_versions_manifest_schema_version",
        "dataset_versions",
        schema=SCHEMA,
        type_="check",
    )
    op.create_check_constraint(
        "ck_dataset_versions_manifest_schema_version",
        "dataset_versions",
        "manifest_schema_version IN ('p2-01-v1', 'p2-09-v1')",
        schema=SCHEMA,
    )
    op.execute(
        """
        ALTER TABLE market_data.dataset_versions
            ADD COLUMN materialization_sha256 TEXT NULL,
            ADD COLUMN replay_recipe BYTEA NULL,
            ADD COLUMN replay_recipe_sha256 TEXT NULL,
            ADD COLUMN published_at TIMESTAMPTZ NULL,
            ADD COLUMN published_by TEXT NULL
        """
    )
    op.create_check_constraint(
        "ck_dataset_versions_p2_09_publication_fields",
        "dataset_versions",
        """
        (manifest_schema_version = 'p2-01-v1'
            AND materialization_sha256 IS NULL
            AND replay_recipe IS NULL
            AND replay_recipe_sha256 IS NULL
            AND published_at IS NULL
            AND published_by IS NULL)
        OR
        (manifest_schema_version = 'p2-09-v1'
            AND materialization_sha256 IS NOT NULL
            AND materialization_sha256 ~ '^[0-9a-f]{64}$'
            AND replay_recipe IS NOT NULL
            AND octet_length(replay_recipe) > 0
            AND replay_recipe_sha256 IS NOT NULL
            AND replay_recipe_sha256 ~ '^[0-9a-f]{64}$'
            AND ((publication_state = 'DRAFT'
                    AND published_at IS NULL AND published_by IS NULL)
                OR (publication_state = 'PUBLISHED'
                    AND published_at IS NOT NULL
                    AND published_by IS NOT NULL
                    AND btrim(published_by) <> '')))
        """,
        schema=SCHEMA,
    )

    op.execute(
        """
        CREATE TABLE market_data.dataset_version_findings (
            dataset_id TEXT NOT NULL,
            dataset_version TEXT NOT NULL,
            finding_id UUID NOT NULL,
            CONSTRAINT pk_dataset_version_findings
                PRIMARY KEY (dataset_id, dataset_version, finding_id),
            CONSTRAINT fk_dataset_version_findings_dataset_version
                FOREIGN KEY (dataset_id, dataset_version)
                REFERENCES market_data.dataset_versions (dataset_id, dataset_version)
                ON DELETE RESTRICT,
            CONSTRAINT fk_dataset_version_findings_finding
                FOREIGN KEY (finding_id)
                REFERENCES market_data.validation_findings (finding_id)
                ON DELETE RESTRICT
        )
        """
    )
    op.create_index(
        "ix_dataset_version_findings_finding_id",
        "dataset_version_findings",
        ["finding_id"],
        schema=SCHEMA,
    )

    op.execute(
        """
        CREATE FUNCTION market_data.reject_published_dataset_version_mutation()
        RETURNS TRIGGER
        LANGUAGE plpgsql
        AS $$
        BEGIN
            IF TG_OP = 'INSERT'
               AND NEW.manifest_schema_version = 'p2-09-v1'
               AND NEW.publication_state <> 'DRAFT' THEN
                RAISE EXCEPTION 'P2-09 dataset versions must be inserted as DRAFT'
                    USING ERRCODE = '55000';
            END IF;
            IF TG_OP IN ('UPDATE', 'DELETE')
               AND OLD.manifest_schema_version = 'p2-09-v1'
               AND OLD.publication_state = 'PUBLISHED' THEN
                RAISE EXCEPTION 'published dataset versions are immutable'
                    USING ERRCODE = '55000';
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
        CREATE FUNCTION market_data.reject_published_dataset_lineage_mutation()
        RETURNS TRIGGER
        LANGUAGE plpgsql
        AS $$
        DECLARE
            old_is_published BOOLEAN := FALSE;
            new_is_published BOOLEAN := FALSE;
        BEGIN
            IF TG_OP IN ('UPDATE', 'DELETE') THEN
                SELECT EXISTS (
                    SELECT 1
                    FROM market_data.dataset_versions
                    WHERE dataset_id = OLD.dataset_id
                      AND dataset_version = OLD.dataset_version
                      AND manifest_schema_version = 'p2-09-v1'
                      AND publication_state = 'PUBLISHED'
                ) INTO old_is_published;
            END IF;
            IF TG_OP IN ('UPDATE', 'INSERT') THEN
                SELECT EXISTS (
                    SELECT 1
                    FROM market_data.dataset_versions
                    WHERE dataset_id = NEW.dataset_id
                      AND dataset_version = NEW.dataset_version
                      AND manifest_schema_version = 'p2-09-v1'
                      AND publication_state = 'PUBLISHED'
                ) INTO new_is_published;
            END IF;
            IF old_is_published OR new_is_published THEN
                RAISE EXCEPTION 'published dataset lineage is immutable'
                    USING ERRCODE = '55000';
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
        CREATE FUNCTION market_data.reject_published_authority_mutation()
        RETURNS TRIGGER
        LANGUAGE plpgsql
        AS $$
        DECLARE
            referenced BOOLEAN;
        BEGIN
            IF TG_TABLE_NAME = 'artifact_captures' THEN
                SELECT EXISTS (
                    SELECT 1
                    FROM market_data.dataset_version_captures AS link
                    JOIN market_data.dataset_versions AS published
                      ON published.dataset_id = link.dataset_id
                     AND published.dataset_version = link.dataset_version
                    WHERE link.capture_id = OLD.capture_id
                      AND published.manifest_schema_version = 'p2-09-v1'
                      AND published.publication_state = 'PUBLISHED'
                ) INTO referenced;
            ELSIF TG_TABLE_NAME = 'validation_findings' THEN
                SELECT EXISTS (
                    SELECT 1
                    FROM market_data.dataset_version_findings AS link
                    JOIN market_data.dataset_versions AS published
                      ON published.dataset_id = link.dataset_id
                     AND published.dataset_version = link.dataset_version
                    WHERE link.finding_id = OLD.finding_id
                      AND published.manifest_schema_version = 'p2-09-v1'
                      AND published.publication_state = 'PUBLISHED'
                ) INTO referenced;
            ELSE
                SELECT EXISTS (
                    SELECT 1
                    FROM market_data.artifact_captures AS capture
                    JOIN market_data.dataset_version_captures AS link
                      ON link.capture_id = capture.capture_id
                    JOIN market_data.dataset_versions AS published
                      ON published.dataset_id = link.dataset_id
                     AND published.dataset_version = link.dataset_version
                    WHERE capture.run_id = OLD.run_id
                      AND published.manifest_schema_version = 'p2-09-v1'
                      AND published.publication_state = 'PUBLISHED'
                ) INTO referenced;
            END IF;
            IF referenced THEN
                RAISE EXCEPTION 'published dataset authority is immutable'
                    USING ERRCODE = '55000';
            END IF;
            RETURN OLD;
        END;
        $$
        """
    )
    op.execute(
        """
        CREATE TRIGGER trg_dataset_versions_immutable_published
        BEFORE INSERT OR UPDATE OR DELETE ON market_data.dataset_versions
        FOR EACH ROW EXECUTE FUNCTION market_data.reject_published_dataset_version_mutation()
        """
    )
    op.execute(
        """
        CREATE TRIGGER trg_dataset_version_captures_immutable_published
        BEFORE INSERT OR UPDATE OR DELETE ON market_data.dataset_version_captures
        FOR EACH ROW EXECUTE FUNCTION market_data.reject_published_dataset_lineage_mutation()
        """
    )
    op.execute(
        """
        CREATE TRIGGER trg_dataset_version_findings_immutable_published
        BEFORE INSERT OR UPDATE OR DELETE ON market_data.dataset_version_findings
        FOR EACH ROW EXECUTE FUNCTION market_data.reject_published_dataset_lineage_mutation()
        """
    )
    op.execute(
        """
        CREATE TRIGGER trg_artifact_captures_immutable_published
        BEFORE UPDATE OR DELETE ON market_data.artifact_captures
        FOR EACH ROW EXECUTE FUNCTION market_data.reject_published_authority_mutation()
        """
    )
    op.execute(
        """
        CREATE TRIGGER trg_ingestion_runs_immutable_published
        BEFORE UPDATE OR DELETE ON market_data.ingestion_runs
        FOR EACH ROW EXECUTE FUNCTION market_data.reject_published_authority_mutation()
        """
    )
    op.execute(
        """
        CREATE TRIGGER trg_validation_findings_immutable_published
        BEFORE UPDATE OR DELETE ON market_data.validation_findings
        FOR EACH ROW EXECUTE FUNCTION market_data.reject_published_authority_mutation()
        """
    )
    op.execute("REVOKE ALL PRIVILEGES ON market_data.dataset_version_findings FROM PUBLIC")
    op.execute("ALTER TABLE market_data.dataset_version_findings ENABLE ROW LEVEL SECURITY")


def downgrade() -> None:
    """Refuse to erase accepted P2-09 publication records during downgrade."""

    op.execute(
        """
        DO $$
        BEGIN
            IF EXISTS (
                SELECT 1 FROM market_data.dataset_versions
                WHERE manifest_schema_version = 'p2-09-v1'
            ) THEN
                RAISE EXCEPTION 'cannot downgrade while P2-09 publication records exist';
            END IF;
        END;
        $$
        """
    )
    op.execute(
        "DROP TRIGGER trg_dataset_version_findings_immutable_published "
        "ON market_data.dataset_version_findings"
    )
    op.execute(
        "DROP TRIGGER trg_dataset_version_captures_immutable_published "
        "ON market_data.dataset_version_captures"
    )
    op.execute(
        "DROP TRIGGER trg_dataset_versions_immutable_published ON market_data.dataset_versions"
    )
    op.execute(
        "DROP TRIGGER trg_validation_findings_immutable_published "
        "ON market_data.validation_findings"
    )
    op.execute("DROP TRIGGER trg_ingestion_runs_immutable_published ON market_data.ingestion_runs")
    op.execute(
        "DROP TRIGGER trg_artifact_captures_immutable_published ON market_data.artifact_captures"
    )
    op.execute("DROP FUNCTION market_data.reject_published_authority_mutation()")
    op.execute("DROP FUNCTION market_data.reject_published_dataset_lineage_mutation()")
    op.execute("DROP FUNCTION market_data.reject_published_dataset_version_mutation()")
    op.drop_table("dataset_version_findings", schema=SCHEMA)
    op.drop_constraint(
        "ck_dataset_versions_p2_09_publication_fields",
        "dataset_versions",
        schema=SCHEMA,
        type_="check",
    )
    op.execute(
        """
        ALTER TABLE market_data.dataset_versions
            DROP COLUMN materialization_sha256,
            DROP COLUMN replay_recipe,
            DROP COLUMN replay_recipe_sha256,
            DROP COLUMN published_at,
            DROP COLUMN published_by
        """
    )
    op.drop_constraint(
        "ck_dataset_versions_manifest_schema_version",
        "dataset_versions",
        schema=SCHEMA,
        type_="check",
    )
    op.create_check_constraint(
        "ck_dataset_versions_manifest_schema_version",
        "dataset_versions",
        "manifest_schema_version = 'p2-01-v1'",
        schema=SCHEMA,
    )
