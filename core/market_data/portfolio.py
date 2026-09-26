"""Exact, bounded integer portfolio construction from persisted Phase 5/7 authority."""

from __future__ import annotations

import re
from collections import defaultdict
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date
from fractions import Fraction
from math import gcd
from typing import Literal, Self
from uuid import UUID

from pydantic import (
    BaseModel,
    Field,
    ValidationError,
    ValidationInfo,
    field_validator,
    model_validator,
)
from sqlalchemy import func, insert, select, text, update
from sqlalchemy.engine import Connection, Engine

from core.market_data.artifact_store import TemporaryLocalArtifactStore
from core.market_data.backtesting import (
    BacktestAuthorityError,
    RankingSnapshotRef,
    _load_ranking,
)
from core.market_data.canonical import (
    canonical_json_bytes,
    canonical_sha256,
    decode_canonical_json_bytes,
    manifest_sha256,
)
from core.market_data.contracts import ContractModel
from core.market_data.dataset_publication import (
    DatasetMaterialization,
    DatasetPublicationManifest,
    dataset_materialization_sha256,
)
from core.market_data.dataset_publisher import replay_published_dataset
from core.market_data.krx_normalization import (
    KrxDailyNormalizationResult,
    KrxDailyObservation,
    KrxMarket,
    KrxTradeActivity,
)
from core.market_data.persistence import (
    portfolio_holdings,
    portfolio_rebalance_deltas,
    portfolio_snapshots,
    ranking_snapshots,
    sector_regime_snapshots,
)
from core.market_data.ranking import RankingEntry, RankingSnapshot
from core.market_data.sector_regime import (
    SectorRegimeAuthorityError,
    SectorRegimeIntegrityError,
    SectorRegimeSnapshot,
    _derive_sector_regime_snapshot,
)
from core.market_data.sector_regime import (
    _verify_persisted_snapshot as _verify_persisted_sector_snapshot,
)

PORTFOLIO_DEFINITION_CONTRACT_VERSION = "p8-portfolio-definition-v1"
PORTFOLIO_REFERENCE_PRICE_CONTRACT_VERSION = "p8-portfolio-reference-price-v1"
PORTFOLIO_HOLDING_CONTRACT_VERSION = "p8-portfolio-holding-v1"
PORTFOLIO_DELTA_CONTRACT_VERSION = "p8-portfolio-rebalance-delta-v1"
PORTFOLIO_CONSTRAINTS_CONTRACT_VERSION = "p8-portfolio-constraint-summary-v1"
PORTFOLIO_SNAPSHOT_CONTRACT_VERSION = "p8-portfolio-snapshot-v1"
PORTFOLIO_RESULT_GRADE = "BOUNDED_RESEARCH_PORTFOLIO"

_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
_SYMBOL_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:/+-]*$")


def _decode_persisted_canonical_model[PersistedModelT: BaseModel](
    payload: bytes, model_type: type[PersistedModelT]
) -> PersistedModelT:
    """Reconstruct a typed model only from exact, bounded canonical snapshot bytes."""

    decoded = decode_canonical_json_bytes(payload)
    if not isinstance(decoded, Mapping):
        raise ValueError("persisted canonical snapshot must be a JSON object")
    model = model_type.model_validate(decoded, strict=False)
    if canonical_json_bytes(model) != payload:
        raise ValueError("persisted snapshot canonical bytes are not stable")
    return model


def _sha256(value: str, *, field_name: str) -> str:
    if not _SHA256_RE.fullmatch(value):
        raise ValueError(f"{field_name} must be lowercase SHA-256 hex")
    return value


def _symbol(value: str, *, field_name: str) -> str:
    if not value or not _SYMBOL_RE.fullmatch(value):
        raise ValueError(f"{field_name} must be a non-empty symbolic identifier")
    return value


