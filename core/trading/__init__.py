"""Transport-neutral bounded Trading Core; no broker clients live here."""

from core.trading.contracts import (
    BOUNDED_TRADING_CORE_RESULT_GRADE,
    NormalizedExecutionObservation,
    NormalizedExternalOrderSnapshot,
    OMSOrder,
    OMSState,
    OrderSide,
    TradingBatch,
    TradingCoreDefinition,
    TradingIntent,
)
from core.trading.service import (
    append_execution_observation,
    build_trading_batch,
    load_oms_projection,
    reconcile_persisted_orders,
)

__all__ = [
    "BOUNDED_TRADING_CORE_RESULT_GRADE",
    "OMSOrder",
    "OMSState",
    "NormalizedExecutionObservation",
    "NormalizedExternalOrderSnapshot",
    "OrderSide",
    "TradingBatch",
    "TradingCoreDefinition",
    "TradingIntent",
    "append_execution_observation",
    "build_trading_batch",
    "load_oms_projection",
    "reconcile_persisted_orders",
]
