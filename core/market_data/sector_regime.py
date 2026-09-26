"""Point-in-time source-sector composition and bounded source-breadth regime."""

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

from pydantic import Field, ValidationError, field_validator, model_validator
from sqlalchemy import func, insert, select, text, update
from sqlalchemy.engine import Connection, Engine

from core.market_data.artifact_store import TemporaryLocalArtifactStore
from core.market_data.backtesting import (
    BacktestAuthorityError,
    RankingSnapshotRef,
    _load_ranking,
)
from core.market_data.canonical import canonical_json_bytes, canonical_sha256, manifest_sha256
from core.market_data.contracts import ContractModel, DatasetVersionRef
from core.market_data.dataset_publication import DatasetMaterialization, DatasetPublicationManifest
from core.market_data.dataset_publisher import replay_published_dataset
from core.market_data.krx_normalization import (
    KrxDailyNormalizationResult,
    KrxDailyObservation,
    KrxMarket,
    KrxMasterNormalizationResult,
    KrxMasterObservation,
    KrxTradeActivity,
)
from core.market_data.persistence import (
    ranking_snapshots,
    sector_assignments,
    sector_breadth_observations,
    sector_exposures,
    sector_regime_snapshots,
)
from core.market_data.ranking import RankingSnapshot

SECTOR_REGIME_DEFINITION_CONTRACT_VERSION = "p7-sector-regime-definition-v1"
SECTOR_ASSIGNMENT_CONTRACT_VERSION = "p7-source-sector-assignment-v1"
SECTOR_EXPOSURE_CONTRACT_VERSION = "p7-ranking-composition-exposure-v1"
BREADTH_OBSERVATION_CONTRACT_VERSION = "p7-source-breadth-observation-v1"
BREADTH_SUMMARY_CONTRACT_VERSION = "p7-source-breadth-summary-v1"
SECTOR_REGIME_SNAPSHOT_CONTRACT_VERSION = "p7-sector-regime-snapshot-v1"
SECTOR_REGIME_RESULT_GRADE = "BOUNDED_SECTOR_REGIME_RESEARCH"

_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
_SYMBOL_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:/+-]*$")


def _validate_symbol(value: str, *, field_name: str) -> str:
    if not value or not _SYMBOL_RE.fullmatch(value):
        raise ValueError(f"{field_name} must be a non-empty symbolic identifier")
    return value


def _validate_sha256(value: str, *, field_name: str) -> str:
    if not _SHA256_RE.fullmatch(value):
        raise ValueError(f"{field_name} must be lowercase SHA-256 hex")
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


class ExactSectorRegimeRational(ContractModel):
    """Canonical signed rational; float conversion is deliberately unsupported."""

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


def _fraction(value: ExactSectorRegimeRational) -> Fraction:
    return Fraction(value.numerator, value.denominator)


def _exact(value: Fraction) -> ExactSectorRegimeRational:
    return ExactSectorRegimeRational(numerator=value.numerator, denominator=value.denominator)


class SectorRegimeDefinition(ContractModel):
    """Versioned research policy for source labels, ranking share, and breadth."""

    contract_version: Literal["p7-sector-regime-definition-v1"] = "p7-sector-regime-definition-v1"
    definition_id: str
    definition_version: str
    ranking_policy_version: Literal["p5-ranking-snapshot-v1"] = "p5-ranking-snapshot-v1"
    sector_assignment_version: Literal["p7-source-sector-assignment-v1"] = (
        "p7-source-sector-assignment-v1"
    )
    exposure_policy_version: Literal["RANKING_MEMBER_SHARE_V1"] = "RANKING_MEMBER_SHARE_V1"
    max_sector_member_share: ExactSectorRegimeRational
    breadth_policy_version: Literal["SOURCE_BREADTH_THRESHOLD_V1"] = "SOURCE_BREADTH_THRESHOLD_V1"
    positive_breadth_threshold: ExactSectorRegimeRational
    negative_breadth_threshold: ExactSectorRegimeRational
    result_grade: Literal["BOUNDED_SECTOR_REGIME_RESEARCH"] = "BOUNDED_SECTOR_REGIME_RESEARCH"

    @field_validator("definition_id", "definition_version")
    @classmethod
    def validate_symbols(cls, value: str) -> str:
        return _validate_symbol(value, field_name="definition identity")

    @model_validator(mode="after")
    def validate_thresholds(self) -> Self:
        share = _fraction(self.max_sector_member_share)
        positive = _fraction(self.positive_breadth_threshold)
        negative = _fraction(self.negative_breadth_threshold)
        if not Fraction(0) <= share <= Fraction(1):
            raise ValueError("max sector member share must be between zero and one")
        if not Fraction(-1) <= negative < positive <= Fraction(1):
            raise ValueError("breadth thresholds must satisfy -1 <= negative < positive <= 1")
        return self

    @property
    def definition_sha256(self) -> str:
        return canonical_sha256(self)


SECTOR_REGIME_DEFINITION_V1 = SectorRegimeDefinition(
    definition_id="source-sector-breadth",
    definition_version="v1",
    max_sector_member_share=ExactSectorRegimeRational(numerator=1, denominator=2),
    positive_breadth_threshold=ExactSectorRegimeRational(numerator=1, denominator=3),
    negative_breadth_threshold=ExactSectorRegimeRational(numerator=-1, denominator=3),
)