def _reduce_rational(value: object) -> object:
    if not isinstance(value, Mapping):
        return value
    numerator = value.get("numerator")
    denominator = value.get("denominator")
    if type(numerator) is not int or type(denominator) is not int:
        raise ValueError("rational numerator and denominator must be exact integers")
    if denominator <= 0:
        raise ValueError("rational denominator must be positive")
    divisor = gcd(abs(numerator), denominator)
    return {**value, "numerator": numerator // divisor, "denominator": denominator // divisor}


class ExactPortfolioRational(ContractModel):
    """Reduced exact rational used for weights and turnover; floats are rejected."""

    numerator: int = Field(strict=True)
    denominator: int = Field(strict=True, ge=1)

    @model_validator(mode="before")
    @classmethod
    def reduce_input(cls, value: object) -> object:
        return _reduce_rational(value)

    @model_validator(mode="after")
    def validate_reduced_form(self) -> Self:
        if gcd(abs(self.numerator), self.denominator) != 1:
            raise ValueError("rational value must use reduced canonical form")
        return self


def _fraction(value: ExactPortfolioRational) -> Fraction:
    return Fraction(value.numerator, value.denominator)


def _exact(value: Fraction) -> ExactPortfolioRational:
    return ExactPortfolioRational(numerator=value.numerator, denominator=value.denominator)


class PortfolioDefinition(ContractModel):
    """Versioned deterministic construction and constraint policy."""

    contract_version: Literal["p8-portfolio-definition-v1"] = "p8-portfolio-definition-v1"
    portfolio_id: str
    portfolio_version: str
    selection_policy_version: Literal["TOP_K_INCLUDE_ALL_TIES_V1"] = "TOP_K_INCLUDE_ALL_TIES_V1"
    top_k: int = Field(strict=True, ge=1)
    capital_policy_version: Literal["PREVIOUS_EQUITY_OR_INITIAL_CASH_V1"] = (
        "PREVIOUS_EQUITY_OR_INITIAL_CASH_V1"
    )
    initial_cash_krw: int = Field(strict=True, ge=1)
    minimum_cash_reserve_krw: int = Field(strict=True, ge=0)
    allocation_policy_version: Literal["EQUAL_SELECTED_NOTIONAL_V1"] = "EQUAL_SELECTED_NOTIONAL_V1"
    integer_quantity_policy: Literal["FLOOR_TARGET_NOTIONAL_V1"] = "FLOOR_TARGET_NOTIONAL_V1"
    cash_reserve_policy: Literal["MINIMUM_CASH_RESERVE_V1"] = "MINIMUM_CASH_RESERVE_V1"
    max_single_name_weight: ExactPortfolioRational
    max_sector_weight: ExactPortfolioRational
    turnover_policy_version: Literal["GROSS_TRADE_NOTIONAL_OVER_EQUITY_V1"] = (
        "GROSS_TRADE_NOTIONAL_OVER_EQUITY_V1"
    )
    max_turnover: ExactPortfolioRational
    reference_price_policy: Literal["SIGNAL_DATE_CLOSE_REFERENCE_V1"] = (
        "SIGNAL_DATE_CLOSE_REFERENCE_V1"
    )
    result_grade: Literal["BOUNDED_RESEARCH_PORTFOLIO"] = "BOUNDED_RESEARCH_PORTFOLIO"

    @field_validator("portfolio_id", "portfolio_version")
    @classmethod
    def validate_identity(cls, value: str, info: ValidationInfo) -> str:
        return _symbol(value, field_name=info.field_name or "portfolio identity")

    @model_validator(mode="after")
    def validate_policy_bounds(self) -> Self:
        single = _fraction(self.max_single_name_weight)
        sector = _fraction(self.max_sector_weight)
        turnover = _fraction(self.max_turnover)
        if not Fraction(0) < single <= Fraction(1):
            raise ValueError("max_single_name_weight must satisfy 0 < weight <= 1")
        if not Fraction(0) < sector <= Fraction(1):
            raise ValueError("max_sector_weight must satisfy 0 < weight <= 1")
        if turnover < 0:
            raise ValueError("max_turnover must be non-negative")
        if self.minimum_cash_reserve_krw >= self.initial_cash_krw:
            raise ValueError("minimum cash reserve must be less than initial cash")
        return self

    @property
    def definition_sha256(self) -> str:
        return canonical_sha256(self)


class PortfolioReferencePrice(ContractModel):
    """Exact T Daily close evidence used only as a valuation/construction reference."""

    contract_version: Literal["p8-portfolio-reference-price-v1"] = "p8-portfolio-reference-price-v1"
    market: KrxMarket
    short_code: str
    requested_date: date
    session_date: date
    close_krw: int = Field(strict=True, gt=0)
    dataset_id: str
    dataset_version: str
    manifest_sha256: str
    materialization_sha256: str
    daily_capture_id: UUID
    daily_content_sha256: str
    daily_capture_identity_sha256: str
    daily_evidence_sha256: str

    @field_validator("short_code", "dataset_id", "dataset_version")
    @classmethod
    def validate_text(cls, value: str, info: ValidationInfo) -> str:
        if not value or not value.strip():
            raise ValueError(f"{info.field_name or 'identity'} must not be blank")
        return value

    @field_validator(
        "manifest_sha256",
        "materialization_sha256",
        "daily_content_sha256",
        "daily_capture_identity_sha256",
        "daily_evidence_sha256",
    )
    @classmethod
    def validate_hashes(cls, value: str, info: ValidationInfo) -> str:
        return _sha256(value, field_name=info.field_name or "reference price hash")

    @model_validator(mode="after")
    def validate_exact_date(self) -> Self:
        if self.requested_date != self.session_date:
            raise ValueError("reference Daily session_date must equal requested T date")
        return self


class PortfolioHolding(ContractModel):
    """One selected security's exact integer target and source provenance."""

    contract_version: Literal["p8-portfolio-holding-v1"] = "p8-portfolio-holding-v1"
    market: KrxMarket
    short_code: str
    standard_code: str
    signal_rank: int = Field(strict=True, ge=1)
    source_ranking_entry_sha256: str
    source_sector_label: str
    sector_assignment_sha256: str
    reference_price: PortfolioReferencePrice
    target_quantity: int = Field(strict=True, ge=1)
    holding_value_krw: int = Field(strict=True, ge=1)
    realized_weight: ExactPortfolioRational
    holding_sha256: str

    @field_validator("short_code", "standard_code", "source_sector_label")
    @classmethod
    def validate_nonblank(cls, value: str, info: ValidationInfo) -> str:
        if not value or not value.strip():
            raise ValueError(f"{info.field_name or 'holding field'} must not be blank")
        return value

    @field_validator("source_ranking_entry_sha256", "sector_assignment_sha256", "holding_sha256")
    @classmethod
    def validate_hashes(cls, value: str, info: ValidationInfo) -> str:
        return _sha256(value, field_name=info.field_name or "holding hash")

    @model_validator(mode="after")
    def validate_arithmetic_and_identity(self) -> Self:
        if (self.reference_price.market, self.reference_price.short_code) != (
            self.market,
            self.short_code,
        ):
            raise ValueError("holding and reference price security identities differ")
        if self.holding_value_krw != self.target_quantity * self.reference_price.close_krw:
            raise ValueError(
                "holding value must equal integer quantity times exact reference close"
            )
        if _fraction(self.realized_weight) <= 0:
            raise ValueError("holding realized weight must be positive")
        if self.holding_sha256 != _holding_sha256(self):
            raise ValueError("holding SHA-256 differs from canonical holding semantics")
        return self


class PortfolioSectorWeight(ContractModel):
    """Realized target exposure for one opaque Phase 7 source-sector label."""

    source_sector_label: str
    holding_value_krw: int = Field(strict=True, ge=1)
    realized_weight: ExactPortfolioRational

    @field_validator("source_sector_label")
    @classmethod
    def validate_label(cls, value: str) -> str:
        if not value or not value.strip():
            raise ValueError("source sector label must not be blank")
        return value

    @property
    def sector_weight_sha256(self) -> str:
        return canonical_sha256(self)


class PortfolioRebalanceDelta(ContractModel):
    """Desired quantity transition, with no broker or order semantics."""

    contract_version: Literal["p8-portfolio-rebalance-delta-v1"] = "p8-portfolio-rebalance-delta-v1"
    market: KrxMarket
    short_code: str
    current_quantity: int = Field(strict=True, ge=0)
    target_quantity: int = Field(strict=True, ge=0)
    quantity_delta: int = Field(strict=True)
    reference_price: PortfolioReferencePrice
    absolute_delta_notional_krw: int = Field(strict=True, ge=0)
    delta_sha256: str

    @field_validator("short_code")
    @classmethod
    def validate_short_code(cls, value: str) -> str:
        if not value or not value.strip():
            raise ValueError("short_code must not be blank")
        return value

    @field_validator("delta_sha256")
    @classmethod
    def validate_hash(cls, value: str) -> str:
        return _sha256(value, field_name="delta_sha256")

    @model_validator(mode="after")
    def validate_delta(self) -> Self:
        if (self.reference_price.market, self.reference_price.short_code) != (
            self.market,
            self.short_code,
        ):
            raise ValueError("delta and reference price security identities differ")
        if self.quantity_delta != self.target_quantity - self.current_quantity:
            raise ValueError("quantity delta must equal target less current quantity")
        expected_notional = abs(self.quantity_delta) * self.reference_price.close_krw
        if self.absolute_delta_notional_krw != expected_notional:
            raise ValueError("absolute delta notional must use the exact T reference close")
        if self.delta_sha256 != _delta_sha256(self):
            raise ValueError("delta SHA-256 differs from canonical transition semantics")
        return self


class PortfolioConstraintSummary(ContractModel):
    """Explicit PASS results for all v1 constraints and the no-optimizer policy."""

    contract_version: Literal["p8-portfolio-constraint-summary-v1"] = (
        "p8-portfolio-constraint-summary-v1"
    )
    selected_count: int = Field(strict=True, ge=1)
    sector_count: int = Field(strict=True, ge=1)
    delta_count: int = Field(strict=True, ge=1)
    single_name_cap_met: Literal[True] = True
    sector_cap_met: Literal[True] = True
    turnover_cap_met: Literal[True] = True
    cash_reserve_met: Literal[True] = True
    equity_conserved: Literal[True] = True
    all_selected_quantities_positive: Literal[True] = True
    deterministic_floor_policy_applied: Literal[True] = True

    @property
    def constraint_summary_sha256(self) -> str:
        return canonical_sha256(self)


class PortfolioSnapshot(ContractModel):
    """Complete immutable bounded portfolio construction and target transition."""

    contract_version: Literal["p8-portfolio-snapshot-v1"] = "p8-portfolio-snapshot-v1"
    portfolio_id: str
    portfolio_version: str
    ranking_snapshot_sha256: str
    sector_regime_snapshot_sha256: str
    previous_portfolio_snapshot_sha256: str | None
    as_of_date: date
    dataset_id: str
    dataset_version: str
    manifest_sha256: str
    materialization_sha256: str
    universe_id: str
    universe_version: str
    definition: PortfolioDefinition
    definition_sha256: str
    reference_price_policy: Literal["SIGNAL_DATE_CLOSE_REFERENCE_V1"]
    capital_policy_version: Literal["PREVIOUS_EQUITY_OR_INITIAL_CASH_V1"]
    selection_policy_version: Literal["TOP_K_INCLUDE_ALL_TIES_V1"]
    allocation_policy_version: Literal["EQUAL_SELECTED_NOTIONAL_V1"]
    integer_quantity_policy: Literal["FLOOR_TARGET_NOTIONAL_V1"]
    cash_reserve_policy: Literal["MINIMUM_CASH_RESERVE_V1"]
    turnover_policy_version: Literal["GROSS_TRADE_NOTIONAL_OVER_EQUITY_V1"]
    previous_cash_krw: int | None = Field(strict=True, ge=0)
    pretrade_equity_krw: int = Field(strict=True, gt=0)
    investable_budget_krw: int = Field(strict=True, ge=0)
    ideal_target_notional_krw: ExactPortfolioRational
    selected_count: int = Field(strict=True, ge=1)
    holdings: tuple[PortfolioHolding, ...]
    ending_cash_krw: int = Field(strict=True, ge=0)
    cash_weight: ExactPortfolioRational
    sector_weights: tuple[PortfolioSectorWeight, ...]
    rebalance_deltas: tuple[PortfolioRebalanceDelta, ...]
    gross_trade_notional_krw: int = Field(strict=True, ge=0)
    turnover: ExactPortfolioRational
    constraint_summary: PortfolioConstraintSummary
    result_grade: Literal["BOUNDED_RESEARCH_PORTFOLIO"] = "BOUNDED_RESEARCH_PORTFOLIO"
    portfolio_snapshot_sha256: str

    @field_validator(
        "ranking_snapshot_sha256",
        "sector_regime_snapshot_sha256",
        "definition_sha256",
        "manifest_sha256",
        "materialization_sha256",
        "portfolio_snapshot_sha256",
    )
    @classmethod
    def validate_hashes(cls, value: str, info: ValidationInfo) -> str:
        return _sha256(value, field_name=info.field_name or "portfolio hash")

    @field_validator("previous_portfolio_snapshot_sha256")
    @classmethod
    def validate_optional_previous_hash(cls, value: str | None) -> str | None:
        return None if value is None else _sha256(value, field_name="previous portfolio SHA-256")

    @field_validator("dataset_id", "dataset_version", "universe_id", "universe_version")
    @classmethod
    def validate_lineage_identity(cls, value: str, info: ValidationInfo) -> str:
        return _symbol(value, field_name=info.field_name or "portfolio lineage")

    @field_validator("holdings")
    @classmethod
    def sort_holdings(cls, values: tuple[PortfolioHolding, ...]) -> tuple[PortfolioHolding, ...]:
        return tuple(sorted(values, key=lambda item: (item.market.value, item.short_code)))

    @field_validator("sector_weights")
    @classmethod
    def sort_sector_weights(
        cls, values: tuple[PortfolioSectorWeight, ...]
    ) -> tuple[PortfolioSectorWeight, ...]:
        return tuple(sorted(values, key=lambda item: item.source_sector_label))

    @field_validator("rebalance_deltas")
    @classmethod
    def sort_deltas(
        cls, values: tuple[PortfolioRebalanceDelta, ...]
    ) -> tuple[PortfolioRebalanceDelta, ...]:
        return tuple(sorted(values, key=lambda item: (item.market.value, item.short_code)))

    @model_validator(mode="after")
    def validate_snapshot(self) -> Self:
        try:
            fresh = PortfolioDefinition.model_validate(self.definition.model_dump(mode="python"))
        except ValidationError as exc:
            raise ValueError("PortfolioDefinition failed fresh reconstruction") from exc
        if fresh != self.definition or self.definition_sha256 != self.definition.definition_sha256:
            raise ValueError("portfolio definition identity changed")
        if self.portfolio_id != self.definition.portfolio_id:
            raise ValueError("portfolio identity differs from its definition")
        if self.portfolio_version != self.definition.portfolio_version:
            raise ValueError("portfolio version differs from its definition")
        if self.reference_price_policy != self.definition.reference_price_policy:
            raise ValueError("reference price policy differs from the definition")
        if self.capital_policy_version != self.definition.capital_policy_version:
            raise ValueError("capital policy differs from the definition")
        if self.selection_policy_version != self.definition.selection_policy_version:
            raise ValueError("selection policy differs from the definition")
        if self.allocation_policy_version != self.definition.allocation_policy_version:
            raise ValueError("allocation policy differs from the definition")
        if self.integer_quantity_policy != self.definition.integer_quantity_policy:
            raise ValueError("integer quantity policy differs from the definition")
        if self.cash_reserve_policy != self.definition.cash_reserve_policy:
            raise ValueError("cash reserve policy differs from the definition")
        if self.turnover_policy_version != self.definition.turnover_policy_version:
            raise ValueError("turnover policy differs from the definition")
        if len(self.holdings) != self.selected_count:
            raise ValueError("all selected Ranking members require a positive integer holding")
        holding_keys = [(item.market, item.short_code) for item in self.holdings]
        delta_keys = [(item.market, item.short_code) for item in self.rebalance_deltas]
        if len(holding_keys) != len(set(holding_keys)) or len(delta_keys) != len(set(delta_keys)):
            raise ValueError("duplicate holding or rebalance delta is forbidden")
        if not set(holding_keys).issubset(set(delta_keys)):
            raise ValueError("every target holding requires a rebalance delta")
        if {
            key
            for key, item in zip(delta_keys, self.rebalance_deltas, strict=True)
            if item.target_quantity
        } != set(holding_keys):
            raise ValueError("positive delta targets must equal the persisted target holdings")
        if any(
            item.reference_price.requested_date != self.as_of_date
            or item.reference_price.manifest_sha256 != self.manifest_sha256
            or item.reference_price.materialization_sha256 != self.materialization_sha256
            for item in self.rebalance_deltas
        ):
            raise ValueError("all prices must be exact-date evidence from the pinned replay")
        if any(item.reference_price.requested_date != self.as_of_date for item in self.holdings):
            raise ValueError("holding reference prices must use the Ranking signal date")

        holding_value = sum(item.holding_value_krw for item in self.holdings)
        if self.ending_cash_krw + holding_value != self.pretrade_equity_krw:
            raise ValueError("holdings value plus cash must exactly conserve pretrade equity")
        if self.investable_budget_krw != (
            self.pretrade_equity_krw - self.definition.minimum_cash_reserve_krw
        ):
            raise ValueError("investable budget must equal equity less the cash reserve")
        if self.ending_cash_krw < self.definition.minimum_cash_reserve_krw:
            raise ValueError("ending cash is below the required minimum reserve")
        if self.pretrade_equity_krw <= self.definition.minimum_cash_reserve_krw:
            raise ValueError("cash reserve must be less than pretrade equity")
        ideal = Fraction(self.investable_budget_krw, self.selected_count)
        if _fraction(self.ideal_target_notional_krw) != ideal:
            raise ValueError("ideal equal selected notional differs from exact budget divided by N")
        for holding in self.holdings:
            expected_quantity = ideal.numerator // (
                ideal.denominator * holding.reference_price.close_krw
            )
            if expected_quantity <= 0 or holding.target_quantity != expected_quantity:
                raise ValueError("holding quantity differs from deterministic floor allocation")
            if _fraction(holding.realized_weight) != Fraction(
                holding.holding_value_krw, self.pretrade_equity_krw
            ):
                raise ValueError("realized holding weight must be exact value over equity")
            if _fraction(holding.realized_weight) > _fraction(
                self.definition.max_single_name_weight
            ):
                raise ValueError("single-name realized weight exceeds its cap")
        exact_cash_weight = Fraction(self.ending_cash_krw, self.pretrade_equity_krw)
        if _fraction(self.cash_weight) != exact_cash_weight:
            raise ValueError("cash weight must equal exact ending cash over pretrade equity")
        if (
            sum((_fraction(item.realized_weight) for item in self.holdings), Fraction(0))
            + exact_cash_weight
            != 1
        ):
            raise ValueError("realized holding weights plus cash weight must equal exactly one")

        expected_sectors: dict[str, int] = defaultdict(int)
        for holding in self.holdings:
            expected_sectors[holding.source_sector_label] += holding.holding_value_krw
        if len(self.sector_weights) != len(expected_sectors):
            raise ValueError("sector weight coverage differs from target holdings")
        for item in self.sector_weights:
            sector_value = expected_sectors.get(item.source_sector_label)
            if sector_value is None or sector_value != item.holding_value_krw:
                raise ValueError("sector weight value differs from exact source-label holdings")
            if _fraction(item.realized_weight) != Fraction(sector_value, self.pretrade_equity_krw):
                raise ValueError("sector realized weight must be exact sector value over equity")
            if _fraction(item.realized_weight) > _fraction(self.definition.max_sector_weight):
                raise ValueError("source-sector realized weight exceeds its cap")

        gross = 0
        for delta in self.rebalance_deltas:
            gross += delta.absolute_delta_notional_krw
            matching = next(
                (
                    item
                    for item in self.holdings
                    if (item.market, item.short_code) == (delta.market, delta.short_code)
                ),
                None,
            )
            if matching is not None and matching.target_quantity != delta.target_quantity:
                raise ValueError("delta target quantity differs from the portfolio holding")
        if gross != self.gross_trade_notional_krw:
            raise ValueError("gross trade notional differs from exact absolute delta sum")
        exact_turnover = Fraction(gross, self.pretrade_equity_krw)
        if _fraction(self.turnover) != exact_turnover:
            raise ValueError("turnover must equal exact gross delta notional over equity")
        if exact_turnover > _fraction(self.definition.max_turnover):
            raise ValueError("turnover exceeds the configured cap")

        if self.previous_portfolio_snapshot_sha256 is None:
            if self.previous_cash_krw is not None:
                raise ValueError("genesis portfolio cannot contain previous cash")
            if self.pretrade_equity_krw != self.definition.initial_cash_krw:
                raise ValueError("genesis pretrade equity must equal configured initial cash")
            if any(item.current_quantity != 0 for item in self.rebalance_deltas):
                raise ValueError("genesis current quantities must all be zero")
        else:
            if self.previous_cash_krw is None:
                raise ValueError("successor portfolio requires exact persisted previous cash")
            marked_value = sum(
                item.current_quantity * item.reference_price.close_krw
                for item in self.rebalance_deltas
            )
            if self.pretrade_equity_krw != self.previous_cash_krw + marked_value:
                raise ValueError(
                    "successor equity must reprice previous holdings at current T closes"
                )

        if self.constraint_summary.selected_count != self.selected_count:
            raise ValueError("constraint summary selected count differs from the portfolio")
        if self.constraint_summary.sector_count != len(self.sector_weights):
            raise ValueError("constraint summary sector count differs from the portfolio")
        if self.constraint_summary.delta_count != len(self.rebalance_deltas):
            raise ValueError("constraint summary delta count differs from the portfolio")
        if self.portfolio_snapshot_sha256 != _snapshot_sha256(self):
            raise ValueError("portfolio snapshot SHA-256 differs from canonical semantics")
        return self


