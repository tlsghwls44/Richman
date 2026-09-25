"""Exact, bounded cross-sectional ranking from persisted Phase 4 factors."""

from __future__ import annotations

import re
from collections import Counter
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
from core.market_data.canonical import canonical_json_bytes, canonical_sha256
from core.market_data.contracts import ContractModel, PinnedDatasetRef
from core.market_data.factors import (
    FACTOR_SET_V1,
    PHASE4_FACTOR_CONTRACT_VERSION,
    FactorId,
    FactorIntegrityError,
    FactorObservation,
    FactorSnapshot,
    _derive_factor_snapshot,
    _read_research_run_pin,
    _replay_pinned_universe,
    _verify_persisted_factor_snapshot,
)
from core.market_data.krx_normalization import KrxMarket
from core.market_data.persistence import (
    factor_snapshots,
    ranking_entries,
    ranking_factor_contributions,
    ranking_snapshots,
)
from core.market_data.universe import UniverseRef

RANKING_DEFINITION_CONTRACT_VERSION = "p5-ranking-definition-v1"
RANKING_NORMALIZATION_VERSION = "PERCENTILE_MIDRANK_V1"
RANKING_SINGLETON_POLICY = "SINGLETON_SCORE_HALF_V1"
RANKING_TIE_POLICY = "COMPETITION_RANK_V1"
RANKING_MISSING_POLICY = "FAIL_CLOSED"
RANKING_SNAPSHOT_CONTRACT_VERSION = "p5-ranking-snapshot-v1"
RANKING_ENTRY_CONTRACT_VERSION = "p5-ranking-entry-v1"
RANKING_CONTRIBUTION_CONTRACT_VERSION = "p5-factor-contribution-v1"

_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
_SYMBOL_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:/+-]*$")


class RankingDirection(StrEnum):
    """The bounded v1 policy compares larger raw values as better."""

    HIGHER_IS_BETTER = "HIGHER_IS_BETTER"


def _validate_symbol(value: str, *, field_name: str) -> str:
    if not value or not _SYMBOL_RE.fullmatch(value):
        raise ValueError(f"{field_name} must be a non-empty symbolic identifier")
    return value


def _validate_sha256(value: str, *, field_name: str) -> str:
    if not _SHA256_RE.fullmatch(value):
        raise ValueError(f"{field_name} must be lowercase SHA-256 hex")
    return value


def _canonical_rational_input(value: object) -> object:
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


class ExactRational(ContractModel):
    """Reduced exact rational used for contributions and composite scores."""

    numerator: int = Field(strict=True, ge=0)
    denominator: int = Field(strict=True, ge=1)

    @model_validator(mode="before")
    @classmethod
    def reduce_input(cls, value: object) -> object:
        return _canonical_rational_input(value)

    @model_validator(mode="after")
    def validate_reduced_form(self) -> Self:
        if gcd(self.numerator, self.denominator) != 1:
            raise ValueError("rational value must use reduced canonical form")
        return self


class ExactRationalScore(ContractModel):
    """Reduced exact percentile score in the closed interval [0, 1]."""

    numerator: int = Field(strict=True, ge=0)
    denominator: int = Field(strict=True, ge=1)

    @model_validator(mode="before")
    @classmethod
    def reduce_input(cls, value: object) -> object:
        return _canonical_rational_input(value)

    @model_validator(mode="after")
    def validate_score(self) -> Self:
        if gcd(self.numerator, self.denominator) != 1:
            raise ValueError("rational score must use reduced canonical form")
        if self.numerator > self.denominator:
            raise ValueError("normalized score must be between zero and one")
        return self


def _rational(value: Fraction) -> ExactRational:
    if value < 0:
        raise ValueError("ranking arithmetic cannot produce a negative score")
    return ExactRational(numerator=value.numerator, denominator=value.denominator)


def _normalized(value: Fraction) -> ExactRationalScore:
    return ExactRationalScore(numerator=value.numerator, denominator=value.denominator)


class RankingFactorPolicy(ContractModel):
    """One exact factor identity, direction, and positive integer weight."""

    factor_id: FactorId
    factor_version: str
    factor_definition_sha256: str
    direction: RankingDirection = RankingDirection.HIGHER_IS_BETTER
    weight: int = Field(strict=True, ge=1)

    @field_validator("factor_version")
    @classmethod
    def validate_factor_version(cls, value: str) -> str:
        return _validate_symbol(value, field_name="factor_version")

    @field_validator("factor_definition_sha256")
    @classmethod
    def validate_factor_digest(cls, value: str) -> str:
        return _validate_sha256(value, field_name="factor_definition_sha256")


