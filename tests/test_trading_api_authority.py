"""GET acceptance through exact immutable Trading and accepted Portfolio authority."""

from __future__ import annotations

from datetime import timedelta
from inspect import signature
from typing import Any

import pytest
from fastapi.testclient import TestClient

from core.config import Settings
from core.market_data.canonical import canonical_sha256
from core.read_models.trading import get_trading_batch_items
from core.trading.contracts import OMSEvent
from core.trading.risk import build_batch
from services.api.main import create_app, get_read_session
from tests.test_market_data_portfolio import T2, _derive, _prices
from tests.trading_read_support import (
    STAMP,
    TradingSession,
    allow_portfolio_sources,
    definition,
    event_chain,
    external,
    sample_batch,
)

START = ("SUBMISSION_STARTED", 0, 0)
ACK = ("ACKNOWLEDGED", 0, 0)
CANCEL = ("CANCEL_REQUESTED", 0, 0)


def _client(session: TradingSession) -> TestClient:
    app = create_app(Settings())
    app.dependency_overrides[get_read_session] = lambda: session
    return TestClient(app, client=("127.0.0.1", 12345), raise_server_exceptions=False)


def _changed_event(event: OMSEvent, **changes: Any) -> OMSEvent:
    fields = event.model_dump(exclude={"event_sha256"})
    fields.update(changes)
    return OMSEvent.model_validate(
        {**fields, "event_sha256": canonical_sha256(fields)}, strict=False
    )


