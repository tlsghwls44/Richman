"""Read acceptance proves immutable authority before DTO or pagination exposure."""

from __future__ import annotations

from datetime import timedelta
from typing import Any

import pytest

from core.market_data.canonical import (
    canonical_json_bytes,
    canonical_sha256,
    decode_canonical_json_bytes,
)
from core.read_models import portfolio_authority
from core.read_models import trading as reads
from core.read_models import trading_authority as authority
from core.read_models.portfolio_contracts import PortfolioReadLimitError
from core.read_models.research_common import ResearchIntegrityError, ResearchNotFound
from core.read_models.trading_contracts import TradingCoreReadLimitError
from core.trading.contracts import (
    OMSEvent,
    OMSOrder,
    OMSState,
    ReconciliationFinding,
    ReconciliationFindingType,
    ReconciliationRun,
    RiskDecision,
    RiskDecisionCode,
    RiskDisposition,
    TradingBatch,
    TradingIntent,
)
from core.trading.risk import build_batch
from core.trading.service import _batch_rows, _event_values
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


@pytest.fixture
def stored(monkeypatch: pytest.MonkeyPatch) -> tuple[Any, Any, TradingSession]:
    allow_portfolio_sources(monkeypatch)
    portfolio, batch = sample_batch()
    return portfolio, batch, TradingSession([portfolio], [batch])


def _replace_canonical(session: TradingSession, batch: TradingBatch) -> None:
    session.batches[batch.batch_sha256]["canonical_batch"] = canonical_json_bytes(batch)
    (
        session.intents[batch.batch_sha256],
        session.decisions[batch.batch_sha256],
        (session.orders[batch.batch_sha256]),
    ) = _batch_rows(batch)


def _rehash(value: Any, field: str, **updates: Any) -> Any:
    data = value.model_dump(mode="python", exclude={field})
    data.update(updates)
    return type(value).model_validate({**data, field: canonical_sha256(data)}, strict=False)


def _persist_rehashed_run(
    session: TradingSession, original: ReconciliationRun, *, data: Any = None, findings: Any = None
) -> ReconciliationRun:
    """Corrupt semantic inputs while keeping byte/SHA/materialized pins consistent."""
    from core.trading.service import _reconciliation_finding_values

    row = dict(session.runs[original.reconciliation_run_sha256])
    if data is None:
        data = decode_canonical_json_bytes(row["canonical_input"])
    new = _rehash(
        original,
        "reconciliation_run_sha256",
        reconciliation_input_sha256=canonical_sha256(data),
        findings=original.findings if findings is None else findings,
    )
    sha = new.reconciliation_run_sha256
    row.update(
        reconciliation_run_sha256=sha,
        reconciliation_input_sha256=new.reconciliation_input_sha256,
        canonical_input=canonical_json_bytes(data),
        canonical_run=canonical_json_bytes(new),
        finding_count=len(new.findings),
    )
    session.runs.pop(original.reconciliation_run_sha256)
    session.findings.pop(original.reconciliation_run_sha256)
    session.runs[sha] = row
    session.findings[sha] = [
        _reconciliation_finding_values(finding, run_sha256=sha, finding_index=index)
        for index, finding in enumerate(new.findings, start=1)
    ]
    return new


def test_canonical_batch_roundtrip_and_complete_parent_verifier(stored: Any) -> None:
    portfolio, batch, session = stored
    result = authority.verify_batch(session, batch.batch_sha256)
    assert result.batch == batch
    assert result.portfolio.snapshot == portfolio
    assert (
        authority.decode_model(canonical_json_bytes(batch), TradingBatch, maximum=8 * 1024 * 1024)
        == batch
    )
    assert session.portfolio_session.statements
    assert (
        reads.get_trading_batch_detail(session, batch.batch_sha256).batch_reference_notional_krw
        == "800"
    )


