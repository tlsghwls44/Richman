from __future__ import annotations

import os
from datetime import UTC, date, datetime, timedelta
from ipaddress import ip_address
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.dialects import postgresql
from sqlalchemy.engine import make_url
from sqlalchemy.sql import Select

from core.config import Settings
from core.database import create_database_engine
from core.read_models.dashboard import (
    _MAX_PUBLISHED_PORTFOLIO_NODES,
    _trading_core,
    get_dashboard_summary,
)
from core.read_models.research_common import ResearchIntegrityError, ResearchNotFound
from services.api.main import create_app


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
        if "dataset_version_captures" in sql and "data_source_policy_versions" not in sql:
            key = "rights_coverage"
        elif "data_source_policy_versions" in sql:
            key = "rights"
        elif "backtest_steps" in sql:
            key = "backtest_datasets"
        elif "portfolio_authority_ranking" in sql:
            key = "portfolio_authority"
        elif "published_portfolio_lineage" in sql:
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
        if key == "rights_coverage":
            return Result(
                rows=self.rows.get(
                    key,
                    [{"dataset_id": "dataset.synthetic", "dataset_version": "v1"}],
                )
            )
        return Result(rows=self.rows.get(key, []))


def test_phase11c_backtest_routes_are_get_only() -> None:
    app = create_app(Settings())
    routes = {
        route.path: route.methods
        for route in app.routes
        if route.path.startswith("/api/v1/backtests")
    }
    assert routes == {
        "/api/v1/backtests": {"GET"},
        "/api/v1/backtests/{result_sha256}": {"GET"},
        "/api/v1/backtests/{result_sha256}/steps": {"GET"},
        "/api/v1/backtests/{result_sha256}/steps/{step_index}/fills": {"GET"},
        "/api/v1/backtests/{result_sha256}/equity": {"GET"},
    }


