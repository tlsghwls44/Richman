"""Persist bounded Market Data metadata in a private application schema."""

import sqlalchemy as sa
from alembic import op

revision = "0003_market_data_metadata"
down_revision = "0002_alembic_version_rls"
branch_labels = None
depends_on = None

SCHEMA = "market_data"
TABLES = (
    "data_source_policy_versions",
    "ingestion_runs",
    "raw_artifacts",
    "artifact_captures",
    "validation_findings",
    "dataset_versions",
    "dataset_version_captures",
)


def upgrade() -> None:
    """Create the private metadata graph without granting client access."""

    op.execute(sa.schema.CreateSchema(SCHEMA))
    op.execute(sa.text("REVOKE ALL PRIVILEGES ON SCHEMA market_data FROM PUBLIC"))

    op.execute(
        """
        CREATE TABLE market_data.data_source_policy_versions (
            source_key TEXT NOT NULL,
            policy_version TEXT NOT NULL,
            license_status TEXT NOT NULL,
            valid_from TIMESTAMPTZ NULL,
            valid_until TIMESTAMPTZ NULL,
            permitted_purposes TEXT[] NOT NULL,
            permitted_storage TEXT[] NOT NULL,
            retention_class TEXT NOT NULL,
            purge_dependency TEXT NOT NULL,
            created_at TIMESTAMPTZ NOT NULL,
            CONSTRAINT pk_data_source_policy_versions
                PRIMARY KEY (source_key, policy_version),
            CONSTRAINT ck_data_source_policy_versions_source_key_nonempty
                CHECK (btrim(source_key) <> ''),
            CONSTRAINT ck_data_source_policy_versions_policy_version_nonempty
                CHECK (btrim(policy_version) <> ''),
            CONSTRAINT ck_data_source_policy_versions_license_status
                CHECK (license_status IN ('ACTIVE', 'INACTIVE', 'REVOKED', 'UNKNOWN')),
            CONSTRAINT ck_data_source_policy_versions_validity_window
                CHECK (valid_until IS NULL OR valid_from IS NULL OR valid_until > valid_from),
            CONSTRAINT ck_data_source_policy_versions_permitted_purposes
                CHECK (cardinality(permitted_purposes) > 0),
            CONSTRAINT ck_data_source_policy_versions_permitted_storage
                CHECK (cardinality(permitted_storage) > 0),
            CONSTRAINT ck_data_source_policy_versions_retention_class_nonempty
                CHECK (btrim(retention_class) <> ''),
            CONSTRAINT ck_data_source_policy_versions_purge_dependency_nonempty
                CHECK (btrim(purge_dependency) <> '')
        )
        """
    )
    op.create_index(
        "ix_data_source_policy_versions_validity",
        "data_source_policy_versions",
        ["source_key", "valid_from", "valid_until"],
        schema=SCHEMA,
    )

    op.execute(
        """
        CREATE TABLE market_data.ingestion_runs (
            run_id UUID NOT NULL,
            source_key TEXT NOT NULL,
            policy_version TEXT NOT NULL,
            started_at TIMESTAMPTZ NOT NULL,
            request_set_sha256 TEXT NOT NULL,
            CONSTRAINT pk_ingestion_runs PRIMARY KEY (run_id),
            CONSTRAINT uq_ingestion_runs_run_source UNIQUE (run_id, source_key),
            CONSTRAINT fk_ingestion_runs_source_policy
                FOREIGN KEY (source_key, policy_version)
                REFERENCES market_data.data_source_policy_versions (source_key, policy_version)
                ON DELETE RESTRICT,
            CONSTRAINT ck_ingestion_runs_request_set_sha256
                CHECK (request_set_sha256 ~ '^[0-9a-f]{64}$')
        )
        """
    )
    op.create_index(
        "ix_ingestion_runs_policy_started_at",
        "ingestion_runs",
        ["source_key", "policy_version", "started_at"],
        schema=SCHEMA,
    )

    op.execute(
        """
        CREATE TABLE market_data.raw_artifacts (
            content_sha256 TEXT NOT NULL,
            content_length BIGINT NOT NULL,
            CONSTRAINT pk_raw_artifacts PRIMARY KEY (content_sha256, content_length),
            CONSTRAINT ck_raw_artifacts_content_sha256
                CHECK (content_sha256 ~ '^[0-9a-f]{64}$'),
            CONSTRAINT ck_raw_artifacts_content_length CHECK (content_length >= 0)
        )
        """
    )

    op.execute(
        """
        CREATE TABLE market_data.artifact_captures (
            capture_id UUID NOT NULL,
            run_id UUID NOT NULL,
            source_key TEXT NOT NULL,
            resource_key TEXT NOT NULL,
            request_sha256 TEXT NOT NULL,
            content_sha256 TEXT NOT NULL,
            content_length BIGINT NOT NULL,
            fetched_at TIMESTAMPTZ NOT NULL,
            source_revision TEXT NULL,
            artifact_format TEXT NOT NULL,
            CONSTRAINT pk_artifact_captures PRIMARY KEY (capture_id),
            CONSTRAINT uq_artifact_captures_capture_artifact
                UNIQUE (capture_id, content_sha256, content_length),
            CONSTRAINT fk_artifact_captures_run_source
                FOREIGN KEY (run_id, source_key)
                REFERENCES market_data.ingestion_runs (run_id, source_key)
                ON DELETE RESTRICT,
            CONSTRAINT fk_artifact_captures_raw_artifact
                FOREIGN KEY (content_sha256, content_length)
                REFERENCES market_data.raw_artifacts (content_sha256, content_length)
                ON DELETE RESTRICT,
            CONSTRAINT ck_artifact_captures_resource_key_nonempty
                CHECK (btrim(resource_key) <> ''),
            CONSTRAINT ck_artifact_captures_request_sha256
                CHECK (request_sha256 ~ '^[0-9a-f]{64}$'),
            CONSTRAINT ck_artifact_captures_source_revision_nonempty
                CHECK (source_revision IS NULL OR btrim(source_revision) <> ''),
            CONSTRAINT ck_artifact_captures_artifact_format_nonempty
                CHECK (btrim(artifact_format) <> '')
        )
        """
    )
    op.create_index(
        "ix_artifact_captures_run_id",
        "artifact_captures",
        ["run_id"],
        schema=SCHEMA,
    )
    op.create_index(
        "ix_artifact_captures_resource_fetched_at",
        "artifact_captures",
        ["source_key", "resource_key", "fetched_at"],
        schema=SCHEMA,
    )
    op.create_index(
        "ix_artifact_captures_artifact",
        "artifact_captures",
        ["content_sha256", "content_length"],
        schema=SCHEMA,
    )

    op.execute(
        """
        CREATE TABLE market_data.validation_findings (
            finding_id UUID NOT NULL,
            capture_id UUID NOT NULL,
            content_sha256 TEXT NOT NULL,
            content_length BIGINT NOT NULL,
            rule_id TEXT NOT NULL,
            rule_version TEXT NOT NULL,
            severity TEXT NOT NULL,
            disposition TEXT NOT NULL,
            reason_code TEXT NOT NULL,
            evaluated_at TIMESTAMPTZ NOT NULL,
            CONSTRAINT pk_validation_findings PRIMARY KEY (finding_id),
            CONSTRAINT fk_validation_findings_capture_artifact
                FOREIGN KEY (capture_id, content_sha256, content_length)
                REFERENCES market_data.artifact_captures
                    (capture_id, content_sha256, content_length)
                ON DELETE RESTRICT,
            CONSTRAINT ck_validation_findings_rule_id_nonempty
                CHECK (btrim(rule_id) <> ''),
            CONSTRAINT ck_validation_findings_rule_version_nonempty
                CHECK (btrim(rule_version) <> ''),
            CONSTRAINT ck_validation_findings_severity
                CHECK (severity IN ('INFO', 'WARNING', 'ERROR', 'CRITICAL')),
            CONSTRAINT ck_validation_findings_disposition
                CHECK (disposition IN ('VALID', 'QUARANTINED', 'REJECTED')),
            CONSTRAINT ck_validation_findings_reason_code_nonempty
                CHECK (btrim(reason_code) <> '')
        )
        """
    )
    op.create_index(
        "ix_validation_findings_capture_evaluated_at",
        "validation_findings",
        ["capture_id", "evaluated_at"],
        schema=SCHEMA,
    )
    op.create_index(
        "ix_validation_findings_disposition_severity_reason",
        "validation_findings",
        ["disposition", "severity", "reason_code"],
        schema=SCHEMA,
    )
    op.create_index(
        "ix_validation_findings_rule",
        "validation_findings",
        ["rule_id", "rule_version"],
        schema=SCHEMA,
    )

    op.execute(
        """
        CREATE TABLE market_data.dataset_versions (
            dataset_id TEXT NOT NULL,
            dataset_version TEXT NOT NULL,
            manifest_sha256 TEXT NOT NULL,
            canonical_manifest BYTEA NOT NULL,
            manifest_schema_version TEXT NOT NULL,
            created_at TIMESTAMPTZ NOT NULL,
            git_sha TEXT NOT NULL,
            dependency_lock_sha256 TEXT NOT NULL,
            normalization_version TEXT NOT NULL,
            validation_rule_version TEXT NOT NULL,
            calendar_version TEXT NOT NULL,
            pit_rule_version TEXT NOT NULL,
            coverage_start DATE NOT NULL,
            coverage_end DATE NOT NULL,
            markets TEXT[] NOT NULL,
            restrictions TEXT[] NOT NULL,
            observation_count BIGINT NOT NULL,
            excluded_observation_count BIGINT NOT NULL,
            quarantine_count BIGINT NOT NULL,
            known_gaps TEXT[] NOT NULL,
            research_grade TEXT NOT NULL,
            publication_state TEXT NOT NULL,
            CONSTRAINT pk_dataset_versions PRIMARY KEY (dataset_id, dataset_version),
            CONSTRAINT uq_dataset_versions_manifest_sha256 UNIQUE (manifest_sha256),
            CONSTRAINT ck_dataset_versions_dataset_id_nonempty
                CHECK (btrim(dataset_id) <> ''),
            CONSTRAINT ck_dataset_versions_dataset_version_nonempty
                CHECK (btrim(dataset_version) <> ''),
            CONSTRAINT ck_dataset_versions_manifest_sha256
                CHECK (manifest_sha256 ~ '^[0-9a-f]{64}$'),
            CONSTRAINT ck_dataset_versions_canonical_manifest_nonempty
                CHECK (octet_length(canonical_manifest) > 0),
            CONSTRAINT ck_dataset_versions_manifest_schema_version
                CHECK (manifest_schema_version = 'p2-01-v1'),
            CONSTRAINT ck_dataset_versions_git_sha
                CHECK (git_sha ~ '^[0-9a-f]{40}$'),
            CONSTRAINT ck_dataset_versions_dependency_lock_sha256
                CHECK (dependency_lock_sha256 ~ '^[0-9a-f]{64}$'),
            CONSTRAINT ck_dataset_versions_coverage_window
                CHECK (coverage_start <= coverage_end),
            CONSTRAINT ck_dataset_versions_markets CHECK (cardinality(markets) > 0),
            CONSTRAINT ck_dataset_versions_restrictions
                CHECK (cardinality(restrictions) > 0),
            CONSTRAINT ck_dataset_versions_observation_count
                CHECK (observation_count >= 0),
            CONSTRAINT ck_dataset_versions_excluded_observation_count
                CHECK (excluded_observation_count >= 0),
            CONSTRAINT ck_dataset_versions_quarantine_count
                CHECK (quarantine_count >= 0),
            CONSTRAINT ck_dataset_versions_research_grade
                CHECK (research_grade IN ('NOT_BACKTEST_GRADE', 'BOUNDED_RESEARCH')),
            CONSTRAINT ck_dataset_versions_publication_state
                CHECK (publication_state IN ('DRAFT', 'PUBLISHED'))
        )
        """
    )
    op.create_index(
        "ix_dataset_versions_state_grade_created_at",
        "dataset_versions",
        ["publication_state", "research_grade", "created_at"],
        schema=SCHEMA,
    )

    op.execute(
        """
        CREATE TABLE market_data.dataset_version_captures (
            dataset_id TEXT NOT NULL,
            dataset_version TEXT NOT NULL,
            capture_id UUID NOT NULL,
            CONSTRAINT pk_dataset_version_captures
                PRIMARY KEY (dataset_id, dataset_version, capture_id),
            CONSTRAINT fk_dataset_version_captures_dataset_version
                FOREIGN KEY (dataset_id, dataset_version)
                REFERENCES market_data.dataset_versions (dataset_id, dataset_version)
                ON DELETE RESTRICT,
            CONSTRAINT fk_dataset_version_captures_capture
                FOREIGN KEY (capture_id)
                REFERENCES market_data.artifact_captures (capture_id)
                ON DELETE RESTRICT
        )
        """
    )
    op.create_index(
        "ix_dataset_version_captures_capture_id",
        "dataset_version_captures",
        ["capture_id"],
        schema=SCHEMA,
    )

    op.execute(sa.text("REVOKE ALL PRIVILEGES ON ALL TABLES IN SCHEMA market_data FROM PUBLIC"))
    for table_name in TABLES:
        op.execute(sa.text(f'ALTER TABLE "{SCHEMA}"."{table_name}" ENABLE ROW LEVEL SECURITY'))


def downgrade() -> None:
    """Remove only known P2-02 objects and fail on unexpected schema contents."""

    op.drop_table("dataset_version_captures", schema=SCHEMA)
    op.drop_table("dataset_versions", schema=SCHEMA)
    op.drop_table("validation_findings", schema=SCHEMA)
    op.drop_table("artifact_captures", schema=SCHEMA)
    op.drop_table("raw_artifacts", schema=SCHEMA)
    op.drop_table("ingestion_runs", schema=SCHEMA)
    op.drop_table("data_source_policy_versions", schema=SCHEMA)
    op.execute(sa.schema.DropSchema(SCHEMA, cascade=False))
