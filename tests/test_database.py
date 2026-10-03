import os
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import inspect
from sqlalchemy.engine import make_url

from core.config import Settings
from core.database import create_database_engine, create_session_factory
from core.market_data.persistence import MARKET_DATA_SCHEMA

ROOT = Path(__file__).resolve().parents[1]
EXPECTED_MARKET_DATA_TABLES = {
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


@pytest.mark.integration
def test_postgres_connection_session_and_migration(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    dsn = os.environ.get("TEST_DATABASE_URL")
    if not dsn:
        pytest.skip("Set TEST_DATABASE_URL to a disposable non-production PostgreSQL database")
    if "supabase" in (make_url(dsn).host or "").casefold():
        pytest.fail("Database integration tests must not target a shared Supabase project")
    monkeypatch.setenv("DATABASE_URL", dsn)
    monkeypatch.setenv("APP_ENV", "DEVELOPMENT")
    settings = Settings()
    engine = create_database_engine(settings)
    assert engine is not None
    config = Config(str(ROOT / "alembic.ini"))
    try:
        command.upgrade(config, "head")
        command.upgrade(config, "head")
        command.current(config)
        with engine.connect() as connection:
            assert (
                connection.exec_driver_sql(
                    "SELECT version_num FROM public.alembic_version"
                ).scalar_one()
                == "0013_phase12a_worker_operations"
            )
            inspector = inspect(connection)
            assert "alembic_version" in inspector.get_table_names(schema="public")
            assert set(inspector.get_table_names(schema=MARKET_DATA_SCHEMA)) == (
                EXPECTED_MARKET_DATA_TABLES
            )
            assert (
                connection.exec_driver_sql(
                    """
                    SELECT c.relrowsecurity
                    FROM pg_class AS c
                    JOIN pg_namespace AS n ON n.oid = c.relnamespace
                    WHERE n.nspname = 'public' AND c.relname = 'alembic_version'
                    """
                ).scalar_one()
                is True
            )
            assert (
                connection.exec_driver_sql(
                    """
                    SELECT count(*)
                    FROM pg_policies
                    WHERE schemaname = 'public' AND tablename = 'alembic_version'
                    """
                ).scalar_one()
                == 0
            )
            rls_rows = connection.exec_driver_sql(
                """
                SELECT c.relname, c.relrowsecurity, c.relforcerowsecurity
                FROM pg_class AS c
                JOIN pg_namespace AS n ON n.oid = c.relnamespace
                WHERE n.nspname = 'market_data' AND c.relkind = 'r'
                ORDER BY c.relname
                """
            ).all()
            assert {row[0] for row in rls_rows} == EXPECTED_MARKET_DATA_TABLES
            assert all(row[1] is True and row[2] is False for row in rls_rows)
            assert (
                connection.exec_driver_sql(
                    "SELECT count(*) FROM pg_policies WHERE schemaname = 'market_data'"
                ).scalar_one()
                == 0
            )
        with create_session_factory(engine)() as session:
            assert session.connection().exec_driver_sql("SELECT 1").scalar_one() == 1
        command.check(config)
    finally:
        engine.dispose()


def test_unconfigured_database_does_not_connect() -> None:
    assert create_database_engine(Settings()) is None
