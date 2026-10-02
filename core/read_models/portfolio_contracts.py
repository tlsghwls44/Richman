"""Allowlisted exact Portfolio research DTOs and Web read budgets."""

from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from core.read_models.research_common import ExactRationalValue

MAX_PORTFOLIO_HOLDINGS = 1000
MAX_PORTFOLIO_SECTOR_WEIGHTS = 1000
MAX_PORTFOLIO_DELTAS = 2000
MAX_PORTFOLIO_CANONICAL_BYTES = 8 * 1024 * 1024
MAX_CANONICAL_DECODED_NODES = 100000
MAX_CANONICAL_NESTING_DEPTH = 64
MAX_PORTFOLIO_CHILD_CANONICAL_BYTES = 16 * 1024 * 1024
MAX_PORTFOLIO_LINEAGE_NODES = 512
MAX_PORTFOLIO_AUTHORITY_BYTES_PER_REQUEST = 128 * 1024 * 1024
HISTORY_CANDIDATE_SCAN_LIMIT = 101


class PortfolioReadLimitError(RuntimeError):
    """A Web read budget was exceeded; never truncate authority."""


class Dto(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


type Integer = str
# Every domain integer uses canonical decimal strings, including small counts.
Unsigned = Field(pattern=r"^(0|[1-9][0-9]*)$")
Signed = Field(pattern=r"^(0|-?[1-9][0-9]*)$")
Sha = Field(pattern=r"^[0-9a-f]{64}$")


class PortfolioHistoryItem(Dto):
    portfolio_snapshot_sha256: str = Sha
    portfolio_id: str
    portfolio_version: str
    as_of_date: date
    published_at: datetime
    result_grade: Literal["BOUNDED_RESEARCH_PORTFOLIO"]


class PortfolioHistory(Dto):
    items: tuple[PortfolioHistoryItem, ...]
    next_cursor: str | None


class PortfolioDefinitionDto(Dto):
    definition_sha256: str = Sha
    top_k: str = Unsigned
    initial_cash_krw: str = Unsigned
    minimum_cash_reserve_krw: str = Unsigned
    max_single_name_weight: ExactRationalValue
    max_sector_weight: ExactRationalValue
    max_turnover: ExactRationalValue
    selection_policy_version: str
    capital_policy_version: str
    allocation_policy_version: str
    integer_quantity_policy: str
    cash_reserve_policy: str
    turnover_policy_version: str
    reference_price_policy: Literal["SIGNAL_DATE_CLOSE_REFERENCE_V1"]


class PortfolioConstraintsDto(Dto):
    selected_count: str = Unsigned
    sector_count: str = Unsigned
    delta_count: str = Unsigned
    single_name_cap_met: Literal[True]
    sector_cap_met: Literal[True]
    turnover_cap_met: Literal[True]
    cash_reserve_met: Literal[True]
    equity_conserved: Literal[True]
    all_selected_quantities_positive: Literal[True]
    deterministic_floor_policy_applied: Literal[True]


class PortfolioDetail(PortfolioHistoryItem):
    definition: PortfolioDefinitionDto
    constraint_summary: PortfolioConstraintsDto
    pretrade_equity_krw: str = Unsigned
    previous_cash_krw: str | None = Field(pattern=r"^(0|[1-9][0-9]*)$")
    investable_budget_krw: str = Unsigned
    ideal_target_notional_krw: ExactRationalValue
    ending_cash_krw: str = Unsigned
    cash_weight: ExactRationalValue
    gross_trade_notional_krw: str = Unsigned
    turnover: ExactRationalValue
    holding_count: str = Unsigned
    sector_count: str = Unsigned
    delta_count: str = Unsigned
    ranking_snapshot_sha256: str = Sha
    sector_regime_snapshot_sha256: str = Sha
    previous_portfolio_snapshot_sha256: str | None
    dataset_id: str
    dataset_version: str
    manifest_sha256: str = Sha
    materialization_sha256: str = Sha
    universe_id: str
    universe_version: str


class PortfolioReferenceDto(Dto):
    reference_date: date
    reference_close_krw: str = Unsigned
    daily_evidence_sha256: str = Sha
    reference_price_policy: Literal["SIGNAL_DATE_CLOSE_REFERENCE_V1"] = (
        "SIGNAL_DATE_CLOSE_REFERENCE_V1"
    )


class PortfolioHoldingDto(PortfolioReferenceDto):
    market: str
    short_code: str
    standard_code: str
    signal_rank: str = Unsigned
    source_ranking_entry_sha256: str = Sha
    source_sector_label: str
    sector_assignment_sha256: str = Sha
    target_quantity: str = Unsigned
    holding_value_krw: str = Unsigned
    realized_weight: ExactRationalValue
    holding_sha256: str = Sha


class PortfolioSectorDto(Dto):
    source_sector_label: str
    holding_value_krw: str = Unsigned
    realized_weight: ExactRationalValue
    sector_weight_sha256: str = Sha


class PortfolioDeltaDto(PortfolioReferenceDto):
    market: str
    short_code: str
    current_quantity: str = Unsigned
    target_quantity: str = Unsigned
    quantity_delta: str = Signed
    absolute_delta_notional_krw: str = Unsigned
    delta_sha256: str = Sha


class PortfolioHoldingPage(Dto):
    items: tuple[PortfolioHoldingDto, ...]
    next_cursor: str | None


class PortfolioSectorPage(Dto):
    items: tuple[PortfolioSectorDto, ...]
    next_cursor: str | None


class PortfolioDeltaPage(Dto):
    items: tuple[PortfolioDeltaDto, ...]
    next_cursor: str | None