def _holding_sha256(holding: PortfolioHolding | Mapping[str, object]) -> str:
    if isinstance(holding, PortfolioHolding):
        semantic = holding.model_dump(mode="python", exclude={"holding_sha256"})
    else:
        semantic = {
            "contract_version": PORTFOLIO_HOLDING_CONTRACT_VERSION,
            **holding,
        }
    return canonical_sha256(semantic)


def _delta_sha256(delta: PortfolioRebalanceDelta | Mapping[str, object]) -> str:
    if isinstance(delta, PortfolioRebalanceDelta):
        semantic = delta.model_dump(mode="python", exclude={"delta_sha256"})
    else:
        semantic = {
            "contract_version": PORTFOLIO_DELTA_CONTRACT_VERSION,
            **delta,
        }
    return canonical_sha256(semantic)


def _snapshot_sha256(snapshot: PortfolioSnapshot | Mapping[str, object]) -> str:
    if isinstance(snapshot, PortfolioSnapshot):
        semantic = snapshot.model_dump(mode="python", exclude={"portfolio_snapshot_sha256"})
    else:
        semantic = {
            "contract_version": PORTFOLIO_SNAPSHOT_CONTRACT_VERSION,
            **snapshot,
        }
    return canonical_sha256(semantic)


class PortfolioAuthorityError(RuntimeError):
    """Persisted Ranking/Sector authority, replay, or exact-date price failed."""


