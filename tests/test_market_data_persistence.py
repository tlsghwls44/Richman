import os
from datetime import UTC, date, datetime
from pathlib import Path
from uuid import UUID, uuid4

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import delete, inspect, select
from sqlalchemy.engine import Engine, make_url
from sqlalchemy.exc import IntegrityError

from core.brokers.kis_paper.persistence import (
    kis_paper_broker_order_references,
    kis_paper_submission_attempts,
)
from core.config import Settings
from core.database import create_database_engine
from core.market_data.canonical import (
    canonical_json_bytes,
    canonical_sha256,
    manifest_sha256,
    raw_artifact_identity,
    sha256_bytes,
)
from core.market_data.contracts import (
    ArtifactCaptureRef,
    DatasetGrade,
    DatasetManifest,
    DatasetVersionRef,
    IngestionRunIdentity,
    PublicationState,
    RequestParameter,
    SanitizedRequestIdentity,
    SourcePolicyRef,
    SourceResource,
    ValidationDisposition,
    ValidationFinding,
    ValidationSeverity,
)
from core.market_data.persistence import (
    MARKET_DATA_SCHEMA,
    artifact_captures,
    data_source_policy_versions,
    dataset_version_captures,
    dataset_versions,
    ingestion_runs,
    market_data_metadata,
    raw_artifacts,
    validation_findings,
)

ROOT = Path(__file__).resolve().parents[1]
EXPECTED_TABLES = {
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
    "ingestion_runs",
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
    "kis_paper_submission_attempts",
    "kis_paper_broker_order_references",
    "raw_artifacts",
    "research_run_input_pins",
    "sector_assignments",
    "sector_breadth_observations",
    "sector_exposures",
    "sector_regime_snapshots",
    "universe_membership_decisions",
    "universe_snapshots",
    "validation_findings",
}
NOW = datetime(2026, 9, 20, 1, 2, 3, tzinfo=UTC)
RUN_ID = UUID("00000000-0000-0000-0000-000000000101")
CAPTURE_ID = UUID("00000000-0000-0000-0000-000000000102")
FINDING_ID = UUID("00000000-0000-0000-0000-000000000103")


def _database_engine(monkeypatch: pytest.MonkeyPatch) -> Engine:
    dsn = os.environ.get("TEST_DATABASE_URL")
    if not dsn:
        pytest.skip("Set TEST_DATABASE_URL to a disposable non-production PostgreSQL database")
    host = (make_url(dsn).host or "").casefold()
    if "supabase" in host:
        pytest.fail("Destructive persistence tests must not target a shared Supabase project")
    monkeypatch.setenv("DATABASE_URL", dsn)
    monkeypatch.setenv("APP_ENV", "DEVELOPMENT")
    engine = create_database_engine(Settings())
    assert engine is not None
    return engine


def _alembic_config() -> Config:
    return Config(str(ROOT / "alembic.ini"))


