from __future__ import annotations

import os
from datetime import UTC, date, datetime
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
from core.read_models.research_common import ResearchIntegrityError, ResearchNotFound
from core.read_models.trading_contracts import (
    OrderDetail,
    OrderEventPage,
    ReconciliationDetail,
    ReconciliationFindingPage,
    ReconciliationHistory,
    TradingBatchDetail,
    TradingBatchHistory,
    TradingBatchItemPage,
    TradingCoreReadLimitError,
)
from services.api.main import create_app, get_read_session

SHA = "a" * 64
PORTFOLIO = "b" * 64
CREATED = datetime(2026, 9, 30, 8, 0, tzinfo=UTC)
ROUTES = (
    ("/api/v1/trading-batches", "get_trading_batch_history"),
    (f"/api/v1/trading-batches/{SHA}", "get_trading_batch_detail"),
    (f"/api/v1/trading-batches/{SHA}/items", "get_trading_batch_items"),
    (f"/api/v1/orders/{SHA}", "get_order_detail"),
    (f"/api/v1/orders/{SHA}/events", "get_order_events"),
    ("/api/v1/reconciliation-runs", "get_reconciliation_history"),
    (f"/api/v1/reconciliation-runs/{SHA}", "get_reconciliation_detail"),
    (f"/api/v1/reconciliation-runs/{SHA}/findings", "get_reconciliation_findings"),
)


def _payloads() -> dict[str, object]:
    definition = {
        "definition_sha256": "c" * 64,
        "trading_core_id": "test.bounded",
        "trading_core_version": "v1",
        "intent_policy_version": "NONZERO_PORTFOLIO_DELTA_V1",
        "risk_policy_version": "BOUNDED_REFERENCE_NOTIONAL_RISK_V1",
        "batch_risk_policy": "ALL_OR_NOTHING_BATCH_RISK_V1",
        "oms_state_machine_version": "OMS_STATE_MACHINE_V1",
        "reconciliation_policy_version": "ORDER_RECONCILIATION_V1",
        "max_intent_count": "2000",
        "max_order_quantity": "9007199254740993",
        "max_order_reference_notional_krw": "90071992547409930",
        "max_batch_reference_notional_krw": "900719925474099300",
        "allowed_markets": ["KOSPI"],
    }
    batch = TradingBatchDetail(
        batch_sha256=SHA,
        portfolio_snapshot_sha256=PORTFOLIO,
        definition_sha256="c" * 64,
        status="READY",
        as_of_date=date(2026, 9, 30),
        created_at=CREATED,
        result_grade="BOUNDED_TRADING_CORE_SIMULATION",
        intent_count="1",
        risk_decision_count="1",
        oms_order_count="1",
        definition=definition,
        batch_reference_notional_krw="90071992547409930",
        passed_risk_count="1",
        blocked_risk_count="0",
        dataset_id="test.synthetic",
        dataset_version="v1",
        manifest_sha256="d" * 64,
        materialization_sha256="e" * 64,
        ranking_snapshot_sha256="f" * 64,
        sector_regime_snapshot_sha256="1" * 64,
    )
    order = OrderDetail(
        order_sha256=SHA,
        batch_sha256="2" * 64,
        intent_sha256="3" * 64,
        portfolio_snapshot_sha256=PORTFOLIO,
        market="KOSPI",
        short_code="000001",
        side="BUY",
        requested_quantity="9007199254740993",
        reference_close_krw="10",
        reference_notional_krw="90071992547409930",
        result_grade="BOUNDED_TRADING_CORE_SIMULATION",
        current_state="UNKNOWN",
        cumulative_filled_quantity="0",
        cumulative_fill_notional_krw="0",
        remaining_quantity="9007199254740993",
        event_count="2",
        reconciliation_runs=(),
    )
    run = ReconciliationDetail(
        reconciliation_run_sha256=SHA,
        reconciliation_input_sha256="4" * 64,
        reconciliation_policy_version="ORDER_RECONCILIATION_V1",
        created_at=CREATED,
        finding_count="1",
        local_order_count="1",
        resolved_unknown_count="0",
        local_order_sha256s=("5" * 64,),
        batch_sha256s=("2" * 64,),
        resolved_unknown_order_sha256s=(),
    )
    return {
        "get_trading_batch_history": TradingBatchHistory(items=(), next_cursor=None),
        "get_trading_batch_detail": batch,
        "get_trading_batch_items": TradingBatchItemPage(items=(), next_cursor=None),
        "get_order_detail": order,
        "get_order_events": OrderEventPage(items=(), next_cursor=None),
        "get_reconciliation_history": ReconciliationHistory(items=(), next_cursor=None),
        "get_reconciliation_detail": run,
        "get_reconciliation_findings": ReconciliationFindingPage(items=(), next_cursor=None),
    }