class RankingDefinition(ContractModel):
    """Versioned equal or custom positive-integer weighting policy for Phase 5 v1."""

    contract_version: Literal["p5-ranking-definition-v1"] = "p5-ranking-definition-v1"
    ranking_id: str
    ranking_version: str
    factor_set_id: str
    factor_set_version: str
    factor_set_sha256: str
    normalization_version: Literal["PERCENTILE_MIDRANK_V1"] = "PERCENTILE_MIDRANK_V1"
    singleton_policy: Literal["SINGLETON_SCORE_HALF_V1"] = "SINGLETON_SCORE_HALF_V1"
    tie_policy: Literal["COMPETITION_RANK_V1"] = "COMPETITION_RANK_V1"
    missing_policy: Literal["FAIL_CLOSED"] = "FAIL_CLOSED"
    factors: tuple[RankingFactorPolicy, ...]

    @field_validator("ranking_id", "ranking_version", "factor_set_id", "factor_set_version")
    @classmethod
    def validate_symbols(cls, value: str, info: ValidationInfo) -> str:
        if info.field_name is None:
            raise ValueError("field context is required")
        return _validate_symbol(value, field_name=info.field_name)

    @field_validator("factor_set_sha256")
    @classmethod
    def validate_factor_set_hash(cls, value: str) -> str:
        return _validate_sha256(value, field_name="factor_set_sha256")

    @field_validator("factors")
    @classmethod
    def sort_factors(
        cls, values: tuple[RankingFactorPolicy, ...]
    ) -> tuple[RankingFactorPolicy, ...]:
        return tuple(sorted(values, key=lambda item: item.factor_id.value))

    @model_validator(mode="after")
    def validate_exact_v1_factor_set(self) -> Self:
        if (
            self.factor_set_id != FACTOR_SET_V1.factor_set_id
            or self.factor_set_version != FACTOR_SET_V1.factor_set_version
            or self.factor_set_sha256 != FACTOR_SET_V1.factor_set_sha256
        ):
            raise ValueError("Phase 5 v1 requires the exact Phase 4 raw-factor set")
        ids = tuple(item.factor_id for item in self.factors)
        if len(ids) != len(set(ids)) or set(ids) != set(FactorId):
            raise ValueError("ranking definition requires exactly the three Phase 4 factors")
        definitions = {item.factor_id: item for item in FACTOR_SET_V1.factors}
        for policy in self.factors:
            expected = definitions[policy.factor_id]
            if (
                policy.factor_version != expected.factor_version
                or policy.factor_definition_sha256 != expected.factor_definition_sha256
                or policy.direction is not RankingDirection.HIGHER_IS_BETTER
            ):
                raise ValueError("ranking factor identity/direction differs from v1 policy")
        return self

    @property
    def ranking_definition_sha256(self) -> str:
        return canonical_sha256(self)


RANKING_DEFINITION_V1 = RankingDefinition(
    ranking_id="bounded-research-equal-weight",
    ranking_version="v1",
    factor_set_id=FACTOR_SET_V1.factor_set_id,
    factor_set_version=FACTOR_SET_V1.factor_set_version,
    factor_set_sha256=FACTOR_SET_V1.factor_set_sha256,
    factors=tuple(
        RankingFactorPolicy(
            factor_id=factor.factor_id,
            factor_version=factor.factor_version,
            factor_definition_sha256=factor.factor_definition_sha256,
            direction=RankingDirection.HIGHER_IS_BETTER,
            weight=1,
        )
        for factor in FACTOR_SET_V1.factors
    ),
)