@pytest.mark.parametrize(
    "which,field",
    [
        ("batch", "batch_sha256"),
        ("intent", "intent_sha256"),
        ("decision", "decision_sha256"),
        ("order", "order_sha256"),
    ],
)
def test_every_semantic_sha_is_verified(stored: Any, which: str, field: str) -> None:
    _, batch, session = stored
    models = {
        "batch": batch,
        "intent": batch.intents[0],
        "decision": batch.risk_decisions[0],
        "order": batch.oms_orders[0],
    }
    model = models[which]
    payload = model.model_dump(mode="python")
    payload[field] = "0" * 64
    with pytest.raises(ResearchIntegrityError):
        authority.decode_model(canonical_json_bytes(payload), type(model), maximum=8 * 1024 * 1024)
    if which == "batch":
        session.batches[batch.batch_sha256]["canonical_batch"] = canonical_json_bytes(payload)
        with pytest.raises(ResearchIntegrityError):
            reads.get_trading_batch_detail(session, batch.batch_sha256)


def test_batch_sha_excludes_orders_but_exact_order_relation_is_verified(stored: Any) -> None:
    _, batch, session = stored
    order = batch.oms_orders[0]
    wrong = _rehash(
        order,
        "order_sha256",
        requested_quantity=order.requested_quantity + 1,
        reference_notional_krw=(order.requested_quantity + 1) * order.reference_close_krw,
    )
    forged = TradingBatch.model_validate(
        {**batch.model_dump(mode="python"), "oms_orders": (wrong, *batch.oms_orders[1:])},
        strict=False,
    )
    assert forged.batch_sha256 == batch.batch_sha256
    _replace_canonical(session, forged)
    with pytest.raises(ResearchIntegrityError, match="approved Batch Intent"):
        authority.verify_batch(session, batch.batch_sha256)


@pytest.mark.parametrize(
    "collection,field,value",
    [
        ("batches", "portfolio_snapshot_sha256", "0" * 64),
        ("batches", "definition_sha256", "0" * 64),
        ("batches", "status", "NO_ACTION"),
        ("batches", "result_grade", "LIVE"),
        ("batches", "intent_count", 3),
        ("batches", "risk_decision_count", 3),
        ("batches", "oms_order_count", 3),
        ("intents", "portfolio_delta_sha256", "0" * 64),
        ("intents", "current_quantity", "1"),
        ("intents", "target_quantity", "5"),
        ("intents", "quantity_delta", "5"),
        ("intents", "side", "SELL"),
        ("intents", "quantity", "5"),
        ("intents", "reference_close_krw", "101"),
        ("intents", "reference_notional_krw", "401"),
        ("intents", "market", "KOSDAQ"),
        ("intents", "short_code", "999999"),
        ("decisions", "disposition", "BLOCKED"),
        ("decisions", "reason_codes", b'["QUANTITY_LIMIT"]'),
        ("decisions", "risk_policy_version", "OTHER"),
        ("decisions", "checked_reference_notional_krw", "401"),
        ("decisions", "batch_reference_notional_krw", "801"),
        ("decisions", "batch_intent_count", 3),
        ("orders", "requested_quantity", "5"),
        ("orders", "intent_sha256", "0" * 64),
        ("orders", "portfolio_snapshot_sha256", "0" * 64),
        ("orders", "side", "SELL"),
        ("orders", "reference_close_krw", "101"),
        ("orders", "reference_notional_krw", "401"),
    ],
)
def test_materialized_columns_cannot_override_canonical(
    stored: Any, collection: str, field: str, value: Any
) -> None:
    _, batch, session = stored
    values = getattr(session, collection)[batch.batch_sha256]
    row = values if isinstance(values, dict) else values[0]
    row[field] = value
    with pytest.raises((ResearchIntegrityError, ResearchNotFound)):
        reads.get_trading_batch_items(session, batch.batch_sha256, limit=1)


@pytest.mark.parametrize("collection", ["intents", "decisions", "orders"])
@pytest.mark.parametrize("mode", ["missing", "additional", "corrupt"])
def test_complete_child_coverage_precedes_page(stored: Any, collection: str, mode: str) -> None:
    _, batch, session = stored
    rows = getattr(session, collection)[batch.batch_sha256]
    if mode == "missing":
        rows.pop()
    elif mode == "additional":
        rows.append(dict(rows[0]))
    else:
        blob = {
            "intents": "canonical_intent",
            "decisions": "canonical_decision",
            "orders": "canonical_order",
        }[collection]
        rows[-1][blob] = b"{}"
    with pytest.raises(ResearchIntegrityError):
        reads.get_trading_batch_items(session, batch.batch_sha256, limit=1)


