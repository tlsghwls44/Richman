"""Bounded exact Phase 6 simulator over persisted Ranking snapshots only."""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date
from enum import StrEnum
from fractions import Fraction
from math import gcd
from typing import Literal, Self
from uuid import UUID

from pydantic import Field, ValidationError, ValidationInfo, field_validator, model_validator
from sqlalchemy import func, insert, select, text, update
from sqlalchemy.engine import Connection, Engine

from core.market_data.artifact_store import TemporaryLocalArtifactStore
from core.market_data.canonical import canonical_json_bytes, canonical_sha256, manifest_sha256
from core.market_data.contracts import ContractModel, PinnedDatasetRef
from core.market_data.dataset_publisher import replay_published_dataset
from core.market_data.factors import _read_research_run_pin
from core.market_data.krx_normalization import KrxDailyObservation, KrxMarket, KrxTradeActivity
from core.market_data.persistence import (
    backtest_fills,
    backtest_runs,
    backtest_steps,
    ranking_snapshots,
)
from core.market_data.ranking import (
    RankingDefinition,
    RankingIntegrityError,
    RankingSnapshot,
    _derive_ranking_snapshot,
    _load_authoritative_factor_snapshot,
    _verify_persisted_ranking_snapshot,
)
from core.market_data.universe import ResearchRunInputPin

BACKTEST_DEFINITION_CONTRACT_VERSION = "p6-backtest-definition-v1"
BACKTEST_STEP_CONTRACT_VERSION = "p6-backtest-step-v1"
BACKTEST_FILL_CONTRACT_VERSION = "p6-simulated-fill-v1"
BACKTEST_TARGET_CONTRACT_VERSION = "p6-backtest-target-v1"
BACKTEST_ORDER_INTENT_CONTRACT_VERSION = "p6-simulated-order-intent-v1"
BACKTEST_RESULT_CONTRACT_VERSION = "p6-backtest-result-v1"
BACKTEST_METRICS_CONTRACT_VERSION = "p6-backtest-metrics-v1"
BACKTEST_RESULT_GRADE = "BOUNDED_SYNTHETIC_BACKTEST"
BACKTEST_SELECTION_POLICY = "TOP_K_INCLUDE_ALL_TIES_V1"
BACKTEST_FILL_POLICY = "NEXT_PINNED_DATE_OPEN_CLOSE_V1"
BACKTEST_COST_POLICY = "FIXED_ENTRY_EXIT_BPS_V1"

_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
_SYMBOL_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:/+-]*$")


def _sha256(value: str, *, field_name: str) -> str:
    if not _SHA256_RE.fullmatch(value):
        raise ValueError(f"{field_name} must be lowercase SHA-256 hex")
    return value


def _symbol(value: str, *, field_name: str) -> str:
    if not _SYMBOL_RE.fullmatch(value):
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


class ExactBacktestRational(ContractModel):
    """Canonical reduced exact rational; unlike ranking scores, values may be signed."""

    numerator: int = Field(strict=True)
    denominator: int = Field(strict=True, ge=1)

    @model_validator(mode="before")
    @classmethod
    def reduce_input(cls, value: object) -> object:
        return _reduce_rational(value)

    @model_validator(mode="after")
    def require_reduced_form(self) -> Self:
        if gcd(abs(self.numerator), self.denominator) != 1:
            raise ValueError("rational value must use reduced canonical form")
        return self


def _exact(value: Fraction) -> ExactBacktestRational:
    return ExactBacktestRational(numerator=value.numerator, denominator=value.denominator)


def _fraction(value: ExactBacktestRational) -> Fraction:
    return Fraction(value.numerator, value.denominator)


class BacktestSplit(StrEnum):
    IN_SAMPLE = "IN_SAMPLE"
    OUT_OF_SAMPLE = "OUT_OF_SAMPLE"


class RankingSnapshotRef(ContractModel):
    """Caller-supplied reference to a persisted Ranking identity, never its entries."""

    ranking_snapshot_sha256: str
    as_of_date: date

    @field_validator("ranking_snapshot_sha256")
    @classmethod
    def validate_hash(cls, value: str) -> str:
        return _sha256(value, field_name="ranking_snapshot_sha256")


