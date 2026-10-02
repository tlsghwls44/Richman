from __future__ import annotations

import os
from ipaddress import ip_address
from pathlib import Path
from typing import Any

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import DBAPIError, OperationalError

from core.config import Settings
from core.read_models.portfolio_contracts import PortfolioHistory, PortfolioReadLimitError
from core.read_models.research_common import ResearchIntegrityError, ResearchNotFound
from services.api.main import create_app, get_read_session
from tests.test_market_data_portfolio import _derive
from tests.test_portfolio_read_models import PortfolioSession

BASE = "/api/v1/portfolio-snapshots"
SHA = "a" * 64


@pytest.mark.parametrize(
    "suffix",
    ["", f"/{SHA}", f"/{SHA}/holdings", f"/{SHA}/sector-weights", f"/{SHA}/rebalance-deltas"],
)
def test_all_portfolio_routes_local_database_gate(suffix: str) -> None:
    app = create_app(Settings())
    with TestClient(app, client=("127.0.0.1", 12345)) as client:
        response = client.get(BASE + suffix)
        assert response.status_code == 503
        assert response.json()["error"]["code"] == "DATABASE_NOT_CONFIGURED"
        assert response.headers["cache-control"] == "no-store"
    with TestClient(app, client=("192.0.2.1", 12345)) as client:
        assert client.get(BASE + suffix).status_code == 404


@pytest.mark.parametrize(
    "suffix",
    [
        "/bad",
        "/" + "A" * 64,
        "?limit=51",
        "?result_grade=LIVE",
        "?published_from=bad",
        "?portfolio_id=%20",
        "?cursor=bad",
        f"/{SHA}/holdings?limit=101",
        f"/{SHA}/sector-weights?source_sector_label=%20",
        f"/{SHA}/holdings?market=BAD",
    ],
)
def test_invalid_sha_filters_cursor_sanitized(suffix: str, monkeypatch: pytest.MonkeyPatch) -> None:
    app = create_app(Settings())
    app.dependency_overrides[get_read_session] = lambda: None
    monkeypatch.setattr(
        "services.api.portfolio.get_portfolio_history",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(ValueError("private")),
    )
    monkeypatch.setattr(
        "services.api.portfolio.get_portfolio_sector_weights",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(ValueError("private")),
    )
    with TestClient(app, client=("127.0.0.1", 12345)) as client:
        response = client.get(BASE + suffix)
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "INVALID_REQUEST"
    assert "private" not in response.text


@pytest.mark.parametrize(
    "error,status,code",
    [
        (ResearchNotFound(), 404, "NOT_FOUND"),
        (ResearchIntegrityError("secret-canonical"), 500, "INTEGRITY_FAILURE"),
        (PortfolioReadLimitError("secret-path"), 500, "PORTFOLIO_READ_LIMIT_EXCEEDED"),
        (
            OperationalError("SELECT private", {}, Exception("secret-dsn")),
            503,
            "DATABASE_UNAVAILABLE",
        ),
    ],
)
def test_protected_integrity_budget_database_errors(
    error: Exception, status: int, code: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    app = create_app(Settings())
    app.dependency_overrides[get_read_session] = lambda: None

    def fail(*_args: Any, **_kwargs: Any) -> Any:
        raise error

    monkeypatch.setattr("services.api.portfolio.get_portfolio_detail", fail)
    with TestClient(app, client=("127.0.0.1", 12345), raise_server_exceptions=False) as client:
        response = client.get(f"{BASE}/{SHA}")
    assert response.status_code == status and response.json()["error"]["code"] == code
    assert response.json()["error"]["request_id"]
    assert response.headers["cache-control"] == "no-store"
    assert "secret" not in response.text and "SELECT" not in response.text


def test_five_get_apis_exact_allowlists_no_mutation(monkeypatch: pytest.MonkeyPatch) -> None:
    snapshot = _derive((("000001", 1, "sector A"), ("000002", 2, "sector B")))
    session = PortfolioSession([snapshot])
    app = create_app(Settings())
    app.dependency_overrides[get_read_session] = lambda: session
    monkeypatch.setattr("core.read_models.portfolio_authority._verify_sources", lambda *_args: None)
    monkeypatch.setattr(
        "core.read_models.portfolio_authority.datasets_displayable", lambda *_args, **_kwargs: True
    )
    with TestClient(app, client=("127.0.0.1", 12345)) as client:
        for suffix in (
            "",
            f"/{snapshot.portfolio_snapshot_sha256}",
            f"/{snapshot.portfolio_snapshot_sha256}/holdings",
            f"/{snapshot.portfolio_snapshot_sha256}/sector-weights",
            f"/{snapshot.portfolio_snapshot_sha256}/rebalance-deltas",
        ):
            response = client.get(BASE + suffix)
            assert response.status_code == 200, response.text
            assert "canonical" not in response.text and "artifact_path" not in response.text
            assert client.post(BASE + suffix, json={}).status_code == 405
        detail = client.get(f"{BASE}/{snapshot.portfolio_snapshot_sha256}").json()
        assert detail["pretrade_equity_krw"] == "1000"
        assert detail["turnover"] == {"numerator": "4", "denominator": "5"}


@pytest.mark.integration
def test_postgres_portfolio_transaction_rejects_writes(monkeypatch: pytest.MonkeyPatch) -> None:
    dsn = os.environ.get("TEST_DATABASE_URL")
    if not dsn:
        pytest.skip("TEST_DATABASE_URL unavailable; PostgreSQL CI remains authoritative")
    parsed = make_url(dsn)
    host = parsed.host or ""
    try:
        loopback = host == "localhost" or ip_address(host).is_loopback
    except ValueError:
        loopback = False
    if not loopback or not any(
        marker in (parsed.database or "").lower() for marker in ("test", "ci")
    ):
        pytest.fail("Requires disposable loopback test PostgreSQL")
    monkeypatch.setenv("DATABASE_URL", dsn)
    command.upgrade(Config(str(Path(__file__).resolve().parents[1] / "alembic.ini")), "head")
    observed = []

    def probe(session: Any, **_kwargs: Any) -> PortfolioHistory:
        assert session.execute(text("SHOW transaction_read_only")).scalar_one() == "on"
        assert session.execute(text("SHOW transaction_isolation")).scalar_one() == "repeatable read"
        with pytest.raises(DBAPIError) as rejected:
            with session.begin_nested():
                session.execute(text("CREATE TABLE public.phase11d_write_probe (id integer)"))
        assert rejected.value.orig.sqlstate == "25006"
        observed.append("WRITE_REJECTED")
        return PortfolioHistory(items=(), next_cursor=None)

    monkeypatch.setattr("services.api.portfolio.get_portfolio_history", probe)
    with TestClient(create_app(Settings()), client=("127.0.0.1", 12345)) as client:
        assert client.get(BASE).status_code == 200
    assert observed == ["WRITE_REJECTED"]