class FactorNormalizedScore(ContractModel):
    """One exact midrank percentile and its persisted Phase 4 observation source."""

    market: KrxMarket
    short_code: str
    standard_code: str | None = None
    factor_id: FactorId
    factor_version: str
    factor_definition_sha256: str
    raw_value: int = Field(strict=True, ge=0)
    normalized_score: ExactRationalScore
    direction: RankingDirection
    source_factor_observation_sha256: str

    @field_validator("market", "short_code")
    @classmethod
    def validate_identity(cls, value: str, info: ValidationInfo) -> str:
        if not value or not value.strip():
            raise ValueError(f"{info.field_name or 'security identity'} must not be blank")
        return value

    @field_validator("standard_code")
    @classmethod
    def validate_standard_code(cls, value: str | None) -> str | None:
        if value is not None and not value.strip():
            raise ValueError("standard_code must not be blank")
        return value

    @field_validator("factor_version")
    @classmethod
    def validate_factor_version(cls, value: str) -> str:
        return _validate_symbol(value, field_name="factor_version")

    @field_validator("factor_definition_sha256", "source_factor_observation_sha256")
    @classmethod
    def validate_hashes(cls, value: str, info: ValidationInfo) -> str:
        if info.field_name is None:
            raise ValueError("field context is required")
        return _validate_sha256(value, field_name=info.field_name)


class FactorContribution(ContractModel):
    """Exact integer-weighted contribution retaining its normalized source."""

    contract_version: Literal["p5-factor-contribution-v1"] = "p5-factor-contribution-v1"
    normalized: FactorNormalizedScore
    weight: int = Field(strict=True, ge=1)
    weighted_contribution: ExactRational

    @model_validator(mode="after")
    def validate_exact_contribution(self) -> Self:
        score = self.normalized.normalized_score
        expected = Fraction(score.numerator * self.weight, score.denominator)
        if (
            Fraction(
                self.weighted_contribution.numerator,
                self.weighted_contribution.denominator,
            )
            != expected
        ):
            raise ValueError("weighted contribution must equal exact score multiplied by weight")
        return self

    @property
    def contribution_sha256(self) -> str:
        return canonical_sha256(self)


class RankingEntry(ContractModel):
    """One ranked security with the exact sum and complete factor explanation."""

    contract_version: Literal["p5-ranking-entry-v1"] = "p5-ranking-entry-v1"
    market: KrxMarket
    short_code: str
    standard_code: str | None = None
    factor_snapshot_sha256: str
    composite_score: ExactRational
    rank: int = Field(strict=True, ge=1)
    contributions: tuple[FactorContribution, ...]

    @field_validator("short_code")
    @classmethod
    def validate_short_code(cls, value: str) -> str:
        if not value or not value.strip():
            raise ValueError("short_code must not be blank")
        return value

    @field_validator("standard_code")
    @classmethod
    def validate_standard_code(cls, value: str | None) -> str | None:
        if value is not None and not value.strip():
            raise ValueError("standard_code must not be blank")
        return value

    @field_validator("factor_snapshot_sha256")
    @classmethod
    def validate_factor_snapshot_hash(cls, value: str) -> str:
        return _validate_sha256(value, field_name="factor_snapshot_sha256")

    @field_validator("contributions")
    @classmethod
    def sort_contributions(
        cls, values: tuple[FactorContribution, ...]
    ) -> tuple[FactorContribution, ...]:
        return tuple(sorted(values, key=lambda item: item.normalized.factor_id.value))

    @model_validator(mode="after")
    def validate_entry_arithmetic(self) -> Self:
        factor_ids = tuple(item.normalized.factor_id for item in self.contributions)
        if len(factor_ids) != len(set(factor_ids)):
            raise ValueError("duplicate factor contribution is forbidden")
        if set(factor_ids) != set(FactorId):
            raise ValueError("each ranking entry requires all three factor contributions")
        for contribution in self.contributions:
            normalized = contribution.normalized
            if (normalized.market, normalized.short_code) != (self.market, self.short_code):
                raise ValueError("factor contribution security identity differs from entry")
        total = sum(
            (
                Fraction(
                    item.weighted_contribution.numerator,
                    item.weighted_contribution.denominator,
                )
                for item in self.contributions
            ),
            Fraction(0, 1),
        )
        if total != Fraction(self.composite_score.numerator, self.composite_score.denominator):
            raise ValueError("composite score must equal the exact sum of contributions")
        return self

    @property
    def entry_sha256(self) -> str:
        return canonical_sha256(self)