class PortfolioConstraintError(RuntimeError):
    """Deterministic floor allocation violates a configured portfolio constraint."""


class PortfolioConflictError(RuntimeError):
    """A portfolio ID/version/date already names different immutable semantics."""


class PortfolioIntegrityError(RuntimeError):
    """Persisted Portfolio snapshot or child rows differ from canonical semantics."""


@dataclass(frozen=True, slots=True)
class PortfolioPublicationResult:
    snapshot: PortfolioSnapshot
    reused: bool


def _fresh_definition(value: PortfolioDefinition) -> PortfolioDefinition:
    if not isinstance(value, PortfolioDefinition):
        raise TypeError("definition must be a versioned PortfolioDefinition")
    try:
        fresh = PortfolioDefinition.model_validate(value.model_dump(mode="python"))
    except ValidationError:
        raise
    if fresh != value:
        raise ValueError("PortfolioDefinition changed during fresh reconstruction")
    return fresh


def _select_entries(ranking: RankingSnapshot, *, top_k: int) -> tuple[RankingEntry, ...]:
    selected = tuple(entry for entry in ranking.entries if entry.rank <= top_k)
    if not selected:
        raise PortfolioConstraintError("TOP_K_INCLUDE_ALL_TIES_V1 selected no Ranking entries")
    return selected


def _reference_prices(
    *,
    ranking: RankingSnapshot,
    materialization: DatasetMaterialization,
    manifest_digest: str,
    materialization_digest: str,
    needed_keys: set[tuple[KrxMarket, str]],
) -> dict[tuple[KrxMarket, str], PortfolioReferencePrice]:
    exact_rows: dict[
        tuple[KrxMarket, str], tuple[KrxDailyObservation, KrxDailyNormalizationResult]
    ] = {}
    for result in materialization.krx_daily:
        requested_date = result.lineage.requested_business_date
        if requested_date != ranking.as_of_date:
            continue
        for observation in result.observations:
            if observation.session_date != ranking.as_of_date:
                raise PortfolioAuthorityError("Daily session_date differs from exact Ranking date")
            key = (result.market, observation.short_code)
            if key in exact_rows:
                raise PortfolioAuthorityError("duplicate exact-date Daily security evidence")
            exact_rows[key] = (observation, result)

    missing = needed_keys - set(exact_rows)
    if missing:
        raise PortfolioAuthorityError("required security is missing exact-date T Daily evidence")

    prices: dict[tuple[KrxMarket, str], PortfolioReferencePrice] = {}
    pin = ranking.pinned_dataset
    for key in sorted(needed_keys, key=lambda item: (item[0].value, item[1])):
        observation, result = exact_rows[key]
        if observation.trade_activity is not KrxTradeActivity.TRADED:
            raise PortfolioAuthorityError("NO_TRADE Daily state cannot price a Portfolio target")
        if observation.status_annotation is not None or observation.close <= 0:
            raise PortfolioAuthorityError("invalid Daily source state or non-positive close")
        lineage = result.lineage
        capture_identity_sha = canonical_sha256(
            {
                "kind": "KRX_DAILY",
                "dataset": pin.dataset,
                "market": result.market,
                "requested_business_date": lineage.requested_business_date,
                "resource": lineage.resource,
                "capture_id": lineage.capture_id,
                "content_sha256": lineage.content_sha256,
                "content_length": lineage.content_length,
                "normalization_version": lineage.normalization_version,
                "validation_rule_set_fingerprint": lineage.validation_rule_set_fingerprint,
            }
        )
        evidence_sha = canonical_sha256(
            {
                "policy": "SIGNAL_DATE_CLOSE_REFERENCE_V1",
                "pinned_dataset": pin,
                "manifest_sha256": manifest_digest,
                "materialization_sha256": materialization_digest,
                "daily_capture_identity_sha256": capture_identity_sha,
                "market": result.market,
                "requested_date": ranking.as_of_date,
                "session_date": observation.session_date,
                "observation": observation,
            }
        )
        prices[key] = PortfolioReferencePrice(
            market=result.market,
            short_code=observation.short_code,
            requested_date=ranking.as_of_date,
            session_date=observation.session_date,
            close_krw=observation.close,
            dataset_id=pin.dataset.dataset_id,
            dataset_version=pin.dataset.dataset_version,
            manifest_sha256=manifest_digest,
            materialization_sha256=materialization_digest,
            daily_capture_id=lineage.capture_id,
            daily_content_sha256=lineage.content_sha256,
            daily_capture_identity_sha256=capture_identity_sha,
            daily_evidence_sha256=evidence_sha,
        )
    return prices


