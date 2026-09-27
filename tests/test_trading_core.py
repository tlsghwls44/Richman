from __future__ import annotations

from inspect import signature
from types import SimpleNamespace

import pytest
from pydantic import ValidationError
from sqlalchemy import (
    Column,
    ForeignKeyConstraint,
    MetaData,
    String,
    Table,
    UniqueConstraint,
    create_engine,
    insert,
)

from core.market_data.canonical import canonical_sha256
from core.market_data.krx_normalization import KrxMarket
from core.market_data.persistence import oms_orders, trading_intents, trading_risk_decisions
from core.trading.contracts import (
    NormalizedExecutionObservation,
    NormalizedExternalOrderSnapshot,
    OMSEventType,
    OMSState,
    OrderSide,
    ReconciliationFindingType,
    RiskDecisionCode,
    RiskDisposition,
    TradingBatchStatus,
    TradingCoreDefinition,
)
from core.trading.oms import OMSProjection, OMSStateError, make_event, replay_oms_events
from core.trading.reconciliation import reconcile_orders
from core.trading.risk import build_batch, derive_intents
from core.trading.service import (
    TradingCoreNotFoundError,
    _verify_children,
    build_trading_batch,
    reconcile_persisted_orders,
)

PORTFOLIO_SHA = "a" * 64


def _definition(**overrides: object) -> TradingCoreDefinition:
    values: dict[str, object] = {
        "trading_core_id": "bounded-core",
        "trading_core_version": "v1",
        "max_intent_count": 8,
        "max_order_quantity": 10,
        "max_order_reference_notional_krw": 1_000,
        "max_batch_reference_notional_krw": 5_000,
        "allowed_markets": (KrxMarket.KOSPI, KrxMarket.KOSDAQ),
    }
    values.update(overrides)
    return TradingCoreDefinition(**values)  # type: ignore[arg-type]


def _delta(
    code: str,
    current: int,
    target: int,
    *,
    close: int = 100,
    market: KrxMarket = KrxMarket.KOSPI,
):
    delta = target - current
    return SimpleNamespace(
        market=market,
        short_code=code,
        current_quantity=current,
        target_quantity=target,
        quantity_delta=delta,
        delta_sha256=canonical_sha256(("delta", code, current, target, close)),
        reference_price=SimpleNamespace(close_krw=close),
        absolute_delta_notional_krw=abs(delta) * close,
    )


def _snapshot(*deltas):
    return SimpleNamespace(
        portfolio_snapshot_sha256=PORTFOLIO_SHA,
        result_grade="BOUNDED_RESEARCH_PORTFOLIO",
        rebalance_deltas=tuple(deltas),
    )


def _observation(
    event_type: OMSEventType,
    event_id: str,
    *,
    filled: int = 0,
    notional: int = 0,
    reason: str | None = None,
):
    return NormalizedExecutionObservation(
        source_system="SYNTHETIC_TEST",
        source_event_id=event_id,
        event_type=event_type,
        cumulative_filled_quantity=filled,
        cumulative_fill_notional_krw=notional,
        reason_code=reason,
    )


def _advance(order, projection, observation, *, resolved_to=None):
    event = make_event(
        order=order,
        previous=projection,
        observation=observation,
        event_index=len(projection.events) + 1,
        resolving_unknown_to=resolved_to,
    )
    return replay_oms_events(order, (*projection.events, event))


def _verify_child_rows(
    actual: list[dict[str, str]],
    expected: list[dict[str, str]],
    *,
    identity_fields: tuple[str, ...],
) -> None:
    columns = tuple(dict.fromkeys(name for row in (*actual, *expected) for name in row))
    metadata = MetaData()
    table = Table(
        "child_rows",
        metadata,
        *(Column(name, String, nullable=False) for name in columns),
    )
    engine = create_engine("sqlite://")
    try:
        metadata.create_all(engine)
        with engine.begin() as connection:
            connection.execute(insert(table), actual)
            _verify_children(
                connection,
                table,
                expected,
                identity_fields,
                table.c.batch_sha256 == "b" * 64,
                "readback regression rows",
            )
    finally:
        engine.dispose()


def test_trading_intent_readback_matches_by_intent_identity() -> None:
    actual = [
        {
            "batch_sha256": "b" * 64,
            "intent_sha256": "f" * 64,
            "canonical_intent": "intent-f",
        },
        {
            "batch_sha256": "b" * 64,
            "intent_sha256": "1" * 64,
            "canonical_intent": "intent-1",
        },
    ]
    expected = [actual[1], actual[0]]

    _verify_child_rows(actual, expected, identity_fields=("intent_sha256",))