class RankingSnapshot(ContractModel):
    """Complete immutable ranking result bound to one exact Phase 4 snapshot."""

    contract_version: Literal["p5-ranking-snapshot-v1"] = "p5-ranking-snapshot-v1"
    research_run_id: UUID
    input_pin_sha256: str
    pinned_dataset: PinnedDatasetRef
    universe: UniverseRef
    as_of_date: date
    factor_snapshot_sha256: str
    factor_set_sha256: str
    ranking_definition: RankingDefinition
    ranking_definition_sha256: str
    entries: tuple[RankingEntry, ...]

    @field_validator("input_pin_sha256", "factor_snapshot_sha256", "factor_set_sha256")
    @classmethod
    def validate_hash_fields(cls, value: str, info: ValidationInfo) -> str:
        if info.field_name is None:
            raise ValueError("field context is required")
        return _validate_sha256(value, field_name=info.field_name)

    @field_validator("ranking_definition_sha256")
    @classmethod
    def validate_definition_hash(cls, value: str) -> str:
        return _validate_sha256(value, field_name="ranking_definition_sha256")

    @field_validator("entries")
    @classmethod
    def sort_entries(cls, values: tuple[RankingEntry, ...]) -> tuple[RankingEntry, ...]:
        return tuple(sorted(values, key=lambda item: (item.market.value, item.short_code)))

    @model_validator(mode="after")
    def validate_complete_ranking(self) -> Self:
        try:
            fresh_definition = RankingDefinition.model_validate(
                self.ranking_definition.model_dump(mode="python")
            )
        except ValidationError as exc:
            raise ValueError("ranking definition failed fresh reconstruction") from exc
        if fresh_definition != self.ranking_definition:
            raise ValueError("ranking definition changed during fresh reconstruction")
        if self.as_of_date != self.universe.as_of_date:
            raise ValueError("ranking date must match exact Universe date")
        if self.factor_set_sha256 != self.ranking_definition.factor_set_sha256:
            raise ValueError("ranking definition must bind the exact FactorSet")
        if self.ranking_definition_sha256 != self.ranking_definition.ranking_definition_sha256:
            raise ValueError("ranking definition digest changed")
        keys = [(item.market, item.short_code) for item in self.entries]
        if len(keys) != len(set(keys)):
            raise ValueError("duplicate ranking entry is forbidden")
        if any(item.factor_snapshot_sha256 != self.factor_snapshot_sha256 for item in self.entries):
            raise ValueError("ranking entry must bind the exact FactorSnapshot")
        policy = {item.factor_id: item for item in self.ranking_definition.factors}
        for entry in self.entries:
            if len(entry.contributions) != len(policy):
                raise ValueError("ranking contribution coverage is incomplete")
            for contribution in entry.contributions:
                normalized = contribution.normalized
                expected = policy[normalized.factor_id]
                if (
                    normalized.factor_version != expected.factor_version
                    or normalized.factor_definition_sha256 != expected.factor_definition_sha256
                    or normalized.direction is not expected.direction
                    or contribution.weight != expected.weight
                ):
                    raise ValueError("ranking contribution differs from its RankingDefinition")
        previous: Fraction | None = None
        expected_rank = 0
        for index, entry in enumerate(
            sorted(
                self.entries,
                key=lambda item: (
                    -Fraction(item.composite_score.numerator, item.composite_score.denominator),
                    item.market.value,
                    item.short_code,
                ),
            ),
            start=1,
        ):
            score = Fraction(entry.composite_score.numerator, entry.composite_score.denominator)
            if previous is None or score != previous:
                expected_rank = index
                previous = score
            if entry.rank != expected_rank:
                raise ValueError("rank must follow descending competition-rank policy")
        return self

    @property
    def entry_count(self) -> int:
        return len(self.entries)

    @property
    def ranking_snapshot_sha256(self) -> str:
        return canonical_sha256(self)


class RankingConflictError(RuntimeError):
    """A ResearchRun/ranking-ID/version key already names different semantics."""


class RankingIntegrityError(RuntimeError):
    """Persisted ResearchRun, FactorSnapshot, or Ranking records drifted."""


class RankingCoverageError(RuntimeError):
    """Authoritative FactorSnapshot coverage is incomplete for bounded ranking."""


@dataclass(frozen=True)
class RankingPublicationResult:
    snapshot: RankingSnapshot
    reused: bool


def _fresh_ranking_definition(value: RankingDefinition) -> RankingDefinition:
    if not isinstance(value, RankingDefinition):
        raise TypeError("ranking_definition must be a versioned RankingDefinition")
    return RankingDefinition.model_validate(value.model_dump(mode="python"))


