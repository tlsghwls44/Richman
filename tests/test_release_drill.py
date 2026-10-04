"""Installed artifact plus disposable PostgreSQL acceptance, never remote runtime."""

import os
import sys
from contextlib import nullcontext
from types import SimpleNamespace
from typing import Any

import pytest

from tests.test_release_delivery import release_candidate  # noqa: F401
from tools.drill_release import authority_snapshot, drill

pytestmark = pytest.mark.integration


def test_snapshot_query_passes_actual_psycopg_parameter_adaptation() -> None:
    """Exercise the driver boundary without claiming PostgreSQL execution."""
    from psycopg._queries import PostgresQuery
    from psycopg.adapt import Transformer
    from sqlalchemy.dialects.postgresql.psycopg import dialect

    driver = dialect()

    class Connection:
        def execution_options(self, **kwargs: Any) -> Any:
            return nullcontext(self)

        def begin(self) -> Any:
            return nullcontext()

        def execute(self, statement: Any, parameters: Any) -> Any:
            compiled = statement.compile(dialect=driver)
            query = PostgresQuery(Transformer())
            query.convert(str(compiled), parameters)
            assert b"NOT LIKE $1" in query.query
            assert query.params == [b"pg_toast%"]
            return SimpleNamespace(
                all=lambda: [("market_data", "oms_orders"), ("operations", "worker_audit")]
            )

        def exec_driver_sql(self, statement: str) -> Any:
            query = PostgresQuery(Transformer())
            query.convert(statement, {})
            return SimpleNamespace(scalars=lambda: ['{"financial":"preserved"}'])

    engine = SimpleNamespace(dialect=driver, connect=Connection)
    assert authority_snapshot(engine) == {"market_data.oms_orders": ['{"financial":"preserved"}']}


def test_disposable_installed_release_preserves_financial_and_unknown_authority(
    release_candidate: Any,  # noqa: F811
) -> None:
    dsn = os.environ.get("TEST_DATABASE_URL")
    if not dsn:
        pytest.skip("TEST_DATABASE_URL unavailable: disposable PostgreSQL release drill")
    if sys.platform != "linux":
        pytest.skip("Supported installed release runtime is Linux CPython 3.12")
    bundle, evidence = release_candidate
    result = drill(bundle, evidence["source_git_sha"], evidence["bundle_digest"], dsn)
    assert result["classification"] == "DISPOSABLE_LOCAL_RELEASE_DRILL"
    assert result["verification"] == "PASS"
    assert result["financial_authority_preserved"] is True
    assert result["unknown_auto_resubmit_attempts"] == result["broker_calls"] == 0