def _validate_previous_lineage(
    *,
    previous: PortfolioSnapshot | None,
    ranking: RankingSnapshot,
    definition: PortfolioDefinition,
) -> None:
    if previous is None:
        return
    if previous.portfolio_id != definition.portfolio_id:
        raise PortfolioAuthorityError("previous Portfolio is outside this portfolio lineage")
    if previous.as_of_date >= ranking.as_of_date:
        raise PortfolioAuthorityError("previous Portfolio date must precede current Ranking date")
    if (
        previous.dataset_id != ranking.pinned_dataset.dataset.dataset_id
        or previous.universe_id != ranking.universe.universe_id
    ):
        raise PortfolioAuthorityError(
            "previous Portfolio is incompatible with current data lineage"
        )


def _derive_portfolio_snapshot(
    *,
    ranking: RankingSnapshot,
    sector_regime: SectorRegimeSnapshot,
    definition: PortfolioDefinition,
    prices: Mapping[tuple[KrxMarket, str], PortfolioReferencePrice],
    previous: PortfolioSnapshot | None,
    previous_portfolio_snapshot_sha256: str | None,
    manifest_digest: str,
    materialization_digest: str,
) -> PortfolioSnapshot:
    """Derive integer targets and deltas from already revalidated persisted authority."""

    if sector_regime.ranking_snapshot_sha256 != _ranking_sha256(ranking):
        raise PortfolioAuthorityError("Sector/Regime snapshot is not bound to exact Ranking SHA")
    if sector_regime.as_of_date != ranking.as_of_date:
        raise PortfolioAuthorityError("Ranking and Sector/Regime as_of_date differ")
    if (previous is None) != (previous_portfolio_snapshot_sha256 is None):
        raise PortfolioAuthorityError(
            "previous Portfolio object and exact SHA must be supplied together"
        )
    if (
        previous is not None
        and previous.portfolio_snapshot_sha256 != previous_portfolio_snapshot_sha256
    ):
        raise PortfolioAuthorityError("previous Portfolio SHA differs from its persisted snapshot")
    _validate_previous_lineage(previous=previous, ranking=ranking, definition=definition)

    selected = _select_entries(ranking, top_k=definition.top_k)
    selected_keys = {(item.market, item.short_code) for item in selected}
    assignment_by_key = {(item.market, item.short_code): item for item in sector_regime.assignments}
    if set(assignment_by_key) != {(item.market, item.short_code) for item in ranking.entries}:
        raise PortfolioAuthorityError(
            "Sector/Regime assignments do not cover exact Ranking entries"
        )
    for entry in selected:
        assignment = assignment_by_key.get((entry.market, entry.short_code))
        if assignment is None or assignment.ranking_entry_sha256 != entry.entry_sha256:
            raise PortfolioAuthorityError(
                "selected member lacks its exact source-sector assignment"
            )

    previous_holdings = (
        {}
        if previous is None
        else {(item.market, item.short_code): item for item in previous.holdings}
    )
    needed_keys = selected_keys | set(previous_holdings)
    if needed_keys - set(prices):
        raise PortfolioAuthorityError(
            "caller or derivation omitted required exact T reference prices"
        )

    if previous is None:
        pretrade_equity = definition.initial_cash_krw
        previous_cash = None
    else:
        previous_cash = previous.ending_cash_krw
        marked_value = sum(
            item.target_quantity * prices[key].close_krw for key, item in previous_holdings.items()
        )
        pretrade_equity = previous_cash + marked_value
    reserve = definition.minimum_cash_reserve_krw
    if reserve >= pretrade_equity:
        raise PortfolioConstraintError("minimum cash reserve must be less than pretrade equity")
    investable = pretrade_equity - reserve
    ideal_notional = Fraction(investable, len(selected))

    holding_values: list[PortfolioHolding] = []
    for entry in selected:
        key = (entry.market, entry.short_code)
        price = prices[key]
        quantity = ideal_notional.numerator // (ideal_notional.denominator * price.close_krw)
        if quantity <= 0:
            raise PortfolioConstraintError(
                "selected Ranking member floors to zero shares; revise capital, "
                "top_k, or constraints"
            )
        value = quantity * price.close_krw
        assignment = assignment_by_key[key]
        payload = {
            "market": entry.market,
            "short_code": entry.short_code,
            "standard_code": assignment.standard_code,
            "signal_rank": entry.rank,
            "source_ranking_entry_sha256": entry.entry_sha256,
            "source_sector_label": assignment.source_sector_label,
            "sector_assignment_sha256": assignment.assignment_sha256,
            "reference_price": price,
            "target_quantity": quantity,
            "holding_value_krw": value,
            "realized_weight": _exact(Fraction(value, pretrade_equity)),
        }
        holding_values.append(
            PortfolioHolding.model_validate({**payload, "holding_sha256": _holding_sha256(payload)})
        )

    holdings_by_key = {(item.market, item.short_code): item for item in holding_values}
    target_notional = sum(item.holding_value_krw for item in holding_values)
    ending_cash = pretrade_equity - target_notional
    if target_notional + reserve > pretrade_equity or ending_cash < reserve:
        raise PortfolioConstraintError("integer floor targets overspend or breach cash reserve")
    if target_notional + ending_cash != pretrade_equity:
        raise PortfolioConstraintError("integer portfolio accounting failed exact conservation")

    for holding in holding_values:
        if _fraction(holding.realized_weight) > _fraction(definition.max_single_name_weight):
            raise PortfolioConstraintError("single-name realized weight exceeds configured cap")
    sector_values: dict[str, int] = defaultdict(int)
    for holding in holding_values:
        sector_values[holding.source_sector_label] += holding.holding_value_krw
    sector_weights: list[PortfolioSectorWeight] = []
    for label, value in sector_values.items():
        weight = Fraction(value, pretrade_equity)
        if weight > _fraction(definition.max_sector_weight):
            raise PortfolioConstraintError("source-sector realized weight exceeds configured cap")
        sector_weights.append(
            PortfolioSectorWeight(
                source_sector_label=label,
                holding_value_krw=value,
                realized_weight=_exact(weight),
            )
        )

    deltas: list[PortfolioRebalanceDelta] = []
    for key in sorted(needed_keys, key=lambda item: (item[0].value, item[1])):
        current = previous_holdings[key].target_quantity if key in previous_holdings else 0
        target = holdings_by_key[key].target_quantity if key in holdings_by_key else 0
        quantity_delta = target - current
        price = prices[key]
        delta_payload = {
            "market": key[0],
            "short_code": key[1],
            "current_quantity": current,
            "target_quantity": target,
            "quantity_delta": quantity_delta,
            "reference_price": price,
            "absolute_delta_notional_krw": abs(quantity_delta) * price.close_krw,
        }
        deltas.append(
            PortfolioRebalanceDelta.model_validate(
                {**delta_payload, "delta_sha256": _delta_sha256(delta_payload)}
            )
        )
    gross = sum(item.absolute_delta_notional_krw for item in deltas)
    turnover = Fraction(gross, pretrade_equity)
    if turnover > _fraction(definition.max_turnover):
        raise PortfolioConstraintError("gross trade notional turnover exceeds configured cap")

    constraint_summary = PortfolioConstraintSummary(
        selected_count=len(selected),
        sector_count=len(sector_weights),
        delta_count=len(deltas),
    )
    fields: dict[str, object] = {
        "portfolio_id": definition.portfolio_id,
        "portfolio_version": definition.portfolio_version,
        "ranking_snapshot_sha256": _ranking_sha256(ranking),
        "sector_regime_snapshot_sha256": sector_regime.sector_regime_snapshot_sha256,
        "previous_portfolio_snapshot_sha256": previous_portfolio_snapshot_sha256,
        "as_of_date": ranking.as_of_date,
        "dataset_id": ranking.pinned_dataset.dataset.dataset_id,
        "dataset_version": ranking.pinned_dataset.dataset.dataset_version,
        "manifest_sha256": manifest_digest,
        "materialization_sha256": materialization_digest,
        "universe_id": ranking.universe.universe_id,
        "universe_version": ranking.universe.universe_version,
        "definition": definition,
        "definition_sha256": definition.definition_sha256,
        "reference_price_policy": definition.reference_price_policy,
        "capital_policy_version": definition.capital_policy_version,
        "selection_policy_version": definition.selection_policy_version,
        "allocation_policy_version": definition.allocation_policy_version,
        "integer_quantity_policy": definition.integer_quantity_policy,
        "cash_reserve_policy": definition.cash_reserve_policy,
        "turnover_policy_version": definition.turnover_policy_version,
        "previous_cash_krw": previous_cash,
        "pretrade_equity_krw": pretrade_equity,
        "investable_budget_krw": investable,
        "ideal_target_notional_krw": _exact(ideal_notional),
        "selected_count": len(selected),
        "holdings": tuple(
            sorted(holding_values, key=lambda item: (item.market.value, item.short_code))
        ),
        "ending_cash_krw": ending_cash,
        "cash_weight": _exact(Fraction(ending_cash, pretrade_equity)),
        "sector_weights": tuple(sorted(sector_weights, key=lambda item: item.source_sector_label)),
        "rebalance_deltas": tuple(
            sorted(deltas, key=lambda item: (item.market.value, item.short_code))
        ),
        "gross_trade_notional_krw": gross,
        "turnover": _exact(turnover),
        "constraint_summary": constraint_summary,
        "result_grade": PORTFOLIO_RESULT_GRADE,
    }
    return PortfolioSnapshot.model_validate(
        {**fields, "portfolio_snapshot_sha256": _snapshot_sha256(fields)}
    )