def test_cross_batch_repeated_intent_and_risk_sha_are_scoped(stored: Any) -> None:
    portfolio, batch, session = stored
    second = build_batch(snapshot=portfolio, definition=definition(trading_core_version="v2"))
    assert second.intents == batch.intents and second.risk_decisions == batch.risk_decisions
    assert second.batch_sha256 != batch.batch_sha256
    session.add_batch(second, created_at=STAMP + timedelta(minutes=1))
    budget = authority.TradingReadBudget()
    assert authority.verify_batch(session, batch.batch_sha256, budget).batch == batch
    assert authority.verify_batch(session, second.batch_sha256, budget).batch == second
    # Corrupt the second Batch copy only. Verification must not borrow cached
    # valid child identities from the first Batch.
    session.decisions[second.batch_sha256][0]["checked_reference_notional_krw"] = "401"
    with pytest.raises(ResearchIntegrityError):
        authority.verify_batch(session, second.batch_sha256, authority.TradingReadBudget())


@pytest.mark.parametrize(
    "cap,value,reason",
    [
        ("max_order_quantity", 4, None),
        ("max_order_quantity", 3, "QUANTITY_LIMIT"),
        ("max_order_reference_notional_krw", 400, None),
        ("max_order_reference_notional_krw", 399, "ORDER_NOTIONAL_LIMIT"),
        ("max_batch_reference_notional_krw", 800, None),
        ("max_batch_reference_notional_krw", 799, "BATCH_NOTIONAL_LIMIT"),
        ("max_intent_count", 2, None),
        ("max_intent_count", 1, "INTENT_COUNT_LIMIT"),
    ],
)
def test_exact_risk_boundaries(stored: Any, cap: str, value: int, reason: str | None) -> None:
    portfolio, _, session = stored
    batch = build_batch(snapshot=portfolio, definition=definition(**{cap: value}))
    session.add_batch(batch)
    dto = reads.get_trading_batch_items(session, batch.batch_sha256)
    assert all(
        (reason in row.risk_decision.reason_codes)
        if reason
        else row.risk_decision.disposition == "PASS"
        for row in dto.items
    )
    if reason:
        assert batch.status == "RISK_BLOCKED" and not batch.oms_orders


def _forge_batch(
    batch: TradingBatch, *, intents: Any = None, decisions: Any = None, status: Any = None
) -> TradingBatch:
    intents = batch.intents if intents is None else intents
    decisions = batch.risk_decisions if decisions is None else decisions
    identity = batch.model_dump(mode="python", exclude={"batch_sha256", "oms_orders"})
    identity.update(
        intents=intents, risk_decisions=decisions, status=batch.status if status is None else status
    )
    sha = canonical_sha256(identity)
    orders = tuple(
        _rehash(order, "order_sha256", batch_sha256=sha, intent_sha256=intent.intent_sha256)
        for order, intent in zip(batch.oms_orders, intents, strict=False)
    )
    if identity["status"] != "READY":
        orders = ()
    return TradingBatch.model_validate(
        {**identity, "batch_sha256": sha, "oms_orders": orders}, strict=False
    )


@pytest.mark.parametrize(
    "field,value",
    [
        ("portfolio_delta_sha256", "f" * 64),
        ("portfolio_snapshot_sha256", "f" * 64),
        ("short_code", "999999"),
    ],
)
def test_rehashed_intent_cannot_reinterpret_verified_portfolio(
    stored: Any, field: str, value: str
) -> None:
    _, batch, session = stored
    intent = _rehash(batch.intents[0], "intent_sha256", **{field: value})
    decision = _rehash(
        batch.risk_decisions[0], "decision_sha256", intent_sha256=intent.intent_sha256
    )
    changed = _forge_batch(
        batch, intents=(intent, *batch.intents[1:]), decisions=(decision, *batch.risk_decisions[1:])
    )
    session.add_batch(changed)
    with pytest.raises(ResearchIntegrityError, match="Portfolio delta"):
        reads.get_trading_batch_detail(session, changed.batch_sha256)


def test_rehashed_risk_cannot_turn_rights_or_authority_into_reason(stored: Any) -> None:
    _, batch, session = stored
    decision = _rehash(
        batch.risk_decisions[0],
        "decision_sha256",
        disposition=RiskDisposition.BLOCKED,
        reason_codes=(RiskDecisionCode.PORTFOLIO_AUTHORITY_INVALID,),
    )
    changed = _forge_batch(
        batch, decisions=(decision, *batch.risk_decisions[1:]), status="RISK_BLOCKED"
    )
    session.add_batch(changed)
    with pytest.raises(ResearchIntegrityError, match="Risk predicates"):
        reads.get_trading_batch_detail(session, changed.batch_sha256)