def _normalized_by_factor(
    observations: tuple[FactorObservation, ...],
    *,
    securities: tuple[tuple[KrxMarket, str], ...],
) -> dict[tuple[FactorId, tuple[KrxMarket, str]], ExactRationalScore]:
    output: dict[tuple[FactorId, tuple[KrxMarket, str]], ExactRationalScore] = {}
    count = len(securities)
    if count == 0:
        raise RankingCoverageError("an empty included Universe cannot produce a Ranking")
    for factor in FactorId:
        values = {
            (item.market, item.short_code): item.raw_value
            for item in observations
            if item.factor_id is factor
        }
        if set(values) != set(securities):
            raise RankingCoverageError(
                f"{factor.value} coverage differs from the exact included security set"
            )
        if count == 1:
            only = securities[0]
            output[(factor, only)] = ExactRationalScore(numerator=1, denominator=2)
            continue
        frequencies = Counter(values.values())
        strictly_below = 0
        by_value: dict[int, ExactRationalScore] = {}
        for raw_value in sorted(frequencies):
            tied_count = frequencies[raw_value]
            by_value[raw_value] = _normalized(Fraction(2 * strictly_below + tied_count, 2 * count))
            strictly_below += tied_count
        for security, raw_value in values.items():
            output[(factor, security)] = by_value[raw_value]
    return output


def _derive_ranking_snapshot(
    *,
    factor_snapshot: FactorSnapshot,
    ranking_definition: RankingDefinition,
) -> RankingSnapshot:
    if (
        factor_snapshot.factor_set.factor_set_id != ranking_definition.factor_set_id
        or factor_snapshot.factor_set.factor_set_version != ranking_definition.factor_set_version
        or factor_snapshot.factor_set_sha256 != ranking_definition.factor_set_sha256
    ):
        raise RankingIntegrityError("FactorSnapshot does not bind the exact RankingDefinition set")
    grouped: dict[tuple[KrxMarket, str], dict[FactorId, FactorObservation]] = {}
    for observation in factor_snapshot.observations:
        key = (observation.market, observation.short_code)
        per_factor = grouped.setdefault(key, {})
        if observation.factor_id in per_factor:
            raise RankingCoverageError("duplicate factor/security observation is forbidden")
        per_factor[observation.factor_id] = observation
    securities = tuple(sorted(grouped, key=lambda item: (item[0].value, item[1])))
    if not securities:
        raise RankingCoverageError("an empty included Universe cannot produce a Ranking")
    if any(set(grouped[key]) != set(FactorId) for key in securities):
        raise RankingCoverageError("every included security must have all three raw factors")
    if len(factor_snapshot.observations) != len(securities) * len(FactorId):
        raise RankingCoverageError("FactorSnapshot observation count is incomplete")

    normalized = _normalized_by_factor(factor_snapshot.observations, securities=securities)
    policies = {item.factor_id: item for item in ranking_definition.factors}
    draft: list[tuple[tuple[KrxMarket, str], tuple[FactorContribution, ...], Fraction]] = []
    for key in securities:
        contributions: list[FactorContribution] = []
        composite = Fraction(0, 1)
        for factor_id in FactorId:
            observation = grouped[key][factor_id]
            policy = policies[factor_id]
            normalized_contract = FactorNormalizedScore(
                market=observation.market,
                short_code=observation.short_code,
                standard_code=observation.standard_code,
                factor_id=factor_id,
                factor_version=observation.factor_version,
                factor_definition_sha256=observation.factor_definition_sha256,
                raw_value=observation.raw_value,
                normalized_score=normalized[(factor_id, key)],
                direction=policy.direction,
                source_factor_observation_sha256=observation.observation_sha256,
            )
            normalized_score = normalized_contract.normalized_score
            weighted = Fraction(
                normalized_score.numerator * policy.weight,
                normalized_score.denominator,
            )
            contribution = FactorContribution(
                normalized=normalized_contract,
                weight=policy.weight,
                weighted_contribution=_rational(weighted),
            )
            contributions.append(contribution)
            composite += weighted
        draft.append((key, tuple(contributions), composite))

    ordered_by_score = sorted(
        draft,
        key=lambda item: (-item[2], item[0][0].value, item[0][1]),
    )
    rank_by_security: dict[tuple[KrxMarket, str], int] = {}
    prior: Fraction | None = None
    rank = 0
    for index, (key, _contributions, score) in enumerate(ordered_by_score, start=1):
        if prior is None or score != prior:
            rank = index
            prior = score
        rank_by_security[key] = rank

    entries = tuple(
        RankingEntry(
            market=key[0],
            short_code=key[1],
            standard_code=grouped[key][FactorId.SIZE_MARKET_CAP_RAW].standard_code,
            factor_snapshot_sha256=factor_snapshot.factor_snapshot_sha256,
            composite_score=_rational(score),
            rank=rank_by_security[key],
            contributions=contributions,
        )
        for key, contributions, score in draft
    )
    return RankingSnapshot(
        research_run_id=factor_snapshot.research_run_id,
        input_pin_sha256=factor_snapshot.input_pin_sha256,
        pinned_dataset=factor_snapshot.pinned_dataset,
        universe=factor_snapshot.universe,
        as_of_date=factor_snapshot.as_of_date,
        factor_snapshot_sha256=factor_snapshot.factor_snapshot_sha256,
        factor_set_sha256=factor_snapshot.factor_set_sha256,
        ranking_definition=ranking_definition,
        ranking_definition_sha256=ranking_definition.ranking_definition_sha256,
        entries=entries,
    )