class BacktestDefinition(ContractModel):
    """Versioned simulation policy and ordered persisted Ranking reference sequence."""

    contract_version: Literal["p6-backtest-definition-v1"] = "p6-backtest-definition-v1"
    backtest_id: str
    backtest_version: str
    ranking_sequence: tuple[RankingSnapshotRef, ...]
    selection_policy: Literal["TOP_K_INCLUDE_ALL_TIES_V1"] = "TOP_K_INCLUDE_ALL_TIES_V1"
    top_k: int = Field(strict=True, ge=1)
    fill_policy: Literal["NEXT_PINNED_DATE_OPEN_CLOSE_V1"] = "NEXT_PINNED_DATE_OPEN_CLOSE_V1"
    cost_policy: Literal["FIXED_ENTRY_EXIT_BPS_V1"] = "FIXED_ENTRY_EXIT_BPS_V1"
    entry_cost_bps: int = Field(strict=True, ge=0)
    exit_cost_bps: int = Field(strict=True, ge=0)
    oos_start_signal_date: date
    result_grade: Literal["BOUNDED_SYNTHETIC_BACKTEST"] = "BOUNDED_SYNTHETIC_BACKTEST"

    @field_validator("backtest_id", "backtest_version")
    @classmethod
    def validate_symbols(cls, value: str, info: ValidationInfo) -> str:
        return _symbol(value, field_name=info.field_name or "backtest identity")

    @field_validator("ranking_sequence")
    @classmethod
    def validate_sequence(
        cls, values: tuple[RankingSnapshotRef, ...]
    ) -> tuple[RankingSnapshotRef, ...]:
        if len(values) < 3:
            raise ValueError("backtest requires at least three persisted Ranking snapshots")
        hashes = [item.ranking_snapshot_sha256 for item in values]
        dates = [item.as_of_date for item in values]
        if len(set(hashes)) != len(hashes):
            raise ValueError("Ranking snapshot references must be unique")
        if any(later <= earlier for earlier, later in zip(dates, dates[1:], strict=False)):
            raise ValueError("Ranking snapshot dates must be strictly increasing")
        return values

    @model_validator(mode="after")
    def validate_oos_boundary(self) -> Self:
        signal_dates = tuple(item.as_of_date for item in self.ranking_sequence[:-1])
        if not any(item < self.oos_start_signal_date for item in signal_dates):
            raise ValueError("v1 backtest requires at least one in-sample signal step")
        if not any(item >= self.oos_start_signal_date for item in signal_dates):
            raise ValueError("v1 backtest requires at least one out-of-sample signal step")
        return self

    @property
    def definition_sha256(self) -> str:
        return canonical_sha256(self)