def _manifest_fixture() -> tuple[ArtifactCaptureRef, ValidationFinding, DatasetManifest]:
    resource = SourceResource(source_key="synthetic", resource_key="daily")
    request = SanitizedRequestIdentity(
        resource=resource,
        operation="fixture",
        parameters=(RequestParameter(name="session_date", value="2026-01-02"),),
    )
    request_hash = canonical_sha256(request)
    run = IngestionRunIdentity(
        run_id=RUN_ID,
        policy=SourcePolicyRef(source_key="synthetic", policy_version="v1"),
        started_at=NOW,
        request_set_sha256=request_hash,
    )
    artifact = raw_artifact_identity(b"SYNTHETIC_P2_02_PAYLOAD")
    capture = ArtifactCaptureRef(
        capture_id=CAPTURE_ID,
        run=run,
        resource=resource,
        request_sha256=request_hash,
        artifact=artifact,
        fetched_at=NOW,
        source_revision="fixture-v1",
        artifact_format="json",
    )
    finding = ValidationFinding(
        finding_id=FINDING_ID,
        capture_id=capture.capture_id,
        artifact=capture.artifact,
        rule_id="fixture.schema",
        rule_version="v1",
        severity=ValidationSeverity.INFO,
        disposition=ValidationDisposition.VALID,
        reason_code="SYNTHETIC_VALID",
        evaluated_at=NOW,
    )
    manifest = DatasetManifest(
        manifest_schema_version="p2-01-v1",
        dataset=DatasetVersionRef(dataset_id="synthetic.daily", dataset_version="2026-v1"),
        created_at=NOW,
        git_sha="a" * 40,
        dependency_lock_sha256="b" * 64,
        captures=(capture,),
        validation_finding_ids=(finding.finding_id,),
        normalization_version="v1",
        validation_rule_version="v1",
        calendar_version="fixture-v1",
        pit_rule_version="fixture-v1",
        coverage_start=date(2026, 1, 2),
        coverage_end=date(2026, 1, 2),
        markets=("SYNTHETIC",),
        restrictions=("NONPRODUCTION",),
        observation_count=1,
        excluded_observation_count=0,
        quarantine_count=0,
        known_gaps=(),
        research_grade=DatasetGrade.BOUNDED_RESEARCH,
        publication_state=PublicationState.DRAFT,
    )
    return capture, finding, manifest


def test_metadata_declares_only_bounded_market_data_tables() -> None:
    assert market_data_metadata.schema == MARKET_DATA_SCHEMA
    assert kis_paper_submission_attempts in market_data_metadata.tables.values()
    assert kis_paper_broker_order_references in market_data_metadata.tables.values()
    assert set(market_data_metadata.tables) == {
        f"{MARKET_DATA_SCHEMA}.{name}" for name in EXPECTED_TABLES
    }
    for table in market_data_metadata.tables.values():
        assert table.schema == MARKET_DATA_SCHEMA
        for column in table.columns:
            assert column.server_default is None
        for foreign_key in table.foreign_key_constraints:
            assert foreign_key.ondelete == "RESTRICT"


