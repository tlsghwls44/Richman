"""Typed, immutable P2-09 dataset replay and publication contracts.

These contracts describe a future publication boundary. They do not perform
database reads or writes and do not establish publication authority.
"""

from __future__ import annotations

import re
from datetime import date, datetime
from decimal import Decimal
from enum import StrEnum
from typing import Final, Literal, Self
from uuid import UUID

from pydantic import Field, field_validator, model_validator

from core.market_data.canonical import canonical_json_bytes, canonical_sha256
from core.market_data.contracts import (
    ArtifactCaptureRef,
    ContractModel,
    DatasetGrade,
    DatasetVersionRef,
    PublicationState,
)
from core.market_data.financial_pit import (
    P2_08_AVAILABILITY_RULE_VERSION,
    P2_08_RECONSTRUCTION_RULE_VERSION,
    P2_08_SESSION_MANIFEST_SHA256,
    P2_08_SESSION_MANIFEST_VERSION,
    FinancialCaptureQuery,
    FinancialDerivedFact,
    FinancialPITSelection,
    FinancialReconstructionResult,
    ReconstructionPeriod,
    SyntheticFinancialVersionEvidence,
    SyntheticFinancialWithdrawalEvidence,
)
from core.market_data.krx_normalization import (
    KrxDailyNormalizationResult,
    KrxDailyObservation,
    KrxMarket,
    KrxMasterNormalizationResult,
    KrxMasterObservation,
)
from core.market_data.opendart_financial import (
    CanonicalFinancialConcept,
    DirectFinancialFact,
    FinancialContextSemantics,
)

P2_09_MANIFEST_SCHEMA_VERSION: Final = "p2-09-v1"
P2_09_REPLAY_RECIPE_VERSION: Final = "p2-09-replay-v1"
P2_09_MATERIALIZATION_VERSION: Final = "p2-09-materialization-v1"
P2_09_MATERIALIZATION_DECIMAL_IDENTITY_VERSION: Final = "p2-09-decimal-identity-v1"

_GIT_SHA_RE = re.compile(r"^[0-9a-f]{40}$")
_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
_SUPPORTED_RECONSTRUCTION_CONCEPTS = frozenset(
    {
        CanonicalFinancialConcept.REVENUE,
        CanonicalFinancialConcept.OPERATING_INCOME_LOSS,
        CanonicalFinancialConcept.PROFIT_LOSS,
    }
)
_REQUIRED_RESTRICTIONS = frozenset(
    {
        "SYNTHETIC_EVIDENCE_FIXTURE_ONLY",
        "NO_REAL_PROVIDER_TRANSPORT",
        "TEMPORARY_NON_DURABLE_RAW_STORE",
        "BOUNDED_KRX_SESSION_MANIFEST",
        "OFS_UNSUPPORTED",
        "NON_KRW_UNSUPPORTED",
        "BOUNDED_TAXONOMY_MAPPING",
    }
)
_REQUIRED_KNOWN_GAPS = frozenset(
    {
        "WITHDRAWAL_CHAIN_UNRESOLVED",
        "Q4_RECONSTRUCTION_UNSUPPORTED",
        "DISCRETE_CASH_FLOW_RECONSTRUCTION_UNSUPPORTED",
        "FULL_HISTORICAL_KRX_CALENDAR_UNSUPPORTED",
    }
)


class KrxDailyReplayInput(ContractModel):
    """Pinned replay identity for one P2-06 daily capture."""

    capture_id: UUID
    resource_key: Literal["kospi_daily_trading", "kosdaq_daily_trading"]
    business_date: date
    validation_evaluation_token: UUID
    normalization_version: Literal["p2-06-v1"] = "p2-06-v1"


class KrxMasterReplayInput(ContractModel):
    """Pinned replay identity for one P2-06 security-master capture."""

    capture_id: UUID
    resource_key: Literal["kospi_security_master", "kosdaq_security_master"]
    business_date: date
    validation_evaluation_token: UUID
    normalization_version: Literal["p2-06-v1"] = "p2-06-v1"


