import os
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import inspect

from core.config import Settings
from core.database import create_database_engine, create_session_factory

ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.integration
def test_postgres_connection_session_and_migration(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    dsn = os.environ.get("TEST_DATABASE_URL")
    if not dsn:
        pytest.skip("Set TEST_DATABASE_URL to a disposable non-production PostgreSQL database")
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
                connection.exec_driver_sql("SELECT version_num FROM alembic_version").scalar_one()
                == "0002_alembic_version_rls"
            )
            assert inspect(connection).get_table_names() == ["alembic_version"]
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
        with create_session_factory(engine)() as session:
            assert session.connection().exec_driver_sql("SELECT 1").scalar_one() == 1
        command.check(config)
    finally:
        engine.dispose()


def test_unconfigured_database_does_not_connect() -> None:
    assert create_database_engine(Settings()) is None