def test_risk_decision_readback_matches_by_decision_identity() -> None:
    decision_a = {
        "batch_sha256": "b" * 64,
        "intent_sha256": "f" * 64,
        "decision_sha256": "1" * 64,
        "canonical_decision": "decision-a",
    }
    decision_b = {
        "batch_sha256": "b" * 64,
        "intent_sha256": "1" * 64,
        "decision_sha256": "f" * 64,
        "canonical_decision": "decision-b",
    }

    _verify_child_rows(
        [decision_a, decision_b],
        [decision_b, decision_a],
        identity_fields=("decision_sha256",),
    )


def test_oms_order_readback_matches_by_order_identity() -> None:
    order_a = {
        "batch_sha256": "b" * 64,
        "intent_sha256": "f" * 64,
        "order_sha256": "1" * 64,
        "canonical_order": "order-a",
    }
    order_b = {
        "batch_sha256": "b" * 64,
        "intent_sha256": "1" * 64,
        "order_sha256": "f" * 64,
        "canonical_order": "order-b",
    }

    _verify_child_rows(
        [order_a, order_b],
        [order_b, order_a],
        identity_fields=("order_sha256",),
    )


def test_trading_persistence_constraints_scope_semantic_identity_by_batch() -> None:
    assert trading_intents.primary_key.name == "pk_trading_intents"
    assert tuple(trading_intents.primary_key.columns.keys()) == ("intent_sha256", "batch_sha256")
    intent_uniques = {
        constraint.name: tuple(column.name for column in constraint.columns)
        for constraint in trading_intents.constraints
        if isinstance(constraint, UniqueConstraint)
    }
    assert intent_uniques == {
        "uq_trading_intents_exact_portfolio": (
            "intent_sha256",
            "batch_sha256",
            "portfolio_snapshot_sha256",
        ),
        "uq_trading_intents_security": ("batch_sha256", "market", "short_code"),
    }

    assert trading_risk_decisions.primary_key.name == "pk_trading_risk_decisions"
    assert tuple(trading_risk_decisions.primary_key.columns.keys()) == (
        "decision_sha256",
        "batch_sha256",
    )
    risk_uniques = {
        constraint.name: tuple(column.name for column in constraint.columns)
        for constraint in trading_risk_decisions.constraints
        if isinstance(constraint, UniqueConstraint)
    }
    assert risk_uniques == {
        "uq_trading_risk_decisions_exact_intent_batch": ("intent_sha256", "batch_sha256")
    }

    order_uniques = {
        constraint.name: tuple(column.name for column in constraint.columns)
        for constraint in oms_orders.constraints
        if isinstance(constraint, UniqueConstraint)
    }
    assert order_uniques == {"uq_oms_orders_exact_intent_batch": ("intent_sha256", "batch_sha256")}
    assert oms_orders.primary_key.name == "pk_oms_orders"
    assert tuple(oms_orders.primary_key.columns.keys()) == ("order_sha256",)

    expected_foreign_keys = {
        "fk_trading_intents_batch_portfolio": (
            ("batch_sha256", "portfolio_snapshot_sha256"),
            (
                "market_data.trading_batches.batch_sha256",
                "market_data.trading_batches.portfolio_snapshot_sha256",
            ),
        ),
    }
    intent_foreign_keys = {
        constraint.name: (
            tuple(constraint.column_keys),
            tuple(element.target_fullname for element in constraint.elements),
        )
        for constraint in trading_intents.constraints
        if isinstance(constraint, ForeignKeyConstraint)
    }
    assert intent_foreign_keys == {
        **expected_foreign_keys,
        "fk_trading_intents_exact_portfolio_delta": (
            ("portfolio_snapshot_sha256", "market", "short_code", "portfolio_delta_sha256"),
            (
                "market_data.portfolio_rebalance_deltas.portfolio_snapshot_sha256",
                "market_data.portfolio_rebalance_deltas.market",
                "market_data.portfolio_rebalance_deltas.short_code",
                "market_data.portfolio_rebalance_deltas.delta_sha256",
            ),
        ),
    }
    risk_fk = next(
        constraint
        for constraint in trading_risk_decisions.constraints
        if isinstance(constraint, ForeignKeyConstraint)
    )
    assert tuple(risk_fk.column_keys) == ("intent_sha256", "batch_sha256")
    assert tuple(element.target_fullname for element in risk_fk.elements) == (
        "market_data.trading_intents.intent_sha256",
        "market_data.trading_intents.batch_sha256",
    )
    order_fk = next(
        constraint
        for constraint in oms_orders.constraints
        if isinstance(constraint, ForeignKeyConstraint)
    )
    assert tuple(order_fk.column_keys) == (
        "intent_sha256",
        "batch_sha256",
        "portfolio_snapshot_sha256",
    )
    assert tuple(element.target_fullname for element in order_fk.elements) == (
        "market_data.trading_intents.intent_sha256",
        "market_data.trading_intents.batch_sha256",
        "market_data.trading_intents.portfolio_snapshot_sha256",
    )