class BacktestTarget(ContractModel):
    """One selected security and its exact fractional research weight."""

    contract_version: Literal["p6-backtest-target-v1"] = "p6-backtest-target-v1"
    market: KrxMarket
    short_code: str
    standard_code: str | None = None
    signal_rank: int = Field(strict=True, ge=1)
    target_weight: ExactBacktestRational

    @field_validator("short_code")
    @classmethod
    def validate_code(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("short_code must not be blank")
        return value

    @model_validator(mode="after")
    def validate_positive_weight(self) -> Self:
        if _fraction(self.target_weight) <= 0:
            raise ValueError("target weight must be positive")
        return self


class SimulatedOrderIntent(ContractModel):
    """Research-only long target intent without integer quantity or broker semantics."""

    contract_version: Literal["p6-simulated-order-intent-v1"] = "p6-simulated-order-intent-v1"
    side: Literal["LONG"] = "LONG"
    signal_ranking_snapshot_sha256: str
    signal_date: date
    execution_ranking_snapshot_sha256: str
    execution_date: date
    target: BacktestTarget

    @field_validator("signal_ranking_snapshot_sha256", "execution_ranking_snapshot_sha256")
    @classmethod
    def validate_hashes(cls, value: str, info: ValidationInfo) -> str:
        return _sha256(value, field_name=info.field_name or "ranking_snapshot_sha256")

    @model_validator(mode="after")
    def require_future_execution_date(self) -> Self:
        if self.execution_date <= self.signal_date:
            raise ValueError("same-day or prior-date fills are forbidden")
        return self


class SimulatedFill(ContractModel):
    """Exact OPEN-to-CLOSE fill and portfolio contribution under pinned bps costs."""

    contract_version: Literal["p6-simulated-fill-v1"] = "p6-simulated-fill-v1"
    order_intent: SimulatedOrderIntent
    entry_open: int = Field(strict=True, gt=0)
    exit_close: int = Field(strict=True, gt=0)
    entry_cost_bps: int = Field(strict=True, ge=0)
    exit_cost_bps: int = Field(strict=True, ge=0)
    price_evidence_sha256: str
    gross_contribution: ExactBacktestRational
    cost_contribution: ExactBacktestRational
    net_contribution: ExactBacktestRational

    @field_validator("price_evidence_sha256")
    @classmethod
    def validate_evidence_hash(cls, value: str) -> str:
        return _sha256(value, field_name="price_evidence_sha256")

    @model_validator(mode="after")
    def verify_exact_fill_arithmetic(self) -> Self:
        weight = _fraction(self.order_intent.target.target_weight)
        gross = weight * Fraction(self.exit_close - self.entry_open, self.entry_open)
        cost = weight * Fraction(self.entry_cost_bps + self.exit_cost_bps, 10_000)
        if _fraction(self.gross_contribution) != gross:
            raise ValueError("gross contribution must match exact OPEN-to-CLOSE return")
        if _fraction(self.cost_contribution) != cost:
            raise ValueError("cost contribution must match pinned exact bps assumptions")
        if _fraction(self.net_contribution) != gross - cost:
            raise ValueError("net contribution must equal gross less cost")
        return self

    @property
    def market(self) -> KrxMarket:
        return self.order_intent.target.market

    @property
    def short_code(self) -> str:
        return self.order_intent.target.short_code

    @property
    def fill_sha256(self) -> str:
        return canonical_sha256(self)


class BacktestStep(ContractModel):
    """One signal date and the next supplied pinned-date execution evidence."""

    contract_version: Literal["p6-backtest-step-v1"] = "p6-backtest-step-v1"
    step_index: int = Field(strict=True, ge=1)
    signal_ranking_snapshot_sha256: str
    signal_date: date
    execution_ranking_snapshot_sha256: str
    execution_date: date
    split: BacktestSplit
    execution_research_run_id: UUID
    execution_input_pin_sha256: str
    execution_dataset: PinnedDatasetRef
    execution_materialization_sha256: str
    targets: tuple[BacktestTarget, ...]
    fills: tuple[SimulatedFill, ...]
    gross_return: ExactBacktestRational
    cost: ExactBacktestRational
    net_return: ExactBacktestRational
    equity_before: ExactBacktestRational
    equity_after: ExactBacktestRational
    cumulative_return: ExactBacktestRational
    peak_equity: ExactBacktestRational
    drawdown: ExactBacktestRational

    @field_validator(
        "signal_ranking_snapshot_sha256",
        "execution_ranking_snapshot_sha256",
        "execution_input_pin_sha256",
        "execution_materialization_sha256",
    )
    @classmethod
    def validate_hash_fields(cls, value: str, info: ValidationInfo) -> str:
        return _sha256(value, field_name=info.field_name or "hash")

    @field_validator("targets")
    @classmethod
    def sort_targets(cls, values: tuple[BacktestTarget, ...]) -> tuple[BacktestTarget, ...]:
        if not values:
            raise ValueError("a backtest step must select at least one security")
        return tuple(sorted(values, key=lambda item: (item.market.value, item.short_code)))

    @field_validator("fills")
    @classmethod
    def sort_fills(cls, values: tuple[SimulatedFill, ...]) -> tuple[SimulatedFill, ...]:
        return tuple(sorted(values, key=lambda item: (item.market.value, item.short_code)))

    @model_validator(mode="after")
    def verify_step(self) -> Self:
        if self.execution_date <= self.signal_date:
            raise ValueError("same-day signal/fill is forbidden")
        if len(self.targets) != len(self.fills):
            raise ValueError("every selected target must have exactly one fill")
        target_keys = [(item.market, item.short_code) for item in self.targets]
        fill_keys = [(item.market, item.short_code) for item in self.fills]
        if len(set(target_keys)) != len(target_keys) or target_keys != fill_keys:
            raise ValueError("targets and fills must have the same unique security identities")
        if sum((_fraction(item.target_weight) for item in self.targets), Fraction(0)) != 1:
            raise ValueError("research target weights must sum exactly to one")
        for target, fill in zip(self.targets, self.fills, strict=True):
            intent = fill.order_intent
            if (
                intent.target != target
                or intent.signal_ranking_snapshot_sha256 != self.signal_ranking_snapshot_sha256
                or intent.signal_date != self.signal_date
                or intent.execution_ranking_snapshot_sha256
                != self.execution_ranking_snapshot_sha256
                or intent.execution_date != self.execution_date
            ):
                raise ValueError("fill order intent differs from its exact backtest step")
        gross = sum((_fraction(item.gross_contribution) for item in self.fills), Fraction(0))
        cost = sum((_fraction(item.cost_contribution) for item in self.fills), Fraction(0))
        net = sum((_fraction(item.net_contribution) for item in self.fills), Fraction(0))
        if (_fraction(self.gross_return), _fraction(self.cost), _fraction(self.net_return)) != (
            gross,
            cost,
            net,
        ):
            raise ValueError("step returns must equal exact sums of security contributions")
        before = _fraction(self.equity_before)
        after = _fraction(self.equity_after)
        peak = _fraction(self.peak_equity)
        if before <= 0 or after <= 0 or peak < max(before, after):
            raise ValueError("equity and peak equity must remain positive and ordered")
        if after != before * (1 + net):
            raise ValueError("equity must compound by the exact net step return")
        if _fraction(self.cumulative_return) != after - 1:
            raise ValueError("cumulative return must be exact equity less starting equity")
        if _fraction(self.drawdown) != (peak - after) / peak:
            raise ValueError("drawdown must be exact peak-to-current equity loss")
        return self

    @property
    def step_sha256(self) -> str:
        return canonical_sha256(self)


class BacktestMetrics(ContractModel):
    """Allowed cumulative return, cost, drawdown, and row-count metrics."""

    contract_version: Literal["p6-backtest-metrics-v1"] = "p6-backtest-metrics-v1"
    step_count: int = Field(strict=True, ge=0)
    selected_count: int = Field(strict=True, ge=0)
    fill_count: int = Field(strict=True, ge=0)
    gross_return: ExactBacktestRational
    cost_total: ExactBacktestRational
    net_return: ExactBacktestRational
    max_drawdown: ExactBacktestRational

    @model_validator(mode="after")
    def validate_nonnegative_metrics(self) -> Self:
        if _fraction(self.cost_total) < 0 or _fraction(self.max_drawdown) < 0:
            raise ValueError("cost total and maximum drawdown must be non-negative")
        return self


class BacktestResult(ContractModel):
    """Immutable exact bounded result over the supplied persisted Ranking sequence."""

    contract_version: Literal["p6-backtest-result-v1"] = "p6-backtest-result-v1"
    definition: BacktestDefinition
    definition_sha256: str
    ranking_sequence: tuple[RankingSnapshotRef, ...]
    steps: tuple[BacktestStep, ...]
    overall_metrics: BacktestMetrics
    is_metrics: BacktestMetrics
    oos_metrics: BacktestMetrics
    result_grade: Literal["BOUNDED_SYNTHETIC_BACKTEST"] = "BOUNDED_SYNTHETIC_BACKTEST"
    backtest_result_sha256: str

    @field_validator("definition_sha256", "backtest_result_sha256")
    @classmethod
    def validate_hashes(cls, value: str, info: ValidationInfo) -> str:
        return _sha256(value, field_name=info.field_name or "hash")

    @model_validator(mode="after")
    def validate_complete_result(self) -> Self:
        try:
            fresh = BacktestDefinition.model_validate(self.definition.model_dump(mode="python"))
        except ValidationError as exc:
            raise ValueError("backtest definition failed fresh reconstruction") from exc
        if fresh != self.definition or self.definition_sha256 != fresh.definition_sha256:
            raise ValueError("result definition or definition digest changed")
        if self.ranking_sequence != fresh.ranking_sequence:
            raise ValueError("result Ranking sequence differs from its definition")
        if len(self.steps) != len(self.ranking_sequence) - 1:
            raise ValueError("result must contain one step for each adjacent Ranking pair")
        for index, step in enumerate(self.steps):
            signal_ref = self.ranking_sequence[index]
            execution_ref = self.ranking_sequence[index + 1]
            expected_split = (
                BacktestSplit.IN_SAMPLE
                if signal_ref.as_of_date < fresh.oos_start_signal_date
                else BacktestSplit.OUT_OF_SAMPLE
            )
            if (
                step.step_index != index + 1
                or step.signal_ranking_snapshot_sha256 != signal_ref.ranking_snapshot_sha256
                or step.signal_date != signal_ref.as_of_date
                or step.execution_ranking_snapshot_sha256 != execution_ref.ranking_snapshot_sha256
                or step.execution_date != execution_ref.as_of_date
                or step.split is not expected_split
            ):
                raise ValueError("step lineage, order, or IS/OOS classification changed")
        if self.overall_metrics != _metrics(self.steps):
            raise ValueError("overall metrics do not match exact steps")
        is_steps = tuple(item for item in self.steps if item.split is BacktestSplit.IN_SAMPLE)
        oos_steps = tuple(item for item in self.steps if item.split is BacktestSplit.OUT_OF_SAMPLE)
        if not is_steps or not oos_steps:
            raise ValueError("result requires both in-sample and out-of-sample steps")
        if self.is_metrics != _metrics(is_steps) or self.oos_metrics != _metrics(oos_steps):
            raise ValueError("IS/OOS metrics do not match exact steps")
        if self.backtest_result_sha256 != _result_sha256(self):
            raise ValueError("backtest result digest does not match canonical result")
        return self


class BacktestAuthorityError(RuntimeError):
    """Persisted Ranking, ResearchRun, replay, or exact-date price evidence failed."""


class BacktestConflictError(RuntimeError):
    """A backtest ID/version already names different semantics."""


class BacktestIntegrityError(RuntimeError):
    """Persisted Backtest records differ from their canonical immutable result."""


@dataclass(frozen=True, slots=True)
class BacktestPublicationResult:
    result: BacktestResult
    reused: bool


@dataclass(frozen=True, slots=True)
class _AuthoritativeRanking:
    snapshot: RankingSnapshot
    input_pin: ResearchRunInputPin


def _fresh_definition(value: BacktestDefinition) -> BacktestDefinition:
    if not isinstance(value, BacktestDefinition):
        raise TypeError("definition must be a versioned BacktestDefinition")
    try:
        fresh = BacktestDefinition.model_validate(value.model_dump(mode="python"))
    except ValidationError:
        raise
    if fresh != value:
        raise ValueError("backtest definition changed during fresh reconstruction")
    return fresh


def _load_ranking(
    connection: Connection,
    *,
    engine: Engine,
    store: TemporaryLocalArtifactStore,
    ref: RankingSnapshotRef,
) -> _AuthoritativeRanking:
    row = (
        connection.execute(
            select(ranking_snapshots).where(
                ranking_snapshots.c.ranking_snapshot_sha256 == ref.ranking_snapshot_sha256
            )
        )
        .mappings()
        .one_or_none()
    )
    if row is None or row["publication_state"] != "PUBLISHED" or row["published_at"] is None:
        raise BacktestAuthorityError("exact persisted Ranking snapshot is not published")
    if row["as_of_date"] != ref.as_of_date:
        raise BacktestAuthorityError("Ranking reference date differs from persisted snapshot")
    try:
        ranking_definition = RankingDefinition.model_validate_json(
            bytes(row["canonical_ranking_definition"])
        )
    except (TypeError, ValueError, ValidationError) as exc:
        raise BacktestAuthorityError("persisted Ranking definition is malformed") from exc
    if (
        canonical_json_bytes(ranking_definition) != bytes(row["canonical_ranking_definition"])
        or ranking_definition.ranking_definition_sha256 != row["ranking_definition_sha256"]
        or ranking_definition.ranking_id != row["ranking_id"]
        or ranking_definition.ranking_version != row["ranking_version"]
    ):
        raise BacktestAuthorityError("persisted Ranking definition identity changed")
    try:
        input_pin = _read_research_run_pin(connection, research_run_id=row["research_run_id"])
        factor_snapshot = _load_authoritative_factor_snapshot(
            connection,
            engine=engine,
            store=store,
            research_run_id=row["research_run_id"],
            ranking_definition=ranking_definition,
        )
        snapshot = _derive_ranking_snapshot(
            factor_snapshot=factor_snapshot,
            ranking_definition=ranking_definition,
        )
        _verify_persisted_ranking_snapshot(connection, snapshot=snapshot)
    except (RankingIntegrityError, RuntimeError, ValueError) as exc:
        if isinstance(exc, BacktestAuthorityError):
            raise
        raise BacktestAuthorityError("persisted Ranking authority failed exact replay") from exc
    if (
        snapshot.ranking_snapshot_sha256 != ref.ranking_snapshot_sha256
        or snapshot.as_of_date != ref.as_of_date
        or input_pin.input_pin_sha256 != row["input_pin_sha256"]
        or input_pin.pinned_dataset != snapshot.pinned_dataset
        or input_pin.universe != snapshot.universe
    ):
        raise BacktestAuthorityError("Ranking did not reproduce its exact ResearchRun pin")
    return _AuthoritativeRanking(snapshot=snapshot, input_pin=input_pin)


def _exact_execution_prices(
    *,
    store: TemporaryLocalArtifactStore,
    engine: Engine,
    connection: Connection,
    authority: _AuthoritativeRanking,
    execution_date: date,
    selected: tuple[BacktestTarget, ...],
) -> tuple[dict[tuple[KrxMarket, str], tuple[KrxDailyObservation, str]], str]:
    manifest, materialization = replay_published_dataset(
        engine=engine,
        store=store,
        pinned_dataset=authority.snapshot.pinned_dataset,
        connection=connection,
    )
    materialization_sha = manifest.materialization_sha256
    if manifest_sha256(manifest) != authority.snapshot.pinned_dataset.manifest_sha256:
        raise BacktestAuthorityError("execution dataset did not reproduce its exact manifest pin")
    if manifest.dataset != authority.snapshot.pinned_dataset.dataset:
        raise BacktestAuthorityError(
            "execution dataset identity differs from exact ResearchRun pin"
        )

    by_security: dict[tuple[KrxMarket, str], tuple[KrxDailyObservation, str]] = {}
    selected_keys = {(item.market, item.short_code) for item in selected}
    found_exact_date = False
    for result in materialization.krx_daily:
        if result.lineage.requested_business_date != execution_date:
            continue
        found_exact_date = True
        for observation in result.observations:
            if observation.session_date != execution_date:
                raise BacktestAuthorityError("execution Daily row date differs from pinned date")
            key = (result.market, observation.short_code)
            if key not in selected_keys:
                continue
            evidence_sha = canonical_sha256(
                {
                    "dataset": authority.snapshot.pinned_dataset,
                    "manifest_sha256": manifest_sha256(manifest),
                    "materialization_sha256": manifest.materialization_sha256,
                    "daily_resource": result.lineage.resource,
                    "requested_business_date": result.lineage.requested_business_date,
                    "observation": observation,
                }
            )
            if key in by_security:
                raise BacktestAuthorityError("execution evidence has duplicate selected securities")
            by_security[key] = (observation, evidence_sha)
    if not found_exact_date:
        raise BacktestAuthorityError("next pinned Ranking dataset has no exact-date Daily evidence")
    missing = selected_keys - set(by_security)
    if missing:
        raise BacktestAuthorityError("selected security is missing from exact execution-date Daily")
    for observation, _evidence_sha in by_security.values():
        if observation.trade_activity is KrxTradeActivity.NO_TRADE:
            raise BacktestAuthorityError("NO_TRADE execution evidence cannot produce a fill")
        if observation.open <= 0 or observation.close <= 0:
            raise BacktestAuthorityError("execution OPEN/CLOSE prices must be positive")
    return by_security, materialization_sha


def _metrics(steps: tuple[BacktestStep, ...]) -> BacktestMetrics:
    gross_equity = Fraction(1)
    net_equity = Fraction(1)
    total_cost = Fraction(0)
    equity = Fraction(1)
    peak = Fraction(1)
    max_drawdown = Fraction(0)
    selected_count = 0
    fill_count = 0
    for step in steps:
        gross_equity *= 1 + _fraction(step.gross_return)
        net_equity *= 1 + _fraction(step.net_return)
        total_cost += _fraction(step.cost)
        equity *= 1 + _fraction(step.net_return)
        peak = max(peak, equity)
        max_drawdown = max(max_drawdown, (peak - equity) / peak)
        selected_count += len(step.targets)
        fill_count += len(step.fills)
    return BacktestMetrics(
        step_count=len(steps),
        selected_count=selected_count,
        fill_count=fill_count,
        gross_return=_exact(gross_equity - 1),
        cost_total=_exact(total_cost),
        net_return=_exact(net_equity - 1),
        max_drawdown=_exact(max_drawdown),
    )


def _result_sha256(result: BacktestResult) -> str:
    payload = result.model_dump(mode="python", exclude={"backtest_result_sha256"})
    return canonical_sha256(payload)


def _simulate(
    *,
    definition: BacktestDefinition,
    rankings: tuple[_AuthoritativeRanking, ...],
    prices_by_step: tuple[
        tuple[dict[tuple[KrxMarket, str], tuple[KrxDailyObservation, str]], str], ...
    ],
) -> BacktestResult:
    steps: list[BacktestStep] = []
    equity = Fraction(1)
    peak_equity = Fraction(1)
    for index, (signal, execution) in enumerate(zip(rankings, rankings[1:], strict=False)):
        signal_snapshot = signal.snapshot
        execution_snapshot = execution.snapshot
        selected_entries = tuple(
            entry for entry in signal_snapshot.entries if entry.rank <= definition.top_k
        )
        if not selected_entries:
            raise BacktestAuthorityError("signal Ranking selected no securities")
        weight = Fraction(1, len(selected_entries))
        targets = tuple(
            BacktestTarget(
                market=entry.market,
                short_code=entry.short_code,
                standard_code=entry.standard_code,
                signal_rank=entry.rank,
                target_weight=_exact(weight),
            )
            for entry in selected_entries
        )
        price_rows, materialization_sha = prices_by_step[index]
        fills: list[SimulatedFill] = []
        for target in targets:
            observation, evidence_sha = price_rows[(target.market, target.short_code)]
            intent = SimulatedOrderIntent(
                signal_ranking_snapshot_sha256=signal_snapshot.ranking_snapshot_sha256,
                signal_date=signal_snapshot.as_of_date,
                execution_ranking_snapshot_sha256=execution_snapshot.ranking_snapshot_sha256,
                execution_date=execution_snapshot.as_of_date,
                target=target,
            )
            gross = weight * Fraction(observation.close - observation.open, observation.open)
            cost = weight * Fraction(
                definition.entry_cost_bps + definition.exit_cost_bps,
                10_000,
            )
            fills.append(
                SimulatedFill(
                    order_intent=intent,
                    entry_open=observation.open,
                    exit_close=observation.close,
                    entry_cost_bps=definition.entry_cost_bps,
                    exit_cost_bps=definition.exit_cost_bps,
                    price_evidence_sha256=evidence_sha,
                    gross_contribution=_exact(gross),
                    cost_contribution=_exact(cost),
                    net_contribution=_exact(gross - cost),
                )
            )
        gross_return = sum((_fraction(fill.gross_contribution) for fill in fills), Fraction(0))
        step_cost = sum((_fraction(fill.cost_contribution) for fill in fills), Fraction(0))
        net_return = gross_return - step_cost
        equity_before = equity
        equity *= 1 + net_return
        if equity <= 0:
            raise BacktestAuthorityError("bounded simulation cannot publish non-positive equity")
        peak_equity = max(peak_equity, equity)
        split = (
            BacktestSplit.IN_SAMPLE
            if signal_snapshot.as_of_date < definition.oos_start_signal_date
            else BacktestSplit.OUT_OF_SAMPLE
        )
        steps.append(
            BacktestStep(
                step_index=index + 1,
                signal_ranking_snapshot_sha256=signal_snapshot.ranking_snapshot_sha256,
                signal_date=signal_snapshot.as_of_date,
                execution_ranking_snapshot_sha256=execution_snapshot.ranking_snapshot_sha256,
                execution_date=execution_snapshot.as_of_date,
                split=split,
                execution_research_run_id=execution_snapshot.research_run_id,
                execution_input_pin_sha256=execution.input_pin.input_pin_sha256,
                execution_dataset=execution_snapshot.pinned_dataset,
                execution_materialization_sha256=materialization_sha,
                targets=targets,
                fills=tuple(fills),
                gross_return=_exact(gross_return),
                cost=_exact(step_cost),
                net_return=_exact(net_return),
                equity_before=_exact(equity_before),
                equity_after=_exact(equity),
                cumulative_return=_exact(equity - 1),
                peak_equity=_exact(peak_equity),
                drawdown=_exact((peak_equity - equity) / peak_equity),
            )
        )
    step_tuple = tuple(steps)
    is_steps = tuple(item for item in step_tuple if item.split is BacktestSplit.IN_SAMPLE)
    oos_steps = tuple(item for item in step_tuple if item.split is BacktestSplit.OUT_OF_SAMPLE)
    overall_metrics = _metrics(step_tuple)
    is_metrics = _metrics(is_steps)
    oos_metrics = _metrics(oos_steps)
    identity = {
        "contract_version": BACKTEST_RESULT_CONTRACT_VERSION,
        "definition": definition,
        "definition_sha256": definition.definition_sha256,
        "ranking_sequence": definition.ranking_sequence,
        "steps": step_tuple,
        "overall_metrics": overall_metrics,
        "is_metrics": is_metrics,
        "oos_metrics": oos_metrics,
        "result_grade": BACKTEST_RESULT_GRADE,
    }
    return BacktestResult(
        definition=definition,
        definition_sha256=definition.definition_sha256,
        ranking_sequence=definition.ranking_sequence,
        steps=step_tuple,
        overall_metrics=overall_metrics,
        is_metrics=is_metrics,
        oos_metrics=oos_metrics,
        backtest_result_sha256=canonical_sha256(identity),
    )


def _run_values(result: BacktestResult) -> dict[str, object]:
    definition = result.definition
    sequence_bytes = canonical_json_bytes(result.ranking_sequence)
    return {
        "backtest_result_sha256": result.backtest_result_sha256,
        "backtest_id": definition.backtest_id,
        "backtest_version": definition.backtest_version,
        "definition_sha256": result.definition_sha256,
        "canonical_definition": canonical_json_bytes(definition),
        "ranking_sequence_sha256": canonical_sha256(result.ranking_sequence),
        "canonical_ranking_sequence": sequence_bytes,
        "result_grade": result.result_grade,
        "step_count": len(result.steps),
        "canonical_result": canonical_json_bytes(result),
        "overall_metrics_sha256": canonical_sha256(result.overall_metrics),
        "is_metrics_sha256": canonical_sha256(result.is_metrics),
        "oos_metrics_sha256": canonical_sha256(result.oos_metrics),
    }


def _step_values(result: BacktestResult, step: BacktestStep) -> dict[str, object]:
    return {
        "backtest_result_sha256": result.backtest_result_sha256,
        "step_index": step.step_index,
        "signal_ranking_snapshot_sha256": step.signal_ranking_snapshot_sha256,
        "signal_date": step.signal_date,
        "execution_ranking_snapshot_sha256": step.execution_ranking_snapshot_sha256,
        "execution_date": step.execution_date,
        "split": step.split.value,
        "execution_research_run_id": step.execution_research_run_id,
        "execution_input_pin_sha256": step.execution_input_pin_sha256,
        "execution_dataset_id": step.execution_dataset.dataset.dataset_id,
        "execution_dataset_version": step.execution_dataset.dataset.dataset_version,
        "execution_manifest_sha256": step.execution_dataset.manifest_sha256,
        "execution_materialization_sha256": step.execution_materialization_sha256,
        "selected_count": len(step.targets),
        "fill_count": len(step.fills),
        "gross_numerator": str(step.gross_return.numerator),
        "gross_denominator": str(step.gross_return.denominator),
        "cost_numerator": str(step.cost.numerator),
        "cost_denominator": str(step.cost.denominator),
        "net_numerator": str(step.net_return.numerator),
        "net_denominator": str(step.net_return.denominator),
        "equity_before_numerator": str(step.equity_before.numerator),
        "equity_before_denominator": str(step.equity_before.denominator),
        "equity_after_numerator": str(step.equity_after.numerator),
        "equity_after_denominator": str(step.equity_after.denominator),
        "cumulative_numerator": str(step.cumulative_return.numerator),
        "cumulative_denominator": str(step.cumulative_return.denominator),
        "peak_numerator": str(step.peak_equity.numerator),
        "peak_denominator": str(step.peak_equity.denominator),
        "drawdown_numerator": str(step.drawdown.numerator),
        "drawdown_denominator": str(step.drawdown.denominator),
        "step_sha256": step.step_sha256,
        "canonical_step": canonical_json_bytes(step),
    }


def _fill_values(
    result: BacktestResult,
    step: BacktestStep,
    fill: SimulatedFill,
) -> dict[str, object]:
    return {
        "backtest_result_sha256": result.backtest_result_sha256,
        "step_index": step.step_index,
        "signal_ranking_snapshot_sha256": step.signal_ranking_snapshot_sha256,
        "market": fill.market.value,
        "short_code": fill.short_code,
        "signal_rank": fill.order_intent.target.signal_rank,
        "target_weight_numerator": str(fill.order_intent.target.target_weight.numerator),
        "target_weight_denominator": str(fill.order_intent.target.target_weight.denominator),
        "entry_open": str(fill.entry_open),
        "exit_close": str(fill.exit_close),
        "entry_cost_bps": str(fill.entry_cost_bps),
        "exit_cost_bps": str(fill.exit_cost_bps),
        "price_evidence_sha256": fill.price_evidence_sha256,
        "gross_numerator": str(fill.gross_contribution.numerator),
        "gross_denominator": str(fill.gross_contribution.denominator),
        "cost_numerator": str(fill.cost_contribution.numerator),
        "cost_denominator": str(fill.cost_contribution.denominator),
        "net_numerator": str(fill.net_contribution.numerator),
        "net_denominator": str(fill.net_contribution.denominator),
        "fill_sha256": fill.fill_sha256,
        "canonical_fill": canonical_json_bytes(fill),
    }


def _verify_persisted_result(connection: Connection, result: BacktestResult) -> None:
    stored = (
        connection.execute(
            select(backtest_runs).where(
                backtest_runs.c.backtest_result_sha256 == result.backtest_result_sha256
            )
        )
        .mappings()
        .one_or_none()
    )
    if (
        stored is None
        or stored["publication_state"] != "PUBLISHED"
        or stored["published_at"] is None
    ):
        raise BacktestIntegrityError("published Backtest run is missing")
    expected_run = _run_values(result)
    expected_run["publication_state"] = "PUBLISHED"
    if any(stored[key] != value for key, value in expected_run.items()):
        raise BacktestIntegrityError("persisted Backtest run differs from canonical result")

    actual_steps = (
        connection.execute(
            select(backtest_steps)
            .where(backtest_steps.c.backtest_result_sha256 == result.backtest_result_sha256)
            .order_by(backtest_steps.c.step_index)
        )
        .mappings()
        .all()
    )
    expected_steps = [_step_values(result, step) for step in result.steps]
    if len(actual_steps) != len(expected_steps) or any(
        any(actual[key] != value for key, value in expected.items())
        for actual, expected in zip(actual_steps, expected_steps, strict=True)
    ):
        raise BacktestIntegrityError("persisted Backtest steps differ from canonical result")

    actual_fills = (
        connection.execute(
            select(backtest_fills)
            .where(backtest_fills.c.backtest_result_sha256 == result.backtest_result_sha256)
            .order_by(
                backtest_fills.c.step_index, backtest_fills.c.market, backtest_fills.c.short_code
            )
        )
        .mappings()
        .all()
    )
    expected_fills = [
        _fill_values(result, step, fill) for step in result.steps for fill in step.fills
    ]
    if len(actual_fills) != len(expected_fills) or any(
        any(actual[key] != value for key, value in expected.items())
        for actual, expected in zip(actual_fills, expected_fills, strict=True)
    ):
        raise BacktestIntegrityError("persisted Backtest fills differ from canonical result")


def _publish_result(connection: Connection, result: BacktestResult) -> BacktestPublicationResult:
    definition = result.definition
    connection.execute(
        text("SELECT pg_advisory_xact_lock(hashtext('backtest-run'), hashtext(:logical_key))"),
        {"logical_key": f"{definition.backtest_id}:{definition.backtest_version}"},
    )
    logical_key = (
        backtest_runs.c.backtest_id == definition.backtest_id,
        backtest_runs.c.backtest_version == definition.backtest_version,
    )
    existing = (
        connection.execute(select(backtest_runs).where(*logical_key).with_for_update())
        .mappings()
        .one_or_none()
    )
    if existing is not None:
        if existing["backtest_result_sha256"] != result.backtest_result_sha256:
            raise BacktestConflictError("backtest ID/version already names different semantics")
        _verify_persisted_result(connection, result)
        return BacktestPublicationResult(result=result, reused=True)

    connection.execute(
        insert(backtest_runs).values(
            **_run_values(result),
            publication_state="DRAFT",
            created_at=func.now(),
            published_at=None,
        )
    )
    step_rows = [_step_values(result, step) for step in result.steps]
    connection.execute(insert(backtest_steps), step_rows)
    fill_rows = [_fill_values(result, step, fill) for step in result.steps for fill in step.fills]
    connection.execute(insert(backtest_fills), fill_rows)
    connection.execute(
        update(backtest_runs)
        .where(
            backtest_runs.c.backtest_result_sha256 == result.backtest_result_sha256,
            backtest_runs.c.publication_state == "DRAFT",
        )
        .values(publication_state="PUBLISHED", published_at=func.now())
    )
    return BacktestPublicationResult(result=result, reused=False)


def build_backtest(
    *,
    engine: Engine,
    store: TemporaryLocalArtifactStore,
    definition: BacktestDefinition,
) -> BacktestPublicationResult:
    """Replay exact persisted Ranking authority, simulate, and atomically publish a result."""

    definition = _fresh_definition(definition)
    if not isinstance(engine, Engine):
        raise TypeError("engine must be a SQLAlchemy Engine")
    if not isinstance(store, TemporaryLocalArtifactStore):
        raise TypeError("store must be a TemporaryLocalArtifactStore")

    with engine.begin() as connection:
        rankings = tuple(
            _load_ranking(connection, engine=engine, store=store, ref=ref)
            for ref in definition.ranking_sequence
        )
        prices_by_step = tuple(
            _exact_execution_prices(
                store=store,
                engine=engine,
                connection=connection,
                authority=rankings[index + 1],
                execution_date=rankings[index + 1].snapshot.as_of_date,
                selected=tuple(
                    BacktestTarget(
                        market=entry.market,
                        short_code=entry.short_code,
                        standard_code=entry.standard_code,
                        signal_rank=entry.rank,
                        target_weight=_exact(
                            Fraction(
                                1,
                                sum(
                                    candidate.rank <= definition.top_k
                                    for candidate in rankings[index].snapshot.entries
                                ),
                            )
                        ),
                    )
                    for entry in rankings[index].snapshot.entries
                    if entry.rank <= definition.top_k
                ),
            )
            for index in range(len(rankings) - 1)
        )
        result = _simulate(
            definition=definition,
            rankings=rankings,
            prices_by_step=prices_by_step,
        )
        return _publish_result(connection, result)


__all__ = [
    "BACKTEST_COST_POLICY",
    "BACKTEST_FILL_POLICY",
    "BACKTEST_RESULT_GRADE",
    "BACKTEST_SELECTION_POLICY",
    "BacktestAuthorityError",
    "BacktestConflictError",
    "BacktestDefinition",
    "BacktestIntegrityError",
    "BacktestMetrics",
    "BacktestPublicationResult",
    "BacktestResult",
    "BacktestSplit",
    "BacktestStep",
    "BacktestTarget",
    "ExactBacktestRational",
    "RankingSnapshotRef",
    "SimulatedFill",
    "SimulatedOrderIntent",
    "build_backtest",
]