def _rights_row(
    *,
    status: str = "ACTIVE",
    valid_until: datetime | None = None,
    permitted_purposes: list[str] | None = None,
) -> dict[str, object]:
    now = datetime.now(UTC)
    return {
        "source_key": "krx_open_api",
        "policy_version": "synthetic.dashboard-test",
        "license_status": status,
        "valid_from": now - timedelta(days=1),
        "valid_until": valid_until or now + timedelta(days=1),
        "permitted_purposes": permitted_purposes
        or ["synthetic_fixture_validation", "synthetic_fixture_normalization"],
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


def _portfolio_row(
    sha: str,
    *,
    previous_sha: str | None = None,
    day: int = 25,
    version: str = "v1",
) -> dict[str, object]:
    return {
        "portfolio_snapshot_sha256": sha,
        "portfolio_id": "portfolio.model",
        "portfolio_version": version,
        "as_of_date": date(2026, 9, day),
        "published_at": datetime(2026, 9, day, 8, 0, tzinfo=UTC),
        "publication_state": "PUBLISHED",
        "previous_portfolio_snapshot_sha256": previous_sha,
        "dataset_id": "dataset.synthetic",
        "dataset_version": "v1",
        "universe_id": "universe.synthetic",
        "universe_version": "v1",
        "ranking_snapshot_sha256": "d" * 64,
        "sector_regime_snapshot_sha256": "e" * 64,
        "result_grade": "BOUNDED_RESEARCH_PORTFOLIO",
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
    rights_sql = next(
        str(statement.compile(dialect=postgresql.dialect()))
        for statement in session.statements
        if "data_source_policy_versions" in str(statement.compile(dialect=postgresql.dialect()))
    )
    assert (
        "market_data.ingestion_runs.source_key = "
        "market_data.data_source_policy_versions.source_key" in rights_sql
    )
    assert (
        "market_data.ingestion_runs.policy_version = "
        "market_data.data_source_policy_versions.policy_version" in rights_sql
    )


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


@pytest.mark.parametrize(
    "rights_rows",
    [
        [],
        [_rights_row(status="INACTIVE")],
        [_rights_row(valid_until=datetime.now(UTC) - timedelta(seconds=1))],
        [_rights_row(permitted_purposes=["display", "review"])],
    ],
    ids=["missing-current-policy", "inactive", "expired", "purpose-not-allowed"],
)
def test_missing_or_ineligible_current_rights_restrict_and_redact(
    rights_rows: list[dict[str, object]],
) -> None:
    session = ReadOnlyFakeSession({"universe": [_universe_row()], "rights": rights_rows})

    universe = get_dashboard_summary(session).publications[0]  # type: ignore[arg-type]

    assert universe.status == "RESTRICTED"
    assert universe.exact_sha256 is None
    assert universe.result_grade is None
    assert universe.logical_id is None
    assert universe.logical_version is None
    assert universe.as_of_date is None
    assert universe.published_at is None
    assert universe.recorded_at is None
    assert "policy" not in universe.model_dump_json()


def test_multiple_portfolio_terminal_branches_are_explicitly_ambiguous() -> None:
    terminal_rows = [
        _portfolio_row("b" * 64, version="branch-a"),
        _portfolio_row("c" * 64, version="branch-b"),
    ]
    session = ReadOnlyFakeSession({"portfolio": terminal_rows})

    portfolio = get_dashboard_summary(session).publications[5]  # type: ignore[arg-type]

    assert portfolio.status == "AMBIGUOUS"
    assert portfolio.exact_sha256 is None
    assert portfolio.as_of_date is None


def test_portfolio_cycle_plus_one_apparent_terminal_is_ambiguous() -> None:
    rows = [
        _portfolio_row("a" * 64, previous_sha="b" * 64, day=23),
        _portfolio_row("b" * 64, previous_sha="a" * 64, day=24),
        _portfolio_row("c" * 64, day=23),
        _portfolio_row("d" * 64, previous_sha="c" * 64, day=24),
    ]
    session = ReadOnlyFakeSession({"portfolio": rows})

    portfolio = get_dashboard_summary(session).publications[5]  # type: ignore[arg-type]

    assert portfolio.status == "AMBIGUOUS"
    assert portfolio.exact_sha256 is None
    assert portfolio.logical_id is None


def test_portfolio_self_cycle_and_dangling_reference_are_ambiguous() -> None:
    invalid_graphs = [
        [_portfolio_row("a" * 64, previous_sha="a" * 64)],
        [_portfolio_row("b" * 64, previous_sha="c" * 64)],
        [
            _portfolio_row("d" * 64, day=24),
            {
                **_portfolio_row("e" * 64, previous_sha="d" * 64, day=25),
                "universe_id": "universe.incompatible",
            },
        ],
    ]
    for rows in invalid_graphs:
        session = ReadOnlyFakeSession({"portfolio": rows})

        portfolio = get_dashboard_summary(session).publications[5]  # type: ignore[arg-type]

        assert portfolio.status == "AMBIGUOUS"
        assert portfolio.exact_sha256 is None


def test_single_valid_portfolio_chain_returns_only_its_terminal_metadata() -> None:
    rows = [
        _portfolio_row("a" * 64, day=24, version="portfolio-v1"),
        _portfolio_row("b" * 64, previous_sha="a" * 64, day=25, version="portfolio-v2"),
    ]
    session = ReadOnlyFakeSession(
        {
            "portfolio": rows,
            "portfolio_authority": [
                {
                    "ranking_dataset_id": "dataset.synthetic",
                    "ranking_dataset_version": "v1",
                    "sector_dataset_id": "dataset.synthetic",
                    "sector_dataset_version": "v1",
                }
            ],
            "rights": [_rights_row()],
        }
    )

    portfolio = get_dashboard_summary(session).publications[5]  # type: ignore[arg-type]

    assert portfolio.status == "AVAILABLE"
    assert portfolio.exact_sha256 == "b" * 64
    assert portfolio.logical_version == "portfolio-v2"


def test_portfolio_lineage_overflow_fails_closed() -> None:
    rows = [
        _portfolio_row(f"{index:064x}", day=1 + index % 28)
        for index in range(_MAX_PUBLISHED_PORTFOLIO_NODES + 1)
    ]
    session = ReadOnlyFakeSession({"portfolio": rows})

    portfolio = get_dashboard_summary(session).publications[5]  # type: ignore[arg-type]
    lineage_statement = next(
        statement
        for statement in session.statements
        if "published_portfolio_lineage" in str(statement.compile(dialect=postgresql.dialect()))
    )
    lineage_compiled = lineage_statement.compile(dialect=postgresql.dialect())

    assert portfolio.status == "AMBIGUOUS"
    assert portfolio.exact_sha256 is None
    assert _MAX_PUBLISHED_PORTFOLIO_NODES + 1 in lineage_compiled.params.values()


def test_dashboard_trading_link_verifies_exact_recent_candidate(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    sha = "c" * 64
    session = ReadOnlyFakeSession({"trading": [{"batch_sha256": sha}]})
    verified = SimpleNamespace(
        batch=SimpleNamespace(batch_sha256=sha, result_grade="BOUNDED_TRADING_CORE_SIMULATION"),
        portfolio=SimpleNamespace(snapshot=SimpleNamespace(as_of_date=date(2026, 9, 30))),
        created_at=datetime(2026, 9, 30, 8, 0, tzinfo=UTC),
    )
    observed: list[str] = []

    def verify(actual_session: Any, actual_sha: str) -> Any:
        assert actual_session is session
        observed.append(actual_sha)
        return verified

    monkeypatch.setattr("core.read_models.dashboard.verify_batch", verify)
    card = _trading_core(session)  # type: ignore[arg-type]
    assert card.status == "AVAILABLE"
    assert card.exact_sha256 == sha and card.recorded_at == verified.created_at
    assert card.as_of_date == date(2026, 9, 30)
    assert observed == [sha]
    statement = session.statements[0].compile(dialect=postgresql.dialect())
    sql = str(statement)
    assert "created_at DESC" in sql and "batch_sha256 ASC" in sql
    assert "JOIN" not in sql
    assert 1 in statement.params.values()


def test_dashboard_trading_rights_denial_restricts_selected_record_without_fallback(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    sha = "c" * 64
    session = ReadOnlyFakeSession({"trading": [{"batch_sha256": sha}, {"batch_sha256": "b" * 64}]})
    observed: list[str] = []

    def verify(_session: Any, actual_sha: str) -> Any:
        observed.append(actual_sha)
        raise ResearchNotFound("private-rights-version")

    monkeypatch.setattr("core.read_models.dashboard.verify_batch", verify)
    card = _trading_core(session)  # type: ignore[arg-type]
    assert card.status == "RESTRICTED"
    assert card.exact_sha256 is None and card.result_grade is None
    assert card.recorded_at is None and card.as_of_date is None
    assert sha not in card.model_dump_json() and "private" not in card.model_dump_json()
    assert observed == [sha]
    assert len(session.statements) == 1


def test_dashboard_trading_integrity_invalid_candidate_is_not_silently_hidden(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    session = ReadOnlyFakeSession({"trading": [{"batch_sha256": "c" * 64}]})

    def verify(*_args: Any) -> Any:
        raise ResearchIntegrityError("invalid OMS order binding")

    monkeypatch.setattr("core.read_models.dashboard.verify_batch", verify)
    with pytest.raises(ResearchIntegrityError):
        _trading_core(session)  # type: ignore[arg-type]
    assert len(session.statements) == 1


@pytest.mark.integration
def test_postgres_dashboard_read_transaction_does_not_change_database_state(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    database_url = os.environ.get("TEST_DATABASE_URL")
    if not database_url:
        pytest.skip("Set TEST_DATABASE_URL to a disposable non-production PostgreSQL database")
    parsed_url = make_url(database_url)
    host = parsed_url.host or ""
    database_name = (parsed_url.database or "").casefold()
    try:
        is_loopback = host.casefold() == "localhost" or ip_address(host).is_loopback
    except ValueError:
        is_loopback = False
    if (
        "supabase" in host.casefold()
        or not is_loopback
        or not any(marker in database_name for marker in ("test", "ci"))
    ):
        pytest.fail("Dashboard integration tests require a loopback test/CI PostgreSQL database")

    root = Path(__file__).resolve().parents[1]
    monkeypatch.setenv("DATABASE_URL", database_url)
    monkeypatch.setenv("APP_ENV", "DEVELOPMENT")
    engine = create_database_engine(Settings())
    assert engine is not None
    try:
        command.upgrade(Config(str(root / "alembic.ini")), "head")
        probe_table = "phase11a_dashboard_readonly_probe"
        with engine.begin() as connection:
            connection.execute(text(f"DROP TABLE IF EXISTS {probe_table}"))
            connection.execute(text(f"CREATE TABLE {probe_table} (probe_id TEXT PRIMARY KEY)"))
            connection.execute(text(f"INSERT INTO {probe_table} (probe_id) VALUES ('baseline')"))

        read_only_modes: list[str] = []
        original_read_model = get_dashboard_summary

        def read_through_real_dependency(session: Any) -> Any:
            mode = session.execute(text("SHOW transaction_read_only")).scalar_one()
            read_only_modes.append(str(mode))
            return original_read_model(session)

        app = create_app(Settings())
        monkeypatch.setattr("services.api.main.get_dashboard_summary", read_through_real_dependency)
        with TestClient(app, client=("127.0.0.1", 43120)) as client:
            response = client.get("/api/v1/dashboard/summary")
            assert response.status_code == 200
            assert len(response.json()["publications"]) == 7
            assert read_only_modes == ["on"]

            write_only_modes: list[str] = []

            def attempt_write_through_real_dependency(session: Any) -> Any:
                write_only_modes.append(
                    str(session.execute(text("SHOW transaction_read_only")).scalar_one())
                )
                session.execute(
                    text(
                        f"INSERT INTO {probe_table} (probe_id) VALUES ('TEST_ONLY_WRITE_SENTINEL')"
                    )
                )
                return original_read_model(session)

            monkeypatch.setattr(
                "services.api.main.get_dashboard_summary",
                attempt_write_through_real_dependency,
            )
            rejected = client.get("/api/v1/dashboard/summary")

        assert write_only_modes == ["on"]
        assert rejected.status_code == 503
        assert rejected.json()["error"]["code"] == "DATABASE_UNAVAILABLE"
        assert rejected.json()["error"]["request_id"] == rejected.headers["x-request-id"]
        assert "TEST_ONLY_WRITE_SENTINEL" not in rejected.text
        assert "INSERT" not in rejected.text
        with engine.connect() as connection:
            persisted = connection.execute(
                text(
                    f"SELECT count(*) FROM {probe_table} "
                    "WHERE probe_id = 'TEST_ONLY_WRITE_SENTINEL'"
                )
            ).scalar_one()
        assert persisted == 0
    finally:
        with engine.begin() as connection:
            connection.execute(text("DROP TABLE IF EXISTS phase11a_dashboard_readonly_probe"))
        engine.dispose()
