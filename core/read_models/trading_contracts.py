"""Allowlisted bounded Trading Core read DTOs; integers remain decimal strings."""

from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from core.trading.contracts import (
    OMSEventType,
    OMSState,
    OrderSide,
    ReconciliationFindingType,
    RiskDecisionCode,
    RiskDisposition,
    TradingBatchStatus,
)

HISTORY_CANDIDATE_SCAN_LIMIT = 101
MAX_BATCH_INTENTS = 2000
MAX_BATCH_RISK_DECISIONS = 2000
MAX_BATCH_ORDERS = 2000
MAX_EVENTS_PER_ORDER = 1024
MAX_EVENTS_PER_REQUEST = 4096
MAX_REPLAYED_ORDERS = 256
MAX_RUN_LOCAL_ORDERS = 256
MAX_RUN_EXTERNAL_SNAPSHOTS = 512
MAX_RUN_FINDINGS = 1024
MAX_BATCH_CLOSURES = 64
MAX_RUN_CLOSURES = 64
MAX_AGGREGATE_CANONICAL_BYTES = 8 * 1024 * 1024
MAX_SCALAR_CANONICAL_BYTES = 256 * 1024
MAX_BATCH_CHILD_BYTES = 16 * 1024 * 1024
MAX_ORDER_EVENT_BYTES = 4 * 1024 * 1024
MAX_RUN_BUNDLE_BYTES = 16 * 1024 * 1024
MAX_REQUEST_AUTHORITY_BYTES = 128 * 1024 * 1024
MAX_DTO_RESPONSE_BYTES = 8 * 1024 * 1024
MAX_CANONICAL_DECODE_NODES = 100000
MAX_CANONICAL_DECODE_DEPTH = 64


class TradingCoreReadLimitError(RuntimeError):
    """A complete Trading authority closure cannot fit its read policy."""