def _entry_values(snapshot: RankingSnapshot, entry: RankingEntry) -> dict[str, object]:
    return {
        "ranking_snapshot_sha256": snapshot.ranking_snapshot_sha256,
        "factor_snapshot_sha256": snapshot.factor_snapshot_sha256,
        "market": entry.market.value,
        "short_code": entry.short_code,
        "standard_code": entry.standard_code,
        "rank": entry.rank,
        "composite_numerator": str(entry.composite_score.numerator),
        "composite_denominator": str(entry.composite_score.denominator),
        "entry_sha256": entry.entry_sha256,
        "canonical_entry": canonical_json_bytes(
            {
                "entry_contract_version": RANKING_ENTRY_CONTRACT_VERSION,
                "entry": entry,
                "entry_sha256": entry.entry_sha256,
            }
        ),
    }


def _contribution_values(
    snapshot: RankingSnapshot,
    entry: RankingEntry,
    contribution: FactorContribution,
) -> dict[str, object]:
    normalized = contribution.normalized
    return {
        "ranking_snapshot_sha256": snapshot.ranking_snapshot_sha256,
        "factor_snapshot_sha256": snapshot.factor_snapshot_sha256,
        "market": entry.market.value,
        "short_code": entry.short_code,
        "factor_id": normalized.factor_id.value,
        "factor_version": normalized.factor_version,
        "factor_definition_sha256": normalized.factor_definition_sha256,
        "raw_value_integer": str(normalized.raw_value),
        "normalized_numerator": str(normalized.normalized_score.numerator),
        "normalized_denominator": str(normalized.normalized_score.denominator),
        "direction": normalized.direction.value,
        "weight_integer": str(contribution.weight),
        "contribution_numerator": str(contribution.weighted_contribution.numerator),
        "contribution_denominator": str(contribution.weighted_contribution.denominator),
        "source_factor_observation_sha256": normalized.source_factor_observation_sha256,
        "contribution_sha256": contribution.contribution_sha256,
        "canonical_contribution": canonical_json_bytes(
            {
                "contribution_contract_version": RANKING_CONTRIBUTION_CONTRACT_VERSION,
                "contribution": contribution,
                "contribution_sha256": contribution.contribution_sha256,
            }
        ),
    }


def _snapshot_values(snapshot: RankingSnapshot) -> dict[str, object]:
    definition = snapshot.ranking_definition
    return {
        "ranking_snapshot_sha256": snapshot.ranking_snapshot_sha256,
        "research_run_id": snapshot.research_run_id,
        "input_pin_sha256": snapshot.input_pin_sha256,
        "factor_snapshot_sha256": snapshot.factor_snapshot_sha256,
        "dataset_id": snapshot.pinned_dataset.dataset.dataset_id,
        "dataset_version": snapshot.pinned_dataset.dataset.dataset_version,
        "manifest_sha256": snapshot.pinned_dataset.manifest_sha256,
        "universe_id": snapshot.universe.universe_id,
        "universe_version": snapshot.universe.universe_version,
        "as_of_date": snapshot.as_of_date,
        "universe_sha256": snapshot.universe.universe_sha256,
        "factor_set_id": definition.factor_set_id,
        "factor_set_version": definition.factor_set_version,
        "factor_set_sha256": snapshot.factor_set_sha256,
        "ranking_id": definition.ranking_id,
        "ranking_version": definition.ranking_version,
        "ranking_definition_sha256": snapshot.ranking_definition_sha256,
        "canonical_ranking_definition": canonical_json_bytes(definition),
        "entry_count": snapshot.entry_count,
    }