class SectorThresholdStatus(StrEnum):
    AT_OR_BELOW_THRESHOLD = "AT_OR_BELOW_THRESHOLD"
    ABOVE_THRESHOLD = "ABOVE_THRESHOLD"


class BreadthDirection(StrEnum):
    ADVANCING = "ADVANCING"
    UNCHANGED = "UNCHANGED"
    DECLINING = "DECLINING"


class BreadthRegime(StrEnum):
    POSITIVE_BREADTH = "POSITIVE_BREADTH"
    MIXED_BREADTH = "MIXED_BREADTH"
    NEGATIVE_BREADTH = "NEGATIVE_BREADTH"


def _source_label(value: str) -> str:
    if not value or not value.strip():
        raise ValueError("source sector label must not be blank")
    return value


class SectorAssignment(ContractModel):
    """One Ranking member assigned its exact-date opaque provider source label."""

    contract_version: Literal["p7-source-sector-assignment-v1"] = "p7-source-sector-assignment-v1"
    as_of_date: date
    market: KrxMarket
    short_code: str
    standard_code: str
    source_sector_label: str
    ranking_entry_sha256: str
    master_capture_id: UUID
    master_content_sha256: str
    master_capture_identity_sha256: str
    master_evidence_sha256: str

    @field_validator("short_code", "standard_code")
    @classmethod
    def validate_security_text(cls, value: str) -> str:
        if not value or not value.strip():
            raise ValueError("security identity text must not be blank")
        return value

    @field_validator("source_sector_label")
    @classmethod
    def preserve_nonblank_source_label(cls, value: str) -> str:
        return _source_label(value)

    @field_validator(
        "ranking_entry_sha256",
        "master_content_sha256",
        "master_capture_identity_sha256",
        "master_evidence_sha256",
    )
    @classmethod
    def validate_hashes(cls, value: str) -> str:
        return _validate_sha256(value, field_name="evidence hash")

    @property
    def assignment_sha256(self) -> str:
        return canonical_sha256(self)


class SectorExposure(ContractModel):
    """Exact equal-member composition share for one untouched source label."""

    contract_version: Literal["p7-ranking-composition-exposure-v1"] = (
        "p7-ranking-composition-exposure-v1"
    )
    source_sector_label: str
    member_count: int = Field(strict=True, ge=1)
    member_share: ExactSectorRegimeRational
    threshold: ExactSectorRegimeRational
    threshold_status: SectorThresholdStatus

    @field_validator("source_sector_label")
    @classmethod
    def preserve_nonblank_source_label(cls, value: str) -> str:
        return _source_label(value)

    @model_validator(mode="after")
    def validate_share_status(self) -> Self:
        share = _fraction(self.member_share)
        threshold = _fraction(self.threshold)
        if not Fraction(0) < share <= Fraction(1):
            raise ValueError("sector member share must be between zero and one")
        expected = (
            SectorThresholdStatus.ABOVE_THRESHOLD
            if share > threshold
            else SectorThresholdStatus.AT_OR_BELOW_THRESHOLD
        )
        if self.threshold_status is not expected:
            raise ValueError("sector threshold status differs from exact share comparison")
        return self

    @property
    def exposure_sha256(self) -> str:
        return canonical_sha256(self)


class BreadthObservation(ContractModel):
    """One exact-date source Daily previous-day difference for a ranked member."""

    contract_version: Literal["p7-source-breadth-observation-v1"] = (
        "p7-source-breadth-observation-v1"
    )
    as_of_date: date
    market: KrxMarket
    short_code: str
    ranking_entry_sha256: str
    previous_day_difference: int = Field(strict=True)
    direction: BreadthDirection
    daily_capture_id: UUID
    daily_content_sha256: str
    daily_capture_identity_sha256: str
    daily_evidence_sha256: str

    @field_validator("short_code")
    @classmethod
    def validate_short_code(cls, value: str) -> str:
        if not value or not value.strip():
            raise ValueError("short_code must not be blank")
        return value

    @field_validator(
        "ranking_entry_sha256",
        "daily_content_sha256",
        "daily_capture_identity_sha256",
        "daily_evidence_sha256",
    )
    @classmethod
    def validate_hashes(cls, value: str) -> str:
        return _validate_sha256(value, field_name="evidence hash")

    @model_validator(mode="after")
    def validate_direction(self) -> Self:
        expected = (
            BreadthDirection.ADVANCING
            if self.previous_day_difference > 0
            else BreadthDirection.DECLINING
            if self.previous_day_difference < 0
            else BreadthDirection.UNCHANGED
        )
        if self.direction is not expected:
            raise ValueError("breadth direction must follow the source difference sign")
        return self

    @property
    def observation_sha256(self) -> str:
        return canonical_sha256(self)


