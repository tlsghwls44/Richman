"""Versioned contracts for bounded portfolio-to-OMS simulation."""

from __future__ import annotations

import re
from enum import StrEnum
from typing import Literal, Self

from pydantic import Field, ValidationInfo, field_validator, model_validator

from core.market_data.canonical import canonical_json_bytes, canonical_sha256
from core.market_data.contracts import ContractModel
from core.market_data.krx_normalization import KrxMarket

BOUNDED_TRADING_CORE_RESULT_GRADE: Literal["BOUNDED_TRADING_CORE_SIMULATION"] = (
    "BOUNDED_TRADING_CORE_SIMULATION"
)
INTENT_POLICY_VERSION: Literal["NONZERO_PORTFOLIO_DELTA_V1"] = "NONZERO_PORTFOLIO_DELTA_V1"
RISK_POLICY_VERSION: Literal["BOUNDED_REFERENCE_NOTIONAL_RISK_V1"] = (
    "BOUNDED_REFERENCE_NOTIONAL_RISK_V1"
)
BATCH_RISK_POLICY_VERSION: Literal["ALL_OR_NOTHING_BATCH_RISK_V1"] = "ALL_OR_NOTHING_BATCH_RISK_V1"
OMS_STATE_MACHINE_VERSION: Literal["OMS_STATE_MACHINE_V1"] = "OMS_STATE_MACHINE_V1"
RECONCILIATION_POLICY_VERSION: Literal["ORDER_RECONCILIATION_V1"] = "ORDER_RECONCILIATION_V1"
_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")


def _hash(value: str, name: str) -> str:
    if not _SHA256_RE.fullmatch(value):
        raise ValueError(f"{name} must be lowercase SHA-256 hex")
    return value


def _semantic_sha(value: ContractModel, field: str) -> str:
    return canonical_sha256(value.model_dump(mode="python", exclude={field}))


class OrderSide(StrEnum):
    BUY = "BUY"
    SELL = "SELL"


class TradingBatchStatus(StrEnum):
    READY = "READY"
    RISK_BLOCKED = "RISK_BLOCKED"
    NO_ACTION = "NO_ACTION"


class RiskDecisionCode(StrEnum):
    MARKET_NOT_ALLOWED = "MARKET_NOT_ALLOWED"
    QUANTITY_LIMIT = "QUANTITY_LIMIT"
    ORDER_NOTIONAL_LIMIT = "ORDER_NOTIONAL_LIMIT"
    BATCH_NOTIONAL_LIMIT = "BATCH_NOTIONAL_LIMIT"
    INTENT_COUNT_LIMIT = "INTENT_COUNT_LIMIT"
    SHORT_CREATION_FORBIDDEN = "SHORT_CREATION_FORBIDDEN"
    PORTFOLIO_AUTHORITY_INVALID = "PORTFOLIO_AUTHORITY_INVALID"


class RiskDisposition(StrEnum):
    PASS = "PASS"
    BLOCKED = "BLOCKED"


class OMSState(StrEnum):
    READY = "READY"
    SUBMITTING = "SUBMITTING"
    ACKNOWLEDGED = "ACKNOWLEDGED"
    PARTIALLY_FILLED = "PARTIALLY_FILLED"
    FILLED = "FILLED"
    CANCEL_PENDING = "CANCEL_PENDING"
    CANCELLED = "CANCELLED"
    REJECTED = "REJECTED"
    UNKNOWN = "UNKNOWN"


class OMSEventType(StrEnum):
    SUBMISSION_STARTED = "SUBMISSION_STARTED"
    ACKNOWLEDGED = "ACKNOWLEDGED"
    FILL_UPDATE = "FILL_UPDATE"
    CANCEL_REQUESTED = "CANCEL_REQUESTED"
    CANCELLED = "CANCELLED"
    REJECTED = "REJECTED"
    SUBMISSION_UNKNOWN = "SUBMISSION_UNKNOWN"
    RECONCILIATION_RESOLVED = "RECONCILIATION_RESOLVED"


