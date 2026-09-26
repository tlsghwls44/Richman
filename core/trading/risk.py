"""Bounded pre-trade checks over exact Portfolio-derived intents."""

from __future__ import annotations

from core.market_data.canonical import canonical_sha256
from core.market_data.portfolio import PortfolioSnapshot
from core.trading.contracts import (
    BOUNDED_TRADING_CORE_RESULT_GRADE,
    OMSOrder,
    OrderSide,
    RiskDecision,
    RiskDecisionCode,
    RiskDisposition,
    TradingBatch,
    TradingBatchStatus,
    TradingCoreDefinition,
    TradingIntent,
)


def derive_intents(snapshot: PortfolioSnapshot) -> tuple[TradingIntent, ...]:
    """Convert exact persisted nonzero delta semantics; zero deltas remain in source lineage."""

    intents: list[TradingIntent] = []
    for delta in snapshot.rebalance_deltas:
        if delta.quantity_delta == 0:
            continue
        side = OrderSide.BUY if delta.quantity_delta > 0 else OrderSide.SELL
        quantity = abs(delta.quantity_delta)
        values = {
            "portfolio_snapshot_sha256": snapshot.portfolio_snapshot_sha256,
            "portfolio_delta_sha256": delta.delta_sha256,
            "market": delta.market,
            "short_code": delta.short_code,
            "current_quantity": delta.current_quantity,
            "target_quantity": delta.target_quantity,
            "quantity_delta": delta.quantity_delta,
            "side": side,
            "quantity": quantity,
            "reference_close_krw": delta.reference_price.close_krw,
            "reference_notional_krw": quantity * delta.reference_price.close_krw,
            "result_grade": BOUNDED_TRADING_CORE_RESULT_GRADE,
        }
        intents.append(
            TradingIntent(**values, intent_sha256=canonical_sha256(values))  # type: ignore[arg-type]
        )
    return tuple(intents)


def evaluate_risk(
    *,
    intents: tuple[TradingIntent, ...],
    definition: TradingCoreDefinition,
    portfolio_authority_valid: bool = True,
) -> tuple[RiskDecision, ...]:
    """Evaluate independent v1 checks; batch limits are applied to every intent."""

    batch_notional = sum(intent.reference_notional_krw for intent in intents)
    batch_count = len(intents)
    decisions: list[RiskDecision] = []
    for intent in intents:
        reasons: set[RiskDecisionCode] = set()
        if (
            not portfolio_authority_valid
            or intent.result_grade != BOUNDED_TRADING_CORE_RESULT_GRADE
        ):
            reasons.add(RiskDecisionCode.PORTFOLIO_AUTHORITY_INVALID)
        if intent.market not in definition.allowed_markets:
            reasons.add(RiskDecisionCode.MARKET_NOT_ALLOWED)
        if intent.quantity <= 0 or intent.quantity > definition.max_order_quantity:
            reasons.add(RiskDecisionCode.QUANTITY_LIMIT)
        if intent.side == OrderSide.SELL and intent.current_quantity - intent.quantity < 0:
            reasons.add(RiskDecisionCode.SHORT_CREATION_FORBIDDEN)
        if intent.reference_notional_krw > definition.max_order_reference_notional_krw:
            reasons.add(RiskDecisionCode.ORDER_NOTIONAL_LIMIT)
        if batch_notional > definition.max_batch_reference_notional_krw:
            reasons.add(RiskDecisionCode.BATCH_NOTIONAL_LIMIT)
        if batch_count > definition.max_intent_count:
            reasons.add(RiskDecisionCode.INTENT_COUNT_LIMIT)
        reason_codes = tuple(sorted(reasons, key=lambda code: code.value))
        values = {
            "intent_sha256": intent.intent_sha256,
            "disposition": RiskDisposition.BLOCKED if reason_codes else RiskDisposition.PASS,
            "reason_codes": reason_codes,
            "risk_policy_version": "BOUNDED_REFERENCE_NOTIONAL_RISK_V1",
            "checked_reference_notional_krw": intent.reference_notional_krw,
            "batch_reference_notional_krw": batch_notional,
            "batch_intent_count": batch_count,
        }
        decisions.append(
            RiskDecision(**values, decision_sha256=canonical_sha256(values))  # type: ignore[arg-type]
        )
    return tuple(decisions)


def build_batch(*, snapshot: PortfolioSnapshot, definition: TradingCoreDefinition) -> TradingBatch:
    """Create deterministic batch, all-or-nothing risk decisions, and approved orders."""

    intents = derive_intents(snapshot)
    decisions = evaluate_risk(intents=intents, definition=definition)
    if not intents:
        status = TradingBatchStatus.NO_ACTION
    elif any(item.disposition == RiskDisposition.BLOCKED for item in decisions):
        status = TradingBatchStatus.RISK_BLOCKED
    else:
        status = TradingBatchStatus.READY

    batch_values = {
        "portfolio_snapshot_sha256": snapshot.portfolio_snapshot_sha256,
        "definition_sha256": definition.definition_sha256,
        "definition": definition,
        "status": status,
        "result_grade": BOUNDED_TRADING_CORE_RESULT_GRADE,
        "intents": intents,
        "risk_decisions": decisions,
        "oms_orders": (),
    }
    batch_sha = canonical_sha256(
        {key: value for key, value in batch_values.items() if key != "oms_orders"}
    )
    final_orders: list[OMSOrder] = []
    for intent in intents if status == TradingBatchStatus.READY else ():
        values = {
            "batch_sha256": batch_sha,
            "intent_sha256": intent.intent_sha256,
            "portfolio_snapshot_sha256": intent.portfolio_snapshot_sha256,
            "market": intent.market,
            "short_code": intent.short_code,
            "side": intent.side,
            "requested_quantity": intent.quantity,
            "reference_close_krw": intent.reference_close_krw,
            "reference_notional_krw": intent.reference_notional_krw,
            "result_grade": BOUNDED_TRADING_CORE_RESULT_GRADE,
        }
        final_orders.append(OMSOrder(**values, order_sha256=canonical_sha256(values)))  # type: ignore[arg-type]
    batch_values["oms_orders"] = tuple(final_orders)
    return TradingBatch(
        batch_sha256=canonical_sha256(
            {key: value for key, value in batch_values.items() if key != "oms_orders"}
        ),
        portfolio_snapshot_sha256=snapshot.portfolio_snapshot_sha256,
        definition_sha256=definition.definition_sha256,
        definition=definition,
        status=status,
        result_grade=BOUNDED_TRADING_CORE_RESULT_GRADE,
        intents=intents,
        risk_decisions=decisions,
        oms_orders=tuple(final_orders),
    )