def _verify_persisted_ranking_snapshot(
    connection: Connection,
    *,
    snapshot: RankingSnapshot,
) -> None:
    row = (
        connection.execute(
            select(ranking_snapshots).where(
                ranking_snapshots.c.ranking_snapshot_sha256 == snapshot.ranking_snapshot_sha256
            )
        )
        .mappings()
        .one_or_none()
    )
    if row is None or row["published_at"] is None or row["publication_state"] != "PUBLISHED":
        raise RankingIntegrityError("published Ranking snapshot is missing")
    expected_snapshot = _snapshot_values(snapshot)
    expected_snapshot["publication_state"] = "PUBLISHED"
    if any(row[field] != value for field, value in expected_snapshot.items()):
        raise RankingIntegrityError("persisted Ranking snapshot metadata changed")

    entry_rows = (
        connection.execute(
            select(ranking_entries)
            .where(ranking_entries.c.ranking_snapshot_sha256 == snapshot.ranking_snapshot_sha256)
            .order_by(ranking_entries.c.market, ranking_entries.c.short_code)
        )
        .mappings()
        .all()
    )
    expected_entries = [_entry_values(snapshot, entry) for entry in snapshot.entries]
    if len(entry_rows) != len(expected_entries):
        raise RankingIntegrityError("persisted Ranking entry count changed")
    for actual, expected in zip(entry_rows, expected_entries, strict=True):
        if any(actual[field] != value for field, value in expected.items()):
            raise RankingIntegrityError("persisted Ranking entry provenance changed")

    contribution_rows = (
        connection.execute(
            select(ranking_factor_contributions)
            .where(
                ranking_factor_contributions.c.ranking_snapshot_sha256
                == snapshot.ranking_snapshot_sha256
            )
            .order_by(
                ranking_factor_contributions.c.market,
                ranking_factor_contributions.c.short_code,
                ranking_factor_contributions.c.factor_id,
            )
        )
        .mappings()
        .all()
    )
    expected_contributions = [
        _contribution_values(snapshot, entry, contribution)
        for entry in snapshot.entries
        for contribution in entry.contributions
    ]
    if len(contribution_rows) != len(expected_contributions):
        raise RankingIntegrityError("persisted Ranking contribution count changed")
    for actual, expected in zip(contribution_rows, expected_contributions, strict=True):
        if any(actual[field] != value for field, value in expected.items()):
            raise RankingIntegrityError("persisted Ranking contribution provenance changed")


def _publish_ranking_snapshot(
    connection: Connection,
    *,
    snapshot: RankingSnapshot,
) -> RankingPublicationResult:
    definition = snapshot.ranking_definition
    logical_key = (
        ranking_snapshots.c.research_run_id == snapshot.research_run_id,
        ranking_snapshots.c.ranking_id == definition.ranking_id,
        ranking_snapshots.c.ranking_version == definition.ranking_version,
    )
    existing = (
        connection.execute(select(ranking_snapshots).where(*logical_key).with_for_update())
        .mappings()
        .one_or_none()
    )
    if existing is not None:
        if existing["ranking_snapshot_sha256"] != snapshot.ranking_snapshot_sha256:
            raise RankingConflictError(
                "ResearchRun/ranking ID/version already names conflicting semantics"
            )
        _verify_persisted_ranking_snapshot(connection, snapshot=snapshot)
        return RankingPublicationResult(snapshot=snapshot, reused=True)

    connection.execute(
        insert(ranking_snapshots).values(
            **_snapshot_values(snapshot),
            publication_state="DRAFT",
            created_at=func.now(),
            published_at=None,
        )
    )
    if snapshot.entries:
        connection.execute(
            insert(ranking_entries),
            [_entry_values(snapshot, entry) for entry in snapshot.entries],
        )
        contribution_rows = [
            _contribution_values(snapshot, entry, contribution)
            for entry in snapshot.entries
            for contribution in entry.contributions
        ]
        connection.execute(insert(ranking_factor_contributions), contribution_rows)
    connection.execute(
        update(ranking_snapshots)
        .where(
            ranking_snapshots.c.ranking_snapshot_sha256 == snapshot.ranking_snapshot_sha256,
            ranking_snapshots.c.publication_state == "DRAFT",
        )
        .values(publication_state="PUBLISHED", published_at=func.now())
    )
    return RankingPublicationResult(snapshot=snapshot, reused=False)