def test_intent_risk_and_order_semantics_reuse_across_distinct_batches() -> None:
    snapshot = _snapshot(_delta("000001", 0, 3))
    first_definition = _definition(trading_core_version="ready-a")
    second_definition = _definition(trading_core_version="ready-b", max_order_quantity=9)
    first = build_batch(snapshot=snapshot, definition=first_definition)  # type: ignore[arg-type]
    second = build_batch(snapshot=snapshot, definition=second_definition)  # type: ignore[arg-type]

    assert first.status == second.status == TradingBatchStatus.READY
    assert first.definition_sha256 != second.definition_sha256
    assert first.batch_sha256 != second.batch_sha256
    assert {item.intent_sha256 for item in first.intents} == {
        item.intent_sha256 for item in second.intents
    }
    assert {item.decision_sha256 for item in first.risk_decisions} == {
        item.decision_sha256 for item in second.risk_decisions
    }
    assert {item.order_sha256 for item in first.oms_orders}.isdisjoint(
        item.order_sha256 for item in second.oms_orders
    )
    assert len(first.oms_orders) == len(first.intents)
    assert len(second.oms_orders) == len(second.intents)

    blocked = build_batch(
        snapshot=snapshot,
        definition=_definition(trading_core_version="blocked", max_order_quantity=1),
    )  # type: ignore[arg-type]
    assert blocked.status == TradingBatchStatus.RISK_BLOCKED
    assert blocked.batch_sha256 not in {first.batch_sha256, second.batch_sha256}
    assert {item.intent_sha256 for item in blocked.intents} == {
        item.intent_sha256 for item in first.intents
    }
    assert blocked.oms_orders == ()


def _order(quantity: int = 3):
    batch = build_batch(
        snapshot=_snapshot(_delta("000001", 0, quantity)),
        definition=_definition(max_order_quantity=100),
    )
    assert batch.status == TradingBatchStatus.READY
    return batch.oms_orders[0]


def test_nonzero_portfolio_deltas_map_exactly_and_zero_is_preserved_only_in_source() -> None:
    snapshot = _snapshot(
        _delta("BUY", 2, 7),
        _delta("SELL", 9, 3),
        _delta("UNCHANGED", 4, 4),
    )
    intents = derive_intents(snapshot)  # type: ignore[arg-type]
    assert [(item.short_code, item.side, item.quantity) for item in intents] == [
        ("BUY", OrderSide.BUY, 5),
        ("SELL", OrderSide.SELL, 6),
    ]
    assert all(item.portfolio_snapshot_sha256 == PORTFOLIO_SHA for item in intents)
    assert all(item.reference_notional_krw == item.quantity * 100 for item in intents)


def test_no_action_batch_is_deterministic_and_has_no_risk_or_oms_rows() -> None:
    first = build_batch(snapshot=_snapshot(_delta("SAME", 5, 5)), definition=_definition())  # type: ignore[arg-type]
    second = build_batch(snapshot=_snapshot(_delta("SAME", 5, 5)), definition=_definition())  # type: ignore[arg-type]
    assert first.status == TradingBatchStatus.NO_ACTION
    assert first.intents == first.risk_decisions == first.oms_orders == ()
    assert first.batch_sha256 == second.batch_sha256


def test_short_creation_is_rejected_before_risk_approval() -> None:
    impossible = _snapshot(_delta("SHORT", 1, 0))
    impossible_delta = SimpleNamespace(**vars(impossible.rebalance_deltas[0]))
    impossible_delta.quantity_delta = -2
    impossible_delta.absolute_delta_notional_krw = 200
    malformed = _snapshot(impossible_delta)
    with pytest.raises(ValidationError, match="quantity_delta must equal target"):
        derive_intents(malformed)  # type: ignore[arg-type]