def test_no_action_cannot_hide_real_nonzero_portfolio_deltas(stored: Any) -> None:
    _, batch, session = stored
    changed = _forge_batch(batch, intents=(), decisions=(), status="NO_ACTION")
    session.add_batch(changed)
    with pytest.raises(ResearchIntegrityError):
        reads.get_trading_batch_detail(session, changed.batch_sha256)


def test_risk_blocked_keeps_actual_mixed_decisions(stored: Any) -> None:
    portfolio, _, session = stored
    # Different reference closes/quantities yield independent quantity checks.
    members = (("000001", 1, "sector A"), ("000002", 2, "sector B"))
    prices = _prices(members, close_by_code={"000002": 200})
    portfolio = _derive(members, prices=prices)
    batch = build_batch(snapshot=portfolio, definition=definition(max_order_quantity=3))
    session = TradingSession([portfolio], [batch])
    assert batch.status == "RISK_BLOCKED"
    items = reads.get_trading_batch_items(session, batch.batch_sha256).items
    assert {row.risk_decision.disposition for row in items} == {"PASS", "BLOCKED"}
    assert all(row.order is None for row in items)


def test_valid_no_action_batch_has_no_children(stored: Any) -> None:
    initial, _, _ = stored
    members = (("000001", 1, "sector A"), ("000002", 2, "sector B"))
    later = _derive(
        members,
        as_of=T2,
        prices=_prices(members, as_of=T2),
        previous=initial,
        previous_sha=initial.portfolio_snapshot_sha256,
    )
    batch = build_batch(snapshot=later, definition=definition())
    assert batch.status == "NO_ACTION"
    session = TradingSession([initial, later], [batch])
    assert reads.get_trading_batch_items(session, batch.batch_sha256).items == ()


@pytest.mark.parametrize("policy", ["revoked", "expired", "unknown", "unsupported"])
def test_current_rights_denial_is_protected_404(
    stored: Any, monkeypatch: pytest.MonkeyPatch, policy: str
) -> None:
    _, batch, session = stored
    monkeypatch.setattr(portfolio_authority, "datasets_displayable", lambda *_a, **_kw: False)
    with pytest.raises(ResearchNotFound):
        reads.get_trading_batch_detail(session, batch.batch_sha256)
    assert policy not in str(ResearchNotFound())