class FinancialPitReplayInput(ContractModel):
    """All typed P2-08 public-API inputs needed to replay a PIT selection."""

    captures: tuple[FinancialCaptureQuery, ...]
    cutoff: datetime
    version_evidence: tuple[SyntheticFinancialVersionEvidence, ...] = ()
    withdrawal_evidence: tuple[SyntheticFinancialWithdrawalEvidence, ...] = ()
    reconstruction_periods: tuple[Literal["Q2", "Q3"], ...] = ()
    reconstruction_concepts: tuple[CanonicalFinancialConcept, ...] = ()
    financial_normalization_version: Literal["p2-08-v1"] = "p2-08-v1"
    financial_mapping_version: Literal["p2-08-mapping-v1"] = "p2-08-mapping-v1"
    availability_rule_version: Literal["p2-08-availability-v1"] = P2_08_AVAILABILITY_RULE_VERSION
    reconstruction_rule_version: Literal["p2-08-reconstruction-v1"] = (
        P2_08_RECONSTRUCTION_RULE_VERSION
    )
    session_manifest_version: Literal["p2-06-session-fixtures-v1"] = P2_08_SESSION_MANIFEST_VERSION
    session_manifest_sha256: Literal[
        "548e1fb2184b183c14d4a55ab21a5be9b6da237a5c751558191edd6209657e80"
    ] = P2_08_SESSION_MANIFEST_SHA256

    @field_validator("captures")
    @classmethod
    def sort_captures(
        cls, values: tuple[FinancialCaptureQuery, ...]
    ) -> tuple[FinancialCaptureQuery, ...]:
        if not values:
            raise ValueError("financial PIT replay requires at least one capture query")
        return tuple(sorted(values, key=canonical_json_bytes))

    @field_validator("version_evidence")
    @classmethod
    def sort_version_evidence(
        cls, values: tuple[SyntheticFinancialVersionEvidence, ...]
    ) -> tuple[SyntheticFinancialVersionEvidence, ...]:
        return tuple(sorted(values, key=canonical_json_bytes))

    @field_validator("withdrawal_evidence")
    @classmethod
    def sort_withdrawal_evidence(
        cls, values: tuple[SyntheticFinancialWithdrawalEvidence, ...]
    ) -> tuple[SyntheticFinancialWithdrawalEvidence, ...]:
        return tuple(sorted(values, key=canonical_json_bytes))

    @field_validator("reconstruction_periods")
    @classmethod
    def sort_reconstruction_periods(
        cls, values: tuple[Literal["Q2", "Q3"], ...]
    ) -> tuple[Literal["Q2", "Q3"], ...]:
        if len(set(values)) != len(values):
            raise ValueError("reconstruction periods must be unique")
        return tuple(sorted(values))

    @field_validator("reconstruction_concepts")
    @classmethod
    def sort_reconstruction_concepts(
        cls, values: tuple[CanonicalFinancialConcept, ...]
    ) -> tuple[CanonicalFinancialConcept, ...]:
        if len(set(values)) != len(values):
            raise ValueError("reconstruction concepts must be unique")
        if not set(values).issubset(_SUPPORTED_RECONSTRUCTION_CONCEPTS):
            raise ValueError("financial reconstruction concept is outside the bounded scope")
        return tuple(sorted(values, key=lambda item: item.value))

    @model_validator(mode="after")
    def validate_financial_replay_inputs(self) -> Self:
        if self.cutoff.tzinfo is None or self.cutoff.utcoffset() is None:
            raise ValueError("cutoff must be timezone-aware")
        capture_ids = [
            capture_id
            for query in self.captures
            for capture_id in (query.discovery_capture_id, query.content_capture_id)
        ]
        if len(set(capture_ids)) != len(capture_ids):
            raise ValueError("financial replay capture references must be unique")
        if bool(self.reconstruction_periods) != bool(self.reconstruction_concepts):
            raise ValueError(
                "reconstruction periods and concepts must both be supplied or both be empty"
            )
        return self


