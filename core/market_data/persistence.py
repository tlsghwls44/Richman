"""SQLAlchemy Core metadata for bounded Market Data persistence.

Pydantic contracts remain the domain authority. Importing this module only
declares metadata; it never connects to a database or performs I/O.
"""

from sqlalchemy import (
    ARRAY,
    BigInteger,
    CheckConstraint,
    Column,
    Date,
    DateTime,
    ForeignKeyConstraint,
    Index,
    LargeBinary,
    MetaData,
    PrimaryKeyConstraint,
    Table,
    Text,
    UniqueConstraint,
    Uuid,
)

MARKET_DATA_SCHEMA = "market_data"

NAMING_CONVENTION = {
    "ix": "ix_%(table_name)s_%(column_0_N_name)s",
    "uq": "uq_%(table_name)s_%(column_0_N_name)s",
    "ck": "ck_%(table_name)s_%(column_0_name)s",
    "fk": "fk_%(table_name)s_%(column_0_N_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}

market_data_metadata = MetaData(
    schema=MARKET_DATA_SCHEMA,
    naming_convention=NAMING_CONVENTION,
)

data_source_policy_versions = Table(
    "data_source_policy_versions",
    market_data_metadata,
    Column("source_key", Text, nullable=False),
    Column("policy_version", Text, nullable=False),
    Column("license_status", Text, nullable=False),
    Column("valid_from", DateTime(timezone=True), nullable=True),
    Column("valid_until", DateTime(timezone=True), nullable=True),
    Column("permitted_purposes", ARRAY(Text), nullable=False),
    Column("permitted_storage", ARRAY(Text), nullable=False),
    Column("retention_class", Text, nullable=False),
    Column("purge_dependency", Text, nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False),
    PrimaryKeyConstraint(
        "source_key",
        "policy_version",
        name="pk_data_source_policy_versions",
    ),
    CheckConstraint(
        "btrim(source_key) <> ''",
        name="ck_data_source_policy_versions_source_key_nonempty",
    ),
    CheckConstraint(
        "btrim(policy_version) <> ''",
        name="ck_data_source_policy_versions_policy_version_nonempty",
    ),
    CheckConstraint(
        "license_status IN ('ACTIVE', 'INACTIVE', 'REVOKED', 'UNKNOWN')",
        name="ck_data_source_policy_versions_license_status",
    ),
    CheckConstraint(
        "valid_until IS NULL OR valid_from IS NULL OR valid_until > valid_from",
        name="ck_data_source_policy_versions_validity_window",
    ),
    CheckConstraint(
        "cardinality(permitted_purposes) > 0",
        name="ck_data_source_policy_versions_permitted_purposes",
    ),
    CheckConstraint(
        "cardinality(permitted_storage) > 0",
        name="ck_data_source_policy_versions_permitted_storage",
    ),
    CheckConstraint(
        "btrim(retention_class) <> ''",
        name="ck_data_source_policy_versions_retention_class_nonempty",
    ),
    CheckConstraint(
        "btrim(purge_dependency) <> ''",
        name="ck_data_source_policy_versions_purge_dependency_nonempty",
    ),
)
Index(
    "ix_data_source_policy_versions_validity",
    data_source_policy_versions.c.source_key,
    data_source_policy_versions.c.valid_from,
    data_source_policy_versions.c.valid_until,
)

ingestion_runs = Table(
    "ingestion_runs",
    market_data_metadata,
    Column("run_id", Uuid(as_uuid=True), nullable=False),
    Column("source_key", Text, nullable=False),
    Column("policy_version", Text, nullable=False),
    Column("started_at", DateTime(timezone=True), nullable=False),
    Column("request_set_sha256", Text, nullable=False),
    PrimaryKeyConstraint("run_id", name="pk_ingestion_runs"),
    UniqueConstraint("run_id", "source_key", name="uq_ingestion_runs_run_source"),
    ForeignKeyConstraint(
        ["source_key", "policy_version"],
        [
            "market_data.data_source_policy_versions.source_key",
            "market_data.data_source_policy_versions.policy_version",
        ],
        name="fk_ingestion_runs_source_policy",
        ondelete="RESTRICT",
    ),
    CheckConstraint(
        "request_set_sha256 ~ '^[0-9a-f]{64}$'",
        name="ck_ingestion_runs_request_set_sha256",
    ),
)
Index(
    "ix_ingestion_runs_policy_started_at",
    ingestion_runs.c.source_key,
    ingestion_runs.c.policy_version,
    ingestion_runs.c.started_at,
)

raw_artifacts = Table(
    "raw_artifacts",
    market_data_metadata,
    Column("content_sha256", Text, nullable=False),
    Column("content_length", BigInteger, nullable=False),
    PrimaryKeyConstraint(
        "content_sha256",
        "content_length",
        name="pk_raw_artifacts",
    ),
    CheckConstraint(
        "content_sha256 ~ '^[0-9a-f]{64}$'",
        name="ck_raw_artifacts_content_sha256",
    ),
    CheckConstraint(
        "content_length >= 0",
        name="ck_raw_artifacts_content_length",
    ),
)

artifact_captures = Table(
    "artifact_captures",
    market_data_metadata,
    Column("capture_id", Uuid(as_uuid=True), nullable=False),
    Column("run_id", Uuid(as_uuid=True), nullable=False),
    Column("source_key", Text, nullable=False),
    Column("resource_key", Text, nullable=False),
    Column("request_sha256", Text, nullable=False),
    Column("content_sha256", Text, nullable=False),
    Column("content_length", BigInteger, nullable=False),
    Column("fetched_at", DateTime(timezone=True), nullable=False),
    Column("source_revision", Text, nullable=True),
    Column("artifact_format", Text, nullable=False),
    PrimaryKeyConstraint("capture_id", name="pk_artifact_captures"),
    UniqueConstraint(
        "capture_id",
        "content_sha256",
        "content_length",
        name="uq_artifact_captures_capture_artifact",
    ),
    ForeignKeyConstraint(
        ["run_id", "source_key"],
        ["market_data.ingestion_runs.run_id", "market_data.ingestion_runs.source_key"],
        name="fk_artifact_captures_run_source",
        ondelete="RESTRICT",
    ),
    ForeignKeyConstraint(
        ["content_sha256", "content_length"],
        ["market_data.raw_artifacts.content_sha256", "market_data.raw_artifacts.content_length"],
        name="fk_artifact_captures_raw_artifact",
        ondelete="RESTRICT",
    ),
    CheckConstraint(
        "btrim(resource_key) <> ''",
        name="ck_artifact_captures_resource_key_nonempty",
    ),
    CheckConstraint(
        "request_sha256 ~ '^[0-9a-f]{64}$'",
        name="ck_artifact_captures_request_sha256",
    ),
    CheckConstraint(
        "source_revision IS NULL OR btrim(source_revision) <> ''",
        name="ck_artifact_captures_source_revision_nonempty",
    ),
    CheckConstraint(
        "btrim(artifact_format) <> ''",
        name="ck_artifact_captures_artifact_format_nonempty",
    ),
)
Index("ix_artifact_captures_run_id", artifact_captures.c.run_id)
Index(
    "ix_artifact_captures_resource_fetched_at",
    artifact_captures.c.source_key,
    artifact_captures.c.resource_key,
    artifact_captures.c.fetched_at,
)
Index(
    "ix_artifact_captures_artifact",
    artifact_captures.c.content_sha256,
    artifact_captures.c.content_length,
)

validation_findings = Table(
    "validation_findings",
    market_data_metadata,
    Column("finding_id", Uuid(as_uuid=True), nullable=False),
    Column("capture_id", Uuid(as_uuid=True), nullable=False),
    Column("content_sha256", Text, nullable=False),
    Column("content_length", BigInteger, nullable=False),
    Column("rule_id", Text, nullable=False),
    Column("rule_version", Text, nullable=False),
    Column("severity", Text, nullable=False),
    Column("disposition", Text, nullable=False),
    Column("reason_code", Text, nullable=False),
    Column("evaluated_at", DateTime(timezone=True), nullable=False),
    PrimaryKeyConstraint("finding_id", name="pk_validation_findings"),
    ForeignKeyConstraint(
        ["capture_id", "content_sha256", "content_length"],
        [
            "market_data.artifact_captures.capture_id",
            "market_data.artifact_captures.content_sha256",
            "market_data.artifact_captures.content_length",
        ],
        name="fk_validation_findings_capture_artifact",
        ondelete="RESTRICT",
    ),
    CheckConstraint("btrim(rule_id) <> ''", name="ck_validation_findings_rule_id_nonempty"),
    CheckConstraint(
        "btrim(rule_version) <> ''",
        name="ck_validation_findings_rule_version_nonempty",
    ),
    CheckConstraint(
        "severity IN ('INFO', 'WARNING', 'ERROR', 'CRITICAL')",
        name="ck_validation_findings_severity",
    ),
    CheckConstraint(
        "disposition IN ('VALID', 'QUARANTINED', 'REJECTED')",
        name="ck_validation_findings_disposition",
    ),
    CheckConstraint(
        "btrim(reason_code) <> ''",
        name="ck_validation_findings_reason_code_nonempty",
    ),
)
Index(
    "ix_validation_findings_capture_evaluated_at",
    validation_findings.c.capture_id,
    validation_findings.c.evaluated_at,
)
Index(
    "ix_validation_findings_disposition_severity_reason",
    validation_findings.c.disposition,
    validation_findings.c.severity,
    validation_findings.c.reason_code,
)
Index(
    "ix_validation_findings_rule",
    validation_findings.c.rule_id,
    validation_findings.c.rule_version,
)

dataset_versions = Table(
    "dataset_versions",
    market_data_metadata,
    Column("dataset_id", Text, nullable=False),
    Column("dataset_version", Text, nullable=False),
    Column("manifest_sha256", Text, nullable=False),
    Column("canonical_manifest", LargeBinary, nullable=False),
    Column("manifest_schema_version", Text, nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Column("git_sha", Text, nullable=False),
    Column("dependency_lock_sha256", Text, nullable=False),
    Column("normalization_version", Text, nullable=False),
    Column("validation_rule_version", Text, nullable=False),
    Column("calendar_version", Text, nullable=False),
    Column("pit_rule_version", Text, nullable=False),
    Column("coverage_start", Date, nullable=False),
    Column("coverage_end", Date, nullable=False),
    Column("markets", ARRAY(Text), nullable=False),
    Column("restrictions", ARRAY(Text), nullable=False),
    Column("observation_count", BigInteger, nullable=False),
    Column("excluded_observation_count", BigInteger, nullable=False),
    Column("quarantine_count", BigInteger, nullable=False),
    Column("known_gaps", ARRAY(Text), nullable=False),
    Column("research_grade", Text, nullable=False),
    Column("publication_state", Text, nullable=False),
    Column("materialization_sha256", Text, nullable=True),
    Column("replay_recipe", LargeBinary, nullable=True),
    Column("replay_recipe_sha256", Text, nullable=True),
    Column("published_at", DateTime(timezone=True), nullable=True),
    Column("published_by", Text, nullable=True),
    PrimaryKeyConstraint("dataset_id", "dataset_version", name="pk_dataset_versions"),
    UniqueConstraint("manifest_sha256", name="uq_dataset_versions_manifest_sha256"),
    CheckConstraint("btrim(dataset_id) <> ''", name="ck_dataset_versions_dataset_id_nonempty"),
    CheckConstraint(
        "btrim(dataset_version) <> ''",
        name="ck_dataset_versions_dataset_version_nonempty",
    ),
    CheckConstraint(
        "manifest_sha256 ~ '^[0-9a-f]{64}$'",
        name="ck_dataset_versions_manifest_sha256",
    ),
    CheckConstraint(
        "octet_length(canonical_manifest) > 0",
        name="ck_dataset_versions_canonical_manifest_nonempty",
    ),
    CheckConstraint(
        "manifest_schema_version IN ('p2-01-v1', 'p2-09-v1')",
        name="ck_dataset_versions_manifest_schema_version",
    ),
    CheckConstraint(
        "(manifest_schema_version = 'p2-01-v1' "
        "AND materialization_sha256 IS NULL AND replay_recipe IS NULL "
        "AND replay_recipe_sha256 IS NULL AND published_at IS NULL AND published_by IS NULL) "
        "OR (manifest_schema_version = 'p2-09-v1' "
        "AND materialization_sha256 IS NOT NULL "
        "AND materialization_sha256 ~ '^[0-9a-f]{64}$' "
        "AND replay_recipe IS NOT NULL "
        "AND octet_length(replay_recipe) > 0 "
        "AND replay_recipe_sha256 IS NOT NULL "
        "AND replay_recipe_sha256 ~ '^[0-9a-f]{64}$' "
        "AND ((publication_state = 'DRAFT' AND published_at IS NULL AND published_by IS NULL) "
        "OR (publication_state = 'PUBLISHED' AND published_at IS NOT NULL "
        "AND published_by IS NOT NULL "
        "AND btrim(published_by) <> ''))) ",
        name="ck_dataset_versions_p2_09_publication_fields",
    ),
    CheckConstraint("git_sha ~ '^[0-9a-f]{40}$'", name="ck_dataset_versions_git_sha"),
    CheckConstraint(
        "dependency_lock_sha256 ~ '^[0-9a-f]{64}$'",
        name="ck_dataset_versions_dependency_lock_sha256",
    ),
    CheckConstraint(
        "coverage_start <= coverage_end",
        name="ck_dataset_versions_coverage_window",
    ),
    CheckConstraint("cardinality(markets) > 0", name="ck_dataset_versions_markets"),
    CheckConstraint(
        "cardinality(restrictions) > 0",
        name="ck_dataset_versions_restrictions",
    ),
    CheckConstraint(
        "observation_count >= 0",
        name="ck_dataset_versions_observation_count",
    ),
    CheckConstraint(
        "excluded_observation_count >= 0",
        name="ck_dataset_versions_excluded_observation_count",
    ),
    CheckConstraint(
        "quarantine_count >= 0",
        name="ck_dataset_versions_quarantine_count",
    ),
    CheckConstraint(
        "research_grade IN ('NOT_BACKTEST_GRADE', 'BOUNDED_RESEARCH')",
        name="ck_dataset_versions_research_grade",
    ),
    CheckConstraint(
        "publication_state IN ('DRAFT', 'PUBLISHED')",
        name="ck_dataset_versions_publication_state",
    ),
)
Index(
    "ix_dataset_versions_state_grade_created_at",
    dataset_versions.c.publication_state,
    dataset_versions.c.research_grade,
    dataset_versions.c.created_at,
)

dataset_version_captures = Table(
    "dataset_version_captures",
    market_data_metadata,
    Column("dataset_id", Text, nullable=False),
    Column("dataset_version", Text, nullable=False),
    Column("capture_id", Uuid(as_uuid=True), nullable=False),
    PrimaryKeyConstraint(
        "dataset_id",
        "dataset_version",
        "capture_id",
        name="pk_dataset_version_captures",
    ),
    ForeignKeyConstraint(
        ["dataset_id", "dataset_version"],
        ["market_data.dataset_versions.dataset_id", "market_data.dataset_versions.dataset_version"],
        name="fk_dataset_version_captures_dataset_version",
        ondelete="RESTRICT",
    ),
    ForeignKeyConstraint(
        ["capture_id"],
        ["market_data.artifact_captures.capture_id"],
        name="fk_dataset_version_captures_capture",
        ondelete="RESTRICT",
    ),
)
Index(
    "ix_dataset_version_captures_capture_id",
    dataset_version_captures.c.capture_id,
)

dataset_version_findings = Table(
    "dataset_version_findings",
    market_data_metadata,
    Column("dataset_id", Text, nullable=False),
    Column("dataset_version", Text, nullable=False),
    Column("finding_id", Uuid(as_uuid=True), nullable=False),
    PrimaryKeyConstraint(
        "dataset_id",
        "dataset_version",
        "finding_id",
        name="pk_dataset_version_findings",
    ),
    ForeignKeyConstraint(
        ["dataset_id", "dataset_version"],
        ["market_data.dataset_versions.dataset_id", "market_data.dataset_versions.dataset_version"],
        name="fk_dataset_version_findings_dataset_version",
        ondelete="RESTRICT",
    ),
    ForeignKeyConstraint(
        ["finding_id"],
        ["market_data.validation_findings.finding_id"],
        name="fk_dataset_version_findings_finding",
        ondelete="RESTRICT",
    ),
)
Index(
    "ix_dataset_version_findings_finding_id",
    dataset_version_findings.c.finding_id,
)

universe_snapshots = Table(
    "universe_snapshots",
    market_data_metadata,
    Column("universe_id", Text, nullable=False),
    Column("universe_version", Text, nullable=False),
    Column("as_of_date", Date, nullable=False),
    Column("source_dataset_id", Text, nullable=False),
    Column("source_dataset_version", Text, nullable=False),
    Column("source_manifest_sha256", Text, nullable=False),
    Column("source_materialization_sha256", Text, nullable=False),
    Column("selected_markets", ARRAY(Text), nullable=False),
    Column("rule_version", Text, nullable=False),
    Column("rule_config_sha256", Text, nullable=False),
    Column("rule_config", LargeBinary, nullable=False),
    Column("canonical_definition", LargeBinary, nullable=False),
    Column("universe_sha256", Text, nullable=False),
    Column("included_count", BigInteger, nullable=False),
    Column("excluded_count", BigInteger, nullable=False),
    Column("publication_state", Text, nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Column("published_at", DateTime(timezone=True), nullable=True),
    PrimaryKeyConstraint(
        "universe_id",
        "universe_version",
        "as_of_date",
        name="pk_universe_snapshots",
    ),
    UniqueConstraint("universe_sha256", name="uq_universe_snapshots_sha256"),
    UniqueConstraint(
        "universe_id",
        "universe_version",
        "as_of_date",
        "source_dataset_id",
        "source_dataset_version",
        "source_manifest_sha256",
        "universe_sha256",
        name="uq_universe_snapshots_exact_dataset_pin",
    ),
    ForeignKeyConstraint(
        ["source_dataset_id", "source_dataset_version"],
        ["market_data.dataset_versions.dataset_id", "market_data.dataset_versions.dataset_version"],
        name="fk_universe_snapshots_dataset_version",
        ondelete="RESTRICT",
    ),
    CheckConstraint("btrim(universe_id) <> ''", name="ck_universe_snapshots_universe_id_nonempty"),
    CheckConstraint(
        "btrim(universe_version) <> ''",
        name="ck_universe_snapshots_universe_version_nonempty",
    ),
    CheckConstraint(
        "source_manifest_sha256 ~ '^[0-9a-f]{64}$'",
        name="ck_universe_snapshots_manifest_sha256",
    ),
    CheckConstraint(
        "source_materialization_sha256 ~ '^[0-9a-f]{64}$'",
        name="ck_universe_snapshots_materialization_sha256",
    ),
    CheckConstraint(
        "rule_config_sha256 ~ '^[0-9a-f]{64}$'",
        name="ck_universe_snapshots_rule_config_sha256",
    ),
    CheckConstraint(
        "octet_length(rule_config) > 0 AND octet_length(canonical_definition) > 0",
        name="ck_universe_snapshots_canonical_bytes_nonempty",
    ),
    CheckConstraint(
        "universe_sha256 ~ '^[0-9a-f]{64}$'",
        name="ck_universe_snapshots_universe_sha256",
    ),
    CheckConstraint(
        "cardinality(selected_markets) > 0",
        name="ck_universe_snapshots_selected_markets",
    ),
    CheckConstraint(
        "included_count >= 0 AND excluded_count >= 0",
        name="ck_universe_snapshots_membership_counts",
    ),
    CheckConstraint(
        "(publication_state = 'DRAFT' AND published_at IS NULL) OR "
        "(publication_state = 'PUBLISHED' AND published_at IS NOT NULL)",
        name="ck_universe_snapshots_publication_state",
    ),
)
Index(
    "ix_universe_snapshots_source_pin",
    universe_snapshots.c.source_dataset_id,
    universe_snapshots.c.source_dataset_version,
    universe_snapshots.c.source_manifest_sha256,
)

universe_membership_decisions = Table(
    "universe_membership_decisions",
    market_data_metadata,
    Column("universe_id", Text, nullable=False),
    Column("universe_version", Text, nullable=False),
    Column("as_of_date", Date, nullable=False),
    Column("market", Text, nullable=False),
    Column("short_code", Text, nullable=False),
    Column("standard_code", Text, nullable=True),
    Column("status", Text, nullable=False),
    Column("reason_codes", ARRAY(Text), nullable=False),
    Column("decision_sha256", Text, nullable=False),
    Column("evidence_sha256", Text, nullable=False),
    Column("canonical_evidence", LargeBinary, nullable=False),
    PrimaryKeyConstraint(
        "universe_id",
        "universe_version",
        "as_of_date",
        "market",
        "short_code",
        name="pk_universe_membership_decisions",
    ),
    ForeignKeyConstraint(
        ["universe_id", "universe_version", "as_of_date"],
        [
            "market_data.universe_snapshots.universe_id",
            "market_data.universe_snapshots.universe_version",
            "market_data.universe_snapshots.as_of_date",
        ],
        name="fk_universe_membership_decisions_snapshot",
        ondelete="RESTRICT",
    ),
    CheckConstraint("btrim(market) <> ''", name="ck_universe_membership_market_nonempty"),
    CheckConstraint("btrim(short_code) <> ''", name="ck_universe_membership_short_code_nonempty"),
    CheckConstraint(
        "standard_code IS NULL OR btrim(standard_code) <> ''",
        name="ck_universe_membership_standard_code_nonempty",
    ),
    CheckConstraint(
        "status IN ('INCLUDED', 'EXCLUDED')",
        name="ck_universe_membership_status",
    ),
    CheckConstraint(
        "cardinality(reason_codes) > 0",
        name="ck_universe_membership_reason_codes",
    ),
    CheckConstraint(
        "decision_sha256 ~ '^[0-9a-f]{64}$' AND evidence_sha256 ~ '^[0-9a-f]{64}$'",
        name="ck_universe_membership_hashes",
    ),
    CheckConstraint(
        "octet_length(canonical_evidence) > 0",
        name="ck_universe_membership_evidence_nonempty",
    ),
)
Index(
    "ix_universe_membership_status_market",
    universe_membership_decisions.c.status,
    universe_membership_decisions.c.market,
)

research_run_input_pins = Table(
    "research_run_input_pins",
    market_data_metadata,
    Column("research_run_id", Uuid(as_uuid=True), nullable=False),
    Column("dataset_id", Text, nullable=False),
    Column("dataset_version", Text, nullable=False),
    Column("manifest_sha256", Text, nullable=False),
    Column("universe_id", Text, nullable=False),
    Column("universe_version", Text, nullable=False),
    Column("as_of_date", Date, nullable=False),
    Column("universe_sha256", Text, nullable=False),
    Column("code_git_sha", Text, nullable=False),
    Column("research_config_version", Text, nullable=False),
    Column("research_config_sha256", Text, nullable=False),
    Column("input_pin_sha256", Text, nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False),
    PrimaryKeyConstraint("research_run_id", name="pk_research_run_input_pins"),
    UniqueConstraint("input_pin_sha256", name="uq_research_run_input_pins_sha256"),
    ForeignKeyConstraint(
        ["dataset_id", "dataset_version"],
        ["market_data.dataset_versions.dataset_id", "market_data.dataset_versions.dataset_version"],
        name="fk_research_run_input_pins_dataset_version",
        ondelete="RESTRICT",
    ),
    ForeignKeyConstraint(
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
    CheckConstraint(
        "manifest_sha256 ~ '^[0-9a-f]{64}$' AND universe_sha256 ~ '^[0-9a-f]{64}$'",
        name="ck_research_run_input_pins_source_hashes",
    ),
    CheckConstraint(
        "code_git_sha ~ '^[0-9a-f]{40}$'",
        name="ck_research_run_input_pins_code_git_sha",
    ),
    CheckConstraint(
        "research_config_sha256 ~ '^[0-9a-f]{64}$' AND input_pin_sha256 ~ '^[0-9a-f]{64}$'",
        name="ck_research_run_input_pins_config_hashes",
    ),
    CheckConstraint(
        "btrim(research_config_version) <> ''",
        name="ck_research_run_input_pins_config_version_nonempty",
    ),
)

__all__ = [
    "MARKET_DATA_SCHEMA",
    "artifact_captures",
    "data_source_policy_versions",
    "dataset_version_captures",
    "dataset_version_findings",
    "dataset_versions",
    "ingestion_runs",
    "market_data_metadata",
    "raw_artifacts",
    "research_run_input_pins",
    "validation_findings",
    "universe_membership_decisions",
    "universe_snapshots",
]