def test_portfolio_limit_translated_and_budget_never_reset(
    stored: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    _, batch, session = stored
    seen: list[Any] = []
    original = authority.verify_portfolio

    def portfolio_read(s: Any, sha: str, budget: Any) -> Any:
        seen.append(budget)
        return original(s, sha, budget)

    monkeypatch.setattr(authority, "verify_portfolio", portfolio_read)
    budget = authority.TradingReadBudget(bytes_reserved=128 * 1024 * 1024 - 1)
    with pytest.raises(TradingCoreReadLimitError):
        authority.verify_batch(session, batch.batch_sha256, budget)
    assert seen == [budget]
    monkeypatch.setattr(
        authority, "verify_portfolio", lambda *_a: (_ for _ in ()).throw(PortfolioReadLimitError())
    )
    with pytest.raises(TradingCoreReadLimitError):
        authority.verify_batch(session, batch.batch_sha256)


@pytest.mark.parametrize(
    "model_type,collection,maximum",
    [
        (TradingBatch, "intents", 2000),
        (TradingBatch, "risk_decisions", 2000),
        (TradingBatch, "oms_orders", 2000),
        (ReconciliationRun, "findings", 1024),
    ],
)
def test_embedded_child_counts_bound_before_model_construction(
    model_type: Any, collection: str, maximum: int
) -> None:
    with pytest.raises(TradingCoreReadLimitError):
        authority.decode_model(
            canonical_json_bytes({collection: [None] * (maximum + 1)}),
            model_type,
            maximum=8 * 1024 * 1024,
        )


def test_embedded_child_scalar_bytes_bound_before_construction() -> None:
    with pytest.raises(TradingCoreReadLimitError):
        authority.decode_model(
            canonical_json_bytes({"intents": [{"x": "x" * (256 * 1024)}]}),
            TradingBatch,
            maximum=8 * 1024 * 1024,
        )


@pytest.mark.parametrize("payload", [b"not-json", b"{}\n", b'{"a":1,"a":2}', b'{"x":1.1}'])
def test_canonical_decoder_fails_closed(payload: bytes) -> None:
    with pytest.raises(ResearchIntegrityError):
        authority.decode_value(payload)


def test_canonical_depth_nodes_and_byte_limits(monkeypatch: pytest.MonkeyPatch) -> None:
    with pytest.raises(TradingCoreReadLimitError):
        authority.decode_value(b"[" * 65 + b"0" + b"]" * 65)
    monkeypatch.setattr(authority, "MAX_CANONICAL_DECODE_NODES", 5)
    with pytest.raises(TradingCoreReadLimitError):
        authority.decode_value(b"[0,0,0,0,0,0]")
    with pytest.raises(TradingCoreReadLimitError):
        authority.decode_value(b'"' + b"x" * 20 + b'"', maximum=10)


def test_complete_event_integrity_before_page(stored: Any) -> None:
    _, batch, session = stored
    order = batch.oms_orders[0]
    session.set_events(
        order, event_chain(order, [("SUBMISSION_STARTED", 0, 0), ("ACKNOWLEDGED", 0, 0)])
    )
    session.events[order.order_sha256][-1]["canonical_event"] = b"{}"
    with pytest.raises(ResearchIntegrityError):
        reads.get_order_events(session, order.order_sha256, limit=1)


@pytest.mark.parametrize(
    "field,value",
    [
        ("event_index", 3),
        ("source_system", "WRONG"),
        ("source_event_id", "wrong"),
        ("external_order_id", "wrong"),
        ("resulting_state", "UNKNOWN"),
        ("cumulative_filled_quantity", "1"),
        ("cumulative_fill_notional_krw", "100"),
        ("event_sha256", "0" * 64),
        ("reason_code", "wrong"),
    ],
)
def test_materialized_event_columns(stored: Any, field: str, value: Any) -> None:
    _, batch, session = stored
    order = batch.oms_orders[0]
    session.set_events(order, event_chain(order, [("SUBMISSION_STARTED", 0, 0)]))
    session.events[order.order_sha256][0][field] = value
    with pytest.raises(ResearchIntegrityError):
        reads.get_order_detail(session, order.order_sha256)


def test_phase10_fake_events_are_replayed(stored: Any) -> None:
    _, batch, session = stored
    order = batch.oms_orders[0]
    events = event_chain(
        order,
        [("SUBMISSION_STARTED", 0, 0), ("ACKNOWLEDGED", 0, 0), ("FILL_UPDATE", 2, 190)],
        source_system="KIS_PAPER_FAKE",
    )
    session.set_events(order, events)
    dto = reads.get_order_detail(session, order.order_sha256)
    assert dto.current_state == "PARTIALLY_FILLED" and dto.remaining_quantity == "2"
    assert {e.source_system for e in reads.get_order_events(session, order.order_sha256).items} == {
        "KIS_PAPER_FAKE"
    }


@pytest.fixture
def unknown(stored: Any) -> tuple[Any, Any, Any]:
    _, batch, session = stored
    order = batch.oms_orders[0]
    session.set_events(
        order, event_chain(order, [("SUBMISSION_STARTED", 0, 0), ("SUBMISSION_UNKNOWN", 0, 0)])
    )
    return order, batch, session


def test_unknown_unresolved_historical_comparison(unknown: Any) -> None:
    order, _, session = unknown
    run = session.add_run((order,), ())
    dto = reads.get_reconciliation_findings(session, run.reconciliation_run_sha256).items[0]
    assert dto.finding_type == "UNKNOWN_UNRESOLVED" and dto.historical_local_state == "UNKNOWN"
    assert reads.get_order_detail(session, order.order_sha256).current_state == "UNKNOWN"


@pytest.mark.parametrize(
    "state,filled,notional",
    [
        (OMSState.ACKNOWLEDGED, 0, 0),
        (OMSState.CANCEL_PENDING, 0, 0),
        (OMSState.CANCELLED, 0, 0),
        (OMSState.REJECTED, 0, 0),
        (OMSState.PARTIALLY_FILLED, 2, 200),
        (OMSState.CANCEL_PENDING, 2, 200),
        (OMSState.CANCELLED, 2, 200),
        (OMSState.FILLED, 4, 400),
    ],
)
def test_exact_unknown_resolution_and_crosslink(
    unknown: Any, state: OMSState, filled: int, notional: int
) -> None:
    order, _, session = unknown
    run = session.add_run((order,), (external(order, state, filled=filled, notional=notional),))
    detail = reads.get_order_detail(session, order.order_sha256)
    assert detail.current_state == state and detail.cumulative_filled_quantity == str(filled)
    findings = reads.get_reconciliation_findings(session, run.reconciliation_run_sha256).items
    assert findings[0].finding_type == "UNKNOWN_RESOLVED"
    assert findings[0].historical_local_state == "UNKNOWN"
    assert findings[0].historical_event_count == "2"
    assert (
        findings[0].resolution_event_sha256
        == session.events[order.order_sha256][-1]["event_sha256"]
    )


@pytest.mark.parametrize("state", [OMSState.READY, OMSState.SUBMITTING, OMSState.UNKNOWN])
def test_unknown_unsupported_external_targets_remain_unresolved(
    unknown: Any, state: OMSState
) -> None:
    order, _, session = unknown
    run = session.add_run((order,), (external(order, state),))
    assert not run.resolved_unknown_order_sha256s
    assert reads.get_order_detail(session, order.order_sha256).current_state == "UNKNOWN"


@pytest.mark.parametrize("mutation", ["missing", "source", "source_id", "external", "state"])
def test_resolution_crosslink_detects_missing_or_changed_event(unknown: Any, mutation: str) -> None:
    order, _, session = unknown
    run = session.add_run((order,), (external(order),))
    rows = session.events[order.order_sha256]
    if mutation == "missing":
        rows.pop()
    else:
        event = OMSEvent.model_validate_json(rows[-1]["canonical_event"])
        updates = {
            "source": {"source_system": "SYNTHETIC"},
            "source_id": {"source_event_id": "resolve:" + "f" * 64},
            "external": {"external_order_id": "DEMO-EXT-WRONG"},
            "state": {"resulting_state": OMSState.CANCELLED},
        }[mutation]
        rows[-1] = _event_values(_rehash(event, "event_sha256", **updates))
    with pytest.raises(ResearchIntegrityError):
        reads.get_reconciliation_detail(session, run.reconciliation_run_sha256)


def test_later_events_do_not_rewrite_historical_finding(stored: Any) -> None:
    _, batch, session = stored
    order = batch.oms_orders[0]
    session.set_events(
        order, event_chain(order, [("SUBMISSION_STARTED", 0, 0), ("ACKNOWLEDGED", 0, 0)])
    )
    run = session.add_run((order,), (external(order),))
    session.set_events(
        order,
        event_chain(
            order, [("SUBMISSION_STARTED", 0, 0), ("ACKNOWLEDGED", 0, 0), ("FILL_UPDATE", 2, 190)]
        ),
    )
    item = reads.get_reconciliation_findings(session, run.reconciliation_run_sha256).items[0]
    assert item.finding_type == "MATCHED" and item.historical_local_state == "ACKNOWLEDGED"
    assert item.local_filled_quantity == "0" and item.historical_event_count == "2"
    assert reads.get_order_detail(session, order.order_sha256).current_state == "PARTIALLY_FILLED"


@pytest.mark.parametrize("mutation", ["event_hash", "state", "filled", "notional"])
def test_rehashed_historical_semantics_fail_replay_validation(stored: Any, mutation: str) -> None:
    _, batch, session = stored
    order = batch.oms_orders[0]
    session.set_events(
        order, event_chain(order, [("SUBMISSION_STARTED", 0, 0), ("ACKNOWLEDGED", 0, 0)])
    )
    run = session.add_run((order,), (external(order),))
    data = decode_canonical_json_bytes(
        session.runs[run.reconciliation_run_sha256]["canonical_input"]
    )
    local = data["local_order_states"][0]
    if mutation == "event_hash":
        local[4][0] = "f" * 64
    else:
        local[{"state": 1, "filled": 2, "notional": 3}[mutation]] = (
            "UNKNOWN" if mutation == "state" else 1
        )
    changed = _persist_rehashed_run(session, run, data=data)
    with pytest.raises(ResearchIntegrityError, match="Historical"):
        reads.get_reconciliation_detail(session, changed.reconciliation_run_sha256)


def test_rehashed_wrong_finding_type_cannot_pass_identity_checks(stored: Any) -> None:
    _, batch, session = stored
    order = batch.oms_orders[0]
    run = session.add_run((order,), ())
    changed = _persist_rehashed_run(
        session,
        run,
        findings=(
            ReconciliationFinding(
                finding_type=ReconciliationFindingType.MATCHED, order_sha256=order.order_sha256
            ),
        ),
    )
    with pytest.raises(ResearchIntegrityError, match="classification"):
        reads.get_reconciliation_detail(session, changed.reconciliation_run_sha256)


def test_historical_run_rejects_later_resolution_without_persisted_run(unknown: Any) -> None:
    order, _, session = unknown
    historical = session.add_run((order,), ())
    resolution = session.add_run((order,), (external(order),))
    session.runs.pop(resolution.reconciliation_run_sha256)
    with pytest.raises(ResearchIntegrityError, match="cross-link missing"):
        reads.get_reconciliation_detail(session, historical.reconciliation_run_sha256)


def test_resolution_rights_denial_remains_protected_404(
    unknown: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    order, _, session = unknown
    run = session.add_run((order,), (external(order),))
    original = authority.verify_run

    def restricted(s: Any, sha: str, budget: Any = None) -> Any:
        if sha == run.reconciliation_run_sha256:
            raise ResearchNotFound
        return original(s, sha, budget)

    monkeypatch.setattr(authority, "verify_run", restricted)
    with pytest.raises(ResearchNotFound):
        reads.get_order_detail(session, order.order_sha256)


@pytest.mark.parametrize(
    "mutation",
    [
        "input_sha",
        "run_sha",
        "prefix",
        "state",
        "findings",
        "finding_materialized",
        "finding_missing",
        "input_extra",
    ],
)
def test_reconciliation_historical_integrity(stored: Any, mutation: str) -> None:
    _, batch, session = stored
    order = batch.oms_orders[0]
    run = session.add_run((order,), ())
    sha = run.reconciliation_run_sha256
    row = session.runs[sha]
    if mutation == "input_sha":
        row["reconciliation_input_sha256"] = "0" * 64
    elif mutation == "run_sha":
        data = decode_canonical_json_bytes(row["canonical_run"])
        data["reconciliation_run_sha256"] = "0" * 64
        row["canonical_run"] = canonical_json_bytes(data)
    elif mutation in ("prefix", "state", "input_extra"):
        data = decode_canonical_json_bytes(row["canonical_input"])
        if mutation == "prefix":
            data["local_order_states"][0][4].append("f" * 64)
        elif mutation == "state":
            data["local_order_states"][0][1] = "UNKNOWN"
        else:
            data["extra"] = True
        row["canonical_input"] = canonical_json_bytes(data)
    elif mutation == "findings":
        row["canonical_run"] = canonical_json_bytes(
            _rehash(
                run,
                "reconciliation_run_sha256",
                findings=(
                    ReconciliationFinding(
                        finding_type=ReconciliationFindingType.MATCHED,
                        order_sha256=order.order_sha256,
                    ),
                ),
            )
        )
    elif mutation == "finding_materialized":
        session.findings[sha][0]["finding_type"] = "MATCHED"
    else:
        session.findings[sha].clear()
    with pytest.raises(ResearchIntegrityError):
        reads.get_reconciliation_findings(session, sha, limit=1)


def test_zero_local_reconciliation_is_protected_404(stored: Any) -> None:
    _, batch, session = stored
    run = session.add_run((), (external(batch.oms_orders[0]),))
    assert run.findings[0].finding_type == "EXTERNAL_ORPHAN"
    with pytest.raises(ResearchNotFound):
        reads.get_reconciliation_detail(session, run.reconciliation_run_sha256)
    assert reads.get_reconciliation_history(session).items == ()


def test_external_orphan_is_explanatory_only_with_authorized_local_scope(stored: Any) -> None:
    _, batch, session = stored
    order, orphan = batch.oms_orders
    before = dict(session.orders)
    run = session.add_run((order,), (external(orphan),))
    detail = reads.get_reconciliation_detail(session, run.reconciliation_run_sha256)
    assert detail.local_order_sha256s == (order.order_sha256,)
    findings = reads.get_reconciliation_findings(session, run.reconciliation_run_sha256).items
    assert {f.finding_type for f in findings} == {"EXTERNAL_MISSING", "EXTERNAL_ORPHAN"}
    assert session.orders == before
    assert next(f for f in findings if f.finding_type == "EXTERNAL_ORPHAN").order_sha256 is None


def test_dependency_cycle_rejected_without_recursion(stored: Any) -> None:
    _, batch, session = stored
    run = session.add_run((batch.oms_orders[0],), ())
    budget = authority.TradingReadBudget(active_runs={run.reconciliation_run_sha256})
    with pytest.raises(ResearchIntegrityError, match="cycle"):
        authority.verify_run(session, run.reconciliation_run_sha256, budget)


@pytest.mark.parametrize(
    "limit_name,read_kind",
    [
        ("MAX_BATCH_INTENTS", "batch"),
        ("MAX_BATCH_RISK_DECISIONS", "batch"),
        ("MAX_BATCH_ORDERS", "batch"),
        ("MAX_BATCH_CHILD_BYTES", "batch"),
        ("MAX_AGGREGATE_CANONICAL_BYTES", "batch"),
        ("MAX_BATCH_CLOSURES", "batch"),
        ("MAX_EVENTS_PER_ORDER", "order"),
        ("MAX_EVENTS_PER_REQUEST", "order"),
        ("MAX_REPLAYED_ORDERS", "order"),
        ("MAX_ORDER_EVENT_BYTES", "order"),
        ("MAX_RUN_CLOSURES", "run"),
        ("MAX_RUN_LOCAL_ORDERS", "run"),
        ("MAX_RUN_EXTERNAL_SNAPSHOTS", "run"),
        ("MAX_RUN_FINDINGS", "run"),
        ("MAX_RUN_BUNDLE_BYTES", "run"),
    ],
)
def test_each_trading_read_limit_fails_closed(
    stored: Any, monkeypatch: pytest.MonkeyPatch, limit_name: str, read_kind: str
) -> None:
    _, batch, session = stored
    order = batch.oms_orders[0]
    session.set_events(order, event_chain(order, [("SUBMISSION_STARTED", 0, 0)]))
    run = session.add_run((order,), (external(order, OMSState.SUBMITTING),))
    monkeypatch.setattr(authority, limit_name, 0)
    with pytest.raises(TradingCoreReadLimitError):
        if read_kind == "batch":
            authority.verify_batch(session, batch.batch_sha256)
        elif read_kind == "order":
            authority.verify_order(session, order.order_sha256)
        else:
            authority.verify_run(session, run.reconciliation_run_sha256)


def test_dto_response_budget_is_enforced(stored: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    _, batch, session = stored
    monkeypatch.setattr(reads, "MAX_DTO_RESPONSE_BYTES", 1)
    with pytest.raises(TradingCoreReadLimitError):
        reads.get_trading_batch_detail(session, batch.batch_sha256)


def test_history_does_not_silently_skip_integrity_invalid_candidate(stored: Any) -> None:
    _, batch, session = stored
    session.batches[batch.batch_sha256]["canonical_batch"] = b"{}"
    with pytest.raises(ResearchIntegrityError):
        reads.get_trading_batch_history(session)


def test_reconciliation_rights_checks_all_local_orders(
    stored: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    portfolio, batch, session = stored
    second = build_batch(snapshot=portfolio, definition=definition(trading_core_version="v2"))
    session.add_batch(second)
    run = session.add_run((batch.oms_orders[0], second.oms_orders[0]), ())
    original = authority.verify_batch

    def restrict(s: Any, sha: str, budget: Any = None) -> Any:
        if sha == second.batch_sha256:
            raise ResearchNotFound
        return original(s, sha, budget)

    monkeypatch.setattr(authority, "verify_batch", restrict)
    with pytest.raises(ResearchNotFound):
        reads.get_reconciliation_detail(session, run.reconciliation_run_sha256)


@pytest.mark.parametrize(
    "model", [TradingIntent, RiskDecision, OMSOrder, OMSEvent, ReconciliationFinding]
)
def test_scalar_canonical_byte_limit(model: Any) -> None:
    with pytest.raises(TradingCoreReadLimitError):
        authority.decode_model(b'"' + b"x" * (256 * 1024) + b'"', model)