class DatasetReplayRecipe(ContractModel):
    """Immutable set of supported authoritative P2-06/P2-08 replay inputs."""

    recipe_version: Literal["p2-09-replay-v1"] = P2_09_REPLAY_RECIPE_VERSION
    krx_daily_inputs: tuple[KrxDailyReplayInput, ...] = ()
    krx_master_inputs: tuple[KrxMasterReplayInput, ...] = ()
    financial_pit_inputs: tuple[FinancialPitReplayInput, ...] = ()

    @field_validator("krx_daily_inputs")
    @classmethod
    def sort_daily_inputs(
        cls, values: tuple[KrxDailyReplayInput, ...]
    ) -> tuple[KrxDailyReplayInput, ...]:
        return tuple(sorted(values, key=canonical_json_bytes))

    @field_validator("krx_master_inputs")
    @classmethod
    def sort_master_inputs(
        cls, values: tuple[KrxMasterReplayInput, ...]
    ) -> tuple[KrxMasterReplayInput, ...]:
        return tuple(sorted(values, key=canonical_json_bytes))

    @field_validator("financial_pit_inputs")
    @classmethod
    def sort_financial_inputs(
        cls, values: tuple[FinancialPitReplayInput, ...]
    ) -> tuple[FinancialPitReplayInput, ...]:
        return tuple(sorted(values, key=canonical_json_bytes))

    @model_validator(mode="after")
    def require_supported_entry(self) -> Self:
        if not (self.krx_daily_inputs or self.krx_master_inputs or self.financial_pit_inputs):
            raise ValueError("replay recipe requires at least one supported replay entry")
        for values, label in (
            (self.krx_daily_inputs, "daily replay inputs"),
            (self.krx_master_inputs, "master replay inputs"),
            (self.financial_pit_inputs, "financial replay inputs"),
        ):
            identities = [canonical_json_bytes(item) for item in values]
            if len(set(identities)) != len(identities):
                raise ValueError(f"{label} must be unique")

        capture_ids = [item.capture_id for item in self.krx_daily_inputs]
        capture_ids.extend(item.capture_id for item in self.krx_master_inputs)
        for item in self.financial_pit_inputs:
            capture_ids.extend(
                capture_id
                for query in item.captures
                for capture_id in (query.discovery_capture_id, query.content_capture_id)
            )
        if len(set(capture_ids)) != len(capture_ids):
            raise ValueError("replay recipe capture references must be unique")
        return self


class DatasetRestrictionCode(StrEnum):
    SYNTHETIC_EVIDENCE_FIXTURE_ONLY = "SYNTHETIC_EVIDENCE_FIXTURE_ONLY"
    NO_REAL_PROVIDER_TRANSPORT = "NO_REAL_PROVIDER_TRANSPORT"
    TEMPORARY_NON_DURABLE_RAW_STORE = "TEMPORARY_NON_DURABLE_RAW_STORE"
    BOUNDED_KRX_SESSION_MANIFEST = "BOUNDED_KRX_SESSION_MANIFEST"
    OFS_UNSUPPORTED = "OFS_UNSUPPORTED"
    NON_KRW_UNSUPPORTED = "NON_KRW_UNSUPPORTED"
    BOUNDED_TAXONOMY_MAPPING = "BOUNDED_TAXONOMY_MAPPING"


class DatasetKnownGapCode(StrEnum):
    WITHDRAWAL_CHAIN_UNRESOLVED = "WITHDRAWAL_CHAIN_UNRESOLVED"
    Q4_RECONSTRUCTION_UNSUPPORTED = "Q4_RECONSTRUCTION_UNSUPPORTED"
    DISCRETE_CASH_FLOW_RECONSTRUCTION_UNSUPPORTED = "DISCRETE_CASH_FLOW_RECONSTRUCTION_UNSUPPORTED"
    FULL_HISTORICAL_KRX_CALENDAR_UNSUPPORTED = "FULL_HISTORICAL_KRX_CALENDAR_UNSUPPORTED"


