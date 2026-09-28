from __future__ import annotations

import os
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import func, select, text
from sqlalchemy.dialects import postgresql
from sqlalchemy.engine import make_url
from sqlalchemy.sql import Select

from core.config import Settings
from core.database import create_database_engine, create_session_factory
from core.market_data.persistence import (
    backtest_runs,
    factor_snapshots,
    portfolio_snapshots,
    ranking_snapshots,
    sector_regime_snapshots,
    trading_batches,
    universe_snapshots,
)
from core.read_models.dashboard import get_dashboard_summary


class Result:
    def __init__(self, rows: list[dict[str, object]] | None = None, scalar: object = None) -> None:
        self.rows = rows or []
        self.scalar = scalar

    def mappings(self) -> Result:
        return self

    def first(self) -> dict[str, object] | None:
        return self.rows[0] if self.rows else None

    def all(self) -> list[dict[str, object]]:
        return self.rows

    def scalar_one(self) -> object:
        return self.scalar


class ReadOnlyFakeSession:
    """Small SELECT recorder; no execute method is provided for writes by the query layer."""

    def __init__(self, rows: dict[str, list[dict[str, object]]] | None = None) -> None:
        self.rows = rows or {}
        self.statements: list[Select[Any]] = []

    def execute(self, statement: object) -> Result:
        assert isinstance(statement, Select)
        self.statements.append(statement)
        sql = str(statement.compile(dialect=postgresql.dialect()))
        if "data_source_policy_versions" in sql:
            key = "rights"
        elif "backtest_steps" in sql:
            key = "backtest_datasets"
        elif "terminal_portfolio" in sql:
            key = "portfolio"
        elif "SELECT EXISTS" in sql and "portfolio_snapshots" in sql:
            key = "portfolio_exists"
        else:
            key = next(
                (
                    domain
                    for domain in (
                        "universe",
                        "factor",
                        "ranking",
                        "sector",
                        "backtest",
                        "trading",
                    )
                    if f"{domain}_snapshots" in sql
                    or f"{domain}_runs" in sql
                    or f"{domain}_batches" in sql
                ),
                "unknown",
            )
            key = {"factor": "factor", "sector": "sector", "trading": "trading"}.get(key, key)
            if "universe_snapshots" in sql:
                key = "universe"
            elif "factor_snapshots" in sql:
                key = "factor"
            elif "ranking_snapshots" in sql:
                key = "ranking"
            elif "sector_regime_snapshots" in sql:
                key = "sector"
            elif "backtest_runs" in sql:
                key = "backtest"
            elif "trading_batches" in sql:
                key = "trading"
        if key == "portfolio_exists":
            return Result(scalar=bool(self.rows.get(key, [{}])[0].get("value", False)))
        return Result(rows=self.rows.get(key, []))


def _rights_row(*, status: str = "ACTIVE") -> dict[str, object]:
    now = datetime.now(UTC)
    return {
        "source_key": "krx_open_api",
        "policy_version": "synthetic.dashboard-test",
        "license_status": status,
        "valid_from": now - timedelta(days=1),
        "valid_until": now + timedelta(days=1),
        "permitted_purposes": [
            "synthetic_fixture_validation",
            "synthetic_fixture_normalization",
        ],
        "permitted_storage": ["temporary_local_synthetic"],
        "retention_class": "synthetic.temporary",
        "purge_dependency": "synthetic.test_end",
    }


def _universe_row() -> dict[str, object]:
    return {
        "universe_id": "universe.kospi",
        "universe_version": "v1",
        "as_of_date": date(2026, 9, 25),
        "source_dataset_id": "dataset.synthetic",
        "source_dataset_version": "v1",
        "universe_sha256": "a" * 64,
        "published_at": datetime(2026, 9, 25, 8, 0, tzinfo=UTC),
        "research_grade": "BOUNDED_RESEARCH",
        # Deliberately supplied extras prove the DTO allowlist omits non-summary values.
        "canonical_definition": b"must not leave the read model",
        "included_count": 10**18,
    }


def test_empty_summary_has_every_domain_in_stable_order_and_only_selects() -> None:
    session = ReadOnlyFakeSession({"portfolio_exists": [{"value": False}]})

    summary = get_dashboard_summary(session)  # type: ignore[arg-type]

    assert [item.domain for item in summary.publications] == [
        "UNIVERSE",
        "FACTORS",
        "RANKING",
        "SECTOR_REGIME",
        "BACKTEST",
        "PORTFOLIO",
        "TRADING_CORE",
    ]
    assert {item.status for item in summary.publications} == {"NO_DATA"}
    assert session.statements
    assert all(isinstance(statement, Select) for statement in session.statements)
    sql = [str(statement.compile(dialect=postgresql.dialect())) for statement in session.statements]
    assert all(
        "INSERT" not in item and "UPDATE" not in item and "DELETE" not in item for item in sql
    )
    assert all("canonical_" not in item for item in sql)
    assert all("portfolio_holdings" not in item and "oms_orders" not in item for item in sql)