class Dto(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


Unsigned = Field(pattern=r"^(0|[1-9][0-9]*)$")
Signed = Field(pattern=r"^(0|-?[1-9][0-9]*)$")
Sha = Field(pattern=r"^[0-9a-f]{64}$")
type Grade = Literal["BOUNDED_TRADING_CORE_SIMULATION"]


class TradingDefinitionDto(Dto):
    definition_sha256: str = Sha
    trading_core_id: str
    trading_core_version: str
    intent_policy_version: Literal["NONZERO_PORTFOLIO_DELTA_V1"]
    risk_policy_version: Literal["BOUNDED_REFERENCE_NOTIONAL_RISK_V1"]
    batch_risk_policy: Literal["ALL_OR_NOTHING_BATCH_RISK_V1"]
    oms_state_machine_version: Literal["OMS_STATE_MACHINE_V1"]
    reconciliation_policy_version: Literal["ORDER_RECONCILIATION_V1"]
    max_intent_count: str = Unsigned
    max_order_quantity: str = Unsigned
    max_order_reference_notional_krw: str = Unsigned
    max_batch_reference_notional_krw: str = Unsigned
    allowed_markets: tuple[str, ...]


class TradingBatchHistoryItem(Dto):
    batch_sha256: str = Sha
    portfolio_snapshot_sha256: str = Sha
    definition_sha256: str = Sha
    status: TradingBatchStatus
    as_of_date: date
    created_at: datetime
    result_grade: Grade
    intent_count: str = Unsigned
    risk_decision_count: str = Unsigned
    oms_order_count: str = Unsigned


class TradingBatchHistory(Dto):
    items: tuple[TradingBatchHistoryItem, ...]
    next_cursor: str | None


class TradingBatchDetail(TradingBatchHistoryItem):
    definition: TradingDefinitionDto
    batch_reference_notional_krw: str = Unsigned
    passed_risk_count: str = Unsigned
    blocked_risk_count: str = Unsigned
    dataset_id: str
    dataset_version: str
    manifest_sha256: str = Sha
    materialization_sha256: str = Sha
    ranking_snapshot_sha256: str = Sha
    sector_regime_snapshot_sha256: str = Sha


class TradingIntentDto(Dto):
    intent_sha256: str = Sha
    portfolio_delta_sha256: str = Sha
    market: str
    short_code: str
    current_quantity: str = Unsigned
    target_quantity: str = Unsigned
    quantity_delta: str = Signed
    side: OrderSide
    quantity: str = Unsigned
    reference_close_krw: str = Unsigned
    reference_notional_krw: str = Unsigned


class RiskDecisionDto(Dto):
    decision_sha256: str = Sha
    disposition: RiskDisposition
    reason_codes: tuple[RiskDecisionCode, ...]
    risk_policy_version: Literal["BOUNDED_REFERENCE_NOTIONAL_RISK_V1"]
    checked_reference_notional_krw: str = Unsigned
    batch_reference_notional_krw: str = Unsigned
    batch_intent_count: str = Unsigned


class OMSOrderReference(Dto):
    order_sha256: str = Sha
    requested_quantity: str = Unsigned


class TradingBatchItem(Dto):
    intent: TradingIntentDto
    risk_decision: RiskDecisionDto
    order: OMSOrderReference | None


class TradingBatchItemPage(Dto):
    items: tuple[TradingBatchItem, ...]
    next_cursor: str | None


class ReconciliationReference(Dto):
    reconciliation_run_sha256: str = Sha
    created_at: datetime


class OrderDetail(Dto):
    order_sha256: str = Sha
    batch_sha256: str = Sha
    intent_sha256: str = Sha
    portfolio_snapshot_sha256: str = Sha
    market: str
    short_code: str
    side: OrderSide
    requested_quantity: str = Unsigned
    reference_close_krw: str = Unsigned
    reference_notional_krw: str = Unsigned
    result_grade: Grade
    current_state: OMSState
    cumulative_filled_quantity: str = Unsigned
    cumulative_fill_notional_krw: str = Unsigned
    remaining_quantity: str = Unsigned
    event_count: str = Unsigned
    auto_resubmit: Literal["FORBIDDEN"] = "FORBIDDEN"
    reconciliation_runs: tuple[ReconciliationReference, ...]


class OrderEventDto(Dto):
    event_sha256: str = Sha
    event_index: str = Unsigned
    source_system: str
    source_event_id: str
    event_type: OMSEventType
    external_order_id: str | None
    resulting_state: OMSState
    cumulative_filled_quantity: str = Unsigned
    cumulative_fill_notional_krw: str = Unsigned


class OrderEventPage(Dto):
    items: tuple[OrderEventDto, ...]
    next_cursor: str | None


class ReconciliationHistoryItem(Dto):
    reconciliation_run_sha256: str = Sha
    reconciliation_input_sha256: str = Sha
    reconciliation_policy_version: Literal["ORDER_RECONCILIATION_V1"]
    created_at: datetime
    finding_count: str = Unsigned
    local_order_count: str = Unsigned
    resolved_unknown_count: str = Unsigned


class ReconciliationHistory(Dto):
    items: tuple[ReconciliationHistoryItem, ...]
    next_cursor: str | None


class ReconciliationDetail(ReconciliationHistoryItem):
    local_order_sha256s: tuple[str, ...]
    batch_sha256s: tuple[str, ...]
    resolved_unknown_order_sha256s: tuple[str, ...]


class ReconciliationFindingDto(Dto):
    finding_index: str = Unsigned
    finding_type: ReconciliationFindingType
    order_sha256: str | None
    external_order_id: str | None
    historical_local_state: OMSState | None
    external_state: OMSState | None
    requested_quantity: str | None
    external_requested_quantity: str | None
    local_filled_quantity: str | None
    external_filled_quantity: str | None
    local_fill_notional_krw: str | None
    external_fill_notional_krw: str | None
    historical_event_count: str | None
    resolution_event_sha256: str | None


class ReconciliationFindingPage(Dto):
    items: tuple[ReconciliationFindingDto, ...]
    next_cursor: str | None
