"""Read DTOs and explicit safety bounds for Phase 11C Backtests."""

from __future__ import annotations

import re
from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from core.read_models.research_common import ExactRationalValue, SignedExactRationalValue

MAX_BACKTEST_STEPS = 10_000
MAX_BACKTEST_TOTAL_FILLS = 50_000
MAX_CANONICAL_RESULT_BYTES = 64 * 1024 * 1024
_MAX_READ_CHILD_BYTES = MAX_CANONICAL_RESULT_BYTES * 2
_MAX_RANKING_REFERENCES = MAX_BACKTEST_STEPS + 1
_SHA256 = re.compile(r"^[0-9a-f]{64}$")
_UNSIGNED_DECIMAL = re.compile(r"^(0|[1-9][0-9]*)$")
_POSITIVE_DECIMAL = re.compile(r"^[1-9][0-9]*$")
_SYMBOL = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:/+-]*$")
_BACKTEST_HISTORY_PARENT = "published-backtests"


class BacktestReadLimitError(RuntimeError):
    """A validly addressed publication exceeds an explicit read-side bound."""


class BacktestHistoryItem(BaseModel):
    model_config = ConfigDict(frozen=True)

    result_sha256: str = Field(pattern=_SHA256.pattern)
    backtest_id: str
    backtest_version: str
    published_at: datetime
    result_grade: Literal["BOUNDED_SYNTHETIC_BACKTEST"]
    step_count: int = Field(ge=2, le=MAX_BACKTEST_STEPS)
    definition_sha256: str = Field(pattern=_SHA256.pattern)


class BacktestHistory(BaseModel):
    model_config = ConfigDict(frozen=True)

    items: tuple[BacktestHistoryItem, ...]
    next_cursor: str | None


class BacktestRankingRef(BaseModel):
    model_config = ConfigDict(frozen=True)

    ranking_sha256: str = Field(pattern=_SHA256.pattern)
    as_of_date: date


class BacktestDefinitionDto(BaseModel):
    model_config = ConfigDict(frozen=True)

    selection_policy: Literal["TOP_K_INCLUDE_ALL_TIES_V1"]
    top_k: int = Field(ge=1)
    fill_policy: Literal["NEXT_PINNED_DATE_OPEN_CLOSE_V1"]
    cost_policy: Literal["FIXED_ENTRY_EXIT_BPS_V1"]
    entry_cost_bps: str = Field(pattern=_UNSIGNED_DECIMAL.pattern)
    exit_cost_bps: str = Field(pattern=_UNSIGNED_DECIMAL.pattern)
    oos_start_signal_date: date
    ranking_sequence: tuple[BacktestRankingRef, ...]


class BacktestMetricsDto(BaseModel):
    model_config = ConfigDict(frozen=True)

    step_count: int = Field(ge=0, le=MAX_BACKTEST_STEPS)
    selected_count: int = Field(ge=0, le=MAX_BACKTEST_TOTAL_FILLS)
    fill_count: int = Field(ge=0, le=MAX_BACKTEST_TOTAL_FILLS)
    gross_return: SignedExactRationalValue
    cost_total: SignedExactRationalValue
    net_return: SignedExactRationalValue
    max_drawdown: SignedExactRationalValue


class BacktestDetail(BaseModel):
    model_config = ConfigDict(frozen=True)

    result_sha256: str = Field(pattern=_SHA256.pattern)
    backtest_id: str
    backtest_version: str
    definition_sha256: str = Field(pattern=_SHA256.pattern)
    published_at: datetime
    result_grade: Literal["BOUNDED_SYNTHETIC_BACKTEST"]
    step_count: int = Field(ge=2, le=MAX_BACKTEST_STEPS)
    definition: BacktestDefinitionDto
    overall: BacktestMetricsDto
    in_sample: BacktestMetricsDto
    out_of_sample: BacktestMetricsDto


class BacktestStepDto(BaseModel):
    model_config = ConfigDict(frozen=True)

    step_index: int = Field(ge=1, le=MAX_BACKTEST_STEPS)
    signal_ranking_snapshot_sha256: str = Field(pattern=_SHA256.pattern)
    signal_date: date
    execution_ranking_snapshot_sha256: str = Field(pattern=_SHA256.pattern)
    execution_date: date
    split: Literal["IN_SAMPLE", "OUT_OF_SAMPLE"]
    selected_count: int = Field(ge=1, le=MAX_BACKTEST_TOTAL_FILLS)
    fill_count: int = Field(ge=1, le=MAX_BACKTEST_TOTAL_FILLS)
    gross_return: SignedExactRationalValue
    cost: SignedExactRationalValue
    net_return: SignedExactRationalValue
    equity_before: SignedExactRationalValue
    equity_after: SignedExactRationalValue
    cumulative_return: SignedExactRationalValue
    peak_equity: SignedExactRationalValue
    drawdown: SignedExactRationalValue


class BacktestStepPage(BaseModel):
    model_config = ConfigDict(frozen=True)

    items: tuple[BacktestStepDto, ...]
    next_cursor: str | None


class BacktestFillDto(BaseModel):
    model_config = ConfigDict(frozen=True)

    market: str
    short_code: str
    signal_rank: str = Field(pattern=_POSITIVE_DECIMAL.pattern)
    target_weight: ExactRationalValue
    entry_open: str = Field(pattern=_POSITIVE_DECIMAL.pattern)
    exit_close: str = Field(pattern=_POSITIVE_DECIMAL.pattern)
    entry_cost_bps: str = Field(pattern=_UNSIGNED_DECIMAL.pattern)
    exit_cost_bps: str = Field(pattern=_UNSIGNED_DECIMAL.pattern)
    gross_contribution: SignedExactRationalValue
    cost_contribution: SignedExactRationalValue
    net_contribution: SignedExactRationalValue


class BacktestFillPage(BaseModel):
    model_config = ConfigDict(frozen=True)

    items: tuple[BacktestFillDto, ...]
    next_cursor: str | None


class BacktestEquityPoint(BaseModel):
    model_config = ConfigDict(frozen=True)

    sequence_index: int = Field(ge=0, le=MAX_BACKTEST_STEPS)
    label: str | None
    execution_date: date | None
    split: Literal["IN_SAMPLE", "OUT_OF_SAMPLE"] | None
    equity: SignedExactRationalValue
    cumulative_return: SignedExactRationalValue | None
    drawdown: SignedExactRationalValue


class BacktestEquity(BaseModel):
    model_config = ConfigDict(frozen=True)

    items: tuple[BacktestEquityPoint, ...]


__all__ = [
    "MAX_BACKTEST_STEPS",
    "MAX_BACKTEST_TOTAL_FILLS",
    "MAX_CANONICAL_RESULT_BYTES",
    "BacktestDefinitionDto",
    "BacktestDetail",
    "BacktestEquity",
    "BacktestEquityPoint",
    "BacktestFillDto",
    "BacktestFillPage",
    "BacktestHistory",
    "BacktestHistoryItem",
    "BacktestMetricsDto",
    "BacktestRankingRef",
    "BacktestReadLimitError",
    "BacktestStepDto",
    "BacktestStepPage",
    "ExactRationalValue",
    "SignedExactRationalValue",
    "_POSITIVE_DECIMAL",
    "_SHA256",
    "_SYMBOL",
]