def _load_authoritative_factor_snapshot(
    connection: Connection,
    *,
    engine: Engine,
    store: TemporaryLocalArtifactStore,
    research_run_id: UUID,
    ranking_definition: RankingDefinition,
) -> FactorSnapshot:
    input_pin = _read_research_run_pin(connection, research_run_id=research_run_id)
    connection.execute(
        text("SELECT pg_advisory_xact_lock(hashtext('ranking-snapshot'), hashtext(:logical_key))"),
        {
            "logical_key": (
                f"{research_run_id}:{ranking_definition.ranking_id}:"
                f"{ranking_definition.ranking_version}"
            )
        },
    )
    persisted = (
        connection.execute(
            select(factor_snapshots)
            .where(
                factor_snapshots.c.research_run_id == research_run_id,
                factor_snapshots.c.factor_set_id == ranking_definition.factor_set_id,
                factor_snapshots.c.factor_set_version == ranking_definition.factor_set_version,
            )
            .with_for_update()
        )
        .mappings()
        .one_or_none()
    )
    if persisted is None:
        raise FactorIntegrityError("required persisted FactorSnapshot was not found")
    if persisted["publication_state"] != "PUBLISHED":
        raise FactorIntegrityError("required FactorSnapshot is not published")
    if (
        persisted["factor_contract_version"] != PHASE4_FACTOR_CONTRACT_VERSION
        or persisted["factor_set_sha256"] != ranking_definition.factor_set_sha256
        or persisted["canonical_factor_set"] != canonical_json_bytes(FACTOR_SET_V1)
    ):
        raise FactorIntegrityError(
            "persisted FactorSnapshot does not bind exact Phase 5 v1 factors"
        )

    universe = _replay_pinned_universe(
        connection,
        engine=engine,
        store=store,
        input_pin=input_pin,
    )
    factor_snapshot = _derive_factor_snapshot(
        input_pin=input_pin,
        universe=universe,
        factor_set=FACTOR_SET_V1,
    )
    if persisted["factor_snapshot_sha256"] != factor_snapshot.factor_snapshot_sha256:
        raise FactorIntegrityError("persisted FactorSnapshot identity differs from exact replay")
    _verify_persisted_factor_snapshot(connection, snapshot=factor_snapshot)
    return factor_snapshot


def build_ranking_snapshot(
    *,
    engine: Engine,
    store: TemporaryLocalArtifactStore,
    research_run_id: UUID,
    ranking_definition: RankingDefinition = RANKING_DEFINITION_V1,
) -> RankingPublicationResult:
    """Revalidate exact persisted Phase 4 authority and publish one immutable Ranking."""

    if not isinstance(engine, Engine):
        raise TypeError("engine must be a SQLAlchemy Engine")
    if not isinstance(store, TemporaryLocalArtifactStore):
        raise TypeError("store must be a TemporaryLocalArtifactStore")
    if not isinstance(research_run_id, UUID):
        raise TypeError("research_run_id must be a persisted ResearchRun UUID")
    ranking_definition = _fresh_ranking_definition(ranking_definition)

    with engine.begin() as connection:
        factor_snapshot = _load_authoritative_factor_snapshot(
            connection,
            engine=engine,
            store=store,
            research_run_id=research_run_id,
            ranking_definition=ranking_definition,
        )
        snapshot = _derive_ranking_snapshot(
            factor_snapshot=factor_snapshot,
            ranking_definition=ranking_definition,
        )
        return _publish_ranking_snapshot(connection, snapshot=snapshot)


__all__ = [
    "RANKING_CONTRIBUTION_CONTRACT_VERSION",
    "RANKING_DEFINITION_CONTRACT_VERSION",
    "RANKING_DEFINITION_V1",
    "RANKING_ENTRY_CONTRACT_VERSION",
    "RANKING_MISSING_POLICY",
    "RANKING_NORMALIZATION_VERSION",
    "RANKING_SINGLETON_POLICY",
    "RANKING_SNAPSHOT_CONTRACT_VERSION",
    "RANKING_TIE_POLICY",
    "ExactRational",
    "ExactRationalScore",
    "FactorContribution",
    "FactorNormalizedScore",
    "RankingConflictError",
    "RankingCoverageError",
    "RankingDefinition",
    "RankingDirection",
    "RankingEntry",
    "RankingFactorPolicy",
    "RankingIntegrityError",
    "RankingPublicationResult",
    "RankingSnapshot",
    "build_ranking_snapshot",
]