class BreadthSummary(ContractModel):
    """Complete exact count summary and threshold-only classification."""

    contract_version: Literal["p7-source-breadth-summary-v1"] = "p7-source-breadth-summary-v1"
    total_count: int = Field(strict=True, ge=1)
    advancing_count: int = Field(strict=True, ge=0)
    unchanged_count: int = Field(strict=True, ge=0)
    declining_count: int = Field(strict=True, ge=0)
    net_breadth: ExactSectorRegimeRational
    positive_threshold: ExactSectorRegimeRational
    negative_threshold: ExactSectorRegimeRational
    classification: BreadthRegime

    @model_validator(mode="after")
    def validate_counts_and_classification(self) -> Self:
        if self.advancing_count + self.unchanged_count + self.declining_count != self.total_count:
            raise ValueError("breadth counts must sum to the complete Ranking member count")
        exact_net = Fraction(self.advancing_count - self.declining_count, self.total_count)
        if _fraction(self.net_breadth) != exact_net:
            raise ValueError("net breadth must equal exact signed advancing-minus-declining share")
        negative = _fraction(self.negative_threshold)
        positive = _fraction(self.positive_threshold)
        if not Fraction(-1) <= negative < positive <= Fraction(1):
            raise ValueError("breadth thresholds must satisfy -1 <= negative < positive <= 1")
        expected = (
            BreadthRegime.POSITIVE_BREADTH
            if exact_net >= positive
            else BreadthRegime.NEGATIVE_BREADTH
            if exact_net <= negative
            else BreadthRegime.MIXED_BREADTH
        )
        if self.classification is not expected:
            raise ValueError("breadth classification differs from the pinned threshold policy")
        return self

    @property
    def breadth_summary_sha256(self) -> str:
        return canonical_sha256(self)


class SectorRegimeSnapshot(ContractModel):
    """Immutable point-in-time composition and source-breadth result."""

    contract_version: Literal["p7-sector-regime-snapshot-v1"] = "p7-sector-regime-snapshot-v1"
    ranking_snapshot_sha256: str
    research_run_id: UUID
    input_pin_sha256: str
    dataset_id: str
    dataset_version: str
    manifest_sha256: str
    materialization_sha256: str
    universe_id: str
    universe_version: str
    universe_sha256: str
    as_of_date: date
    definition: SectorRegimeDefinition
    definition_sha256: str
    assignments: tuple[SectorAssignment, ...]
    exposures: tuple[SectorExposure, ...]
    breadth_observations: tuple[BreadthObservation, ...]
    breadth: BreadthSummary
    result_grade: Literal["BOUNDED_SECTOR_REGIME_RESEARCH"] = "BOUNDED_SECTOR_REGIME_RESEARCH"

    @field_validator(
        "ranking_snapshot_sha256",
        "input_pin_sha256",
        "manifest_sha256",
        "materialization_sha256",
        "universe_sha256",
        "definition_sha256",
    )
    @classmethod
    def validate_hashes(cls, value: str) -> str:
        return _validate_sha256(value, field_name="snapshot provenance hash")

    @field_validator("dataset_id", "dataset_version", "universe_id", "universe_version")
    @classmethod
    def validate_tokens(cls, value: str) -> str:
        return _validate_symbol(value, field_name="lineage identity")

    @field_validator("assignments")
    @classmethod
    def sort_assignments(cls, values: tuple[SectorAssignment, ...]) -> tuple[SectorAssignment, ...]:
        return tuple(sorted(values, key=lambda item: (item.market.value, item.short_code)))

    @field_validator("exposures")
    @classmethod
    def sort_exposures(cls, values: tuple[SectorExposure, ...]) -> tuple[SectorExposure, ...]:
        return tuple(sorted(values, key=lambda item: item.source_sector_label))

    @field_validator("breadth_observations")
    @classmethod
    def sort_breadth(cls, values: tuple[BreadthObservation, ...]) -> tuple[BreadthObservation, ...]:
        return tuple(sorted(values, key=lambda item: (item.market.value, item.short_code)))

    @model_validator(mode="after")
    def validate_complete_result(self) -> Self:
        try:
            fresh_definition = SectorRegimeDefinition.model_validate(
                self.definition.model_dump(mode="python")
            )
        except ValidationError as exc:
            raise ValueError("SectorRegimeDefinition failed fresh reconstruction") from exc
        if fresh_definition != self.definition:
            raise ValueError("SectorRegimeDefinition changed during fresh reconstruction")
        if self.definition_sha256 != self.definition.definition_sha256:
            raise ValueError("SectorRegimeDefinition digest changed")
        if not self.assignments:
            raise ValueError("empty Ranking snapshots cannot produce sector-regime results")
        assignment_keys = [(item.market, item.short_code) for item in self.assignments]
        breadth_keys = [(item.market, item.short_code) for item in self.breadth_observations]
        if len(assignment_keys) != len(set(assignment_keys)):
            raise ValueError("duplicate sector assignment is forbidden")
        if len(breadth_keys) != len(set(breadth_keys)):
            raise ValueError("duplicate Daily breadth evidence is forbidden")
        if set(assignment_keys) != set(breadth_keys):
            raise ValueError("sector and breadth evidence must exactly cover Ranking members")
        if any(item.as_of_date != self.as_of_date for item in self.assignments):
            raise ValueError("sector assignments must use the exact Ranking as-of date")
        if any(item.as_of_date != self.as_of_date for item in self.breadth_observations):
            raise ValueError("Daily breadth observations must use the exact Ranking as-of date")
        counts = Counter(item.source_sector_label for item in self.assignments)
        if len(counts) != len(self.exposures):
            raise ValueError("sector exposure coverage must equal all exact source labels")
        share_sum = Fraction(0)
        threshold = _fraction(self.definition.max_sector_member_share)
        for exposure in self.exposures:
            member_count = counts.get(exposure.source_sector_label)
            if member_count != exposure.member_count:
                raise ValueError("sector exposure member count differs from assignments")
            if _fraction(exposure.member_share) != Fraction(member_count, len(self.assignments)):
                raise ValueError("sector member share must use exact equal Ranking-member weights")
            if _fraction(exposure.threshold) != threshold:
                raise ValueError("sector exposure threshold differs from the pinned definition")
            share_sum += _fraction(exposure.member_share)
        if set(counts) != {item.source_sector_label for item in self.exposures}:
            raise ValueError("source sector labels cannot be silently omitted")
        if share_sum != Fraction(1):
            raise ValueError("sector composition shares must sum exactly to one")
        if len(self.breadth_observations) != len(self.assignments):
            raise ValueError("Daily breadth coverage must equal all Ranking members")
        if self.breadth.total_count != len(self.assignments):
            raise ValueError("breadth total must equal exact Ranking member count")
        direction_counts = Counter(item.direction for item in self.breadth_observations)
        if (
            self.breadth.advancing_count != direction_counts[BreadthDirection.ADVANCING]
            or self.breadth.unchanged_count != direction_counts[BreadthDirection.UNCHANGED]
            or self.breadth.declining_count != direction_counts[BreadthDirection.DECLINING]
        ):
            raise ValueError("breadth summary counts differ from exact Daily evidence")
        if (
            self.breadth.positive_threshold != self.definition.positive_breadth_threshold
            or self.breadth.negative_threshold != self.definition.negative_breadth_threshold
        ):
            raise ValueError("breadth thresholds differ from the pinned definition")
        return self

    @property
    def sector_regime_snapshot_sha256(self) -> str:
        return canonical_sha256(
            {
                "contract_version": self.contract_version,
                "ranking_snapshot_sha256": self.ranking_snapshot_sha256,
                "research_run_id": self.research_run_id,
                "input_pin_sha256": self.input_pin_sha256,
                "dataset_id": self.dataset_id,
                "dataset_version": self.dataset_version,
                "universe_id": self.universe_id,
                "universe_version": self.universe_version,
                "universe_sha256": self.universe_sha256,
                "as_of_date": self.as_of_date,
                "definition": self.definition,
                "definition_sha256": self.definition_sha256,
                "assignments": self.assignments,
                "exposures": self.exposures,
                "breadth_observations": self.breadth_observations,
                "breadth": self.breadth,
                "result_grade": self.result_grade,
            }
        )