def _ranking_sha256(ranking: RankingSnapshot) -> str:
    return ranking.ranking_snapshot_sha256


def _reference_to_dict(item: PortfolioReferencePrice) -> dict[str, object]:
    return item.model_dump(mode="python")


def _snapshot_values(snapshot: PortfolioSnapshot) -> dict[str, object]:
    return {
        "portfolio_snapshot_sha256": snapshot.portfolio_snapshot_sha256,
        "portfolio_id": snapshot.portfolio_id,
        "portfolio_version": snapshot.portfolio_version,
        "as_of_date": snapshot.as_of_date,
        "definition_sha256": snapshot.definition_sha256,
        "canonical_definition": canonical_json_bytes(snapshot.definition),
        "ranking_snapshot_sha256": snapshot.ranking_snapshot_sha256,
        "sector_regime_snapshot_sha256": snapshot.sector_regime_snapshot_sha256,
        "previous_portfolio_snapshot_sha256": snapshot.previous_portfolio_snapshot_sha256,
        "dataset_id": snapshot.dataset_id,
        "dataset_version": snapshot.dataset_version,
        "manifest_sha256": snapshot.manifest_sha256,
        "materialization_sha256": snapshot.materialization_sha256,
        "universe_id": snapshot.universe_id,
        "universe_version": snapshot.universe_version,
        "pretrade_equity_krw": str(snapshot.pretrade_equity_krw),
        "previous_cash_krw": (
            None if snapshot.previous_cash_krw is None else str(snapshot.previous_cash_krw)
        ),
        "investable_budget_krw": str(snapshot.investable_budget_krw),
        "ending_cash_krw": str(snapshot.ending_cash_krw),
        "cash_weight_numerator": str(snapshot.cash_weight.numerator),
        "cash_weight_denominator": str(snapshot.cash_weight.denominator),
        "gross_trade_notional_krw": str(snapshot.gross_trade_notional_krw),
        "turnover_numerator": str(snapshot.turnover.numerator),
        "turnover_denominator": str(snapshot.turnover.denominator),
        "holding_count": len(snapshot.holdings),
        "delta_count": len(snapshot.rebalance_deltas),
        "result_grade": snapshot.result_grade,
        "canonical_snapshot": canonical_json_bytes(snapshot),
    }


def _holding_values(snapshot: PortfolioSnapshot, holding: PortfolioHolding) -> dict[str, object]:
    reference = holding.reference_price
    return {
        "portfolio_snapshot_sha256": snapshot.portfolio_snapshot_sha256,
        "ranking_snapshot_sha256": snapshot.ranking_snapshot_sha256,
        "sector_regime_snapshot_sha256": snapshot.sector_regime_snapshot_sha256,
        "market": holding.market.value,
        "short_code": holding.short_code,
        "standard_code": holding.standard_code,
        "signal_rank": holding.signal_rank,
        "source_ranking_entry_sha256": holding.source_ranking_entry_sha256,
        "source_sector_label": holding.source_sector_label,
        "sector_assignment_sha256": holding.sector_assignment_sha256,
        "reference_close_krw": str(reference.close_krw),
        "daily_evidence_sha256": reference.daily_evidence_sha256,
        "target_quantity": str(holding.target_quantity),
        "holding_value_krw": str(holding.holding_value_krw),
        "realized_weight_numerator": str(holding.realized_weight.numerator),
        "realized_weight_denominator": str(holding.realized_weight.denominator),
        "holding_sha256": holding.holding_sha256,
        "canonical_holding": canonical_json_bytes(holding),
    }


def _delta_values(snapshot: PortfolioSnapshot, delta: PortfolioRebalanceDelta) -> dict[str, object]:
    return {
        "portfolio_snapshot_sha256": snapshot.portfolio_snapshot_sha256,
        "previous_portfolio_snapshot_sha256": (
            snapshot.previous_portfolio_snapshot_sha256 if delta.current_quantity > 0 else None
        ),
        "market": delta.market.value,
        "short_code": delta.short_code,
        "current_quantity": str(delta.current_quantity),
        "target_quantity": str(delta.target_quantity),
        "quantity_delta": str(delta.quantity_delta),
        "reference_close_krw": str(delta.reference_price.close_krw),
        "daily_evidence_sha256": delta.reference_price.daily_evidence_sha256,
        "absolute_delta_notional_krw": str(delta.absolute_delta_notional_krw),
        "delta_sha256": delta.delta_sha256,
        "canonical_delta": canonical_json_bytes(delta),
    }


def _verify_persisted_snapshot(connection: Connection, snapshot: PortfolioSnapshot) -> None:
    row = (
        connection.execute(
            select(portfolio_snapshots).where(
                portfolio_snapshots.c.portfolio_snapshot_sha256
                == snapshot.portfolio_snapshot_sha256
            )
        )
        .mappings()
        .one_or_none()
    )
    if row is None or row["publication_state"] != "PUBLISHED" or row["published_at"] is None:
        raise PortfolioIntegrityError("published Portfolio snapshot is missing")
    expected = _snapshot_values(snapshot)
    expected["publication_state"] = "PUBLISHED"
    if any(row[key] != value for key, value in expected.items()):
        raise PortfolioIntegrityError("persisted Portfolio snapshot differs from canonical result")
    for table, order_by, expected_values, label in (
        (
            portfolio_holdings,
            (portfolio_holdings.c.market, portfolio_holdings.c.short_code),
            [_holding_values(snapshot, item) for item in snapshot.holdings],
            "holdings",
        ),
        (
            portfolio_rebalance_deltas,
            (portfolio_rebalance_deltas.c.market, portfolio_rebalance_deltas.c.short_code),
            [_delta_values(snapshot, item) for item in snapshot.rebalance_deltas],
            "rebalance deltas",
        ),
    ):
        actual = (
            connection.execute(
                select(table)
                .where(table.c.portfolio_snapshot_sha256 == snapshot.portfolio_snapshot_sha256)
                .order_by(*order_by)
            )
            .mappings()
            .all()
        )
        if len(actual) != len(expected_values) or any(
            any(stored[key] != value for key, value in expected.items())
            for stored, expected in zip(actual, expected_values, strict=True)
        ):
            raise PortfolioIntegrityError(f"persisted Portfolio {label} changed")