@pytest.mark.integration
def test_market_data_schema_constraints_and_lineage(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    engine = _database_engine(monkeypatch)
    config = _alembic_config()
    try:
        command.upgrade(config, "head")
        command.upgrade(config, "head")
        command.current(config)
        command.check(config)

        with engine.connect() as connection:
            inspector = inspect(connection)
            assert set(inspector.get_table_names(schema=MARKET_DATA_SCHEMA)) == EXPECTED_TABLES
            assert "alembic_version" in inspector.get_table_names(schema="public")
            assert (
                connection.exec_driver_sql(
                    "SELECT version_num FROM public.alembic_version"
                ).scalar_one()
                == "0013_phase12a_worker_operations"
            )

            expected_primary_keys = {
                "backtest_runs": {"backtest_result_sha256"},
                "backtest_steps": {"backtest_result_sha256", "step_index"},
                "backtest_fills": {
                    "backtest_result_sha256",
                    "step_index",
                    "market",
                    "short_code",
                },
                "data_source_policy_versions": {"source_key", "policy_version"},
                "ingestion_runs": {"run_id"},
                "raw_artifacts": {"content_sha256", "content_length"},
                "artifact_captures": {"capture_id"},
                "validation_findings": {"finding_id"},
                "dataset_versions": {"dataset_id", "dataset_version"},
                "dataset_version_captures": {
                    "dataset_id",
                    "dataset_version",
                    "capture_id",
                },
                "dataset_version_findings": {
                    "dataset_id",
                    "dataset_version",
                    "finding_id",
                },
                "factor_snapshots": {"factor_snapshot_sha256"},
                "factor_observations": {
                    "factor_snapshot_sha256",
                    "market",
                    "short_code",
                    "factor_id",
                    "factor_version",
                },
                "sector_regime_snapshots": {"sector_regime_snapshot_sha256"},
                "sector_assignments": {
                    "sector_regime_snapshot_sha256",
                    "market",
                    "short_code",
                },
                "sector_exposures": {
                    "sector_regime_snapshot_sha256",
                    "source_sector_label",
                },
                "sector_breadth_observations": {
                    "sector_regime_snapshot_sha256",
                    "market",
                    "short_code",
                },
                "portfolio_snapshots": {"portfolio_snapshot_sha256"},
                "portfolio_holdings": {
                    "portfolio_snapshot_sha256",
                    "market",
                    "short_code",
                },
                "portfolio_rebalance_deltas": {
                    "portfolio_snapshot_sha256",
                    "market",
                    "short_code",
                },
                "trading_batches": {"batch_sha256"},
                "trading_intents": {"intent_sha256", "batch_sha256"},
                "trading_risk_decisions": {"decision_sha256", "batch_sha256"},
                "oms_orders": {"order_sha256"},
                "oms_events": {"order_sha256", "event_index"},
                "reconciliation_runs": {"reconciliation_run_sha256"},
                "reconciliation_findings": {
                    "reconciliation_run_sha256",
                    "finding_index",
                },
            }
            for table_name, columns in expected_primary_keys.items():
                primary_key = inspector.get_pk_constraint(table_name, schema=MARKET_DATA_SCHEMA)
                assert set(primary_key["constrained_columns"]) == columns
                for foreign_key in inspector.get_foreign_keys(
                    table_name, schema=MARKET_DATA_SCHEMA
                ):
                    assert foreign_key["options"].get("ondelete") == "RESTRICT"

            expected_pk_order = {
                "trading_intents": ["intent_sha256", "batch_sha256"],
                "trading_risk_decisions": ["decision_sha256", "batch_sha256"],
                "oms_orders": ["order_sha256"],
            }
            for table_name, columns in expected_pk_order.items():
                primary_key = inspector.get_pk_constraint(table_name, schema=MARKET_DATA_SCHEMA)
                assert primary_key["name"] == f"pk_{table_name}"
                assert primary_key["constrained_columns"] == columns

            expected_unique_constraints = {
                "trading_intents": {
                    "uq_trading_intents_exact_portfolio": [
                        "intent_sha256",
                        "batch_sha256",
                        "portfolio_snapshot_sha256",
                    ],
                    "uq_trading_intents_security": ["batch_sha256", "market", "short_code"],
                },
                "trading_risk_decisions": {
                    "uq_trading_risk_decisions_exact_intent_batch": [
                        "intent_sha256",
                        "batch_sha256",
                    ],
                },
                "oms_orders": {
                    "uq_oms_orders_exact_intent_batch": ["intent_sha256", "batch_sha256"],
                },
            }
            for table_name, expected in expected_unique_constraints.items():
                actual = {
                    item["name"]: item["column_names"]
                    for item in inspector.get_unique_constraints(
                        table_name, schema=MARKET_DATA_SCHEMA
                    )
                }
                assert {name: actual.get(name) for name in expected} == expected
                assert set(actual).isdisjoint(
                    {
                        "uq_trading_intents_exact_batch",
                        "uq_trading_risk_decisions_intent",
                        "uq_oms_orders_exact_intent",
                    }
                )

            expected_exact_fks = {
                "trading_intents": {
                    "fk_trading_intents_batch_portfolio": (
                        ["batch_sha256", "portfolio_snapshot_sha256"],
                        "trading_batches",
                        ["batch_sha256", "portfolio_snapshot_sha256"],
                    ),
                    "fk_trading_intents_exact_portfolio_delta": (
                        [
                            "portfolio_snapshot_sha256",
                            "market",
                            "short_code",
                            "portfolio_delta_sha256",
                        ],
                        "portfolio_rebalance_deltas",
                        [
                            "portfolio_snapshot_sha256",
                            "market",
                            "short_code",
                            "delta_sha256",
                        ],
                    ),
                },
                "trading_risk_decisions": {
                    "fk_trading_risk_decisions_exact_intent": (
                        ["intent_sha256", "batch_sha256"],
                        "trading_intents",
                        ["intent_sha256", "batch_sha256"],
                    ),
                },
                "oms_orders": {
                    "fk_oms_orders_exact_approved_intent": (
                        ["intent_sha256", "batch_sha256", "portfolio_snapshot_sha256"],
                        "trading_intents",
                        ["intent_sha256", "batch_sha256", "portfolio_snapshot_sha256"],
                    ),
                },
            }
            for table_name, expected in expected_exact_fks.items():
                actual = {
                    item["name"]: (
                        item["constrained_columns"],
                        item["referred_schema"],
                        item["referred_table"],
                        item["referred_columns"],
                    )
                    for item in inspector.get_foreign_keys(table_name, schema=MARKET_DATA_SCHEMA)
                }
                for name, columns in expected.items():
                    assert actual[name][0] == columns[0]
                    assert actual[name][1] == MARKET_DATA_SCHEMA
                    assert actual[name][2] == columns[1]
                    assert actual[name][3] == columns[2]

            capture_uniques = inspector.get_unique_constraints(
                "artifact_captures", schema=MARKET_DATA_SCHEMA
            )
            assert any(
                set(item["column_names"]) == {"capture_id", "content_sha256", "content_length"}
                for item in capture_uniques
            )
            capture_indexes = inspector.get_indexes(
                "dataset_version_captures", schema=MARKET_DATA_SCHEMA
            )
            assert any(
                item["name"] == "ix_dataset_version_captures_capture_id"
                and item["column_names"] == ["capture_id"]
                for item in capture_indexes
            )
            finding_indexes = inspector.get_indexes(
                "dataset_version_findings", schema=MARKET_DATA_SCHEMA
            )
            assert any(
                item["name"] == "ix_dataset_version_findings_finding_id"
                and item["column_names"] == ["finding_id"]
                for item in finding_indexes
            )
            assert inspector.get_check_constraints("dataset_versions", schema=MARKET_DATA_SCHEMA)

            rls_rows = connection.exec_driver_sql(
                """
                SELECT c.relname, c.relrowsecurity, c.relforcerowsecurity
                FROM pg_class AS c
                JOIN pg_namespace AS n ON n.oid = c.relnamespace
                WHERE n.nspname = 'market_data' AND c.relkind = 'r'
                ORDER BY c.relname
                """
            ).all()
            assert {row[0] for row in rls_rows} == EXPECTED_TABLES
            assert all(row[1] is True and row[2] is False for row in rls_rows)
            assert (
                connection.exec_driver_sql(
                    "SELECT count(*) FROM pg_policies WHERE schemaname = 'market_data'"
                ).scalar_one()
                == 0
            )
            assert (
                connection.exec_driver_sql(
                    """
                    SELECT count(*)
                    FROM pg_namespace AS n
                    CROSS JOIN LATERAL aclexplode(
                        COALESCE(n.nspacl, acldefault('n', n.nspowner))
                    ) AS acl
                    WHERE n.nspname = 'market_data'
                      AND acl.grantee = 0
                      AND acl.privilege_type = 'USAGE'
                    """
                ).scalar_one()
                == 0
            )
            assert (
                connection.exec_driver_sql(
                    """
                    SELECT count(*)
                    FROM information_schema.table_privileges
                    WHERE table_schema = 'market_data' AND grantee = 'PUBLIC'
                    """
                ).scalar_one()
                == 0
            )

            capture, finding, manifest = _manifest_fixture()
            canonical_manifest = canonical_json_bytes(manifest)
            expected_manifest_hash = manifest_sha256(manifest)
            assert sha256_bytes(canonical_manifest) == expected_manifest_hash

            connection.rollback()
            transaction = connection.begin()
            try:
                connection.execute(
                    data_source_policy_versions.insert(),
                    {
                        "source_key": capture.run.policy.source_key,
                        "policy_version": capture.run.policy.policy_version,
                        "license_status": "ACTIVE",
                        "valid_from": NOW,
                        "valid_until": None,
                        "permitted_purposes": ["research"],
                        "permitted_storage": ["postgres_metadata"],
                        "retention_class": "fixture",
                        "purge_dependency": "fixture",
                        "created_at": NOW,
                    },
                )
                connection.execute(
                    ingestion_runs.insert(),
                    {
                        "run_id": capture.run.run_id,
                        "source_key": capture.run.policy.source_key,
                        "policy_version": capture.run.policy.policy_version,
                        "started_at": capture.run.started_at,
                        "request_set_sha256": capture.run.request_set_sha256,
                    },
                )
                connection.execute(
                    raw_artifacts.insert(),
                    {
                        "content_sha256": capture.artifact.content_sha256,
                        "content_length": capture.artifact.content_length,
                    },
                )
                connection.execute(
                    artifact_captures.insert(),
                    {
                        "capture_id": capture.capture_id,
                        "run_id": capture.run.run_id,
                        "source_key": capture.resource.source_key,
                        "resource_key": capture.resource.resource_key,
                        "request_sha256": capture.request_sha256,
                        "content_sha256": capture.artifact.content_sha256,
                        "content_length": capture.artifact.content_length,
                        "fetched_at": capture.fetched_at,
                        "source_revision": capture.source_revision,
                        "artifact_format": capture.artifact_format,
                    },
                )
                connection.execute(
                    validation_findings.insert(),
                    {
                        "finding_id": finding.finding_id,
                        "capture_id": finding.capture_id,
                        "content_sha256": finding.artifact.content_sha256,
                        "content_length": finding.artifact.content_length,
                        "rule_id": finding.rule_id,
                        "rule_version": finding.rule_version,
                        "severity": finding.severity.value,
                        "disposition": finding.disposition.value,
                        "reason_code": finding.reason_code,
                        "evaluated_at": finding.evaluated_at,
                    },
                )
                connection.execute(
                    dataset_versions.insert(),
                    {
                        "dataset_id": manifest.dataset.dataset_id,
                        "dataset_version": manifest.dataset.dataset_version,
                        "manifest_sha256": expected_manifest_hash,
                        "canonical_manifest": canonical_manifest,
                        "manifest_schema_version": manifest.manifest_schema_version,
                        "created_at": manifest.created_at,
                        "git_sha": manifest.git_sha,
                        "dependency_lock_sha256": manifest.dependency_lock_sha256,
                        "normalization_version": manifest.normalization_version,
                        "validation_rule_version": manifest.validation_rule_version,
                        "calendar_version": manifest.calendar_version,
                        "pit_rule_version": manifest.pit_rule_version,
                        "coverage_start": manifest.coverage_start,
                        "coverage_end": manifest.coverage_end,
                        "markets": list(manifest.markets),
                        "restrictions": list(manifest.restrictions),
                        "observation_count": manifest.observation_count,
                        "excluded_observation_count": manifest.excluded_observation_count,
                        "quarantine_count": manifest.quarantine_count,
                        "known_gaps": list(manifest.known_gaps),
                        "research_grade": manifest.research_grade.value,
                        "publication_state": manifest.publication_state.value,
                    },
                )
                connection.execute(
                    dataset_version_captures.insert(),
                    {
                        "dataset_id": manifest.dataset.dataset_id,
                        "dataset_version": manifest.dataset.dataset_version,
                        "capture_id": capture.capture_id,
                    },
                )

                stored_manifest = connection.execute(
                    select(
                        dataset_versions.c.canonical_manifest,
                        dataset_versions.c.manifest_sha256,
                    ).where(
                        dataset_versions.c.dataset_id == manifest.dataset.dataset_id,
                        dataset_versions.c.dataset_version == manifest.dataset.dataset_version,
                    )
                ).one()
                assert stored_manifest.canonical_manifest == canonical_manifest
                assert stored_manifest.manifest_sha256 == expected_manifest_hash
                assert sha256_bytes(stored_manifest.canonical_manifest) == (
                    stored_manifest.manifest_sha256
                )

                rights_path = (
                    dataset_version_captures.join(
                        artifact_captures,
                        dataset_version_captures.c.capture_id == artifact_captures.c.capture_id,
                    )
                    .join(
                        ingestion_runs,
                        (artifact_captures.c.run_id == ingestion_runs.c.run_id)
                        & (artifact_captures.c.source_key == ingestion_runs.c.source_key),
                    )
                    .join(
                        data_source_policy_versions,
                        (ingestion_runs.c.source_key == data_source_policy_versions.c.source_key)
                        & (
                            ingestion_runs.c.policy_version
                            == data_source_policy_versions.c.policy_version
                        ),
                    )
                )
                assert (
                    connection.execute(
                        select(data_source_policy_versions.c.license_status)
                        .select_from(rights_path)
                        .where(dataset_version_captures.c.dataset_id == manifest.dataset.dataset_id)
                    ).scalar_one()
                    == "ACTIVE"
                )

                with pytest.raises(IntegrityError):
                    with connection.begin_nested():
                        connection.execute(
                            raw_artifacts.insert(),
                            {"content_sha256": "INVALID", "content_length": 1},
                        )
                with pytest.raises(IntegrityError):
                    with connection.begin_nested():
                        connection.execute(
                            data_source_policy_versions.insert(),
                            {
                                "source_key": "invalid",
                                "policy_version": "v1",
                                "license_status": "INVALID",
                                "valid_from": None,
                                "valid_until": None,
                                "permitted_purposes": ["research"],
                                "permitted_storage": ["memory"],
                                "retention_class": "fixture",
                                "purge_dependency": "fixture",
                                "created_at": NOW,
                            },
                        )
                with pytest.raises(IntegrityError):
                    with connection.begin_nested():
                        connection.execute(
                            dataset_version_captures.insert(),
                            {
                                "dataset_id": manifest.dataset.dataset_id,
                                "dataset_version": manifest.dataset.dataset_version,
                                "capture_id": uuid4(),
                            },
                        )
                with pytest.raises(IntegrityError):
                    with connection.begin_nested():
                        connection.execute(
                            delete(data_source_policy_versions).where(
                                data_source_policy_versions.c.source_key
                                == capture.run.policy.source_key,
                                data_source_policy_versions.c.policy_version
                                == capture.run.policy.policy_version,
                            )
                        )
            finally:
                transaction.rollback()
    finally:
        engine.dispose()


@pytest.mark.integration
def test_market_data_downgrade_preserves_public_and_reupgrades(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    engine = _database_engine(monkeypatch)
    config = _alembic_config()
    try:
        command.upgrade(config, "head")
        with engine.connect() as connection:
            public_acl_before = connection.exec_driver_sql(
                "SELECT nspacl::text FROM pg_namespace WHERE nspname = 'public'"
            ).scalar_one_or_none()

        command.downgrade(config, "0002_alembic_version_rls")
        with engine.connect() as connection:
            assert MARKET_DATA_SCHEMA not in inspect(connection).get_schema_names()
            assert (
                connection.exec_driver_sql(
                    "SELECT version_num FROM public.alembic_version"
                ).scalar_one()
                == "0002_alembic_version_rls"
            )
            assert (
                connection.exec_driver_sql(
                    "SELECT nspacl::text FROM pg_namespace WHERE nspname = 'public'"
                ).scalar_one_or_none()
                == public_acl_before
            )

        command.upgrade(config, "head")
        command.check(config)
        with engine.connect() as connection:
            assert MARKET_DATA_SCHEMA in inspect(connection).get_schema_names()
            assert (
                connection.exec_driver_sql(
                    "SELECT version_num FROM public.alembic_version"
                ).scalar_one()
                == "0013_phase12a_worker_operations"
            )
    finally:
        engine.dispose()