@pytest.mark.parametrize(
    ("overrides", "delta", "expected"),
    [
        ({"max_order_quantity": 2}, _delta("QTY", 0, 3), RiskDecisionCode.QUANTITY_LIMIT),
        (
            {"max_order_reference_notional_krw": 199},
            _delta("ORDER", 0, 2),
            RiskDecisionCode.ORDER_NOTIONAL_LIMIT,
        ),
        (
            {"max_batch_reference_notional_krw": 199},
            _delta("BATCH", 0, 2),
            RiskDecisionCode.BATCH_NOTIONAL_LIMIT,
        ),
        ({"max_intent_count": 1}, _delta("COUNT", 0, 1), RiskDecisionCode.INTENT_COUNT_LIMIT),
        (
            {"allowed_markets": (KrxMarket.KOSDAQ,)},
            _delta("MARKET", 0, 1),
            RiskDecisionCode.MARKET_NOT_ALLOWED,
        ),
    ],
)
def test_bounded_risk_checks_block_whole_batch(overrides, delta, expected) -> None:
    deltas = (
        (delta, _delta("OTHER", 0, 1))
        if expected == RiskDecisionCode.INTENT_COUNT_LIMIT
        else (delta,)
    )
    batch = build_batch(snapshot=_snapshot(*deltas), definition=_definition(**overrides))  # type: ignore[arg-type]
    assert batch.status == TradingBatchStatus.RISK_BLOCKED
    assert batch.oms_orders == ()
    assert all(item.disposition == RiskDisposition.BLOCKED for item in batch.risk_decisions)
    assert all(expected in item.reason_codes for item in batch.risk_decisions)


def test_exact_risk_boundaries_pass() -> None:
    batch = build_batch(
        snapshot=_snapshot(_delta("BOUNDARY", 0, 2, close=100)),
        definition=_definition(
            max_intent_count=1,
            max_order_quantity=2,
            max_order_reference_notional_krw=200,
            max_batch_reference_notional_krw=200,
        ),
    )  # type: ignore[arg-type]
    assert batch.status == TradingBatchStatus.READY
    assert batch.risk_decisions[0].disposition == RiskDisposition.PASS
    assert len(batch.oms_orders) == 1


def test_public_definition_is_reconstructed_before_database_access() -> None:
    assert set(signature(build_trading_batch).parameters) == {
        "engine",
        "store",
        "portfolio_snapshot_sha256",
        "definition",
    }
    base = _definition()
    invalid = (
        base.model_copy(update={"max_intent_count": 0}),
        base.model_copy(update={"max_order_quantity": 0}),
        base.model_copy(update={"max_order_reference_notional_krw": 0}),
        base.model_copy(update={"max_batch_reference_notional_krw": -1}),
        base.model_copy(update={"allowed_markets": ()}),
        base.model_copy(update={"batch_risk_policy": "SUBSET"}),
        base.model_copy(update={"oms_state_machine_version": "LATEST"}),
        base.model_copy(update={"result_grade": "LIVE"}),
    )
    for definition in invalid:
        with pytest.raises(ValidationError):
            build_trading_batch(
                engine=object(),  # type: ignore[arg-type]
                store=object(),  # type: ignore[arg-type]
                portfolio_snapshot_sha256=PORTFOLIO_SHA,
                definition=definition,
            )
    with pytest.raises(ValidationError):
        _definition(max_order_quantity=1.5)