@pytest.mark.parametrize("path,name", ROUTES)
def test_all_eight_get_apis_succeed_and_have_no_write_method(
    path: str, name: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    expected = _payloads()[name]
    observed: list[tuple[tuple[Any, ...], dict[str, Any]]] = []
    session = object()

    def read(*args: Any, **kwargs: Any) -> object:
        observed.append((args, kwargs))
        return expected

    monkeypatch.setattr(f"services.api.trading.{name}", read)
    app = create_app(Settings())
    app.dependency_overrides[get_read_session] = lambda: session
    with TestClient(app, client=("127.0.0.1", 12345)) as client:
        response = client.get(path)
        assert response.status_code == 200, response.text
        assert response.json() == expected.model_dump(mode="json")
        for method in ("post", "put", "patch", "delete"):
            assert getattr(client, method)(path).status_code == 405
    assert observed[0][0][0] is session
    if path.endswith(SHA):
        assert observed[0][0][1] == SHA
    assert "canonical_" not in response.text and "adapter_payload" not in response.text
    assert response.headers["cache-control"] == "no-store"
    assert response.headers["x-request-id"]


def test_exact_eight_get_only_trading_route_set() -> None:
    app = create_app(Settings())
    routes = {
        route.path: route.methods
        for route in app.routes
        if route.path.startswith(
            ("/api/v1/trading-batches", "/api/v1/orders", "/api/v1/reconciliation-runs")
        )
    }
    assert routes == {
        "/api/v1/trading-batches": {"GET"},
        "/api/v1/trading-batches/{sha}": {"GET"},
        "/api/v1/trading-batches/{sha}/items": {"GET"},
        "/api/v1/orders/{sha}": {"GET"},
        "/api/v1/orders/{sha}/events": {"GET"},
        "/api/v1/reconciliation-runs": {"GET"},
        "/api/v1/reconciliation-runs/{sha}": {"GET"},
        "/api/v1/reconciliation-runs/{sha}/findings": {"GET"},
    }


@pytest.mark.parametrize("path,_name", ROUTES)
def test_all_trading_routes_local_database_gate(path: str, _name: str) -> None:
    app = create_app(Settings())
    with TestClient(app, client=("127.0.0.1", 12345)) as client:
        response = client.get(path)
        assert response.status_code == 503
        assert response.json()["error"]["code"] == "DATABASE_NOT_CONFIGURED"
    with TestClient(app, client=("192.0.2.1", 12345)) as client:
        response = client.get(path)
        assert response.status_code == 404
        assert response.json()["error"]["code"] == "NOT_FOUND"
        assert SHA not in response.text
    with TestClient(
        create_app(Settings(APP_ENV="PAPER", GIT_SHA="1" * 40)), client=("127.0.0.1", 12345)
    ) as client:
        assert client.get(path).status_code == 404


@pytest.mark.parametrize(
    "path",
    [
        "/api/v1/trading-batches/bad",
        "/api/v1/orders/" + "A" * 64,
        "/api/v1/reconciliation-runs/bad",
        "/api/v1/trading-batches?limit=51",
        "/api/v1/trading-batches?limit=0",
        "/api/v1/trading-batches?portfolio_snapshot_sha256=bad",
        "/api/v1/trading-batches?definition_sha256=bad",
        "/api/v1/trading-batches?status=SUBMITTED",
        "/api/v1/trading-batches?result_grade=LIVE",
        "/api/v1/trading-batches?as_of_date=bad",
        "/api/v1/trading-batches?created_from=bad",
        f"/api/v1/trading-batches/{SHA}/items?limit=101",
        f"/api/v1/trading-batches/{SHA}/items?market=BAD",
        f"/api/v1/trading-batches/{SHA}/items?side=HOLD",
        f"/api/v1/trading-batches/{SHA}/items?risk_disposition=BLOCK",
        f"/api/v1/orders/{SHA}/events?event_type=RETRY",
        f"/api/v1/orders/{SHA}/events?resulting_state=NOT_SUBMITTED",
        f"/api/v1/orders/{SHA}/events?limit=101",
        "/api/v1/reconciliation-runs?limit=51",
        "/api/v1/reconciliation-runs?batch_sha256=bad",
        "/api/v1/reconciliation-runs?order_sha256=bad",
        "/api/v1/reconciliation-runs?finding_type=ADOPTED",
        f"/api/v1/reconciliation-runs/{SHA}/findings?order_sha256=bad",
        f"/api/v1/reconciliation-runs/{SHA}/findings?limit=101",
    ],
)
def test_invalid_sha_filter_and_page_requests_are_safe(path: str) -> None:
    app = create_app(Settings())
    app.dependency_overrides[get_read_session] = lambda: None
    with TestClient(app, client=("127.0.0.1", 12345)) as client:
        response = client.get(path)
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "INVALID_REQUEST"
    assert response.json()["error"]["request_id"] == response.headers["x-request-id"]
    assert SHA not in response.text


@pytest.mark.parametrize("path,name", [ROUTES[index] for index in (0, 2, 4, 5, 7)])
def test_normalized_filter_or_cursor_failure_is_invalid_request(
    path: str, name: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    def fail(*_args: Any, **_kwargs: Any) -> Any:
        raise ValueError("private-filter-or-cursor")

    monkeypatch.setattr(f"services.api.trading.{name}", fail)
    app = create_app(Settings())
    app.dependency_overrides[get_read_session] = lambda: None
    with TestClient(app, client=("127.0.0.1", 12345)) as client:
        response = client.get(path + "?cursor=bad")
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "INVALID_REQUEST"
    assert "private" not in response.text


@pytest.mark.parametrize("path,name", ROUTES)
@pytest.mark.parametrize(
    "error,status,code",
    [
        (ResearchNotFound("rights-private"), 404, "NOT_FOUND"),
        (ResearchIntegrityError("canonical-private"), 500, "INTEGRITY_FAILURE"),
        (TradingCoreReadLimitError("budget-private"), 500, "TRADING_CORE_READ_LIMIT_EXCEEDED"),
        (
            OperationalError("SELECT private", {}, Exception("dsn-private")),
            503,
            "DATABASE_UNAVAILABLE",
        ),
    ],
)
def test_every_endpoint_safe_not_found_integrity_budget_and_database_errors(
    path: str,
    name: str,
    error: Exception,
    status: int,
    code: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def fail(*_args: Any, **_kwargs: Any) -> Any:
        raise error

    monkeypatch.setattr(f"services.api.trading.{name}", fail)
    app = create_app(Settings())
    app.dependency_overrides[get_read_session] = lambda: None
    with TestClient(app, client=("127.0.0.1", 12345), raise_server_exceptions=False) as client:
        response = client.get(path)
    assert response.status_code == status
    assert response.json()["error"]["code"] == code
    assert response.json()["error"]["request_id"] == response.headers["x-request-id"]
    assert response.headers["cache-control"] == "no-store"
    assert (
        "private" not in response.text
        and "SELECT" not in response.text
        and SHA not in response.text
    )


def test_filters_enums_and_exact_parent_forwarded_without_cosmetic_rewriting(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    observed: dict[str, Any] = {}

    def items(*args: Any, **kwargs: Any) -> TradingBatchItemPage:
        observed["args"] = args
        observed.update(kwargs)
        return TradingBatchItemPage(items=(), next_cursor=None)

    monkeypatch.setattr("services.api.trading.get_trading_batch_items", items)
    app = create_app(Settings())
    app.dependency_overrides[get_read_session] = lambda: None
    with TestClient(app, client=("127.0.0.1", 12345)) as client:
        response = client.get(
            f"/api/v1/trading-batches/{SHA}/items",
            params={
                "market": "KOSPI",
                "short_code": "000001",
                "side": "SELL",
                "risk_disposition": "BLOCKED",
                "limit": 100,
                "cursor": "opaque",
            },
        )
    assert response.status_code == 200
    assert observed["args"][1] == SHA
    assert observed["market"] == "KOSPI" and observed["short_code"] == "000001"
    assert observed["side"].value == "SELL" and observed["risk_disposition"].value == "BLOCKED"
    assert observed["limit"] == 100 and observed["cursor"] == "opaque"


@pytest.mark.integration
def test_postgres_trading_session_read_only_repeatable_read_write_rejection(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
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
    observed: list[str] = []

    def probe(session: Any, **_kwargs: Any) -> TradingBatchHistory:
        assert session.execute(text("SHOW transaction_read_only")).scalar_one() == "on"
        assert session.execute(text("SHOW transaction_isolation")).scalar_one() == "repeatable read"
        with pytest.raises(DBAPIError) as rejected:
            with session.begin_nested():
                session.execute(text("CREATE TABLE public.phase11e_write_probe (id integer)"))
        assert rejected.value.orig.sqlstate == "25006"
        observed.append("WRITE_REJECTED")
        return TradingBatchHistory(items=(), next_cursor=None)

    monkeypatch.setattr("services.api.trading.get_trading_batch_history", probe)
    with TestClient(create_app(Settings()), client=("127.0.0.1", 12345)) as client:
        assert client.get("/api/v1/trading-batches").status_code == 200
    assert observed == ["WRITE_REJECTED"]
