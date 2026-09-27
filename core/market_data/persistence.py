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
    UniqueConstraint(
        "universe_id",
        "universe_version",
        "as_of_date",
        "market",
        "short_code",
        "decision_sha256",
        "evidence_sha256",
        name="uq_universe_membership_decisions_exact_evidence",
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
    UniqueConstraint(
        "research_run_id",
        "input_pin_sha256",
        "dataset_id",
        "dataset_version",
        "manifest_sha256",
        "universe_id",
        "universe_version",
        "as_of_date",
        "universe_sha256",
        name="uq_research_run_input_pins_exact_binding",
    ),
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

factor_snapshots = Table(
    "factor_snapshots",
    market_data_metadata,
    Column("factor_snapshot_sha256", Text, nullable=False),
    Column("factor_set_id", Text, nullable=False),
    Column("factor_set_version", Text, nullable=False),
    Column("factor_contract_version", Text, nullable=False),
    Column("research_run_id", Uuid(as_uuid=True), nullable=False),
    Column("input_pin_sha256", Text, nullable=False),
    Column("dataset_id", Text, nullable=False),
    Column("dataset_version", Text, nullable=False),
    Column("manifest_sha256", Text, nullable=False),
    Column("universe_id", Text, nullable=False),
    Column("universe_version", Text, nullable=False),
    Column("as_of_date", Date, nullable=False),
    Column("universe_sha256", Text, nullable=False),
    Column("factor_set_sha256", Text, nullable=False),
    Column("canonical_factor_set", LargeBinary, nullable=False),
    Column("observation_count", BigInteger, nullable=False),
    Column("publication_state", Text, nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Column("published_at", DateTime(timezone=True), nullable=True),
    PrimaryKeyConstraint("factor_snapshot_sha256", name="pk_factor_snapshots"),
    UniqueConstraint(
        "factor_snapshot_sha256",
        "factor_set_sha256",
        name="uq_factor_snapshots_sha_factor_set_sha256",
    ),
    UniqueConstraint(
        "research_run_id",
        "factor_set_id",
        "factor_set_version",
        name="uq_factor_snapshots_run_factor_set",
    ),
    UniqueConstraint(
        "factor_snapshot_sha256",
        "research_run_id",
        "input_pin_sha256",
        "universe_id",
        "universe_version",
        "as_of_date",
        "universe_sha256",
        name="uq_factor_snapshots_exact_observation_binding",
    ),
    ForeignKeyConstraint(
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
        name="fk_factor_snapshots_exact_universe_binding",
        ondelete="RESTRICT",
    ),
    CheckConstraint(
        "btrim(factor_set_id) <> '' AND btrim(factor_set_version) <> ''",
        name="ck_factor_snapshots_factor_set_identity",
    ),
    CheckConstraint(
        "factor_contract_version = 'p4-raw-factor-v1'",
        name="ck_factor_snapshots_contract_version",
    ),
    CheckConstraint(
        "input_pin_sha256 ~ '^[0-9a-f]{64}$' AND manifest_sha256 ~ '^[0-9a-f]{64}$' "
        "AND universe_sha256 ~ '^[0-9a-f]{64}$' AND factor_set_sha256 ~ '^[0-9a-f]{64}$' "
        "AND factor_snapshot_sha256 ~ '^[0-9a-f]{64}$'",
        name="ck_factor_snapshots_hashes",
    ),
    CheckConstraint(
        "octet_length(canonical_factor_set) > 0",
        name="ck_factor_snapshots_factor_set_nonempty",
    ),
    CheckConstraint("observation_count >= 0", name="ck_factor_snapshots_observation_count"),
    CheckConstraint(
        "(publication_state = 'DRAFT' AND published_at IS NULL) OR "
        "(publication_state = 'PUBLISHED' AND published_at IS NOT NULL)",
        name="ck_factor_snapshots_publication_state",
    ),
)

factor_observations = Table(
    "factor_observations",
    market_data_metadata,
    Column("factor_snapshot_sha256", Text, nullable=False),
    Column("research_run_id", Uuid(as_uuid=True), nullable=False),
    Column("input_pin_sha256", Text, nullable=False),
    Column("universe_id", Text, nullable=False),
    Column("universe_version", Text, nullable=False),
    Column("as_of_date", Date, nullable=False),
    Column("universe_sha256", Text, nullable=False),
    Column("market", Text, nullable=False),
    Column("short_code", Text, nullable=False),
    Column("standard_code", Text, nullable=True),
    Column("factor_id", Text, nullable=False),
    Column("factor_version", Text, nullable=False),
    Column("factor_definition_sha256", Text, nullable=False),
    Column("source_metric", Text, nullable=False),
    Column("raw_value_integer", Text, nullable=False),
    Column("universe_decision_sha256", Text, nullable=False),
    Column("source_evidence_sha256", Text, nullable=False),
    Column("observation_sha256", Text, nullable=False),
    Column("canonical_observation", LargeBinary, nullable=False),
    PrimaryKeyConstraint(
        "factor_snapshot_sha256",
        "market",
        "short_code",
        "factor_id",
        "factor_version",
        name="pk_factor_observations",
    ),
    UniqueConstraint(
        "factor_snapshot_sha256",
        "market",
        "short_code",
        "factor_id",
        "factor_version",
        "observation_sha256",
        name="uq_factor_observations_exact_sha256",
    ),
    ForeignKeyConstraint(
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
    ForeignKeyConstraint(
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
    CheckConstraint(
        "btrim(market) <> '' AND btrim(short_code) <> '' "
        "AND (standard_code IS NULL OR btrim(standard_code) <> '')",
        name="ck_factor_observations_security_identity",
    ),
    CheckConstraint(
        "factor_id IN ('SIZE_MARKET_CAP_RAW', 'LIQUIDITY_TRADING_VALUE_RAW', "
        "'ACTIVITY_VOLUME_RAW')",
        name="ck_factor_observations_factor_id",
    ),
    CheckConstraint(
        "source_metric IN ('MARKET_CAP', 'TRADING_VALUE', 'VOLUME')",
        name="ck_factor_observations_source_metric",
    ),
    CheckConstraint(
        "(factor_id = 'SIZE_MARKET_CAP_RAW' AND source_metric = 'MARKET_CAP') OR "
        "(factor_id = 'LIQUIDITY_TRADING_VALUE_RAW' AND source_metric = 'TRADING_VALUE') OR "
        "(factor_id = 'ACTIVITY_VOLUME_RAW' AND source_metric = 'VOLUME')",
        name="ck_factor_observations_factor_source_pair",
    ),
    CheckConstraint(
        "raw_value_integer ~ '^(0|[1-9][0-9]*)$'",
        name="ck_factor_observations_raw_value_integer",
    ),
    CheckConstraint(
        "input_pin_sha256 ~ '^[0-9a-f]{64}$' AND universe_sha256 ~ '^[0-9a-f]{64}$' "
        "AND factor_definition_sha256 ~ '^[0-9a-f]{64}$' "
        "AND universe_decision_sha256 ~ '^[0-9a-f]{64}$' "
        "AND source_evidence_sha256 ~ '^[0-9a-f]{64}$' "
        "AND observation_sha256 ~ '^[0-9a-f]{64}$'",
        name="ck_factor_observations_hashes",
    ),
    CheckConstraint(
        "octet_length(canonical_observation) > 0",
        name="ck_factor_observations_canonical_nonempty",
    ),
)
Index(
    "ix_factor_observations_security_factor",
    factor_observations.c.market,
    factor_observations.c.short_code,
    factor_observations.c.factor_id,
)

ranking_snapshots = Table(
    "ranking_snapshots",
    market_data_metadata,
    Column("ranking_snapshot_sha256", Text, nullable=False),
    Column("research_run_id", Uuid(as_uuid=True), nullable=False),
    Column("input_pin_sha256", Text, nullable=False),
    Column("factor_snapshot_sha256", Text, nullable=False),
    Column("dataset_id", Text, nullable=False),
    Column("dataset_version", Text, nullable=False),
    Column("manifest_sha256", Text, nullable=False),
    Column("universe_id", Text, nullable=False),
    Column("universe_version", Text, nullable=False),
    Column("as_of_date", Date, nullable=False),
    Column("universe_sha256", Text, nullable=False),
    Column("factor_set_id", Text, nullable=False),
    Column("factor_set_version", Text, nullable=False),
    Column("factor_set_sha256", Text, nullable=False),
    Column("ranking_id", Text, nullable=False),
    Column("ranking_version", Text, nullable=False),
    Column("ranking_definition_sha256", Text, nullable=False),
    Column("canonical_ranking_definition", LargeBinary, nullable=False),
    Column("entry_count", BigInteger, nullable=False),
    Column("publication_state", Text, nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Column("published_at", DateTime(timezone=True), nullable=True),
    PrimaryKeyConstraint("ranking_snapshot_sha256", name="pk_ranking_snapshots"),
    UniqueConstraint(
        "research_run_id",
        "ranking_id",
        "ranking_version",
        name="uq_ranking_snapshots_run_definition",
    ),
    UniqueConstraint(
        "ranking_snapshot_sha256",
        "factor_snapshot_sha256",
        name="uq_ranking_snapshots_exact_factor_snapshot",
    ),
    ForeignKeyConstraint(
        ["factor_snapshot_sha256", "factor_set_sha256"],
        [
            "market_data.factor_snapshots.factor_snapshot_sha256",
            "market_data.factor_snapshots.factor_set_sha256",
        ],
        name="fk_ranking_snapshots_exact_factor_set",
        ondelete="RESTRICT",
    ),
    ForeignKeyConstraint(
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
    CheckConstraint(
        "ranking_snapshot_sha256 ~ '^[0-9a-f]{64}$' "
        "AND input_pin_sha256 ~ '^[0-9a-f]{64}$' "
        "AND factor_snapshot_sha256 ~ '^[0-9a-f]{64}$' "
        "AND manifest_sha256 ~ '^[0-9a-f]{64}$' "
        "AND universe_sha256 ~ '^[0-9a-f]{64}$' "
        "AND factor_set_sha256 ~ '^[0-9a-f]{64}$' "
        "AND ranking_definition_sha256 ~ '^[0-9a-f]{64}$'",
        name="ck_ranking_snapshots_hashes",
    ),
    CheckConstraint(
        "btrim(factor_set_id) <> '' AND btrim(factor_set_version) <> '' "
        "AND btrim(ranking_id) <> '' AND btrim(ranking_version) <> ''",
        name="ck_ranking_snapshots_definition_identity",
    ),
    CheckConstraint(
        "octet_length(canonical_ranking_definition) > 0",
        name="ck_ranking_snapshots_definition_nonempty",
    ),
    CheckConstraint("entry_count > 0", name="ck_ranking_snapshots_entry_count"),
    CheckConstraint(
        "(publication_state = 'DRAFT' AND published_at IS NULL) OR "
        "(publication_state = 'PUBLISHED' AND published_at IS NOT NULL)",
        name="ck_ranking_snapshots_publication_state",
    ),
)

ranking_entries = Table(
    "ranking_entries",
    market_data_metadata,
    Column("ranking_snapshot_sha256", Text, nullable=False),
    Column("factor_snapshot_sha256", Text, nullable=False),
    Column("market", Text, nullable=False),
    Column("short_code", Text, nullable=False),
    Column("standard_code", Text, nullable=True),
    Column("rank", BigInteger, nullable=False),
    Column("composite_numerator", Text, nullable=False),
    Column("composite_denominator", Text, nullable=False),
    Column("entry_sha256", Text, nullable=False),
    Column("canonical_entry", LargeBinary, nullable=False),
    PrimaryKeyConstraint(
        "ranking_snapshot_sha256", "market", "short_code", name="pk_ranking_entries"
    ),
    UniqueConstraint(
        "ranking_snapshot_sha256",
        "factor_snapshot_sha256",
        "market",
        "short_code",
        name="uq_ranking_entries_exact_factor_identity",
    ),
    ForeignKeyConstraint(
        ["ranking_snapshot_sha256", "factor_snapshot_sha256"],
        [
            "market_data.ranking_snapshots.ranking_snapshot_sha256",
            "market_data.ranking_snapshots.factor_snapshot_sha256",
        ],
        name="fk_ranking_entries_exact_snapshot",
        ondelete="RESTRICT",
    ),
    CheckConstraint(
        "btrim(market) <> '' AND btrim(short_code) <> '' "
        "AND (standard_code IS NULL OR btrim(standard_code) <> '')",
        name="ck_ranking_entries_security_identity",
    ),
    CheckConstraint("rank > 0", name="ck_ranking_entries_rank"),
    CheckConstraint(
        "composite_numerator ~ '^(0|[1-9][0-9]*)$' AND composite_denominator ~ '^[1-9][0-9]*$'",
        name="ck_ranking_entries_exact_score",
    ),
    CheckConstraint("entry_sha256 ~ '^[0-9a-f]{64}$'", name="ck_ranking_entries_sha256"),
    CheckConstraint("octet_length(canonical_entry) > 0", name="ck_ranking_entries_canonical"),
)

ranking_factor_contributions = Table(
    "ranking_factor_contributions",
    market_data_metadata,
    Column("ranking_snapshot_sha256", Text, nullable=False),
    Column("factor_snapshot_sha256", Text, nullable=False),
    Column("market", Text, nullable=False),
    Column("short_code", Text, nullable=False),
    Column("factor_id", Text, nullable=False),
    Column("factor_version", Text, nullable=False),
    Column("factor_definition_sha256", Text, nullable=False),
    Column("raw_value_integer", Text, nullable=False),
    Column("normalized_numerator", Text, nullable=False),
    Column("normalized_denominator", Text, nullable=False),
    Column("direction", Text, nullable=False),
    Column("weight_integer", Text, nullable=False),
    Column("contribution_numerator", Text, nullable=False),
    Column("contribution_denominator", Text, nullable=False),
    Column("source_factor_observation_sha256", Text, nullable=False),
    Column("contribution_sha256", Text, nullable=False),
    Column("canonical_contribution", LargeBinary, nullable=False),
    PrimaryKeyConstraint(
        "ranking_snapshot_sha256",
        "market",
        "short_code",
        "factor_id",
        "factor_version",
        name="pk_ranking_factor_contributions",
    ),
    ForeignKeyConstraint(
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
    ForeignKeyConstraint(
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
    CheckConstraint(
        "btrim(market) <> '' AND btrim(short_code) <> '' AND btrim(factor_version) <> ''",
        name="ck_ranking_factor_contributions_identity",
    ),
    CheckConstraint(
        "factor_id IN ('SIZE_MARKET_CAP_RAW', 'LIQUIDITY_TRADING_VALUE_RAW', "
        "'ACTIVITY_VOLUME_RAW') AND direction = 'HIGHER_IS_BETTER'",
        name="ck_ranking_factor_contributions_policy",
    ),
    CheckConstraint(
        "raw_value_integer ~ '^(0|[1-9][0-9]*)$' "
        "AND normalized_numerator ~ '^(0|[1-9][0-9]*)$' "
        "AND normalized_denominator ~ '^[1-9][0-9]*$' "
        "AND weight_integer ~ '^[1-9][0-9]*$' "
        "AND contribution_numerator ~ '^(0|[1-9][0-9]*)$' "
        "AND contribution_denominator ~ '^[1-9][0-9]*$'",
        name="ck_ranking_factor_contributions_exact_values",
    ),
    CheckConstraint(
        "factor_definition_sha256 ~ '^[0-9a-f]{64}$' "
        "AND source_factor_observation_sha256 ~ '^[0-9a-f]{64}$' "
        "AND contribution_sha256 ~ '^[0-9a-f]{64}$'",
        name="ck_ranking_factor_contributions_hashes",
    ),
    CheckConstraint(
        "octet_length(canonical_contribution) > 0",
        name="ck_ranking_factor_contributions_canonical",
    ),
)
Index(
    "ix_ranking_entries_rank",
    ranking_entries.c.ranking_snapshot_sha256,
    ranking_entries.c.rank,
)

sector_regime_snapshots = Table(
    "sector_regime_snapshots",
    market_data_metadata,
    Column("sector_regime_snapshot_sha256", Text, nullable=False),
    Column("ranking_snapshot_sha256", Text, nullable=False),
    Column("research_run_id", Uuid(as_uuid=True), nullable=False),
    Column("input_pin_sha256", Text, nullable=False),
    Column("dataset_id", Text, nullable=False),
    Column("dataset_version", Text, nullable=False),
    Column("manifest_sha256", Text, nullable=False),
    Column("materialization_sha256", Text, nullable=False),
    Column("universe_id", Text, nullable=False),
    Column("universe_version", Text, nullable=False),
    Column("universe_sha256", Text, nullable=False),
    Column("as_of_date", Date, nullable=False),
    Column("definition_id", Text, nullable=False),
    Column("definition_version", Text, nullable=False),
    Column("definition_sha256", Text, nullable=False),
    Column("canonical_definition", LargeBinary, nullable=False),
    Column("ranking_policy_version", Text, nullable=False),
    Column("sector_assignment_version", Text, nullable=False),
    Column("exposure_policy_version", Text, nullable=False),
    Column("max_sector_share_numerator", Text, nullable=False),
    Column("max_sector_share_denominator", Text, nullable=False),
    Column("breadth_policy_version", Text, nullable=False),
    Column("positive_threshold_numerator", Text, nullable=False),
    Column("positive_threshold_denominator", Text, nullable=False),
    Column("negative_threshold_numerator", Text, nullable=False),
    Column("negative_threshold_denominator", Text, nullable=False),
    Column("assignment_count", BigInteger, nullable=False),
    Column("exposure_count", BigInteger, nullable=False),
    Column("advancing_count", BigInteger, nullable=False),
    Column("unchanged_count", BigInteger, nullable=False),
    Column("declining_count", BigInteger, nullable=False),
    Column("net_breadth_numerator", Text, nullable=False),
    Column("net_breadth_denominator", Text, nullable=False),
    Column("regime_classification", Text, nullable=False),
    Column("result_grade", Text, nullable=False),
    Column("canonical_snapshot", LargeBinary, nullable=False),
    Column("publication_state", Text, nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Column("published_at", DateTime(timezone=True), nullable=True),
    PrimaryKeyConstraint("sector_regime_snapshot_sha256", name="pk_sector_regime_snapshots"),
    UniqueConstraint(
        "ranking_snapshot_sha256",
        "definition_id",
        "definition_version",
        name="uq_sector_regime_snapshots_ranking_definition",
    ),
    UniqueConstraint(
        "sector_regime_snapshot_sha256",
        "ranking_snapshot_sha256",
        "as_of_date",
        name="uq_sector_regime_snapshots_exact_ranking_date",
    ),
    ForeignKeyConstraint(
        ["ranking_snapshot_sha256"],
        ["market_data.ranking_snapshots.ranking_snapshot_sha256"],
        name="fk_sector_regime_snapshots_ranking",
        ondelete="RESTRICT",
    ),
    CheckConstraint(
        "sector_regime_snapshot_sha256 ~ '^[0-9a-f]{64}$' "
        "AND ranking_snapshot_sha256 ~ '^[0-9a-f]{64}$' "
        "AND input_pin_sha256 ~ '^[0-9a-f]{64}$' "
        "AND manifest_sha256 ~ '^[0-9a-f]{64}$' "
        "AND materialization_sha256 ~ '^[0-9a-f]{64}$' "
        "AND universe_sha256 ~ '^[0-9a-f]{64}$' "
        "AND definition_sha256 ~ '^[0-9a-f]{64}$'",
        name="ck_sector_regime_snapshots_hashes",
    ),
    CheckConstraint(
        "btrim(dataset_id) <> '' AND btrim(dataset_version) <> '' "
        "AND btrim(universe_id) <> '' AND btrim(universe_version) <> '' "
        "AND btrim(definition_id) <> '' AND btrim(definition_version) <> ''",
        name="ck_sector_regime_snapshots_identity",
    ),
    CheckConstraint(
        "ranking_policy_version = 'p5-ranking-snapshot-v1' "
        "AND sector_assignment_version = 'p7-source-sector-assignment-v1' "
        "AND exposure_policy_version = 'RANKING_MEMBER_SHARE_V1' "
        "AND breadth_policy_version = 'SOURCE_BREADTH_THRESHOLD_V1'",
        name="ck_sector_regime_snapshots_policy_versions",
    ),
    CheckConstraint(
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
    CheckConstraint(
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
    CheckConstraint(
        "assignment_count > 0 AND exposure_count > 0 "
        "AND advancing_count >= 0 AND unchanged_count >= 0 AND declining_count >= 0",
        name="ck_sector_regime_snapshots_counts",
    ),
    CheckConstraint(
        "regime_classification IN ('POSITIVE_BREADTH', 'MIXED_BREADTH', 'NEGATIVE_BREADTH') "
        "AND result_grade = 'BOUNDED_SECTOR_REGIME_RESEARCH'",
        name="ck_sector_regime_snapshots_restricted_result",
    ),
    CheckConstraint(
        "octet_length(canonical_definition) > 0 AND octet_length(canonical_snapshot) > 0",
        name="ck_sector_regime_snapshots_canonical_nonempty",
    ),
    CheckConstraint(
        "(publication_state = 'DRAFT' AND published_at IS NULL) OR "
        "(publication_state = 'PUBLISHED' AND published_at IS NOT NULL)",
        name="ck_sector_regime_snapshots_publication_state",
    ),
)

sector_exposures = Table(
    "sector_exposures",
    market_data_metadata,
    Column("sector_regime_snapshot_sha256", Text, nullable=False),
    Column("source_sector_label", Text, nullable=False),
    Column("member_count", BigInteger, nullable=False),
    Column("share_numerator", Text, nullable=False),
    Column("share_denominator", Text, nullable=False),
    Column("threshold_numerator", Text, nullable=False),
    Column("threshold_denominator", Text, nullable=False),
    Column("threshold_status", Text, nullable=False),
    Column("exposure_sha256", Text, nullable=False),
    Column("canonical_exposure", LargeBinary, nullable=False),
    PrimaryKeyConstraint(
        "sector_regime_snapshot_sha256", "source_sector_label", name="pk_sector_exposures"
    ),
    ForeignKeyConstraint(
        ["sector_regime_snapshot_sha256"],
        ["market_data.sector_regime_snapshots.sector_regime_snapshot_sha256"],
        name="fk_sector_exposures_snapshot",
        ondelete="RESTRICT",
    ),
    CheckConstraint(
        "btrim(source_sector_label) <> '' AND member_count > 0",
        name="ck_sector_exposures_source_and_count",
    ),
    CheckConstraint(
        "share_numerator ~ '^[1-9][0-9]*$' AND share_denominator ~ '^[1-9][0-9]*$' "
        "AND threshold_numerator ~ '^(0|[1-9][0-9]*)$' "
        "AND threshold_denominator ~ '^[1-9][0-9]*$' "
        "AND share_numerator::numeric <= share_denominator::numeric "
        "AND threshold_numerator::numeric <= threshold_denominator::numeric",
        name="ck_sector_exposures_exact_shares",
    ),
    CheckConstraint(
        "threshold_status IN ('AT_OR_BELOW_THRESHOLD', 'ABOVE_THRESHOLD') "
        "AND exposure_sha256 ~ '^[0-9a-f]{64}$'",
        name="ck_sector_exposures_status_hash",
    ),
    CheckConstraint("octet_length(canonical_exposure) > 0", name="ck_sector_exposures_canonical"),
)

sector_assignments = Table(
    "sector_assignments",
    market_data_metadata,
    Column("sector_regime_snapshot_sha256", Text, nullable=False),
    Column("ranking_snapshot_sha256", Text, nullable=False),
    Column("as_of_date", Date, nullable=False),
    Column("market", Text, nullable=False),
    Column("short_code", Text, nullable=False),
    Column("standard_code", Text, nullable=False),
    Column("source_sector_label", Text, nullable=False),
    Column("ranking_entry_sha256", Text, nullable=False),
    Column("master_capture_id", Uuid(as_uuid=True), nullable=False),
    Column("master_content_sha256", Text, nullable=False),
    Column("master_capture_identity_sha256", Text, nullable=False),
    Column("master_evidence_sha256", Text, nullable=False),
    Column("assignment_sha256", Text, nullable=False),
    Column("canonical_assignment", LargeBinary, nullable=False),
    PrimaryKeyConstraint(
        "sector_regime_snapshot_sha256", "market", "short_code", name="pk_sector_assignments"
    ),
    ForeignKeyConstraint(
        ["sector_regime_snapshot_sha256", "ranking_snapshot_sha256", "as_of_date"],
        [
            "market_data.sector_regime_snapshots.sector_regime_snapshot_sha256",
            "market_data.sector_regime_snapshots.ranking_snapshot_sha256",
            "market_data.sector_regime_snapshots.as_of_date",
        ],
        name="fk_sector_assignments_snapshot_ranking_date",
        ondelete="RESTRICT",
    ),
    ForeignKeyConstraint(
        ["ranking_snapshot_sha256", "market", "short_code"],
        [
            "market_data.ranking_entries.ranking_snapshot_sha256",
            "market_data.ranking_entries.market",
            "market_data.ranking_entries.short_code",
        ],
        name="fk_sector_assignments_exact_ranking_entry",
        ondelete="RESTRICT",
    ),
    ForeignKeyConstraint(
        ["sector_regime_snapshot_sha256", "source_sector_label"],
        [
            "market_data.sector_exposures.sector_regime_snapshot_sha256",
            "market_data.sector_exposures.source_sector_label",
        ],
        name="fk_sector_assignments_exposure",
        ondelete="RESTRICT",
    ),
    CheckConstraint(
        "market IN ('KOSPI', 'KOSDAQ') AND btrim(short_code) <> '' "
        "AND btrim(standard_code) <> '' AND btrim(source_sector_label) <> ''",
        name="ck_sector_assignments_identity",
    ),
    CheckConstraint(
        "ranking_entry_sha256 ~ '^[0-9a-f]{64}$' "
        "AND master_content_sha256 ~ '^[0-9a-f]{64}$' "
        "AND master_capture_identity_sha256 ~ '^[0-9a-f]{64}$' "
        "AND master_evidence_sha256 ~ '^[0-9a-f]{64}$' "
        "AND assignment_sha256 ~ '^[0-9a-f]{64}$'",
        name="ck_sector_assignments_hashes",
    ),
    CheckConstraint(
        "octet_length(canonical_assignment) > 0",
        name="ck_sector_assignments_canonical",
    ),
)

sector_breadth_observations = Table(
    "sector_breadth_observations",
    market_data_metadata,
    Column("sector_regime_snapshot_sha256", Text, nullable=False),
    Column("ranking_snapshot_sha256", Text, nullable=False),
    Column("as_of_date", Date, nullable=False),
    Column("market", Text, nullable=False),
    Column("short_code", Text, nullable=False),
    Column("ranking_entry_sha256", Text, nullable=False),
    Column("previous_day_difference", Text, nullable=False),
    Column("direction", Text, nullable=False),
    Column("daily_capture_id", Uuid(as_uuid=True), nullable=False),
    Column("daily_content_sha256", Text, nullable=False),
    Column("daily_capture_identity_sha256", Text, nullable=False),
    Column("daily_evidence_sha256", Text, nullable=False),
    Column("observation_sha256", Text, nullable=False),
    Column("canonical_observation", LargeBinary, nullable=False),
    PrimaryKeyConstraint(
        "sector_regime_snapshot_sha256",
        "market",
        "short_code",
        name="pk_sector_breadth_observations",
    ),
    ForeignKeyConstraint(
        ["sector_regime_snapshot_sha256", "ranking_snapshot_sha256", "as_of_date"],
        [
            "market_data.sector_regime_snapshots.sector_regime_snapshot_sha256",
            "market_data.sector_regime_snapshots.ranking_snapshot_sha256",
            "market_data.sector_regime_snapshots.as_of_date",
        ],
        name="fk_sector_breadth_observations_snapshot_ranking_date",
        ondelete="RESTRICT",
    ),
    ForeignKeyConstraint(
        ["ranking_snapshot_sha256", "market", "short_code"],
        [
            "market_data.ranking_entries.ranking_snapshot_sha256",
            "market_data.ranking_entries.market",
            "market_data.ranking_entries.short_code",
        ],
        name="fk_sector_breadth_observations_exact_ranking_entry",
        ondelete="RESTRICT",
    ),
    CheckConstraint(
        "market IN ('KOSPI', 'KOSDAQ') AND btrim(short_code) <> '' "
        "AND previous_day_difference ~ '^(0|[1-9][0-9]*|-[1-9][0-9]*)$' "
        "AND direction IN ('ADVANCING', 'UNCHANGED', 'DECLINING')",
        name="ck_sector_breadth_observations_source_state",
    ),
    CheckConstraint(
        "ranking_entry_sha256 ~ '^[0-9a-f]{64}$' "
        "AND daily_content_sha256 ~ '^[0-9a-f]{64}$' "
        "AND daily_capture_identity_sha256 ~ '^[0-9a-f]{64}$' "
        "AND daily_evidence_sha256 ~ '^[0-9a-f]{64}$' "
        "AND observation_sha256 ~ '^[0-9a-f]{64}$'",
        name="ck_sector_breadth_observations_hashes",
    ),
    CheckConstraint(
        "(direction = 'ADVANCING' AND previous_day_difference::numeric > 0) OR "
        "(direction = 'UNCHANGED' AND previous_day_difference = '0') OR "
        "(direction = 'DECLINING' AND previous_day_difference::numeric < 0)",
        name="ck_sector_breadth_observations_sign_direction",
    ),
    CheckConstraint(
        "octet_length(canonical_observation) > 0",
        name="ck_sector_breadth_observations_canonical",
    ),
)

Index(
    "ix_sector_regime_snapshots_ranking_date",
    sector_regime_snapshots.c.ranking_snapshot_sha256,
    sector_regime_snapshots.c.as_of_date,
)

portfolio_snapshots = Table(
    "portfolio_snapshots",
    market_data_metadata,
    Column("portfolio_snapshot_sha256", Text, nullable=False),
    Column("portfolio_id", Text, nullable=False),
    Column("portfolio_version", Text, nullable=False),
    Column("as_of_date", Date, nullable=False),
    Column("definition_sha256", Text, nullable=False),
    Column("canonical_definition", LargeBinary, nullable=False),
    Column("ranking_snapshot_sha256", Text, nullable=False),
    Column("sector_regime_snapshot_sha256", Text, nullable=False),
    Column("previous_portfolio_snapshot_sha256", Text, nullable=True),
    Column("dataset_id", Text, nullable=False),
    Column("dataset_version", Text, nullable=False),
    Column("manifest_sha256", Text, nullable=False),
    Column("materialization_sha256", Text, nullable=False),
    Column("universe_id", Text, nullable=False),
    Column("universe_version", Text, nullable=False),
    Column("pretrade_equity_krw", Text, nullable=False),
    Column("previous_cash_krw", Text, nullable=True),
    Column("investable_budget_krw", Text, nullable=False),
    Column("ending_cash_krw", Text, nullable=False),
    Column("cash_weight_numerator", Text, nullable=False),
    Column("cash_weight_denominator", Text, nullable=False),
    Column("gross_trade_notional_krw", Text, nullable=False),
    Column("turnover_numerator", Text, nullable=False),
    Column("turnover_denominator", Text, nullable=False),
    Column("holding_count", BigInteger, nullable=False),
    Column("delta_count", BigInteger, nullable=False),
    Column("result_grade", Text, nullable=False),
    Column("canonical_snapshot", LargeBinary, nullable=False),
    Column("publication_state", Text, nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Column("published_at", DateTime(timezone=True), nullable=True),
    PrimaryKeyConstraint("portfolio_snapshot_sha256", name="pk_portfolio_snapshots"),
    UniqueConstraint(
        "portfolio_id",
        "portfolio_version",
        "as_of_date",
        name="uq_portfolio_snapshots_logical_date",
    ),
    UniqueConstraint(
        "portfolio_snapshot_sha256",
        "ranking_snapshot_sha256",
        "sector_regime_snapshot_sha256",
        name="uq_portfolio_snapshots_exact_authority",
    ),
    ForeignKeyConstraint(
        ["ranking_snapshot_sha256"],
        ["market_data.ranking_snapshots.ranking_snapshot_sha256"],
        name="fk_portfolio_snapshots_ranking",
        ondelete="RESTRICT",
    ),
    ForeignKeyConstraint(
        ["sector_regime_snapshot_sha256", "ranking_snapshot_sha256", "as_of_date"],
        [
            "market_data.sector_regime_snapshots.sector_regime_snapshot_sha256",
            "market_data.sector_regime_snapshots.ranking_snapshot_sha256",
            "market_data.sector_regime_snapshots.as_of_date",
        ],
        name="fk_portfolio_snapshots_exact_sector_ranking_date",
        ondelete="RESTRICT",
    ),
    ForeignKeyConstraint(
        ["previous_portfolio_snapshot_sha256"],
        ["market_data.portfolio_snapshots.portfolio_snapshot_sha256"],
        name="fk_portfolio_snapshots_previous",
        ondelete="RESTRICT",
    ),
    CheckConstraint(
        "portfolio_snapshot_sha256 ~ '^[0-9a-f]{64}$' "
        "AND definition_sha256 ~ '^[0-9a-f]{64}$' "
        "AND manifest_sha256 ~ '^[0-9a-f]{64}$' "
        "AND materialization_sha256 ~ '^[0-9a-f]{64}$'",
        name="ck_portfolio_snapshots_hashes",
    ),
    CheckConstraint(
        "btrim(portfolio_id) <> '' AND btrim(portfolio_version) <> '' "
        "AND btrim(dataset_id) <> '' AND btrim(dataset_version) <> '' "
        "AND btrim(universe_id) <> '' AND btrim(universe_version) <> ''",
        name="ck_portfolio_snapshots_identity",
    ),
    CheckConstraint(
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
    CheckConstraint(
        "holding_count > 0 AND delta_count >= holding_count "
        "AND result_grade = 'BOUNDED_RESEARCH_PORTFOLIO'",
        name="ck_portfolio_snapshots_counts_grade",
    ),
    CheckConstraint(
        "octet_length(canonical_definition) > 0 AND octet_length(canonical_snapshot) > 0",
        name="ck_portfolio_snapshots_canonical_nonempty",
    ),
    CheckConstraint(
        "(publication_state = 'DRAFT' AND published_at IS NULL) OR "
        "(publication_state = 'PUBLISHED' AND published_at IS NOT NULL)",
        name="ck_portfolio_snapshots_publication_state",
    ),
)

portfolio_holdings = Table(
    "portfolio_holdings",
    market_data_metadata,
    Column("portfolio_snapshot_sha256", Text, nullable=False),
    Column("ranking_snapshot_sha256", Text, nullable=False),
    Column("sector_regime_snapshot_sha256", Text, nullable=False),
    Column("market", Text, nullable=False),
    Column("short_code", Text, nullable=False),
    Column("standard_code", Text, nullable=False),
    Column("signal_rank", BigInteger, nullable=False),
    Column("source_ranking_entry_sha256", Text, nullable=False),
    Column("source_sector_label", Text, nullable=False),
    Column("sector_assignment_sha256", Text, nullable=False),
    Column("reference_close_krw", Text, nullable=False),
    Column("daily_evidence_sha256", Text, nullable=False),
    Column("target_quantity", Text, nullable=False),
    Column("holding_value_krw", Text, nullable=False),
    Column("realized_weight_numerator", Text, nullable=False),
    Column("realized_weight_denominator", Text, nullable=False),
    Column("holding_sha256", Text, nullable=False),
    Column("canonical_holding", LargeBinary, nullable=False),
    PrimaryKeyConstraint(
        "portfolio_snapshot_sha256", "market", "short_code", name="pk_portfolio_holdings"
    ),
    ForeignKeyConstraint(
        ["portfolio_snapshot_sha256", "ranking_snapshot_sha256", "sector_regime_snapshot_sha256"],
        [
            "market_data.portfolio_snapshots.portfolio_snapshot_sha256",
            "market_data.portfolio_snapshots.ranking_snapshot_sha256",
            "market_data.portfolio_snapshots.sector_regime_snapshot_sha256",
        ],
        name="fk_portfolio_holdings_snapshot_authority",
        ondelete="RESTRICT",
    ),
    ForeignKeyConstraint(
        ["ranking_snapshot_sha256", "market", "short_code"],
        [
            "market_data.ranking_entries.ranking_snapshot_sha256",
            "market_data.ranking_entries.market",
            "market_data.ranking_entries.short_code",
        ],
        name="fk_portfolio_holdings_exact_ranking_entry",
        ondelete="RESTRICT",
    ),
    ForeignKeyConstraint(
        ["sector_regime_snapshot_sha256", "market", "short_code"],
        [
            "market_data.sector_assignments.sector_regime_snapshot_sha256",
            "market_data.sector_assignments.market",
            "market_data.sector_assignments.short_code",
        ],
        name="fk_portfolio_holdings_exact_sector_assignment",
        ondelete="RESTRICT",
    ),
    CheckConstraint(
        "market IN ('KOSPI', 'KOSDAQ') AND btrim(short_code) <> '' "
        "AND btrim(standard_code) <> '' AND btrim(source_sector_label) <> '' "
        "AND signal_rank > 0",
        name="ck_portfolio_holdings_security_identity",
    ),
    CheckConstraint(
        "source_ranking_entry_sha256 ~ '^[0-9a-f]{64}$' "
        "AND sector_assignment_sha256 ~ '^[0-9a-f]{64}$' "
        "AND daily_evidence_sha256 ~ '^[0-9a-f]{64}$' "
        "AND holding_sha256 ~ '^[0-9a-f]{64}$'",
        name="ck_portfolio_holdings_hashes",
    ),
    CheckConstraint(
        "reference_close_krw ~ '^[1-9][0-9]*$' "
        "AND target_quantity ~ '^[1-9][0-9]*$' "
        "AND holding_value_krw ~ '^[1-9][0-9]*$' "
        "AND realized_weight_numerator ~ '^[1-9][0-9]*$' "
        "AND realized_weight_denominator ~ '^[1-9][0-9]*$'",
        name="ck_portfolio_holdings_exact_values",
    ),
    CheckConstraint("octet_length(canonical_holding) > 0", name="ck_portfolio_holdings_canonical"),
)

portfolio_rebalance_deltas = Table(
    "portfolio_rebalance_deltas",
    market_data_metadata,
    Column("portfolio_snapshot_sha256", Text, nullable=False),
    Column("previous_portfolio_snapshot_sha256", Text, nullable=True),
    Column("market", Text, nullable=False),
    Column("short_code", Text, nullable=False),
    Column("current_quantity", Text, nullable=False),
    Column("target_quantity", Text, nullable=False),
    Column("quantity_delta", Text, nullable=False),
    Column("reference_close_krw", Text, nullable=False),
    Column("daily_evidence_sha256", Text, nullable=False),
    Column("absolute_delta_notional_krw", Text, nullable=False),
    Column("delta_sha256", Text, nullable=False),
    Column("canonical_delta", LargeBinary, nullable=False),
    PrimaryKeyConstraint(
        "portfolio_snapshot_sha256",
        "market",
        "short_code",
        name="pk_portfolio_rebalance_deltas",
    ),
    UniqueConstraint(
        "portfolio_snapshot_sha256",
        "market",
        "short_code",
        "delta_sha256",
        name="uq_portfolio_rebalance_deltas_exact_delta",
    ),
    ForeignKeyConstraint(
        ["portfolio_snapshot_sha256"],
        ["market_data.portfolio_snapshots.portfolio_snapshot_sha256"],
        name="fk_portfolio_rebalance_deltas_snapshot",
        ondelete="RESTRICT",
    ),
    ForeignKeyConstraint(
        ["previous_portfolio_snapshot_sha256", "market", "short_code"],
        [
            "market_data.portfolio_holdings.portfolio_snapshot_sha256",
            "market_data.portfolio_holdings.market",
            "market_data.portfolio_holdings.short_code",
        ],
        name="fk_portfolio_rebalance_deltas_previous_holding",
        ondelete="RESTRICT",
    ),
    CheckConstraint(
        "market IN ('KOSPI', 'KOSDAQ') AND btrim(short_code) <> ''",
        name="ck_portfolio_rebalance_deltas_identity",
    ),
    CheckConstraint(
        "current_quantity ~ '^(0|[1-9][0-9]*)$' "
        "AND target_quantity ~ '^(0|[1-9][0-9]*)$' "
        "AND quantity_delta ~ '^(0|[1-9][0-9]*|-[1-9][0-9]*)$' "
        "AND reference_close_krw ~ '^[1-9][0-9]*$' "
        "AND absolute_delta_notional_krw ~ '^(0|[1-9][0-9]*)$'",
        name="ck_portfolio_rebalance_deltas_exact_values",
    ),
    CheckConstraint(
        "daily_evidence_sha256 ~ '^[0-9a-f]{64}$' AND delta_sha256 ~ '^[0-9a-f]{64}$'",
        name="ck_portfolio_rebalance_deltas_hashes",
    ),
    CheckConstraint(
        "octet_length(canonical_delta) > 0", name="ck_portfolio_rebalance_deltas_canonical"
    ),
)

backtest_runs = Table(
    "backtest_runs",
    market_data_metadata,
    Column("backtest_result_sha256", Text, nullable=False),
    Column("backtest_id", Text, nullable=False),
    Column("backtest_version", Text, nullable=False),
    Column("definition_sha256", Text, nullable=False),
    Column("canonical_definition", LargeBinary, nullable=False),
    Column("ranking_sequence_sha256", Text, nullable=False),
    Column("canonical_ranking_sequence", LargeBinary, nullable=False),
    Column("result_grade", Text, nullable=False),
    Column("step_count", BigInteger, nullable=False),
    Column("canonical_result", LargeBinary, nullable=False),
    Column("overall_metrics_sha256", Text, nullable=False),
    Column("is_metrics_sha256", Text, nullable=False),
    Column("oos_metrics_sha256", Text, nullable=False),
    Column("publication_state", Text, nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Column("published_at", DateTime(timezone=True), nullable=True),
    PrimaryKeyConstraint("backtest_result_sha256", name="pk_backtest_runs"),
    UniqueConstraint("backtest_id", "backtest_version", name="uq_backtest_runs_logical_identity"),
    CheckConstraint(
        "backtest_result_sha256 ~ '^[0-9a-f]{64}$' "
        "AND definition_sha256 ~ '^[0-9a-f]{64}$' "
        "AND ranking_sequence_sha256 ~ '^[0-9a-f]{64}$' "
        "AND overall_metrics_sha256 ~ '^[0-9a-f]{64}$' "
        "AND is_metrics_sha256 ~ '^[0-9a-f]{64}$' "
        "AND oos_metrics_sha256 ~ '^[0-9a-f]{64}$'",
        name="ck_backtest_runs_hashes",
    ),
    CheckConstraint(
        "btrim(backtest_id) <> '' AND btrim(backtest_version) <> ''",
        name="ck_backtest_runs_identity",
    ),
    CheckConstraint(
        "result_grade = 'BOUNDED_SYNTHETIC_BACKTEST'",
        name="ck_backtest_runs_restricted_grade",
    ),
    CheckConstraint("step_count >= 2", name="ck_backtest_runs_step_count"),
    CheckConstraint(
        "octet_length(canonical_definition) > 0 "
        "AND octet_length(canonical_ranking_sequence) > 0 "
        "AND octet_length(canonical_result) > 0",
        name="ck_backtest_runs_canonical_bytes",
    ),
    CheckConstraint(
        "(publication_state = 'DRAFT' AND published_at IS NULL) OR "
        "(publication_state = 'PUBLISHED' AND published_at IS NOT NULL)",
        name="ck_backtest_runs_publication_state",
    ),
)

backtest_steps = Table(
    "backtest_steps",
    market_data_metadata,
    Column("backtest_result_sha256", Text, nullable=False),
    Column("step_index", BigInteger, nullable=False),
    Column("signal_ranking_snapshot_sha256", Text, nullable=False),
    Column("signal_date", Date, nullable=False),
    Column("execution_ranking_snapshot_sha256", Text, nullable=False),
    Column("execution_date", Date, nullable=False),
    Column("split", Text, nullable=False),
    Column("execution_research_run_id", Uuid, nullable=False),
    Column("execution_input_pin_sha256", Text, nullable=False),
    Column("execution_dataset_id", Text, nullable=False),
    Column("execution_dataset_version", Text, nullable=False),
    Column("execution_manifest_sha256", Text, nullable=False),
    Column("execution_materialization_sha256", Text, nullable=False),
    Column("selected_count", BigInteger, nullable=False),
    Column("fill_count", BigInteger, nullable=False),
    Column("gross_numerator", Text, nullable=False),
    Column("gross_denominator", Text, nullable=False),
    Column("cost_numerator", Text, nullable=False),
    Column("cost_denominator", Text, nullable=False),
    Column("net_numerator", Text, nullable=False),
    Column("net_denominator", Text, nullable=False),
    Column("equity_before_numerator", Text, nullable=False),
    Column("equity_before_denominator", Text, nullable=False),
    Column("equity_after_numerator", Text, nullable=False),
    Column("equity_after_denominator", Text, nullable=False),
    Column("cumulative_numerator", Text, nullable=False),
    Column("cumulative_denominator", Text, nullable=False),
    Column("peak_numerator", Text, nullable=False),
    Column("peak_denominator", Text, nullable=False),
    Column("drawdown_numerator", Text, nullable=False),
    Column("drawdown_denominator", Text, nullable=False),
    Column("step_sha256", Text, nullable=False),
    Column("canonical_step", LargeBinary, nullable=False),
    PrimaryKeyConstraint("backtest_result_sha256", "step_index", name="pk_backtest_steps"),
    ForeignKeyConstraint(
        ["backtest_result_sha256"],
        ["market_data.backtest_runs.backtest_result_sha256"],
        name="fk_backtest_steps_run",
        ondelete="RESTRICT",
    ),
    ForeignKeyConstraint(
        ["signal_ranking_snapshot_sha256"],
        ["market_data.ranking_snapshots.ranking_snapshot_sha256"],
        name="fk_backtest_steps_signal_ranking",
        ondelete="RESTRICT",
    ),
    ForeignKeyConstraint(
        ["execution_ranking_snapshot_sha256"],
        ["market_data.ranking_snapshots.ranking_snapshot_sha256"],
        name="fk_backtest_steps_execution_ranking",
        ondelete="RESTRICT",
    ),
    CheckConstraint(
        "step_index > 0 AND signal_date < execution_date", name="ck_backtest_steps_order"
    ),
    CheckConstraint(
        "split IN ('IN_SAMPLE', 'OUT_OF_SAMPLE')",
        name="ck_backtest_steps_split",
    ),
    CheckConstraint(
        "btrim(execution_dataset_id) <> '' AND btrim(execution_dataset_version) <> ''",
        name="ck_backtest_steps_dataset_identity",
    ),
    CheckConstraint(
        "execution_input_pin_sha256 ~ '^[0-9a-f]{64}$' "
        "AND execution_manifest_sha256 ~ '^[0-9a-f]{64}$' "
        "AND execution_materialization_sha256 ~ '^[0-9a-f]{64}$' "
        "AND step_sha256 ~ '^[0-9a-f]{64}$'",
        name="ck_backtest_steps_hashes",
    ),
    CheckConstraint(
        "selected_count > 0 AND fill_count = selected_count",
        name="ck_backtest_steps_fill_counts",
    ),
    CheckConstraint(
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
    CheckConstraint(
        "octet_length(canonical_step) > 0",
        name="ck_backtest_steps_canonical",
    ),
)

backtest_fills = Table(
    "backtest_fills",
    market_data_metadata,
    Column("backtest_result_sha256", Text, nullable=False),
    Column("step_index", BigInteger, nullable=False),
    Column("signal_ranking_snapshot_sha256", Text, nullable=False),
    Column("market", Text, nullable=False),
    Column("short_code", Text, nullable=False),
    Column("signal_rank", BigInteger, nullable=False),
    Column("target_weight_numerator", Text, nullable=False),
    Column("target_weight_denominator", Text, nullable=False),
    Column("entry_open", Text, nullable=False),
    Column("exit_close", Text, nullable=False),
    Column("entry_cost_bps", Text, nullable=False),
    Column("exit_cost_bps", Text, nullable=False),
    Column("price_evidence_sha256", Text, nullable=False),
    Column("gross_numerator", Text, nullable=False),
    Column("gross_denominator", Text, nullable=False),
    Column("cost_numerator", Text, nullable=False),
    Column("cost_denominator", Text, nullable=False),
    Column("net_numerator", Text, nullable=False),
    Column("net_denominator", Text, nullable=False),
    Column("fill_sha256", Text, nullable=False),
    Column("canonical_fill", LargeBinary, nullable=False),
    PrimaryKeyConstraint(
        "backtest_result_sha256",
        "step_index",
        "market",
        "short_code",
        name="pk_backtest_fills",
    ),
    ForeignKeyConstraint(
        ["backtest_result_sha256", "step_index"],
        [
            "market_data.backtest_steps.backtest_result_sha256",
            "market_data.backtest_steps.step_index",
        ],
        name="fk_backtest_fills_step",
        ondelete="RESTRICT",
    ),
    ForeignKeyConstraint(
        ["signal_ranking_snapshot_sha256", "market", "short_code"],
        [
            "market_data.ranking_entries.ranking_snapshot_sha256",
            "market_data.ranking_entries.market",
            "market_data.ranking_entries.short_code",
        ],
        name="fk_backtest_fills_signal_ranking_entry",
        ondelete="RESTRICT",
    ),
    CheckConstraint(
        "btrim(market) <> '' AND btrim(short_code) <> '' AND signal_rank > 0",
        name="ck_backtest_fills_security_identity",
    ),
    CheckConstraint(
        "target_weight_numerator ~ '^[1-9][0-9]*$' "
        "AND target_weight_denominator ~ '^[1-9][0-9]*$' "
        "AND entry_open ~ '^[1-9][0-9]*$' AND exit_close ~ '^[1-9][0-9]*$'",
        name="ck_backtest_fills_positive_exact_values",
    ),
    CheckConstraint(
        "entry_cost_bps ~ '^(0|[1-9][0-9]*)$' AND exit_cost_bps ~ '^(0|[1-9][0-9]*)$'",
        name="ck_backtest_fills_costs",
    ),
    CheckConstraint(
        "price_evidence_sha256 ~ '^[0-9a-f]{64}$' AND fill_sha256 ~ '^[0-9a-f]{64}$'",
        name="ck_backtest_fills_hashes",
    ),
    CheckConstraint(
        "gross_denominator ~ '^[1-9][0-9]*$' "
        "AND cost_denominator ~ '^[1-9][0-9]*$' "
        "AND net_denominator ~ '^[1-9][0-9]*$'",
        name="ck_backtest_fills_rational_denominators",
    ),
    CheckConstraint("octet_length(canonical_fill) > 0", name="ck_backtest_fills_canonical"),
)
Index(
    "ix_backtest_steps_execution_date",
    backtest_steps.c.execution_date,
    backtest_steps.c.split,
)
Index(
    "ix_backtest_fills_signal_security",
    backtest_fills.c.signal_ranking_snapshot_sha256,
    backtest_fills.c.market,
    backtest_fills.c.short_code,
)

# Phase 9 Trading Core records share the established Market Data schema and metadata.
trading_batches = Table(
    "trading_batches",
    market_data_metadata,
    Column("batch_sha256", Text, nullable=False),
    Column("portfolio_snapshot_sha256", Text, nullable=False),
    Column("definition_sha256", Text, nullable=False),
    Column("status", Text, nullable=False),
    Column("result_grade", Text, nullable=False),
    Column("intent_count", BigInteger, nullable=False),
    Column("risk_decision_count", BigInteger, nullable=False),
    Column("oms_order_count", BigInteger, nullable=False),
    Column("canonical_batch", LargeBinary, nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False),
    PrimaryKeyConstraint("batch_sha256", name="pk_trading_batches"),
    UniqueConstraint(
        "portfolio_snapshot_sha256",
        "definition_sha256",
        name="uq_trading_batches_portfolio_definition",
    ),
    UniqueConstraint(
        "batch_sha256", "portfolio_snapshot_sha256", name="uq_trading_batches_exact_portfolio"
    ),
    ForeignKeyConstraint(
        ["portfolio_snapshot_sha256"],
        ["market_data.portfolio_snapshots.portfolio_snapshot_sha256"],
        name="fk_trading_batches_portfolio",
        ondelete="RESTRICT",
    ),
    CheckConstraint(
        "batch_sha256 ~ '^[0-9a-f]{64}$' AND definition_sha256 ~ '^[0-9a-f]{64}$'",
        name="ck_trading_batches_hashes",
    ),
    CheckConstraint(
        "status IN ('READY', 'RISK_BLOCKED', 'NO_ACTION') "
        "AND result_grade = 'BOUNDED_TRADING_CORE_SIMULATION'",
        name="ck_trading_batches_status_grade",
    ),
    CheckConstraint(
        "intent_count >= 0 AND risk_decision_count >= 0 AND oms_order_count >= 0 "
        "AND ((status = 'NO_ACTION' AND intent_count = 0 AND risk_decision_count = 0 "
        "AND oms_order_count = 0) OR (status = 'RISK_BLOCKED' AND intent_count > 0 "
        "AND risk_decision_count = intent_count AND oms_order_count = 0) OR "
        "(status = 'READY' AND intent_count > 0 AND risk_decision_count = intent_count "
        "AND oms_order_count = intent_count))",
        name="ck_trading_batches_atomic_shape",
    ),
    CheckConstraint("octet_length(canonical_batch) > 0", name="ck_trading_batches_canonical"),
)

trading_intents = Table(
    "trading_intents",
    market_data_metadata,
    Column("intent_sha256", Text, nullable=False),
    Column("batch_sha256", Text, nullable=False),
    Column("portfolio_snapshot_sha256", Text, nullable=False),
    Column("portfolio_delta_sha256", Text, nullable=False),
    Column("market", Text, nullable=False),
    Column("short_code", Text, nullable=False),
    Column("current_quantity", Text, nullable=False),
    Column("target_quantity", Text, nullable=False),
    Column("quantity_delta", Text, nullable=False),
    Column("side", Text, nullable=False),
    Column("quantity", Text, nullable=False),
    Column("reference_close_krw", Text, nullable=False),
    Column("reference_notional_krw", Text, nullable=False),
    Column("result_grade", Text, nullable=False),
    Column("canonical_intent", LargeBinary, nullable=False),
    PrimaryKeyConstraint("intent_sha256", "batch_sha256", name="pk_trading_intents"),
    UniqueConstraint(
        "intent_sha256",
        "batch_sha256",
        "portfolio_snapshot_sha256",
        name="uq_trading_intents_exact_portfolio",
    ),
    UniqueConstraint("batch_sha256", "market", "short_code", name="uq_trading_intents_security"),
    ForeignKeyConstraint(
        ["batch_sha256", "portfolio_snapshot_sha256"],
        [
            "market_data.trading_batches.batch_sha256",
            "market_data.trading_batches.portfolio_snapshot_sha256",
        ],
        name="fk_trading_intents_batch_portfolio",
        ondelete="RESTRICT",
    ),
    ForeignKeyConstraint(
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
    CheckConstraint(
        "intent_sha256 ~ '^[0-9a-f]{64}$' AND portfolio_delta_sha256 ~ '^[0-9a-f]{64}$'",
        name="ck_trading_intents_hashes",
    ),
    CheckConstraint(
        "market IN ('KOSPI', 'KOSDAQ') AND btrim(short_code) <> '' "
        "AND side IN ('BUY', 'SELL') AND result_grade = 'BOUNDED_TRADING_CORE_SIMULATION'",
        name="ck_trading_intents_identity_grade",
    ),
    CheckConstraint(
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
        "AND reference_notional_krw::numeric = quantity::numeric * reference_close_krw::numeric",
        name="ck_trading_intents_exact_transition",
    ),
    CheckConstraint("octet_length(canonical_intent) > 0", name="ck_trading_intents_canonical"),
)

trading_risk_decisions = Table(
    "trading_risk_decisions",
    market_data_metadata,
    Column("decision_sha256", Text, nullable=False),
    Column("intent_sha256", Text, nullable=False),
    Column("batch_sha256", Text, nullable=False),
    Column("disposition", Text, nullable=False),
    Column("reason_codes", LargeBinary, nullable=False),
    Column("risk_policy_version", Text, nullable=False),
    Column("checked_reference_notional_krw", Text, nullable=False),
    Column("batch_reference_notional_krw", Text, nullable=False),
    Column("batch_intent_count", BigInteger, nullable=False),
    Column("canonical_decision", LargeBinary, nullable=False),
    PrimaryKeyConstraint("decision_sha256", "batch_sha256", name="pk_trading_risk_decisions"),
    UniqueConstraint(
        "intent_sha256", "batch_sha256", name="uq_trading_risk_decisions_exact_intent_batch"
    ),
    ForeignKeyConstraint(
        ["intent_sha256", "batch_sha256"],
        ["market_data.trading_intents.intent_sha256", "market_data.trading_intents.batch_sha256"],
        name="fk_trading_risk_decisions_exact_intent",
        ondelete="RESTRICT",
    ),
    CheckConstraint(
        "decision_sha256 ~ '^[0-9a-f]{64}$' AND disposition IN ('PASS', 'BLOCKED') "
        "AND risk_policy_version = 'BOUNDED_REFERENCE_NOTIONAL_RISK_V1'",
        name="ck_trading_risk_decisions_policy",
    ),
    CheckConstraint(
        "checked_reference_notional_krw ~ '^(0|[1-9][0-9]*)$' "
        "AND batch_reference_notional_krw ~ '^(0|[1-9][0-9]*)$' AND batch_intent_count > 0",
        name="ck_trading_risk_decisions_exact_values",
    ),
    CheckConstraint(
        "octet_length(reason_codes) > 0 AND octet_length(canonical_decision) > 0",
        name="ck_trading_risk_decisions_canonical",
    ),
)

oms_orders = Table(
    "oms_orders",
    market_data_metadata,
    Column("order_sha256", Text, nullable=False),
    Column("batch_sha256", Text, nullable=False),
    Column("intent_sha256", Text, nullable=False),
    Column("portfolio_snapshot_sha256", Text, nullable=False),
    Column("market", Text, nullable=False),
    Column("short_code", Text, nullable=False),
    Column("side", Text, nullable=False),
    Column("requested_quantity", Text, nullable=False),
    Column("reference_close_krw", Text, nullable=False),
    Column("reference_notional_krw", Text, nullable=False),
    Column("result_grade", Text, nullable=False),
    Column("canonical_order", LargeBinary, nullable=False),
    PrimaryKeyConstraint("order_sha256", name="pk_oms_orders"),
    UniqueConstraint("intent_sha256", "batch_sha256", name="uq_oms_orders_exact_intent_batch"),
    ForeignKeyConstraint(
        ["intent_sha256", "batch_sha256", "portfolio_snapshot_sha256"],
        [
            "market_data.trading_intents.intent_sha256",
            "market_data.trading_intents.batch_sha256",
            "market_data.trading_intents.portfolio_snapshot_sha256",
        ],
        name="fk_oms_orders_exact_approved_intent",
        ondelete="RESTRICT",
    ),
    CheckConstraint(
        "order_sha256 ~ '^[0-9a-f]{64}$' AND market IN ('KOSPI', 'KOSDAQ') "
        "AND btrim(short_code) <> '' AND side IN ('BUY', 'SELL') "
        "AND result_grade = 'BOUNDED_TRADING_CORE_SIMULATION'",
        name="ck_oms_orders_identity_grade",
    ),
    CheckConstraint(
        "requested_quantity ~ '^[1-9][0-9]*$' "
        "AND reference_close_krw ~ '^[1-9][0-9]*$' "
        "AND reference_notional_krw ~ '^[1-9][0-9]*$' "
        "AND reference_notional_krw::numeric = requested_quantity::numeric "
        "* reference_close_krw::numeric",
        name="ck_oms_orders_exact_values",
    ),
    CheckConstraint("octet_length(canonical_order) > 0", name="ck_oms_orders_canonical"),
)

oms_events = Table(
    "oms_events",
    market_data_metadata,
    Column("order_sha256", Text, nullable=False),
    Column("event_index", BigInteger, nullable=False),
    Column("source_system", Text, nullable=False),
    Column("source_event_id", Text, nullable=False),
    Column("event_type", Text, nullable=False),
    Column("external_order_id", Text, nullable=True),
    Column("reason_code", Text, nullable=True),
    Column("cumulative_filled_quantity", Text, nullable=False),
    Column("cumulative_fill_notional_krw", Text, nullable=False),
    Column("resulting_state", Text, nullable=False),
    Column("event_sha256", Text, nullable=False),
    Column("canonical_event", LargeBinary, nullable=False),
    PrimaryKeyConstraint("order_sha256", "event_index", name="pk_oms_events"),
    UniqueConstraint("order_sha256", "source_event_id", name="uq_oms_events_source_event"),
    ForeignKeyConstraint(
        ["order_sha256"],
        ["market_data.oms_orders.order_sha256"],
        name="fk_oms_events_order",
        ondelete="RESTRICT",
    ),
    CheckConstraint(
        "event_index > 0 AND btrim(source_system) <> '' AND btrim(source_event_id) <> '' "
        "AND event_type IN ('SUBMISSION_STARTED', 'ACKNOWLEDGED', 'FILL_UPDATE', "
        "'CANCEL_REQUESTED', 'CANCELLED', 'REJECTED', 'SUBMISSION_UNKNOWN', "
        "'RECONCILIATION_RESOLVED') "
        "AND resulting_state IN ('READY', 'SUBMITTING', 'ACKNOWLEDGED', 'PARTIALLY_FILLED', "
        "'FILLED', 'CANCEL_PENDING', 'CANCELLED', 'REJECTED', 'UNKNOWN') "
        "AND event_sha256 ~ '^[0-9a-f]{64}$'",
        name="ck_oms_events_identity_state",
    ),
    CheckConstraint(
        "cumulative_filled_quantity ~ '^(0|[1-9][0-9]*)$' "
        "AND cumulative_fill_notional_krw ~ '^(0|[1-9][0-9]*)$' "
        "AND ((cumulative_filled_quantity = '0' AND cumulative_fill_notional_krw = '0') OR "
        "(cumulative_filled_quantity <> '0' AND cumulative_fill_notional_krw <> '0')) "
        "AND cumulative_fill_notional_krw::numeric >= cumulative_filled_quantity::numeric",
        name="ck_oms_events_exact_fills",
    ),
    CheckConstraint("octet_length(canonical_event) > 0", name="ck_oms_events_canonical"),
)
Index("ix_oms_events_order_index", oms_events.c.order_sha256, oms_events.c.event_index)

reconciliation_runs = Table(
    "reconciliation_runs",
    market_data_metadata,
    Column("reconciliation_run_sha256", Text, nullable=False),
    Column("reconciliation_input_sha256", Text, nullable=False),
    Column("reconciliation_policy_version", Text, nullable=False),
    Column("finding_count", BigInteger, nullable=False),
    Column("canonical_input", LargeBinary, nullable=False),
    Column("canonical_run", LargeBinary, nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False),
    PrimaryKeyConstraint("reconciliation_run_sha256", name="pk_reconciliation_runs"),
    CheckConstraint(
        "reconciliation_run_sha256 ~ '^[0-9a-f]{64}$' "
        "AND reconciliation_input_sha256 ~ '^[0-9a-f]{64}$' "
        "AND reconciliation_policy_version = 'ORDER_RECONCILIATION_V1' AND finding_count >= 0",
        name="ck_reconciliation_runs_identity_policy",
    ),
    CheckConstraint(
        "octet_length(canonical_input) > 0 AND octet_length(canonical_run) > 0",
        name="ck_reconciliation_runs_canonical",
    ),
)

reconciliation_findings = Table(
    "reconciliation_findings",
    market_data_metadata,
    Column("reconciliation_run_sha256", Text, nullable=False),
    Column("finding_index", BigInteger, nullable=False),
    Column("order_sha256", Text, nullable=True),
    Column("finding_type", Text, nullable=False),
    Column("external_order_id", Text, nullable=True),
    Column("canonical_finding", LargeBinary, nullable=False),
    PrimaryKeyConstraint(
        "reconciliation_run_sha256", "finding_index", name="pk_reconciliation_findings"
    ),
    ForeignKeyConstraint(
        ["reconciliation_run_sha256"],
        ["market_data.reconciliation_runs.reconciliation_run_sha256"],
        name="fk_reconciliation_findings_run",
        ondelete="RESTRICT",
    ),
    ForeignKeyConstraint(
        ["order_sha256"],
        ["market_data.oms_orders.order_sha256"],
        name="fk_reconciliation_findings_order",
        ondelete="RESTRICT",
    ),
    CheckConstraint(
        "finding_index > 0 AND finding_type IN ('MATCHED', 'EXTERNAL_MISSING', 'EXTERNAL_ORPHAN', "
        "'STATE_MISMATCH', 'QUANTITY_MISMATCH', 'FILL_MISMATCH', 'UNKNOWN_UNRESOLVED', "
        "'UNKNOWN_RESOLVED') AND ((finding_type = 'EXTERNAL_ORPHAN' AND order_sha256 IS NULL) "
        "OR (finding_type <> 'EXTERNAL_ORPHAN' AND order_sha256 IS NOT NULL))",
        name="ck_reconciliation_findings_type_identity",
    ),
    CheckConstraint(
        "octet_length(canonical_finding) > 0", name="ck_reconciliation_findings_canonical"
    ),
)

__all__ = [
    "MARKET_DATA_SCHEMA",
    "artifact_captures",
    "backtest_fills",
    "backtest_runs",
    "backtest_steps",
    "data_source_policy_versions",
    "dataset_version_captures",
    "dataset_version_findings",
    "dataset_versions",
    "factor_observations",
    "factor_snapshots",
    "ranking_entries",
    "ranking_factor_contributions",
    "ranking_snapshots",
    "portfolio_holdings",
    "portfolio_rebalance_deltas",
    "portfolio_snapshots",
    "trading_batches",
    "trading_intents",
    "trading_risk_decisions",
    "oms_orders",
    "oms_events",
    "reconciliation_runs",
    "reconciliation_findings",
    "sector_assignments",
    "sector_breadth_observations",
    "sector_exposures",
    "sector_regime_snapshots",
    "ingestion_runs",
    "market_data_metadata",
    "raw_artifacts",
    "research_run_input_pins",
    "validation_findings",
    "universe_membership_decisions",
    "universe_snapshots",
]