class ReconciliationFindingType(StrEnum):
    MATCHED = "MATCHED"
    EXTERNAL_MISSING = "EXTERNAL_MISSING"
    EXTERNAL_ORPHAN = "EXTERNAL_ORPHAN"
    STATE_MISMATCH = "STATE_MISMATCH"
    QUANTITY_MISMATCH = "QUANTITY_MISMATCH"
    FILL_MISMATCH = "FILL_MISMATCH"
    UNKNOWN_UNRESOLVED = "UNKNOWN_UNRESOLVED"
    UNKNOWN_RESOLVED = "UNKNOWN_RESOLVED"


class TradingCoreDefinition(ContractModel):
    """Freshly reconstructed, bounded v1 definition; all limits are exact integers."""

    trading_core_id: str
    trading_core_version: str
    intent_policy_version: Literal["NONZERO_PORTFOLIO_DELTA_V1"] = INTENT_POLICY_VERSION
    risk_policy_version: Literal["BOUNDED_REFERENCE_NOTIONAL_RISK_V1"] = RISK_POLICY_VERSION
    max_intent_count: int = Field(strict=True, gt=0)
    max_order_quantity: int = Field(strict=True, gt=0)
    max_order_reference_notional_krw: int = Field(strict=True, gt=0)
    max_batch_reference_notional_krw: int = Field(strict=True, gt=0)
    allowed_markets: tuple[KrxMarket, ...]
    batch_risk_policy: Literal["ALL_OR_NOTHING_BATCH_RISK_V1"] = BATCH_RISK_POLICY_VERSION
    oms_state_machine_version: Literal["OMS_STATE_MACHINE_V1"] = OMS_STATE_MACHINE_VERSION
    reconciliation_policy_version: Literal["ORDER_RECONCILIATION_V1"] = (
        RECONCILIATION_POLICY_VERSION
    )
    result_grade: Literal["BOUNDED_TRADING_CORE_SIMULATION"] = BOUNDED_TRADING_CORE_RESULT_GRADE

    @field_validator("trading_core_id", "trading_core_version")
    @classmethod
    def nonempty_identity(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Trading Core identity must not be blank")
        return value

    @field_validator("allowed_markets")
    @classmethod
    def normalized_markets(cls, value: tuple[KrxMarket, ...]) -> tuple[KrxMarket, ...]:
        if not value or len(set(value)) != len(value):
            raise ValueError("allowed_markets must be non-empty and unique")
        return tuple(sorted(value, key=lambda market: market.value))

    @property
    def definition_sha256(self) -> str:
        return canonical_sha256(self)


class TradingIntent(ContractModel):
    """Deterministic internal semantic intent derived from one exact P8 delta."""

    portfolio_snapshot_sha256: str
    portfolio_delta_sha256: str
    market: KrxMarket
    short_code: str
    current_quantity: int = Field(strict=True, ge=0)
    target_quantity: int = Field(strict=True, ge=0)
    quantity_delta: int = Field(strict=True)
    side: OrderSide
    quantity: int = Field(strict=True, gt=0)
    reference_close_krw: int = Field(strict=True, gt=0)
    reference_notional_krw: int = Field(strict=True, gt=0)
    result_grade: Literal["BOUNDED_TRADING_CORE_SIMULATION"] = BOUNDED_TRADING_CORE_RESULT_GRADE
    intent_sha256: str

    @field_validator("portfolio_snapshot_sha256", "portfolio_delta_sha256")
    @classmethod
    def valid_hashes(cls, value: str, info: ValidationInfo) -> str:
        return _hash(value, info.field_name or "portfolio reference")

    @model_validator(mode="after")
    def exact_transition(self) -> Self:
        if not self.short_code.strip():
            raise ValueError("short_code must not be blank")
        if self.quantity_delta != self.target_quantity - self.current_quantity:
            raise ValueError("quantity_delta must equal target less current quantity")
        if self.quantity_delta == 0 or self.quantity != abs(self.quantity_delta):
            raise ValueError("intent quantity must equal the nonzero absolute delta")
        expected_side = OrderSide.BUY if self.quantity_delta > 0 else OrderSide.SELL
        if self.side != expected_side:
            raise ValueError("side differs from the signed Portfolio delta")
        if self.current_quantity - (self.quantity if self.side == OrderSide.SELL else 0) < 0:
            raise ValueError("SELL intent cannot create a short position")
        if self.reference_notional_krw != self.quantity * self.reference_close_krw:
            raise ValueError("reference notional must equal quantity times exact reference close")
        if self.intent_sha256 != _semantic_sha(self, "intent_sha256"):
            raise ValueError("intent SHA differs from canonical semantics")
        return self


class RiskDecision(ContractModel):
    intent_sha256: str
    disposition: RiskDisposition
    reason_codes: tuple[RiskDecisionCode, ...]
    risk_policy_version: Literal["BOUNDED_REFERENCE_NOTIONAL_RISK_V1"] = RISK_POLICY_VERSION
    checked_reference_notional_krw: int = Field(strict=True, ge=0)
    batch_reference_notional_krw: int = Field(strict=True, ge=0)
    batch_intent_count: int = Field(strict=True, ge=0)
    decision_sha256: str

    @model_validator(mode="after")
    def consistent_decision(self) -> Self:
        _hash(self.intent_sha256, "intent_sha256")
        if tuple(sorted(set(self.reason_codes), key=lambda code: code.value)) != self.reason_codes:
            raise ValueError("risk reason codes must be unique and deterministic")
        if (self.disposition == RiskDisposition.PASS) != (not self.reason_codes):
            raise ValueError("PASS requires no reason codes and BLOCKED requires reasons")
        if self.decision_sha256 != _semantic_sha(self, "decision_sha256"):
            raise ValueError("risk decision SHA differs from canonical semantics")
        return self


class OMSOrder(ContractModel):
    order_sha256: str
    batch_sha256: str
    intent_sha256: str
    portfolio_snapshot_sha256: str
    market: KrxMarket
    short_code: str
    side: OrderSide
    requested_quantity: int = Field(strict=True, gt=0)
    reference_close_krw: int = Field(strict=True, gt=0)
    reference_notional_krw: int = Field(strict=True, gt=0)
    result_grade: Literal["BOUNDED_TRADING_CORE_SIMULATION"] = BOUNDED_TRADING_CORE_RESULT_GRADE

    @model_validator(mode="after")
    def valid_identity(self) -> Self:
        for name in ("order_sha256", "batch_sha256", "intent_sha256", "portfolio_snapshot_sha256"):
            _hash(getattr(self, name), name)
        if self.reference_notional_krw != self.requested_quantity * self.reference_close_krw:
            raise ValueError("OMS reference notional differs from quantity and reference close")
        expected = _semantic_sha(self, "order_sha256")
        if self.order_sha256 != expected:
            raise ValueError("OMS order SHA differs from canonical semantics")
        return self


class TradingBatch(ContractModel):
    batch_sha256: str
    portfolio_snapshot_sha256: str
    definition_sha256: str
    definition: TradingCoreDefinition
    status: TradingBatchStatus
    result_grade: Literal["BOUNDED_TRADING_CORE_SIMULATION"] = BOUNDED_TRADING_CORE_RESULT_GRADE
    intents: tuple[TradingIntent, ...]
    risk_decisions: tuple[RiskDecision, ...]
    oms_orders: tuple[OMSOrder, ...]

    @model_validator(mode="after")
    def exact_batch_policy(self) -> Self:
        _hash(self.portfolio_snapshot_sha256, "portfolio_snapshot_sha256")
        _hash(self.definition_sha256, "definition_sha256")
        if self.definition.definition_sha256 != self.definition_sha256:
            raise ValueError("Trading Core definition SHA differs from batch binding")
        identity = self.model_dump(mode="python", exclude={"batch_sha256", "oms_orders"})
        if self.batch_sha256 != canonical_sha256(identity):
            raise ValueError("batch SHA differs from canonical semantics")
        if not self.intents:
            if (
                self.status != TradingBatchStatus.NO_ACTION
                or self.risk_decisions
                or self.oms_orders
            ):
                raise ValueError("empty intent batch must be deterministic NO_ACTION")
            return self
        if len(self.intents) != len(self.risk_decisions):
            raise ValueError("every intent requires exactly one risk decision")
        passed = all(item.disposition == RiskDisposition.PASS for item in self.risk_decisions)
        if passed:
            if self.status != TradingBatchStatus.READY or len(self.oms_orders) != len(self.intents):
                raise ValueError("fully approved intent batch must have one OMS order per intent")
            if any(item.batch_sha256 != self.batch_sha256 for item in self.oms_orders):
                raise ValueError("OMS orders must bind this exact batch SHA")
            if {item.intent_sha256 for item in self.oms_orders} != {
                item.intent_sha256 for item in self.intents
            }:
                raise ValueError("OMS orders must bind each exact approved intent")
        elif self.status != TradingBatchStatus.RISK_BLOCKED or self.oms_orders:
            raise ValueError("all-or-nothing risk failure must block every OMS order")
        return self


class NormalizedExecutionObservation(ContractModel):
    """Adapter-neutral execution evidence; Phase 9 callers use synthetic sources only."""

    source_system: str
    source_event_id: str
    external_order_id: str | None = None
    event_type: OMSEventType
    cumulative_filled_quantity: int = Field(strict=True, ge=0)
    cumulative_fill_notional_krw: int = Field(strict=True, ge=0)
    reason_code: str | None = None

    @model_validator(mode="after")
    def valid_observation(self) -> Self:
        if not self.source_system.strip() or not self.source_event_id.strip():
            raise ValueError("source system and source event ID must not be blank")
        if self.external_order_id is not None and not self.external_order_id.strip():
            raise ValueError("external order ID must be absent or nonblank")
        if self.reason_code is not None and not self.reason_code.strip():
            raise ValueError("reason code must be absent or nonblank")
        if (self.cumulative_filled_quantity == 0) != (self.cumulative_fill_notional_krw == 0):
            raise ValueError("fill quantity and notional must both be zero or both positive")
        if self.cumulative_fill_notional_krw < self.cumulative_filled_quantity:
            raise ValueError("fill notional cannot be less than one KRW per filled share")
        return self


class NormalizedExternalOrderSnapshot(ContractModel):
    """Adapter-neutral order snapshot for explicit reconciliation."""

    order_correlation_key: str
    external_order_id: str | None = None
    state: OMSState
    requested_quantity: int = Field(strict=True, gt=0)
    cumulative_filled_quantity: int = Field(strict=True, ge=0)
    cumulative_fill_notional_krw: int = Field(strict=True, ge=0)

    @field_validator("order_correlation_key")
    @classmethod
    def correlation_key(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("order correlation key must not be blank")
        return value

    @model_validator(mode="after")
    def valid_snapshot(self) -> Self:
        if self.external_order_id is not None and not self.external_order_id.strip():
            raise ValueError("external order ID must be absent or nonblank")
        if self.cumulative_filled_quantity > self.requested_quantity:
            raise ValueError("external filled quantity exceeds requested quantity")
        if (self.cumulative_filled_quantity == 0) != (self.cumulative_fill_notional_krw == 0):
            raise ValueError("external fill quantity and notional must both be zero or positive")
        if self.cumulative_fill_notional_krw < self.cumulative_filled_quantity:
            raise ValueError("external fill notional cannot be less than one KRW per share")
        filled = self.cumulative_filled_quantity
        if filled == 0 and self.state in {OMSState.PARTIALLY_FILLED, OMSState.FILLED}:
            raise ValueError("external fill state requires a positive cumulative fill")
        if filled == self.requested_quantity and self.state != OMSState.FILLED:
            raise ValueError("full external fill requires FILLED state")
        if 0 < filled < self.requested_quantity and self.state not in {
            OMSState.PARTIALLY_FILLED,
            OMSState.CANCEL_PENDING,
            OMSState.CANCELLED,
        }:
            raise ValueError("external state contradicts cumulative fill quantities")
        return self


class OMSEvent(ContractModel):
    order_sha256: str
    event_index: int = Field(strict=True, ge=1)
    source_system: str
    source_event_id: str
    event_type: OMSEventType
    external_order_id: str | None = None
    reason_code: str | None = None
    cumulative_filled_quantity: int = Field(strict=True, ge=0)
    cumulative_fill_notional_krw: int = Field(strict=True, ge=0)
    resulting_state: OMSState
    event_sha256: str

    @model_validator(mode="after")
    def valid_event(self) -> Self:
        _hash(self.order_sha256, "order_sha256")
        if not self.source_system.strip() or not self.source_event_id.strip():
            raise ValueError("source system and source event ID must not be blank")
        if self.reason_code is not None and not self.reason_code.strip():
            raise ValueError("event reason code must be absent or nonblank")
        if (self.cumulative_filled_quantity == 0) != (self.cumulative_fill_notional_krw == 0):
            raise ValueError("event fill quantity and notional must both be zero or positive")
        if self.cumulative_fill_notional_krw < self.cumulative_filled_quantity:
            raise ValueError("event fill notional cannot be less than one KRW per share")
        if self.event_sha256 != _semantic_sha(self, "event_sha256"):
            raise ValueError("OMS event SHA differs from canonical semantics")
        return self

    @property
    def canonical_bytes(self) -> bytes:
        return canonical_json_bytes(self)


class ReconciliationFinding(ContractModel):
    finding_type: ReconciliationFindingType
    order_sha256: str | None = None
    external_order_id: str | None = None
    detail_codes: tuple[str, ...] = ()

    @field_validator("detail_codes")
    @classmethod
    def stable_details(cls, value: tuple[str, ...]) -> tuple[str, ...]:
        if any(not item.strip() for item in value):
            raise ValueError("finding detail codes must not be blank")
        return tuple(sorted(set(value)))

    @model_validator(mode="after")
    def exact_order_identity(self) -> Self:
        if self.order_sha256 is not None:
            _hash(self.order_sha256, "order_sha256")
        if self.external_order_id is not None and not self.external_order_id.strip():
            raise ValueError("external order ID must be absent or nonblank")
        if (self.finding_type == ReconciliationFindingType.EXTERNAL_ORPHAN) != (
            self.order_sha256 is None
        ):
            raise ValueError("only external orphan findings may omit a local order SHA")
        return self


class ReconciliationRun(ContractModel):
    reconciliation_run_sha256: str
    reconciliation_input_sha256: str
    reconciliation_policy_version: Literal["ORDER_RECONCILIATION_V1"] = (
        RECONCILIATION_POLICY_VERSION
    )
    findings: tuple[ReconciliationFinding, ...]
    resolved_unknown_order_sha256s: tuple[str, ...]

    @model_validator(mode="after")
    def deterministic_identity(self) -> Self:
        _hash(self.reconciliation_run_sha256, "reconciliation_run_sha256")
        _hash(self.reconciliation_input_sha256, "reconciliation_input_sha256")
        for value in self.resolved_unknown_order_sha256s:
            _hash(value, "resolved order SHA")
        if tuple(sorted(set(self.resolved_unknown_order_sha256s))) != (
            self.resolved_unknown_order_sha256s
        ):
            raise ValueError("resolved UNKNOWN orders must be unique and sorted")
        identity = self.model_dump(mode="python", exclude={"reconciliation_run_sha256"})
        if self.reconciliation_run_sha256 != canonical_sha256(identity):
            raise ValueError("reconciliation run SHA differs from canonical semantics")
        return self