def _publish_snapshot(
    connection: Connection, snapshot: PortfolioSnapshot
) -> PortfolioPublicationResult:
    connection.execute(
        text("SELECT pg_advisory_xact_lock(hashtext('portfolio'), hashtext(:logical_key))"),
        {
            "logical_key": (
                f"{snapshot.portfolio_id}:{snapshot.portfolio_version}:{snapshot.as_of_date.isoformat()}"
            )
        },
    )
    logical_key = (
        portfolio_snapshots.c.portfolio_id == snapshot.portfolio_id,
        portfolio_snapshots.c.portfolio_version == snapshot.portfolio_version,
        portfolio_snapshots.c.as_of_date == snapshot.as_of_date,
    )
    existing = (
        connection.execute(select(portfolio_snapshots).where(*logical_key).with_for_update())
        .mappings()
        .one_or_none()
    )
    if existing is not None:
        if existing["portfolio_snapshot_sha256"] != snapshot.portfolio_snapshot_sha256:
            raise PortfolioConflictError(
                "portfolio ID/version/date already names different semantics"
            )
        _verify_persisted_snapshot(connection, snapshot)
        return PortfolioPublicationResult(snapshot=snapshot, reused=True)

    connection.execute(
        insert(portfolio_snapshots).values(
            **_snapshot_values(snapshot),
            publication_state="DRAFT",
            created_at=func.now(),
            published_at=None,
        )
    )
    connection.execute(
        insert(portfolio_holdings),
        [_holding_values(snapshot, item) for item in snapshot.holdings],
    )
    connection.execute(
        insert(portfolio_rebalance_deltas),
        [_delta_values(snapshot, item) for item in snapshot.rebalance_deltas],
    )
    connection.execute(
        update(portfolio_snapshots)
        .where(
            portfolio_snapshots.c.portfolio_snapshot_sha256 == snapshot.portfolio_snapshot_sha256,
            portfolio_snapshots.c.publication_state == "DRAFT",
        )
        .values(publication_state="PUBLISHED", published_at=func.now())
    )
    return PortfolioPublicationResult(snapshot=snapshot, reused=False)


def _load_previous_snapshot(connection: Connection, snapshot_sha256: str) -> PortfolioSnapshot:
    row = (
        connection.execute(
            select(portfolio_snapshots).where(
                portfolio_snapshots.c.portfolio_snapshot_sha256 == snapshot_sha256
            )
        )
        .mappings()
        .one_or_none()
    )
    if row is None or row["publication_state"] != "PUBLISHED" or row["published_at"] is None:
        raise PortfolioAuthorityError("previous Portfolio snapshot is not persisted and published")
    try:
        payload = bytes(row["canonical_snapshot"])
        snapshot = _decode_persisted_canonical_model(payload, PortfolioSnapshot)
    except (TypeError, ValueError, ValidationError) as exc:
        raise PortfolioIntegrityError("persisted previous Portfolio contract is malformed") from exc
    if snapshot.portfolio_snapshot_sha256 != snapshot_sha256:
        raise PortfolioIntegrityError("previous Portfolio SHA does not match its primary key")
    _verify_persisted_snapshot(connection, snapshot)
    return snapshot


def _load_sector_authority(
    *,
    connection: Connection,
    ranking: RankingSnapshot,
    sector_regime_snapshot_sha256: str,
    manifest: DatasetPublicationManifest,
    materialization: DatasetMaterialization,
) -> SectorRegimeSnapshot:
    row = (
        connection.execute(
            select(sector_regime_snapshots).where(
                sector_regime_snapshots.c.sector_regime_snapshot_sha256
                == sector_regime_snapshot_sha256
            )
        )
        .mappings()
        .one_or_none()
    )
    if row is None or row["publication_state"] != "PUBLISHED" or row["published_at"] is None:
        raise PortfolioAuthorityError("exact persisted Sector/Regime snapshot is not published")
    if (
        row["ranking_snapshot_sha256"] != ranking.ranking_snapshot_sha256
        or row["as_of_date"] != ranking.as_of_date
    ):
        raise PortfolioAuthorityError(
            "Sector/Regime authority must bind exact Ranking SHA and date"
        )
    try:
        payload = bytes(row["canonical_snapshot"])
        persisted = _decode_persisted_canonical_model(payload, SectorRegimeSnapshot)
        if persisted.sector_regime_snapshot_sha256 != row["sector_regime_snapshot_sha256"]:
            raise PortfolioIntegrityError(
                "persisted Sector/Regime SHA does not match its primary key"
            )
        if persisted.ranking_snapshot_sha256 != ranking.ranking_snapshot_sha256:
            raise PortfolioIntegrityError(
                "persisted Sector/Regime snapshot does not bind the exact Ranking SHA"
            )
        if persisted.as_of_date != ranking.as_of_date:
            raise PortfolioIntegrityError(
                "persisted Sector/Regime snapshot does not bind the exact Ranking date"
            )
        rebuilt = _derive_sector_regime_snapshot(
            ranking=ranking,
            manifest=manifest,
            materialization=materialization,
            definition=persisted.definition,
        )
        _verify_persisted_sector_snapshot(connection, rebuilt)
    except (
        SectorRegimeAuthorityError,
        SectorRegimeIntegrityError,
        RuntimeError,
        ValueError,
        ValidationError,
    ) as exc:
        raise PortfolioAuthorityError(
            "Sector/Regime source evidence failed current-rights replay"
        ) from exc
    if rebuilt.sector_regime_snapshot_sha256 != sector_regime_snapshot_sha256:
        raise PortfolioAuthorityError("Sector/Regime source replay changed the exact persisted SHA")
    if rebuilt.sector_regime_snapshot_sha256 != persisted.sector_regime_snapshot_sha256:
        raise PortfolioAuthorityError(
            "Sector/Regime source replay changed the persisted snapshot SHA"
        )
    return rebuilt


