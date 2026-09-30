"""Public Phase 11C Backtest read-model interface."""

from core.read_models.backtest_contracts import (
    MAX_BACKTEST_STEPS,
    MAX_BACKTEST_TOTAL_FILLS,
    MAX_CANONICAL_RESULT_BYTES,
    BacktestDetail,
    BacktestEquity,
    BacktestFillPage,
    BacktestHistory,
    BacktestReadLimitError,
    BacktestStepPage,
)
from core.read_models.backtest_queries import (
    get_backtest_detail,
    get_backtest_equity,
    get_backtest_fills,
    get_backtest_history,
    get_backtest_steps,
)

__all__ = [
    "MAX_BACKTEST_STEPS",
    "MAX_BACKTEST_TOTAL_FILLS",
    "MAX_CANONICAL_RESULT_BYTES",
    "BacktestDetail",
    "BacktestEquity",
    "BacktestFillPage",
    "BacktestHistory",
    "BacktestReadLimitError",
    "BacktestStepPage",
    "get_backtest_detail",
    "get_backtest_equity",
    "get_backtest_fills",
    "get_backtest_history",
    "get_backtest_steps",
]