@pytest.mark.parametrize(
    "specs,state",
    [
        ([], "READY"),
        ([START], "SUBMITTING"),
        ([START, ACK], "ACKNOWLEDGED"),
        ([START, ACK, ("FILL_UPDATE", 1, 100)], "PARTIALLY_FILLED"),
        ([START, ACK, ("FILL_UPDATE", 4, 400)], "FILLED"),
        ([START, ACK, CANCEL], "CANCEL_PENDING"),
        ([START, ACK, CANCEL, ("CANCELLED", 0, 0)], "CANCELLED"),
        ([START, ("REJECTED", 0, 0)], "REJECTED"),
        ([START, ("SUBMISSION_UNKNOWN", 0, 0)], "UNKNOWN"),
        ([START, ACK, ACK], "ACKNOWLEDGED"),
        ([START, ACK, ("FILL_UPDATE", 1, 100), ("ACKNOWLEDGED", 1, 100)], "PARTIALLY_FILLED"),
        ([START, ACK, CANCEL, ACK], "CANCEL_PENDING"),
        ([START, ACK, ("FILL_UPDATE", 1, 100), ("FILL_UPDATE", 2, 200)], "PARTIALLY_FILLED"),
        ([START, ACK, CANCEL, ("FILL_UPDATE", 1, 100)], "PARTIALLY_FILLED"),
        ([START, ACK, ("FILL_UPDATE", 1, 100), ("FILL_UPDATE", 4, 400)], "FILLED"),
        ([START, ACK, CANCEL, ("FILL_UPDATE", 4, 400)], "FILLED"),
        ([START, ACK, ("FILL_UPDATE", 1, 100), ("CANCEL_REQUESTED", 1, 100)], "CANCEL_PENDING"),
        (
            [
                START,
                ACK,
                ("FILL_UPDATE", 1, 100),
                ("CANCEL_REQUESTED", 1, 100),
                ("CANCELLED", 1, 100),
            ],
            "CANCELLED",
        ),
    ],
)
def test_complete_replay_all_nine_states_and_legal_ordinary_transitions(
    specs: list[tuple[str, int, int]], state: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    allow_portfolio_sources(monkeypatch)
    portfolio, batch = sample_batch()
    order = batch.oms_orders[0]
    assert order.requested_quantity == 4
    session = TradingSession([portfolio], [batch])
    session.set_events(order, event_chain(order, specs))
    with _client(session) as client:
        detail = client.get(f"/api/v1/orders/{order.order_sha256}")
        page = client.get(f"/api/v1/orders/{order.order_sha256}/events?limit=100")
    assert detail.status_code == 200, detail.text
    assert page.status_code == 200, page.text
    value = detail.json()
    assert value["current_state"] == state
    assert value["event_count"] == str(len(specs))
    assert value["auto_resubmit"] == "FORBIDDEN"
    assert int(value["remaining_quantity"]) == 4 - int(value["cumulative_filled_quantity"])
    assert [event["event_index"] for event in page.json()["items"]] == [
        str(index) for index in range(1, len(specs) + 1)
    ]
    assert all("timestamp" not in event for event in page.json()["items"])


def test_fake_phase10_evidence_is_replayed_and_complete_chain_precedes_pagination(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    allow_portfolio_sources(monkeypatch)
    portfolio, batch = sample_batch()
    order = batch.oms_orders[0]
    session = TradingSession([portfolio], [batch])
    events = event_chain(
        order, [START, ACK, ("FILL_UPDATE", 4, 400)], source_system="KIS_PAPER_FAKE"
    )
    session.set_events(order, events)
    with _client(session) as client:
        detail = client.get(f"/api/v1/orders/{order.order_sha256}")
        first = client.get(f"/api/v1/orders/{order.order_sha256}/events?limit=1")
        assert detail.json()["current_state"] == "FILLED"
        assert first.json()["items"][0]["resulting_state"] == "SUBMITTING"
        assert first.json()["items"][0]["source_system"] == "KIS_PAPER_FAKE"
        assert first.json()["next_cursor"]
        # An invalid final event invalidates even a request for the first page.
        session.events[order.order_sha256][-1]["resulting_state"] = "ACKNOWLEDGED"
        invalid = client.get(f"/api/v1/orders/{order.order_sha256}/events?limit=1")
        assert invalid.status_code == 500
        assert invalid.json()["error"]["code"] == "INTEGRITY_FAILURE"


@pytest.mark.parametrize(
    "kind",
    [
        "illegal-transition",
        "index-gap",
        "duplicate-source",
        "source-system-duplicate",
        "quantity-decrease",
        "notional-decrease",
        "notional-without-fill",
        "overfill",
        "ordinary-unknown-resolution",
    ],
)
def test_impossible_complete_event_chain_fails_closed_at_api(
    kind: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    allow_portfolio_sources(monkeypatch)
    portfolio, batch = sample_batch()
    order = batch.oms_orders[0]
    session = TradingSession([portfolio], [batch])
    events = list(
        event_chain(order, [START, ACK, ("FILL_UPDATE", 1, 100), ("FILL_UPDATE", 2, 200)])
    )
    if kind == "illegal-transition":
        events[1] = _changed_event(events[1], event_type="CANCELLED", resulting_state="CANCELLED")
    elif kind == "index-gap":
        events[1] = _changed_event(events[1], event_index=3)
    elif kind in {"duplicate-source", "source-system-duplicate"}:
        changes: dict[str, Any] = {"source_event_id": events[0].source_event_id}
        if kind == "source-system-duplicate":
            changes["source_system"] = "ANOTHER_SYNTHETIC_SYSTEM"
        events[1] = _changed_event(events[1], **changes)
    elif kind == "quantity-decrease":
        events[-1] = _changed_event(
            events[-1], cumulative_filled_quantity=0, cumulative_fill_notional_krw=0
        )
    elif kind == "notional-decrease":
        events[-1] = _changed_event(events[-1], cumulative_fill_notional_krw=99)
    elif kind == "notional-without-fill":
        events[-1] = _changed_event(events[-1], cumulative_filled_quantity=1)
    elif kind == "overfill":
        events[-1] = _changed_event(
            events[-1],
            cumulative_filled_quantity=5,
            cumulative_fill_notional_krw=500,
            resulting_state="FILLED",
        )
    else:
        events = list(event_chain(order, [START, ("SUBMISSION_UNKNOWN", 0, 0)]))
        events.append(
            _changed_event(
                events[1],
                event_index=3,
                source_event_id="ordinary-ack",
                event_type="ACKNOWLEDGED",
                resulting_state="ACKNOWLEDGED",
            )
        )
    session.set_events(order, tuple(events))
    with _client(session) as client:
        response = client.get(f"/api/v1/orders/{order.order_sha256}/events?limit=1")
    assert response.status_code == 500, response.text
    assert response.json()["error"]["code"] == "INTEGRITY_FAILURE"
    assert order.order_sha256 not in response.text


def test_all_eight_routes_execute_exact_real_read_authority(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    allow_portfolio_sources(monkeypatch)
    portfolio, batch = sample_batch()
    order = batch.oms_orders[0]
    session = TradingSession([portfolio], [batch])
    session.set_events(order, event_chain(order, [START, ACK]))
    run = session.add_run((order,), (external(order),))
    paths = (
        "/api/v1/trading-batches",
        f"/api/v1/trading-batches/{batch.batch_sha256}",
        f"/api/v1/trading-batches/{batch.batch_sha256}/items",
        f"/api/v1/orders/{order.order_sha256}",
        f"/api/v1/orders/{order.order_sha256}/events",
        "/api/v1/reconciliation-runs",
        f"/api/v1/reconciliation-runs/{run.reconciliation_run_sha256}",
        f"/api/v1/reconciliation-runs/{run.reconciliation_run_sha256}/findings",
    )
    with _client(session) as client:
        for path in paths:
            response = client.get(path)
            assert response.status_code == 200, response.text
            assert (
                "canonical_" not in response.text and "policy_version_private" not in response.text
            )
            assert response.headers["cache-control"] == "no-store"
        items = client.get(paths[2]).json()["items"]
        assert len(items) == 2
        assert {item["risk_decision"]["disposition"] for item in items} == {"PASS"}
        assert all(item["order"] is not None for item in items)
        assert client.get(paths[7]).json()["items"][0]["finding_type"] == "MATCHED"
        assert (
            client.get(paths[3]).json()["reconciliation_runs"][0]["reconciliation_run_sha256"]
            == run.reconciliation_run_sha256
        )


def test_real_cursors_bind_parent_collection_limit_filters_and_anchor_rights(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    allow_portfolio_sources(monkeypatch)
    portfolio, batch = sample_batch()
    other = build_batch(snapshot=portfolio, definition=definition(trading_core_version="v2"))
    session = TradingSession([portfolio], [batch, other])
    order, other_order = batch.oms_orders[:2]
    session.set_events(order, event_chain(order, [START, ACK, ("FILL_UPDATE", 1, 100)]))
    session.set_events(other_order, event_chain(other_order, [START, ACK]))
    batch_path = f"/api/v1/trading-batches/{batch.batch_sha256}/items"
    order_path = f"/api/v1/orders/{order.order_sha256}/events"
    with _client(session) as client:
        batch_page = client.get(batch_path, params={"limit": 1}).json()
        event_page = client.get(order_path, params={"limit": 1}).json()
        history_page = client.get("/api/v1/trading-batches", params={"limit": 1}).json()
        batch_cursor, event_cursor, history_cursor = (
            batch_page["next_cursor"],
            event_page["next_cursor"],
            history_page["next_cursor"],
        )
        assert batch_cursor and event_cursor and history_cursor
        second = client.get(batch_path, params={"limit": 1, "cursor": batch_cursor})
        assert second.status_code == 200
        assert (
            second.json()["items"][0]["intent"]["intent_sha256"]
            != batch_page["items"][0]["intent"]["intent_sha256"]
        )
        valid_history = client.get(
            "/api/v1/trading-batches", params={"limit": 1, "cursor": history_cursor}
        )
        assert (
            valid_history.status_code == 200
            and valid_history.json()["items"][0]["batch_sha256"] == batch.batch_sha256
        )
        rejected = (
            (batch_path, {"limit": 2, "cursor": batch_cursor}),
            (batch_path, {"limit": 1, "cursor": batch_cursor, "side": "BUY"}),
            (
                f"/api/v1/trading-batches/{other.batch_sha256}/items",
                {"limit": 1, "cursor": batch_cursor},
            ),
            (order_path, {"limit": 1, "cursor": batch_cursor}),
            (
                f"/api/v1/orders/{other_order.order_sha256}/events",
                {"limit": 1, "cursor": event_cursor},
            ),
            (order_path, {"limit": 1, "cursor": event_cursor, "event_type": "ACKNOWLEDGED"}),
            ("/api/v1/reconciliation-runs", {"limit": 1, "cursor": history_cursor}),
            ("/api/v1/trading-batches", {"limit": 2, "cursor": history_cursor}),
        )
        for path, params in rejected:
            response = client.get(path, params=params)
            assert response.status_code == 422, response.text
            assert response.json()["error"]["code"] == "INVALID_REQUEST"
        monkeypatch.setattr(
            "core.read_models.portfolio_authority.datasets_displayable", lambda *_a, **_k: False
        )
        revoked = client.get(
            "/api/v1/trading-batches", params={"limit": 1, "cursor": history_cursor}
        )
        assert revoked.status_code == 404
        assert batch.batch_sha256 not in revoked.text and other.batch_sha256 not in revoked.text


def test_reconciliation_cursor_and_filters_use_historical_membership(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    allow_portfolio_sources(monkeypatch)
    portfolio, batch = sample_batch()
    session = TradingSession([portfolio], [batch])
    orders = batch.oms_orders
    run = session.add_run(orders, ())
    other_run = session.add_run(
        (orders[0],), (external(orders[0]),), created_at=STAMP + timedelta(minutes=1)
    )
    path = f"/api/v1/reconciliation-runs/{run.reconciliation_run_sha256}/findings"
    with _client(session) as client:
        first = client.get(path, params={"limit": 1})
        cursor = first.json()["next_cursor"]
        assert cursor
        second = client.get(path, params={"limit": 1, "cursor": cursor})
        assert second.json()["items"][0]["finding_index"] == "2"
        for suffix, params in (
            (path, {"limit": 2, "cursor": cursor}),
            (path, {"limit": 1, "cursor": cursor, "finding_type": "EXTERNAL_MISSING"}),
            (
                f"/api/v1/reconciliation-runs/{other_run.reconciliation_run_sha256}/findings",
                {"limit": 1, "cursor": cursor},
            ),
        ):
            assert client.get(suffix, params=params).status_code == 422
        filtered = client.get(
            "/api/v1/reconciliation-runs",
            params={
                "batch_sha256": batch.batch_sha256,
                "order_sha256": orders[1].order_sha256,
                "finding_type": "EXTERNAL_MISSING",
            },
        )
        assert filtered.status_code == 200, filtered.text
        assert [item["reconciliation_run_sha256"] for item in filtered.json()["items"]] == [
            run.reconciliation_run_sha256
        ]


def test_batch_items_has_exact_filter_contract_without_oms_state_filter() -> None:
    assert set(signature(get_trading_batch_items).parameters) == {
        "session",
        "sha",
        "limit",
        "cursor",
        "market",
        "short_code",
        "side",
        "risk_disposition",
    }


def test_risk_blocked_batch_preserves_mixed_per_intent_pass_and_blocked(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    allow_portfolio_sources(monkeypatch)
    members = (("000001", 1, "sector A"), ("000002", 2, "sector B"))
    portfolio = _derive(members, prices=_prices(members, close_by_code={"000002": 200}))
    batch = build_batch(snapshot=portfolio, definition=definition(max_order_quantity=3))
    session = TradingSession([portfolio], [batch])
    with _client(session) as client:
        detail = client.get(f"/api/v1/trading-batches/{batch.batch_sha256}")
        page = client.get(f"/api/v1/trading-batches/{batch.batch_sha256}/items")
    assert detail.status_code == 200, detail.text
    assert detail.json()["status"] == "RISK_BLOCKED"
    assert detail.json()["oms_order_count"] == "0"
    assert detail.json()["passed_risk_count"] == "1"
    assert detail.json()["blocked_risk_count"] == "1"
    items = page.json()["items"]
    assert [item["risk_decision"]["disposition"] for item in items] == ["BLOCKED", "PASS"]
    assert items[0]["risk_decision"]["reason_codes"] == ["QUANTITY_LIMIT"]
    assert items[1]["risk_decision"]["reason_codes"] == []
    assert all(item["order"] is None for item in items)


def test_no_action_batch_is_valid_with_zero_children(monkeypatch: pytest.MonkeyPatch) -> None:
    allow_portfolio_sources(monkeypatch)
    members = (("000001", 1, "sector A"), ("000002", 2, "sector B"))
    previous = _derive(members)
    portfolio = _derive(
        members,
        as_of=T2,
        prices=_prices(members, as_of=T2),
        previous=previous,
        previous_sha=previous.portfolio_snapshot_sha256,
    )
    batch = build_batch(snapshot=portfolio, definition=definition())
    session = TradingSession([previous, portfolio], [batch])
    with _client(session) as client:
        detail = client.get(f"/api/v1/trading-batches/{batch.batch_sha256}")
        page = client.get(f"/api/v1/trading-batches/{batch.batch_sha256}/items")
    assert detail.status_code == 200, detail.text
    assert detail.json()["status"] == "NO_ACTION"
    assert (
        detail.json()["intent_count"]
        == detail.json()["risk_decision_count"]
        == detail.json()["oms_order_count"]
        == "0"
    )
    assert page.json()["items"] == []


def test_exact_missing_and_revoked_records_are_protected_with_no_sha_leak(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    allow_portfolio_sources(monkeypatch)
    portfolio, batch = sample_batch()
    order = batch.oms_orders[0]
    session = TradingSession([portfolio], [batch])
    run = session.add_run((order,), ())
    paths = (
        f"/api/v1/trading-batches/{batch.batch_sha256}",
        f"/api/v1/trading-batches/{batch.batch_sha256}/items",
        f"/api/v1/orders/{order.order_sha256}",
        f"/api/v1/orders/{order.order_sha256}/events",
        f"/api/v1/reconciliation-runs/{run.reconciliation_run_sha256}",
        f"/api/v1/reconciliation-runs/{run.reconciliation_run_sha256}/findings",
    )
    with _client(session) as client:
        for path in paths:
            missing = client.get(
                path.replace(batch.batch_sha256, "0" * 64)
                .replace(order.order_sha256, "0" * 64)
                .replace(run.reconciliation_run_sha256, "0" * 64)
            )
            assert missing.status_code == 404
            assert missing.json()["error"]["code"] == "NOT_FOUND"
        monkeypatch.setattr(
            "core.read_models.portfolio_authority.datasets_displayable", lambda *_a, **_k: False
        )
        for path in paths:
            revoked = client.get(path)
            assert revoked.status_code == 404
            assert revoked.json()["error"]["code"] == "NOT_FOUND"
            assert batch.batch_sha256 not in revoked.text and order.order_sha256 not in revoked.text
        for path in ("/api/v1/trading-batches", "/api/v1/reconciliation-runs"):
            history = client.get(path)
            assert history.status_code == 200
            assert history.json() == {"items": [], "next_cursor": None}


def test_history_same_timestamp_sha_tie_break_and_timezone_normalized_cursor(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    allow_portfolio_sources(monkeypatch)
    portfolio, batch = sample_batch()
    other = build_batch(snapshot=portfolio, definition=definition(trading_core_version="v2"))
    session = TradingSession([portfolio], [batch, other])
    session.batches[other.batch_sha256]["created_at"] = STAMP
    ordered = sorted((batch.batch_sha256, other.batch_sha256))
    with _client(session) as client:
        first = client.get(
            "/api/v1/trading-batches",
            params={"limit": 1, "created_from": "2026-10-03T09:00:00+09:00"},
        )
        assert first.status_code == 200, first.text
        assert first.json()["items"][0]["batch_sha256"] == ordered[0]
        second = client.get(
            "/api/v1/trading-batches",
            params={
                "limit": 1,
                "created_from": "2026-10-03T00:00:00Z",
                "cursor": first.json()["next_cursor"],
            },
        )
        assert second.status_code == 200, second.text
        assert second.json()["items"][0]["batch_sha256"] == ordered[1]
        assert second.json()["next_cursor"] is None


@pytest.mark.parametrize("kind", ["batch", "reconciliation"])
def test_bounded_history_without_safe_continuation_fails_closed(
    kind: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    allow_portfolio_sources(monkeypatch)
    portfolio, batch = sample_batch()
    other = build_batch(snapshot=portfolio, definition=definition(trading_core_version="v2"))
    session = TradingSession([portfolio], [batch, other])
    session.add_run((batch.oms_orders[0],), ())
    session.add_run((other.oms_orders[0],), (), created_at=STAMP + timedelta(minutes=1))
    monkeypatch.setattr("core.read_models.trading.HISTORY_CANDIDATE_SCAN_LIMIT", 1)
    path = "/api/v1/trading-batches" if kind == "batch" else "/api/v1/reconciliation-runs"
    with _client(session) as client:
        response = client.get(path, params={"limit": 1})
    assert response.status_code == 500, response.text
    assert response.json()["error"]["code"] == "TRADING_CORE_READ_LIMIT_EXCEEDED"
    assert "next_cursor" not in response.json()