class DatasetPublicationManifest(ContractModel):
    """Strict p2-09-v1 manifest; its shape alone is not publication authority."""

    manifest_schema_version: Literal["p2-09-v1"] = P2_09_MANIFEST_SCHEMA_VERSION
    dataset: DatasetVersionRef
    created_at: datetime
    git_sha: str
    dependency_lock_sha256: str
    replay_recipe: DatasetReplayRecipe
    authoritative_captures: tuple[ArtifactCaptureRef, ...]
    validation_finding_ids: tuple[UUID, ...]
    materialization_sha256: str
    coverage_start: date
    coverage_end: date
    markets: tuple[KrxMarket, ...]
    restrictions: tuple[DatasetRestrictionCode, ...]
    known_gaps: tuple[DatasetKnownGapCode, ...]
    observation_count: int = Field(ge=0)
    excluded_observation_count: int = Field(ge=0)
    quarantine_count: int = Field(ge=0)
    research_grade: Literal[DatasetGrade.NOT_BACKTEST_GRADE] = DatasetGrade.NOT_BACKTEST_GRADE
    publication_state: Literal[PublicationState.PUBLISHED] = PublicationState.PUBLISHED

    @field_validator("created_at")
    @classmethod
    def validate_created_at(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("created_at must be timezone-aware")
        return value

    @field_validator("git_sha")
    @classmethod
    def validate_git_sha(cls, value: str) -> str:
        if not _GIT_SHA_RE.fullmatch(value):
            raise ValueError("git_sha must be a lowercase 40-character hex digest")
        return value

    @field_validator("dependency_lock_sha256", "materialization_sha256")
    @classmethod
    def validate_sha256(cls, value: str) -> str:
        if not _SHA256_RE.fullmatch(value):
            raise ValueError("value must be a lowercase SHA-256 hex digest")
        return value

    @field_validator("authoritative_captures")
    @classmethod
    def normalize_authoritative_captures(
        cls, values: tuple[ArtifactCaptureRef, ...]
    ) -> tuple[ArtifactCaptureRef, ...]:
        if not values:
            raise ValueError("authoritative capture snapshots must not be empty")
        unique: dict[UUID, ArtifactCaptureRef] = {}
        for capture in values:
            prior = unique.get(capture.capture_id)
            if prior is not None and prior != capture:
                raise ValueError("capture_id cannot identify conflicting snapshots")
            if prior is not None:
                raise ValueError("authoritative capture references must be unique")
            unique[capture.capture_id] = capture
        return tuple(unique[key] for key in sorted(unique, key=str))

    @field_validator("validation_finding_ids")
    @classmethod
    def normalize_validation_finding_ids(cls, values: tuple[UUID, ...]) -> tuple[UUID, ...]:
        if len(set(values)) != len(values):
            raise ValueError("validation finding references must be unique")
        return tuple(sorted(values, key=str))

    @field_validator("markets")
    @classmethod
    def normalize_markets(cls, values: tuple[KrxMarket, ...]) -> tuple[KrxMarket, ...]:
        if not values:
            raise ValueError("markets must not be empty")
        if len(set(values)) != len(values):
            raise ValueError("markets must be unique")
        return tuple(sorted(values, key=lambda item: item.value))

    @field_validator("restrictions")
    @classmethod
    def normalize_restrictions(
        cls, values: tuple[DatasetRestrictionCode, ...]
    ) -> tuple[DatasetRestrictionCode, ...]:
        if len(set(values)) != len(values):
            raise ValueError("restriction codes must be unique")
        return tuple(sorted(values, key=lambda item: item.value))

    @field_validator("known_gaps")
    @classmethod
    def normalize_known_gaps(
        cls, values: tuple[DatasetKnownGapCode, ...]
    ) -> tuple[DatasetKnownGapCode, ...]:
        if len(set(values)) != len(values):
            raise ValueError("known-gap codes must be unique")
        return tuple(sorted(values, key=lambda item: item.value))

    @model_validator(mode="after")
    def validate_manifest(self) -> Self:
        if self.coverage_start > self.coverage_end:
            raise ValueError("coverage_start must not be later than coverage_end")
        missing_restrictions = _REQUIRED_RESTRICTIONS - {item.value for item in self.restrictions}
        if missing_restrictions:
            raise ValueError("required dataset restrictions are missing")
        missing_gaps = _REQUIRED_KNOWN_GAPS - {item.value for item in self.known_gaps}
        if missing_gaps:
            raise ValueError("required dataset known gaps are missing")
        return self


class DatasetMaterialization(ContractModel):
    """Frozen in-memory domain outputs included in a P2-09 semantic digest."""

    krx_daily: tuple[KrxDailyNormalizationResult, ...] = ()
    krx_master: tuple[KrxMasterNormalizationResult, ...] = ()
    financial_pit: tuple[FinancialPITSelection, ...] = ()
    financial_reconstructions: tuple[FinancialReconstructionResult, ...] = ()

    @model_validator(mode="after")
    def require_materialized_section(self) -> Self:
        if not any(
            (
                self.krx_daily,
                self.krx_master,
                self.financial_pit,
                self.financial_reconstructions,
            )
        ):
            raise ValueError("dataset materialization must contain at least one typed section")
        if any(
            result.lineage.normalization_version != "p2-06-v1" for result in self.krx_daily
        ) or any(result.lineage.normalization_version != "p2-06-v1" for result in self.krx_master):
            raise ValueError("P2-09 materialization requires pinned p2-06-v1 KRX results")
        if any(
            result.period not in {ReconstructionPeriod.Q2, ReconstructionPeriod.Q3}
            for result in self.financial_reconstructions
        ):
            raise ValueError("P2-09 materialization supports only bounded Q2/Q3 reconstruction")
        daily_keys = [
            (result.market, row.session_date, row.short_code)
            for result in self.krx_daily
            for row in result.observations
        ]
        master_keys = [
            (result.market, result.lineage.requested_business_date, row.short_code)
            for result in self.krx_master
            for row in result.observations
        ]
        financial_keys = [item.semantic_observation_key for item in self.financial_pit]
        reconstruction_keys = [
            (
                item.period,
                item.canonical_concept,
                item.derived_fact.corp_code,
                canonical_sha256(item.derived_fact.context),
            )
            for item in self.financial_reconstructions
            if item.derived_fact is not None
        ]
        for identities, label in (
            (daily_keys, "daily KRX observations"),
            (master_keys, "security-master observations"),
            (financial_keys, "financial PIT observations"),
            (reconstruction_keys, "financial reconstruction observations"),
        ):
            if len(set(identities)) != len(identities):
                raise ValueError(f"duplicate logical {label} are not publishable")
        return self


def _decimal_materialization_identity(value: Decimal) -> dict[str, str]:
    """Encode exact numeric Decimal semantics without consulting decimal context.

    Coefficient trailing zeros are removed while adjusting the exponent, so scale
    variants share an identity. Both signed zeros map to ``0e0`` because sign and
    scale do not change a dataset numeric zero.
    """

    if not value.is_finite():
        raise ValueError("materialization Decimal must be finite")
    sign, digits, exponent = value.as_tuple()
    if not isinstance(exponent, int):
        raise ValueError("finite materialization Decimal exponent must be an integer")
    if not any(digits):
        canonical = "0e0"
    else:
        significant_digits = list(digits)
        while significant_digits[-1] == 0:
            significant_digits.pop()
            exponent += 1
        coefficient = "".join(str(digit) for digit in significant_digits)
        canonical = f"{'-' if sign else ''}{coefficient}e{exponent}"
    return {"p2_09_decimal_exact_v1": canonical}


def _sort_projections(values: list[dict[str, object]]) -> list[dict[str, object]]:
    return sorted(values, key=canonical_json_bytes)


def _krx_daily_projection(
    result: KrxDailyNormalizationResult, observation: KrxDailyObservation
) -> dict[str, object]:
    return {
        "kind": "KRX_DAILY",
        "normalization_version": result.lineage.normalization_version,
        "market": result.market,
        "business_date": result.lineage.requested_business_date,
        "security_id": observation.short_code,
        "short_code": observation.short_code,
        "source_name": observation.source_name,
        "provider_market_label": observation.provider_market_label,
        "provider_sector_label": observation.provider_sector_label,
        "close": observation.close,
        "previous_day_difference": observation.previous_day_difference,
        "fluctuation_rate": _decimal_materialization_identity(observation.fluctuation_rate),
        "open": observation.open,
        "high": observation.high,
        "low": observation.low,
        "volume": observation.volume,
        "trading_value": observation.trading_value,
        "market_cap": observation.market_cap,
        "listed_shares": observation.listed_shares,
        "trade_activity": observation.trade_activity,
        "status_annotation": observation.status_annotation,
        "tradability": observation.tradability,
    }


def _krx_master_projection(
    result: KrxMasterNormalizationResult, observation: KrxMasterObservation
) -> dict[str, object]:
    return {
        "kind": "KRX_MASTER",
        "normalization_version": result.lineage.normalization_version,
        "market": result.market,
        "business_date": result.lineage.requested_business_date,
        "security_id": observation.standard_code,
        "standard_code": observation.standard_code,
        "short_code": observation.short_code,
        "source_name": observation.source_name,
        "source_abbreviation": observation.source_abbreviation,
        "source_english_name": observation.source_english_name,
        "listing_date": observation.listing_date,
        "provider_market_label": observation.provider_market_label,
        "source_security_group_label": observation.source_security_group_label,
        "source_sector_label": observation.source_sector_label,
        "source_security_type_label": observation.source_security_type_label,
        "par_value_source_text": observation.par_value_source_text,
        "listed_shares": observation.listed_shares,
    }


def _financial_context_projection(context: FinancialContextSemantics) -> dict[str, object]:
    return {
        "entity_identifier": context.entity_identifier,
        "entity_scheme": context.entity_scheme,
        "period_kind": context.period_kind,
        "start_date": context.start_date,
        "end_date": context.end_date,
        "instant_date": context.instant_date,
        "explicit_dimensions": tuple(sorted(context.explicit_dimensions, key=canonical_json_bytes)),
    }


def _direct_fact_projection(
    fact: DirectFinancialFact,
    *,
    available_at: datetime,
    availability_rule_version: str,
    session_manifest_version: str,
    session_manifest_sha256: str,
) -> dict[str, object]:
    return {
        "kind": "FINANCIAL_PIT_DIRECT",
        "financial_normalization_version": fact.normalization_version,
        "financial_mapping_version": fact.mapping_version,
        "availability_rule_version": availability_rule_version,
        "session_manifest_version": session_manifest_version,
        "session_manifest_sha256": session_manifest_sha256,
        "corp_code": fact.corp_code,
        "market": fact.market,
        "concept": fact.canonical_concept,
        "report_type": fact.report_type,
        "report_code": fact.reprt_code,
        "scope": fact.fs_scope,
        "currency": fact.currency,
        "context": _financial_context_projection(fact.context),
        "fact_kind": fact.fact_kind,
        "value": _decimal_materialization_identity(fact.value),
        "available_at": available_at,
        "formula": None,
    }


def _derived_fact_projection(fact: FinancialDerivedFact) -> dict[str, object]:
    return {
        "kind": "FINANCIAL_PIT_DERIVED",
        "financial_normalization_version": "p2-08-v1",
        "financial_mapping_version": "p2-08-mapping-v1",
        "availability_rule_version": fact.availability_rule_version,
        "session_manifest_version": fact.session_manifest_version,
        "session_manifest_sha256": fact.session_manifest_sha256,
        "reconstruction_rule_version": fact.reconstruction_rule_version,
        "corp_code": fact.corp_code,
        "concept": fact.canonical_concept,
        "scope": fact.fs_scope,
        "currency": fact.currency,
        "context": _financial_context_projection(fact.context),
        "fact_kind": fact.fact_kind,
        "value": _decimal_materialization_identity(fact.value),
        "available_at": fact.available_at,
        "formula": fact.formula,
    }


def _pit_selection_projection(selection: FinancialPITSelection) -> dict[str, object]:
    if selection.selected is not None:
        candidate = selection.selected
        assert candidate.available_at is not None
        return _direct_fact_projection(
            candidate.fact,
            available_at=candidate.available_at,
            availability_rule_version=candidate.availability_rule_version,
            session_manifest_version=candidate.session_manifest_version,
            session_manifest_sha256=candidate.session_manifest_sha256,
        )
    return {
        "kind": "FINANCIAL_PIT_SELECTION_OUTCOME",
        "semantic_observation_key": selection.semantic_observation_key,
        "eligibility": selection.eligibility,
        "reason_code": selection.reason_code,
        "cutoffs": tuple(sorted({item.cutoff for item in selection.candidates})),
        "availability_rule_version": selection.availability_rule_version,
        "session_manifest_version": selection.session_manifest_version,
        "session_manifest_sha256": selection.session_manifest_sha256,
    }


def _reconstruction_projection(
    result: FinancialReconstructionResult,
) -> dict[str, object]:
    if result.derived_fact is not None:
        projection = _derived_fact_projection(result.derived_fact)
        projection["reconstruction_period"] = result.period
        return projection
    return {
        "kind": "FINANCIAL_RECONSTRUCTION_OUTCOME",
        "period": result.period,
        "concept": result.canonical_concept,
        "eligibility": result.eligibility,
        "reason_code": result.reason_code,
        "availability_rule_version": result.availability_rule_version,
        "session_manifest_version": result.session_manifest_version,
        "session_manifest_sha256": result.session_manifest_sha256,
        "reconstruction_rule_version": result.reconstruction_rule_version,
    }


def _materialization_semantic_projection(
    materialization: DatasetMaterialization,
) -> dict[str, object]:
    daily = [
        _krx_daily_projection(result, observation)
        for result in materialization.krx_daily
        for observation in result.observations
    ]
    master = [
        _krx_master_projection(result, observation)
        for result in materialization.krx_master
        for observation in result.observations
    ]
    financial_pit = [_pit_selection_projection(item) for item in materialization.financial_pit]
    reconstructions = [
        _reconstruction_projection(item) for item in materialization.financial_reconstructions
    ]
    return {
        "materialization_version": P2_09_MATERIALIZATION_VERSION,
        "decimal_identity_version": P2_09_MATERIALIZATION_DECIMAL_IDENTITY_VERSION,
        "krx_daily": _sort_projections(daily),
        "krx_master": _sort_projections(master),
        "financial_pit": _sort_projections(financial_pit),
        "financial_reconstructions": _sort_projections(reconstructions),
    }


def dataset_materialization_sha256(materialization: DatasetMaterialization) -> str:
    """Hash normalized market and PIT semantics, excluding capture/run provenance."""

    return canonical_sha256(_materialization_semantic_projection(materialization))


__all__ = [
    "P2_09_MANIFEST_SCHEMA_VERSION",
    "P2_09_REPLAY_RECIPE_VERSION",
    "P2_09_MATERIALIZATION_VERSION",
    "P2_09_MATERIALIZATION_DECIMAL_IDENTITY_VERSION",
    "KrxDailyReplayInput",
    "KrxMasterReplayInput",
    "FinancialPitReplayInput",
    "DatasetReplayRecipe",
    "DatasetRestrictionCode",
    "DatasetKnownGapCode",
    "DatasetPublicationManifest",
    "DatasetMaterialization",
    "dataset_materialization_sha256",
]