def replay_persisted_portfolio_snapshot(
    *,
    connection: Connection,
    engine: Engine,
    store: TemporaryLocalArtifactStore,
    portfolio_snapshot_sha256: str,
) -> PortfolioSnapshot:
    """Reload, current-rights replay, and exactly reconstruct one published Portfolio."""

    _sha256(portfolio_snapshot_sha256, field_name="portfolio_snapshot_sha256")
    row = (
        connection.execute(
            select(portfolio_snapshots).where(
                portfolio_snapshots.c.portfolio_snapshot_sha256 == portfolio_snapshot_sha256
            )
        )
        .mappings()
        .one_or_none()
    )
    if row is None or row["publication_state"] != "PUBLISHED" or row["published_at"] is None:
        raise PortfolioAuthorityError("exact published Portfolio snapshot was not found")
    try:
        persisted = _decode_persisted_canonical_model(
            bytes(row["canonical_snapshot"]), PortfolioSnapshot
        )
    except (TypeError, ValueError, ValidationError) as exc:
        raise PortfolioIntegrityError(
            "persisted Portfolio canonical contract is malformed"
        ) from exc
    if persisted.portfolio_snapshot_sha256 != portfolio_snapshot_sha256:
        raise PortfolioIntegrityError("Portfolio SHA differs from its persisted primary key")
    _verify_persisted_snapshot(connection, persisted)

    try:
        authority = _load_ranking(
            connection,
            engine=engine,
            store=store,
            ref=RankingSnapshotRef(
                ranking_snapshot_sha256=persisted.ranking_snapshot_sha256,
                as_of_date=persisted.as_of_date,
            ),
        )
        manifest, materialization = replay_published_dataset(
            engine=engine,
            store=store,
            pinned_dataset=authority.snapshot.pinned_dataset,
            connection=connection,
        )
        if (
            manifest_sha256(manifest) != persisted.manifest_sha256
            or manifest.materialization_sha256 != persisted.materialization_sha256
            or dataset_materialization_sha256(materialization) != persisted.materialization_sha256
            or authority.snapshot.pinned_dataset.manifest_sha256 != persisted.manifest_sha256
        ):
            raise PortfolioAuthorityError("current-rights replay differs from exact Portfolio pins")
        sector = _load_sector_authority(
            connection=connection,
            ranking=authority.snapshot,
            sector_regime_snapshot_sha256=persisted.sector_regime_snapshot_sha256,
            manifest=manifest,
            materialization=materialization,
        )
        previous = (
            None
            if persisted.previous_portfolio_snapshot_sha256 is None
            else _load_previous_snapshot(connection, persisted.previous_portfolio_snapshot_sha256)
        )
        _validate_previous_lineage(
            previous=previous,
            ranking=authority.snapshot,
            definition=persisted.definition,
        )
        selected = _select_entries(authority.snapshot, top_k=persisted.definition.top_k)
        needed_keys = {(item.market, item.short_code) for item in selected}
        if previous is not None:
            needed_keys.update((item.market, item.short_code) for item in previous.holdings)
        prices = _reference_prices(
            ranking=authority.snapshot,
            materialization=materialization,
            manifest_digest=manifest_sha256(manifest),
            materialization_digest=manifest.materialization_sha256,
            needed_keys=needed_keys,
        )
        rebuilt = _derive_portfolio_snapshot(
            ranking=authority.snapshot,
            sector_regime=sector,
            definition=persisted.definition,
            prices=prices,
            previous=previous,
            previous_portfolio_snapshot_sha256=persisted.previous_portfolio_snapshot_sha256,
            manifest_digest=manifest_sha256(manifest),
            materialization_digest=manifest.materialization_sha256,
        )
    except (BacktestAuthorityError, SectorRegimeAuthorityError, RuntimeError, ValueError) as exc:
        if isinstance(exc, (PortfolioAuthorityError, PortfolioIntegrityError)):
            raise
        raise PortfolioAuthorityError(
            "Portfolio source lineage or current-rights replay failed"
        ) from exc
    if rebuilt.portfolio_snapshot_sha256 != portfolio_snapshot_sha256 or canonical_json_bytes(
        rebuilt
    ) != bytes(row["canonical_snapshot"]):
        raise PortfolioIntegrityError("current replay did not reproduce exact persisted Portfolio")
    return rebuilt


def build_portfolio_snapshot(
    *,
    engine: Engine,
    store: TemporaryLocalArtifactStore,
    ranking_snapshot_sha256: str,
    sector_regime_snapshot_sha256: str,
    definition: PortfolioDefinition,
    previous_portfolio_snapshot_sha256: str | None = None,
) -> PortfolioPublicationResult:
    """Resolve persisted authority, replay current rights, derive, and atomically publish."""

    fresh_definition = _fresh_definition(definition)
    _sha256(ranking_snapshot_sha256, field_name="ranking_snapshot_sha256")
    _sha256(sector_regime_snapshot_sha256, field_name="sector_regime_snapshot_sha256")
    if previous_portfolio_snapshot_sha256 is not None:
        _sha256(previous_portfolio_snapshot_sha256, field_name="previous_portfolio_snapshot_sha256")
    if not isinstance(engine, Engine):
        raise TypeError("engine must be a SQLAlchemy Engine")
    if not isinstance(store, TemporaryLocalArtifactStore):
        raise TypeError("store must be a TemporaryLocalArtifactStore")

    with engine.begin() as connection:
        ranking_row = connection.execute(
            select(ranking_snapshots.c.as_of_date).where(
                ranking_snapshots.c.ranking_snapshot_sha256 == ranking_snapshot_sha256
            )
        ).scalar_one_or_none()
        if ranking_row is None:
            raise PortfolioAuthorityError("exact persisted Ranking snapshot was not found")
        connection.execute(
            text("SELECT pg_advisory_xact_lock(hashtext('portfolio'), hashtext(:logical_key))"),
            {
                "logical_key": (
                    f"{fresh_definition.portfolio_id}:{fresh_definition.portfolio_version}:"
                    f"{ranking_row.isoformat()}"
                )
            },
        )
        try:
            authority = _load_ranking(
                connection,
                engine=engine,
                store=store,
                ref=RankingSnapshotRef(
                    ranking_snapshot_sha256=ranking_snapshot_sha256,
                    as_of_date=ranking_row,
                ),
            )
            manifest, materialization = replay_published_dataset(
                engine=engine,
                store=store,
                pinned_dataset=authority.snapshot.pinned_dataset,
                connection=connection,
            )
            manifest_digest = manifest_sha256(manifest)
            if manifest_digest != authority.snapshot.pinned_dataset.manifest_sha256:
                raise PortfolioAuthorityError(
                    "current replay differs from the exact Ranking manifest"
                )
            sector_regime = _load_sector_authority(
                connection=connection,
                ranking=authority.snapshot,
                sector_regime_snapshot_sha256=sector_regime_snapshot_sha256,
                manifest=manifest,
                materialization=materialization,
            )
            previous = (
                None
                if previous_portfolio_snapshot_sha256 is None
                else _load_previous_snapshot(connection, previous_portfolio_snapshot_sha256)
            )
            _validate_previous_lineage(
                previous=previous,
                ranking=authority.snapshot,
                definition=fresh_definition,
            )
            selected = _select_entries(authority.snapshot, top_k=fresh_definition.top_k)
            needed_keys = {(item.market, item.short_code) for item in selected}
            if previous is not None:
                needed_keys.update((item.market, item.short_code) for item in previous.holdings)
            prices = _reference_prices(
                ranking=authority.snapshot,
                materialization=materialization,
                manifest_digest=manifest_digest,
                materialization_digest=manifest.materialization_sha256,
                needed_keys=needed_keys,
            )
            portfolio = _derive_portfolio_snapshot(
                ranking=authority.snapshot,
                sector_regime=sector_regime,
                definition=fresh_definition,
                prices=prices,
                previous=previous,
                previous_portfolio_snapshot_sha256=previous_portfolio_snapshot_sha256,
                manifest_digest=manifest_digest,
                materialization_digest=manifest.materialization_sha256,
            )
        except (
            BacktestAuthorityError,
            SectorRegimeAuthorityError,
            RuntimeError,
            ValueError,
        ) as exc:
            if isinstance(exc, (PortfolioAuthorityError, PortfolioConstraintError)):
                raise
            raise PortfolioAuthorityError(
                "exact persisted authority or current-rights replay failed"
            ) from exc
        return _publish_snapshot(connection, portfolio)


__all__ = [
    "ExactPortfolioRational",
    "PORTFOLIO_CONSTRAINTS_CONTRACT_VERSION",
    "PORTFOLIO_DEFINITION_CONTRACT_VERSION",
    "PORTFOLIO_DELTA_CONTRACT_VERSION",
    "PORTFOLIO_HOLDING_CONTRACT_VERSION",
    "PORTFOLIO_REFERENCE_PRICE_CONTRACT_VERSION",
    "PORTFOLIO_RESULT_GRADE",
    "PORTFOLIO_SNAPSHOT_CONTRACT_VERSION",
    "PortfolioAuthorityError",
    "PortfolioConflictError",
    "PortfolioConstraintError",
    "PortfolioDefinition",
    "PortfolioHolding",
    "PortfolioIntegrityError",
    "PortfolioPublicationResult",
    "PortfolioReferencePrice",
    "PortfolioRebalanceDelta",
    "PortfolioSectorWeight",
    "PortfolioSnapshot",
    "build_portfolio_snapshot",
    "replay_persisted_portfolio_snapshot",
]