def test_published_metadata_has_exact_sha_and_deterministic_tie_break_order() -> None:
    session = ReadOnlyFakeSession(
        {
            "universe": [_universe_row()],
            "rights": [_rights_row()],
            "portfolio_exists": [{"value": False}],
        }
    )

    summary = get_dashboard_summary(session)  # type: ignore[arg-type]
    universe = summary.publications[0]
    payload = universe.model_dump(mode="json")
    universe_sql = str(session.statements[0].compile(dialect=postgresql.dialect()))

    assert universe.status == "AVAILABLE"
    assert universe.as_of_date == date(2026, 9, 25)
    assert universe.published_at == datetime(2026, 9, 25, 8, 0, tzinfo=UTC)
    assert universe.exact_sha256 == "a" * 64
    assert universe.result_grade == "BOUNDED_RESEARCH"
    assert "universe_sha256" not in payload or payload["exact_sha256"] == "a" * 64
    assert "ORDER BY" in universe_sql
    assert "universe_sha256 ASC" in universe_sql
    assert "canonical_definition" not in universe_sql
    assert "included_count" not in universe_sql
    assert "must not leave" not in str(payload)


def test_current_rights_denial_restricts_metadata_without_leaking_policy_details() -> None:
    session = ReadOnlyFakeSession(
        {
            "universe": [_universe_row()],
            "rights": [_rights_row(status="REVOKED")],
            "portfolio_exists": [{"value": False}],
        }
    )

    universe = get_dashboard_summary(session).publications[0]  # type: ignore[arg-type]

    assert universe.status == "RESTRICTED"
    assert universe.exact_sha256 is None
    assert universe.result_grade is None
    assert universe.logical_id is None
    assert "REVOKED" not in universe.model_dump_json()
    assert "policy" not in universe.model_dump_json()


def test_multiple_portfolio_terminal_branches_are_explicitly_ambiguous() -> None:
    now = datetime.now(UTC)
    terminal_rows = [
        {
            "portfolio_snapshot_sha256": sha,
            "portfolio_id": "portfolio.model",
            "portfolio_version": version,
            "as_of_date": date(2026, 9, 25),
            "published_at": now,
            "dataset_id": "dataset.synthetic",
            "dataset_version": "v1",
            "result_grade": "BOUNDED_RESEARCH_PORTFOLIO",
        }
        for sha, version in (("b" * 64, "branch-a"), ("c" * 64, "branch-b"))
    ]
    session = ReadOnlyFakeSession({"portfolio": terminal_rows})

    portfolio = get_dashboard_summary(session).publications[5]  # type: ignore[arg-type]

    assert portfolio.status == "AMBIGUOUS"
    assert portfolio.exact_sha256 is None
    assert portfolio.as_of_date is None


@pytest.mark.integration
def test_postgres_dashboard_read_transaction_does_not_change_database_state(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    database_url = os.environ.get("TEST_DATABASE_URL")
    if not database_url:
        pytest.skip("Set TEST_DATABASE_URL to a disposable non-production PostgreSQL database")
    if "supabase" in (make_url(database_url).host or "").casefold():
        pytest.fail("Dashboard integration tests must not target a shared Supabase project")

    root = Path(__file__).resolve().parents[1]
    monkeypatch.setenv("DATABASE_URL", database_url)
    monkeypatch.setenv("APP_ENV", "DEVELOPMENT")
    engine = create_database_engine(Settings())
    assert engine is not None
    try:
        command.upgrade(Config(str(root / "alembic.ini")), "head")
        tables = (
            universe_snapshots,
            factor_snapshots,
            ranking_snapshots,
            sector_regime_snapshots,
            backtest_runs,
            portfolio_snapshots,
            trading_batches,
        )
        with engine.connect() as connection:
            before = tuple(
                connection.execute(select(func.count()).select_from(table)).scalar_one()
                for table in tables
            )

        factory = create_session_factory(engine)
        with factory() as session:
            with session.begin():
                session.execute(text("SET TRANSACTION READ ONLY"))
                summary = get_dashboard_summary(session)

        assert len(summary.publications) == 7
        with engine.connect() as connection:
            after = tuple(
                connection.execute(select(func.count()).select_from(table)).scalar_one()
                for table in tables
            )
        assert after == before
    finally:
        engine.dispose()