def test_scoped_reconciliation_rejects_invalid_or_unpersisted_order_scope(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from core.trading import service as trading_service

    metadata = MetaData()
    orders_table = Table(
        "oms_orders",
        metadata,
        Column("order_sha256", String, primary_key=True),
    )
    engine = create_engine("sqlite://")
    try:
        metadata.create_all(engine)
        monkeypatch.setattr(trading_service, "oms_orders", orders_table)

        with pytest.raises(ValueError, match="lowercase SHA-256"):
            reconcile_persisted_orders(
                engine=engine,
                external_snapshots=(),
                order_sha256s=("malformed",),
            )
        with pytest.raises(ValueError, match="duplicate"):
            reconcile_persisted_orders(
                engine=engine,
                external_snapshots=(),
                order_sha256s=("a" * 64, "a" * 64),
            )
        with pytest.raises(ValueError, match="at least one"):
            reconcile_persisted_orders(
                engine=engine,
                external_snapshots=(),
                order_sha256s=(),
            )
        with pytest.raises(ValueError, match="outside the requested"):
            reconcile_persisted_orders(
                engine=engine,
                external_snapshots=(
                    NormalizedExternalOrderSnapshot(
                        order_correlation_key="b" * 64,
                        state=OMSState.ACKNOWLEDGED,
                        requested_quantity=1,
                        cumulative_filled_quantity=0,
                        cumulative_fill_notional_krw=0,
                    ),
                ),
                order_sha256s=("a" * 64,),
            )
        with pytest.raises(TradingCoreNotFoundError, match="not persisted"):
            reconcile_persisted_orders(
                engine=engine,
                external_snapshots=(),
                order_sha256s=("a" * 64,),
            )
    finally:
        engine.dispose()


def test_ready_submit_ack_partial_fill_and_filled_replay() -> None:
    order = _order(3)
    projection = OMSProjection(OMSState.READY, 0, 0, ())
    assert projection.state == OMSState.READY
    projection = _advance(order, projection, _observation(OMSEventType.SUBMISSION_STARTED, "s1"))
    assert projection.state == OMSState.SUBMITTING
    projection = _advance(order, projection, _observation(OMSEventType.ACKNOWLEDGED, "a1"))
    assert projection.state == OMSState.ACKNOWLEDGED
    projection = _advance(
        order, projection, _observation(OMSEventType.FILL_UPDATE, "f1", filled=1, notional=100)
    )
    assert projection.state == OMSState.PARTIALLY_FILLED
    projection = _advance(
        order, projection, _observation(OMSEventType.FILL_UPDATE, "f2", filled=3, notional=300)
    )
    assert projection.state == OMSState.FILLED
    assert projection.cumulative_filled_quantity == 3
    assert projection.cumulative_fill_notional_krw == 300
    assert replay_oms_events(order, projection.events) == projection
    with pytest.raises(OMSStateError):
        _advance(order, projection, _observation(OMSEventType.ACKNOWLEDGED, "late-ack"))


def test_reject_cancel_and_cancel_fill_race_transitions() -> None:
    order = _order(3)
    rejected = _advance(
        order,
        _advance(
            order,
            OMSProjection(OMSState.READY, 0, 0, ()),
            _observation(OMSEventType.SUBMISSION_STARTED, "s"),
        ),
        _observation(OMSEventType.REJECTED, "r", reason="SYNTHETIC_REJECT"),
    )
    assert rejected.state == OMSState.REJECTED

    cancelled = _advance(
        order,
        _advance(
            order,
            _advance(
                order,
                _advance(
                    order,
                    OMSProjection(OMSState.READY, 0, 0, ()),
                    _observation(OMSEventType.SUBMISSION_STARTED, "s2"),
                ),
                _observation(OMSEventType.ACKNOWLEDGED, "a2"),
            ),
            _observation(OMSEventType.CANCEL_REQUESTED, "c2"),
        ),
        _observation(OMSEventType.CANCELLED, "cx2"),
    )
    assert cancelled.state == OMSState.CANCELLED

    race = _advance(
        order,
        _advance(
            order,
            _advance(
                order,
                _advance(
                    order,
                    OMSProjection(OMSState.READY, 0, 0, ()),
                    _observation(OMSEventType.SUBMISSION_STARTED, "s3"),
                ),
                _observation(OMSEventType.ACKNOWLEDGED, "a3"),
            ),
            _observation(OMSEventType.CANCEL_REQUESTED, "c3"),
        ),
        _observation(OMSEventType.FILL_UPDATE, "f3", filled=1, notional=100),
    )
    assert race.state == OMSState.PARTIALLY_FILLED
    race = _advance(
        order, race, _observation(OMSEventType.FILL_UPDATE, "f4", filled=3, notional=300)
    )
    assert race.state == OMSState.FILLED


def test_invalid_transition_overfill_fill_decrease_and_notional_conflict_reject() -> None:
    order = _order(2)
    ready = OMSProjection(OMSState.READY, 0, 0, ())
    with pytest.raises(OMSStateError):
        _advance(
            order, ready, _observation(OMSEventType.FILL_UPDATE, "early", filled=2, notional=200)
        )

    projection = _advance(order, ready, _observation(OMSEventType.SUBMISSION_STARTED, "s"))
    projection = _advance(order, projection, _observation(OMSEventType.ACKNOWLEDGED, "a"))
    with pytest.raises(OMSStateError, match="overfill"):
        _advance(
            order,
            projection,
            _observation(OMSEventType.FILL_UPDATE, "too-many", filled=3, notional=300),
        )
    projection = _advance(
        order, projection, _observation(OMSEventType.FILL_UPDATE, "part", filled=1, notional=100)
    )
    with pytest.raises(OMSStateError, match="decrease"):
        _advance(
            order,
            projection,
            _observation(OMSEventType.FILL_UPDATE, "decrease", filled=0, notional=0),
        )
    with pytest.raises(OMSStateError, match="notional"):
        _advance(
            order,
            projection,
            _observation(OMSEventType.FILL_UPDATE, "bad-notional", filled=1, notional=101),
        )


def test_unknown_stays_blocked_until_explicit_external_reconciliation() -> None:
    order = _order(2)
    projection = _advance(
        order,
        OMSProjection(OMSState.READY, 0, 0, ()),
        _observation(OMSEventType.SUBMISSION_STARTED, "start"),
    )
    projection = _advance(
        order, projection, _observation(OMSEventType.SUBMISSION_UNKNOWN, "ambiguous")
    )
    assert projection.state == OMSState.UNKNOWN
    with pytest.raises(OMSStateError):
        _advance(order, projection, _observation(OMSEventType.SUBMISSION_STARTED, "retry"))
    with pytest.raises(OMSStateError):
        _advance(order, projection, _observation(OMSEventType.ACKNOWLEDGED, "implicit-ack"))
    resolved = _advance(
        order,
        projection,
        NormalizedExecutionObservation(
            source_system="SYNTHETIC_RECON",
            source_event_id="explicit-resolution",
            event_type=OMSEventType.RECONCILIATION_RESOLVED,
            cumulative_filled_quantity=1,
            cumulative_fill_notional_krw=100,
        ),
        resolved_to=OMSState.PARTIALLY_FILLED,
    )
    assert resolved.state == OMSState.PARTIALLY_FILLED


def test_reconciliation_matches_missing_orphan_mismatch_and_unknown_resolution() -> None:
    batch = build_batch(
        snapshot=_snapshot(_delta("ONE", 0, 2), _delta("TWO", 0, 2), _delta("THREE", 0, 2)),
        definition=_definition(),
    )  # type: ignore[arg-type]
    orders = {item.order_sha256: item for item in batch.oms_orders}
    first, second, third = batch.oms_orders
    ack = _advance(
        first,
        _advance(
            first,
            OMSProjection(OMSState.READY, 0, 0, ()),
            _observation(OMSEventType.SUBMISSION_STARTED, "1s"),
        ),
        _observation(OMSEventType.ACKNOWLEDGED, "1a"),
    )
    unknown = _advance(
        second,
        _advance(
            second,
            OMSProjection(OMSState.READY, 0, 0, ()),
            _observation(OMSEventType.SUBMISSION_STARTED, "2s"),
        ),
        _observation(OMSEventType.SUBMISSION_UNKNOWN, "2u"),
    )
    third_projection = _advance(
        third,
        _advance(
            third,
            OMSProjection(OMSState.READY, 0, 0, ()),
            _observation(OMSEventType.SUBMISSION_STARTED, "3s"),
        ),
        _observation(OMSEventType.ACKNOWLEDGED, "3a"),
    )
    projections = {
        first.order_sha256: ack,
        second.order_sha256: unknown,
        third.order_sha256: third_projection,
    }
    external = (
        NormalizedExternalOrderSnapshot(
            order_correlation_key=first.order_sha256,
            state=OMSState.PARTIALLY_FILLED,
            requested_quantity=3,
            cumulative_filled_quantity=1,
            cumulative_fill_notional_krw=100,
        ),
        NormalizedExternalOrderSnapshot(
            order_correlation_key=second.order_sha256,
            external_order_id="synthetic-ext-2",
            state=OMSState.ACKNOWLEDGED,
            requested_quantity=2,
            cumulative_filled_quantity=0,
            cumulative_fill_notional_krw=0,
        ),
        NormalizedExternalOrderSnapshot(
            order_correlation_key=third.order_sha256,
            state=OMSState.ACKNOWLEDGED,
            requested_quantity=2,
            cumulative_filled_quantity=0,
            cumulative_fill_notional_krw=0,
        ),
        NormalizedExternalOrderSnapshot(
            order_correlation_key="f" * 64,
            external_order_id="orphan",
            state=OMSState.ACKNOWLEDGED,
            requested_quantity=4,
            cumulative_filled_quantity=0,
            cumulative_fill_notional_krw=0,
        ),
    )
    run = reconcile_orders(orders=orders, projections=projections, external_snapshots=external)
    kinds = {item.finding_type for item in run.findings}
    assert {
        ReconciliationFindingType.MATCHED,
        ReconciliationFindingType.EXTERNAL_ORPHAN,
        ReconciliationFindingType.STATE_MISMATCH,
        ReconciliationFindingType.QUANTITY_MISMATCH,
        ReconciliationFindingType.FILL_MISMATCH,
        ReconciliationFindingType.UNKNOWN_RESOLVED,
    }.issubset(kinds)
    assert run.resolved_unknown_order_sha256s == (second.order_sha256,)
    assert projections[first.order_sha256].state == OMSState.ACKNOWLEDGED

    missing = reconcile_orders(orders=orders, projections=projections, external_snapshots=())
    assert (
        sum(
            item.finding_type == ReconciliationFindingType.EXTERNAL_MISSING
            for item in missing.findings
        )
        == 2
    )
    assert (
        sum(
            item.finding_type == ReconciliationFindingType.UNKNOWN_UNRESOLVED
            for item in missing.findings
        )
        == 1
    )


@pytest.mark.parametrize(
    "external_state",
    (OMSState.PARTIALLY_FILLED, OMSState.CANCEL_PENDING, OMSState.CANCELLED),
)
def test_unknown_reconciliation_resolves_authoritative_partial_fill(
    external_state: OMSState,
) -> None:
    order = _order(3)
    unknown = _advance(
        order,
        _advance(
            order,
            OMSProjection(OMSState.READY, 0, 0, ()),
            _observation(OMSEventType.SUBMISSION_STARTED, "recon-start"),
        ),
        _observation(OMSEventType.SUBMISSION_UNKNOWN, "recon-unknown"),
    )
    snapshot = NormalizedExternalOrderSnapshot(
        order_correlation_key=order.order_sha256,
        external_order_id="synthetic-cancel-race",
        state=external_state,
        requested_quantity=3,
        cumulative_filled_quantity=1,
        cumulative_fill_notional_krw=110,
    )
    run = reconcile_orders(
        orders={order.order_sha256: order},
        projections={order.order_sha256: unknown},
        external_snapshots=(snapshot,),
    )
    assert run.resolved_unknown_order_sha256s == (order.order_sha256,)
    assert ReconciliationFindingType.UNKNOWN_RESOLVED in {
        item.finding_type for item in run.findings
    }
    assert ReconciliationFindingType.FILL_MISMATCH not in {
        item.finding_type for item in run.findings
    }

    resolved = _advance(
        order,
        unknown,
        NormalizedExecutionObservation(
            source_system="RECONCILIATION",
            source_event_id=f"resolve:{run.reconciliation_run_sha256}",
            external_order_id=snapshot.external_order_id,
            event_type=OMSEventType.RECONCILIATION_RESOLVED,
            cumulative_filled_quantity=snapshot.cumulative_filled_quantity,
            cumulative_fill_notional_krw=snapshot.cumulative_fill_notional_krw,
        ),
        resolved_to=snapshot.state,
    )
    assert resolved.state == external_state
    assert resolved.cumulative_filled_quantity == 1
    assert resolved.cumulative_fill_notional_krw == 110


def test_external_fill_notional_must_cover_integer_krw_per_share() -> None:
    with pytest.raises(ValidationError, match="less than one KRW per share"):
        NormalizedExternalOrderSnapshot(
            order_correlation_key="external-order",
            state=OMSState.PARTIALLY_FILLED,
            requested_quantity=10,
            cumulative_filled_quantity=2,
            cumulative_fill_notional_krw=1,
        )


def test_external_fill_state_requires_positive_fill() -> None:
    with pytest.raises(ValidationError, match="positive cumulative fill"):
        NormalizedExternalOrderSnapshot(
            order_correlation_key="external-order",
            state=OMSState.PARTIALLY_FILLED,
            requested_quantity=10,
            cumulative_filled_quantity=0,
            cumulative_fill_notional_krw=0,
        )