class SectorRegimeAuthorityError(RuntimeError):
    """Persisted Ranking, current rights, or exact-date source evidence failed replay."""


class SectorRegimeConflictError(RuntimeError):
    """A Ranking/definition identity already names different immutable semantics."""


class SectorRegimeIntegrityError(RuntimeError):
    """Persisted Sector/Regime rows differ from their canonical immutable result."""


@dataclass(frozen=True, slots=True)
class SectorRegimePublicationResult:
    snapshot: SectorRegimeSnapshot
    reused: bool


def _fresh_definition(value: SectorRegimeDefinition) -> SectorRegimeDefinition:
    if not isinstance(value, SectorRegimeDefinition):
        raise TypeError("definition must be a versioned SectorRegimeDefinition")
    fresh = SectorRegimeDefinition.model_validate(value.model_dump(mode="python"))
    if fresh != value:
        raise ValueError("SectorRegimeDefinition changed during fresh reconstruction")
    return fresh


def _capture_identity(
    *,
    kind: Literal["KRX_DAILY", "KRX_MASTER"],
    dataset: DatasetVersionRef,
    result: KrxDailyNormalizationResult | KrxMasterNormalizationResult,
) -> str:
    lineage = result.lineage
    return canonical_sha256(
        {
            "kind": kind,
            "dataset": dataset,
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


def _derive_sector_regime_snapshot(
    *,
    ranking: RankingSnapshot,
    manifest: DatasetPublicationManifest,
    materialization: DatasetMaterialization,
    definition: SectorRegimeDefinition,
) -> SectorRegimeSnapshot:
    """Build only from exact replayed result objects; never exposed as a public builder."""

    as_of_date = ranking.as_of_date
    dataset_manifest_sha256 = manifest_sha256(manifest)
    if dataset_manifest_sha256 != ranking.pinned_dataset.manifest_sha256:
        raise SectorRegimeAuthorityError(
            "replayed dataset did not reproduce the exact manifest pin"
        )
    if manifest.dataset != ranking.pinned_dataset.dataset:
        raise SectorRegimeAuthorityError("replayed dataset differs from the exact ResearchRun pin")
    materialization_sha256 = manifest.materialization_sha256

    exact_daily: list[KrxDailyNormalizationResult] = []
    exact_master: list[KrxMasterNormalizationResult] = []
    for daily_result in materialization.krx_daily:
        if daily_result.lineage.requested_business_date == as_of_date:
            if any(row.session_date != as_of_date for row in daily_result.observations):
                raise SectorRegimeAuthorityError(
                    "Daily observation date differs from exact Ranking date"
                )
            exact_daily.append(daily_result)
    for master_result in materialization.krx_master:
        if master_result.lineage.requested_business_date == as_of_date:
            exact_master.append(master_result)

    daily_by_security: dict[
        tuple[KrxMarket, str],
        tuple[KrxDailyObservation, KrxDailyNormalizationResult, str, str],
    ] = {}
    for daily_result in exact_daily:
        capture_sha = _capture_identity(
            kind="KRX_DAILY",
            dataset=ranking.pinned_dataset.dataset,
            result=daily_result,
        )
        for daily_observation in daily_result.observations:
            key = (daily_result.market, daily_observation.short_code)
            if key in daily_by_security:
                raise SectorRegimeAuthorityError("duplicate exact-date Daily security evidence")
            evidence_sha = canonical_sha256(
                {
                    "kind": "KRX_DAILY_ROW_V1",
                    "capture_identity_sha256": capture_sha,
                    "observation": daily_observation,
                }
            )
            daily_by_security[key] = (
                daily_observation,
                daily_result,
                capture_sha,
                evidence_sha,
            )

    master_by_security: dict[
        tuple[KrxMarket, str], tuple[KrxMasterObservation, KrxMasterNormalizationResult, str, str]
    ] = {}
    for master_result in exact_master:
        capture_sha = _capture_identity(
            kind="KRX_MASTER",
            dataset=ranking.pinned_dataset.dataset,
            result=master_result,
        )
        for master_observation in master_result.observations:
            key = (master_result.market, master_observation.short_code)
            if key in master_by_security:
                raise SectorRegimeAuthorityError("duplicate exact-date Master security evidence")
            evidence_sha = canonical_sha256(
                {
                    "kind": "KRX_MASTER_ROW_V1",
                    "capture_identity_sha256": capture_sha,
                    "observation": master_observation,
                }
            )
            master_by_security[key] = (
                master_observation,
                master_result,
                capture_sha,
                evidence_sha,
            )

    ranking_by_security = {(item.market, item.short_code): item for item in ranking.entries}
    if not ranking_by_security:
        raise SectorRegimeAuthorityError("persisted Ranking snapshot contains no members")
    assignments: list[SectorAssignment] = []
    breadth_observations: list[BreadthObservation] = []
    for key, entry in ranking_by_security.items():
        master_evidence = master_by_security.get(key)
        if master_evidence is None:
            raise SectorRegimeAuthorityError("Ranking member is missing exact-date Master evidence")
        master_row, master_result, master_capture_sha, master_evidence_sha = master_evidence
        if entry.standard_code is not None and entry.standard_code != master_row.standard_code:
            raise SectorRegimeAuthorityError(
                "Master standard code differs from exact Ranking entry"
            )
        assignments.append(
            SectorAssignment(
                as_of_date=as_of_date,
                market=entry.market,
                short_code=entry.short_code,
                standard_code=master_row.standard_code,
                source_sector_label=master_row.source_sector_label,
                ranking_entry_sha256=entry.entry_sha256,
                master_capture_id=master_result.lineage.capture_id,
                master_content_sha256=master_result.lineage.content_sha256,
                master_capture_identity_sha256=master_capture_sha,
                master_evidence_sha256=master_evidence_sha,
            )
        )

        daily_evidence = daily_by_security.get(key)
        if daily_evidence is None:
            raise SectorRegimeAuthorityError("Ranking member is missing exact-date Daily evidence")
        daily_row, daily_result, daily_capture_sha, daily_evidence_sha = daily_evidence
        if daily_row.trade_activity is KrxTradeActivity.NO_TRADE:
            raise SectorRegimeAuthorityError(
                "unexpected NO_TRADE state for an included Ranking member"
            )
        if daily_row.trade_activity is not KrxTradeActivity.TRADED:
            raise SectorRegimeAuthorityError("unsupported exact-date Daily source state")
        difference = daily_row.previous_day_difference
        if type(difference) is not int:
            raise SectorRegimeAuthorityError("Daily previous_day_difference is missing or invalid")
        direction = (
            BreadthDirection.ADVANCING
            if difference > 0
            else BreadthDirection.DECLINING
            if difference < 0
            else BreadthDirection.UNCHANGED
        )
        breadth_observations.append(
            BreadthObservation(
                as_of_date=as_of_date,
                market=entry.market,
                short_code=entry.short_code,
                ranking_entry_sha256=entry.entry_sha256,
                previous_day_difference=difference,
                direction=direction,
                daily_capture_id=daily_result.lineage.capture_id,
                daily_content_sha256=daily_result.lineage.content_sha256,
                daily_capture_identity_sha256=daily_capture_sha,
                daily_evidence_sha256=daily_evidence_sha,
            )
        )

    if set(daily_by_security).intersection(ranking_by_security) != set(ranking_by_security):
        raise SectorRegimeAuthorityError(
            "exact-date Daily security set does not cover Ranking members"
        )
    if set(master_by_security).intersection(ranking_by_security) != set(ranking_by_security):
        raise SectorRegimeAuthorityError(
            "exact-date Master security set does not cover Ranking members"
        )

    sector_counts = Counter(item.source_sector_label for item in assignments)
    total = len(ranking_by_security)
    concentration_threshold = definition.max_sector_member_share
    exposures = tuple(
        SectorExposure(
            source_sector_label=label,
            member_count=count,
            member_share=_exact(Fraction(count, total)),
            threshold=concentration_threshold,
            threshold_status=(
                SectorThresholdStatus.ABOVE_THRESHOLD
                if Fraction(count, total) > _fraction(concentration_threshold)
                else SectorThresholdStatus.AT_OR_BELOW_THRESHOLD
            ),
        )
        for label, count in sorted(sector_counts.items())
    )
    direction_counts = Counter(item.direction for item in breadth_observations)
    net = Fraction(
        direction_counts[BreadthDirection.ADVANCING] - direction_counts[BreadthDirection.DECLINING],
        total,
    )
    positive_threshold = definition.positive_breadth_threshold
    negative_threshold = definition.negative_breadth_threshold
    classification = (
        BreadthRegime.POSITIVE_BREADTH
        if net >= _fraction(positive_threshold)
        else BreadthRegime.NEGATIVE_BREADTH
        if net <= _fraction(negative_threshold)
        else BreadthRegime.MIXED_BREADTH
    )
    breadth = BreadthSummary(
        total_count=total,
        advancing_count=direction_counts[BreadthDirection.ADVANCING],
        unchanged_count=direction_counts[BreadthDirection.UNCHANGED],
        declining_count=direction_counts[BreadthDirection.DECLINING],
        net_breadth=_exact(net),
        positive_threshold=positive_threshold,
        negative_threshold=negative_threshold,
        classification=classification,
    )
    return SectorRegimeSnapshot(
        ranking_snapshot_sha256=ranking.ranking_snapshot_sha256,
        research_run_id=ranking.research_run_id,
        input_pin_sha256=ranking.input_pin_sha256,
        dataset_id=ranking.pinned_dataset.dataset.dataset_id,
        dataset_version=ranking.pinned_dataset.dataset.dataset_version,
        manifest_sha256=dataset_manifest_sha256,
        materialization_sha256=materialization_sha256,
        universe_id=ranking.universe.universe_id,
        universe_version=ranking.universe.universe_version,
        universe_sha256=ranking.universe.universe_sha256,
        as_of_date=as_of_date,
        definition=definition,
        definition_sha256=definition.definition_sha256,
        assignments=tuple(assignments),
        exposures=exposures,
        breadth_observations=tuple(breadth_observations),
        breadth=breadth,
    )


def _snapshot_values(snapshot: SectorRegimeSnapshot) -> dict[str, object]:
    definition = snapshot.definition
    return {
        "sector_regime_snapshot_sha256": snapshot.sector_regime_snapshot_sha256,
        "ranking_snapshot_sha256": snapshot.ranking_snapshot_sha256,
        "research_run_id": snapshot.research_run_id,
        "input_pin_sha256": snapshot.input_pin_sha256,
        "dataset_id": snapshot.dataset_id,
        "dataset_version": snapshot.dataset_version,
        "manifest_sha256": snapshot.manifest_sha256,
        "materialization_sha256": snapshot.materialization_sha256,
        "universe_id": snapshot.universe_id,
        "universe_version": snapshot.universe_version,
        "universe_sha256": snapshot.universe_sha256,
        "as_of_date": snapshot.as_of_date,
        "definition_id": definition.definition_id,
        "definition_version": definition.definition_version,
        "definition_sha256": snapshot.definition_sha256,
        "canonical_definition": canonical_json_bytes(definition),
        "ranking_policy_version": definition.ranking_policy_version,
        "sector_assignment_version": definition.sector_assignment_version,
        "exposure_policy_version": definition.exposure_policy_version,
        "max_sector_share_numerator": str(definition.max_sector_member_share.numerator),
        "max_sector_share_denominator": str(definition.max_sector_member_share.denominator),
        "breadth_policy_version": definition.breadth_policy_version,
        "positive_threshold_numerator": str(definition.positive_breadth_threshold.numerator),
        "positive_threshold_denominator": str(definition.positive_breadth_threshold.denominator),
        "negative_threshold_numerator": str(definition.negative_breadth_threshold.numerator),
        "negative_threshold_denominator": str(definition.negative_breadth_threshold.denominator),
        "assignment_count": len(snapshot.assignments),
        "exposure_count": len(snapshot.exposures),
        "advancing_count": snapshot.breadth.advancing_count,
        "unchanged_count": snapshot.breadth.unchanged_count,
        "declining_count": snapshot.breadth.declining_count,
        "net_breadth_numerator": str(snapshot.breadth.net_breadth.numerator),
        "net_breadth_denominator": str(snapshot.breadth.net_breadth.denominator),
        "regime_classification": snapshot.breadth.classification.value,
        "result_grade": snapshot.result_grade,
        "canonical_snapshot": canonical_json_bytes(snapshot),
    }


def _assignment_values(snapshot: SectorRegimeSnapshot, item: SectorAssignment) -> dict[str, object]:
    return {
        "sector_regime_snapshot_sha256": snapshot.sector_regime_snapshot_sha256,
        "ranking_snapshot_sha256": snapshot.ranking_snapshot_sha256,
        "as_of_date": item.as_of_date,
        "market": item.market.value,
        "short_code": item.short_code,
        "standard_code": item.standard_code,
        "source_sector_label": item.source_sector_label,
        "ranking_entry_sha256": item.ranking_entry_sha256,
        "master_capture_id": item.master_capture_id,
        "master_content_sha256": item.master_content_sha256,
        "master_capture_identity_sha256": item.master_capture_identity_sha256,
        "master_evidence_sha256": item.master_evidence_sha256,
        "assignment_sha256": item.assignment_sha256,
        "canonical_assignment": canonical_json_bytes(
            {"assignment": item, "assignment_sha256": item.assignment_sha256}
        ),
    }


def _exposure_values(snapshot: SectorRegimeSnapshot, item: SectorExposure) -> dict[str, object]:
    return {
        "sector_regime_snapshot_sha256": snapshot.sector_regime_snapshot_sha256,
        "source_sector_label": item.source_sector_label,
        "member_count": item.member_count,
        "share_numerator": str(item.member_share.numerator),
        "share_denominator": str(item.member_share.denominator),
        "threshold_numerator": str(item.threshold.numerator),
        "threshold_denominator": str(item.threshold.denominator),
        "threshold_status": item.threshold_status.value,
        "exposure_sha256": item.exposure_sha256,
        "canonical_exposure": canonical_json_bytes(
            {"exposure": item, "exposure_sha256": item.exposure_sha256}
        ),
    }


def _breadth_values(snapshot: SectorRegimeSnapshot, item: BreadthObservation) -> dict[str, object]:
    return {
        "sector_regime_snapshot_sha256": snapshot.sector_regime_snapshot_sha256,
        "ranking_snapshot_sha256": snapshot.ranking_snapshot_sha256,
        "as_of_date": item.as_of_date,
        "market": item.market.value,
        "short_code": item.short_code,
        "ranking_entry_sha256": item.ranking_entry_sha256,
        "previous_day_difference": str(item.previous_day_difference),
        "direction": item.direction.value,
        "daily_capture_id": item.daily_capture_id,
        "daily_content_sha256": item.daily_content_sha256,
        "daily_capture_identity_sha256": item.daily_capture_identity_sha256,
        "daily_evidence_sha256": item.daily_evidence_sha256,
        "observation_sha256": item.observation_sha256,
        "canonical_observation": canonical_json_bytes(
            {"observation": item, "observation_sha256": item.observation_sha256}
        ),
    }


def _verify_persisted_snapshot(connection: Connection, snapshot: SectorRegimeSnapshot) -> None:
    row = (
        connection.execute(
            select(sector_regime_snapshots).where(
                sector_regime_snapshots.c.sector_regime_snapshot_sha256
                == snapshot.sector_regime_snapshot_sha256
            )
        )
        .mappings()
        .one_or_none()
    )
    if row is None or row["publication_state"] != "PUBLISHED" or row["published_at"] is None:
        raise SectorRegimeIntegrityError("published Sector/Regime snapshot is missing")
    expected = _snapshot_values(snapshot)
    expected["publication_state"] = "PUBLISHED"
    if any(row[key] != value for key, value in expected.items()):
        raise SectorRegimeIntegrityError("persisted Sector/Regime snapshot changed")
    for table, ordering, expected_values, label in (
        (
            sector_assignments,
            (sector_assignments.c.market, sector_assignments.c.short_code),
            [_assignment_values(snapshot, item) for item in snapshot.assignments],
            "assignments",
        ),
        (
            sector_exposures,
            (sector_exposures.c.source_sector_label,),
            [_exposure_values(snapshot, item) for item in snapshot.exposures],
            "exposures",
        ),
        (
            sector_breadth_observations,
            (sector_breadth_observations.c.market, sector_breadth_observations.c.short_code),
            [_breadth_values(snapshot, item) for item in snapshot.breadth_observations],
            "breadth observations",
        ),
    ):
        actual = (
            connection.execute(
                select(table)
                .where(
                    table.c.sector_regime_snapshot_sha256 == snapshot.sector_regime_snapshot_sha256
                )
                .order_by(*ordering)
            )
            .mappings()
            .all()
        )
        if len(actual) != len(expected_values) or any(
            any(stored[key] != value for key, value in expected.items())
            for stored, expected in zip(actual, expected_values, strict=True)
        ):
            raise SectorRegimeIntegrityError(f"persisted Sector/Regime {label} changed")


def _publish_snapshot(
    connection: Connection, snapshot: SectorRegimeSnapshot
) -> SectorRegimePublicationResult:
    definition = snapshot.definition
    connection.execute(
        text("SELECT pg_advisory_xact_lock(hashtext('sector-regime'), hashtext(:logical_key))"),
        {
            "logical_key": (
                f"{snapshot.ranking_snapshot_sha256}:"
                f"{definition.definition_id}:{definition.definition_version}"
            )
        },
    )
    logical_key = (
        sector_regime_snapshots.c.ranking_snapshot_sha256 == snapshot.ranking_snapshot_sha256,
        sector_regime_snapshots.c.definition_id == definition.definition_id,
        sector_regime_snapshots.c.definition_version == definition.definition_version,
    )
    existing = (
        connection.execute(select(sector_regime_snapshots).where(*logical_key).with_for_update())
        .mappings()
        .one_or_none()
    )
    if existing is not None:
        if existing["sector_regime_snapshot_sha256"] != snapshot.sector_regime_snapshot_sha256:
            raise SectorRegimeConflictError(
                "Ranking/definition ID/version already names different semantics"
            )
        _verify_persisted_snapshot(connection, snapshot)
        return SectorRegimePublicationResult(snapshot=snapshot, reused=True)

    connection.execute(
        insert(sector_regime_snapshots).values(
            **_snapshot_values(snapshot),
            publication_state="DRAFT",
            created_at=func.now(),
            published_at=None,
        )
    )
    connection.execute(
        insert(sector_exposures),
        [_exposure_values(snapshot, item) for item in snapshot.exposures],
    )
    connection.execute(
        insert(sector_assignments),
        [_assignment_values(snapshot, item) for item in snapshot.assignments],
    )
    connection.execute(
        insert(sector_breadth_observations),
        [_breadth_values(snapshot, item) for item in snapshot.breadth_observations],
    )
    connection.execute(
        update(sector_regime_snapshots)
        .where(
            sector_regime_snapshots.c.sector_regime_snapshot_sha256
            == snapshot.sector_regime_snapshot_sha256,
            sector_regime_snapshots.c.publication_state == "DRAFT",
        )
        .values(publication_state="PUBLISHED", published_at=func.now())
    )
    return SectorRegimePublicationResult(snapshot=snapshot, reused=False)


def build_sector_regime_snapshot(
    *,
    engine: Engine,
    store: TemporaryLocalArtifactStore,
    ranking_snapshot_sha256: str,
    definition: SectorRegimeDefinition,
) -> SectorRegimePublicationResult:
    """Resolve, replay, classify, and atomically publish one exact Ranking snapshot."""

    fresh_definition = _fresh_definition(definition)
    _validate_sha256(ranking_snapshot_sha256, field_name="ranking_snapshot_sha256")
    if not isinstance(engine, Engine):
        raise TypeError("engine must be a SQLAlchemy Engine")
    if not isinstance(store, TemporaryLocalArtifactStore):
        raise TypeError("store must be a TemporaryLocalArtifactStore")
    with engine.begin() as connection:
        persisted = connection.execute(
            select(
                # Only persisted date is used to construct the reference; membership is reloaded.
                ranking_snapshots.c.as_of_date
            ).where(ranking_snapshots.c.ranking_snapshot_sha256 == ranking_snapshot_sha256)
        ).scalar_one_or_none()
        if persisted is None:
            raise SectorRegimeAuthorityError("exact persisted Ranking snapshot was not found")
        try:
            authority = _load_ranking(
                connection,
                engine=engine,
                store=store,
                ref=RankingSnapshotRef(
                    ranking_snapshot_sha256=ranking_snapshot_sha256,
                    as_of_date=persisted,
                ),
            )
            manifest, materialization = replay_published_dataset(
                engine=engine,
                store=store,
                pinned_dataset=authority.snapshot.pinned_dataset,
                connection=connection,
            )
            snapshot = _derive_sector_regime_snapshot(
                ranking=authority.snapshot,
                manifest=manifest,
                materialization=materialization,
                definition=fresh_definition,
            )
        except (BacktestAuthorityError, RuntimeError, ValueError, ValidationError) as exc:
            if isinstance(exc, SectorRegimeAuthorityError):
                raise
            raise SectorRegimeAuthorityError(
                "exact Ranking or current-rights dataset replay failed"
            ) from exc
        return _publish_snapshot(connection, snapshot)


__all__ = [
    "BREADTH_OBSERVATION_CONTRACT_VERSION",
    "BREADTH_SUMMARY_CONTRACT_VERSION",
    "SECTOR_ASSIGNMENT_CONTRACT_VERSION",
    "SECTOR_EXPOSURE_CONTRACT_VERSION",
    "SECTOR_REGIME_DEFINITION_CONTRACT_VERSION",
    "SECTOR_REGIME_RESULT_GRADE",
    "SECTOR_REGIME_SNAPSHOT_CONTRACT_VERSION",
    "SECTOR_REGIME_DEFINITION_V1",
    "BreadthDirection",
    "BreadthObservation",
    "BreadthRegime",
    "BreadthSummary",
    "ExactSectorRegimeRational",
    "SectorAssignment",
    "SectorExposure",
    "SectorRegimeAuthorityError",
    "SectorRegimeConflictError",
    "SectorRegimeDefinition",
    "SectorRegimeIntegrityError",
    "SectorRegimePublicationResult",
    "SectorRegimeSnapshot",
    "SectorThresholdStatus",
    "build_sector_regime_snapshot",
]
