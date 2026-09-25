"""Point-in-time, exact-pinned bounded KRX research universes."""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, datetime
from enum import StrEnum
from typing import Literal, Self
from uuid import UUID

from pydantic import Field, ValidationInfo, field_validator, model_validator
from sqlalchemy import func, insert, select, text, update
from sqlalchemy.engine import Connection, Engine

from core.market_data.artifact_store import TemporaryLocalArtifactStore
from core.market_data.canonical import canonical_json_bytes, canonical_sha256
from core.market_data.contracts import ContractModel, DatasetVersionRef, PinnedDatasetRef
from core.market_data.dataset_publication import (
    DatasetMaterialization,
    DatasetPublicationManifest,
    dataset_materialization_sha256,
)
from core.market_data.dataset_publisher import (
    DatasetPublicationIntegrityError,
    replay_published_dataset,
)
from core.market_data.krx_normalization import (
    KrxDailyNormalizationResult,
    KrxDailyObservation,
    KrxMarket,
    KrxMasterNormalizationResult,
    KrxMasterObservation,
    KrxTradability,
    KrxTradeActivity,
)
from core.market_data.persistence import (
    research_run_input_pins,
    universe_membership_decisions,
    universe_snapshots,
)

UNIVERSE_CONTRACT_VERSION = "p3-universe-v1"
_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
_GIT_SHA_RE = re.compile(r"^[0-9a-f]{40}$")
_SYMBOL_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:/+-]*$")


class UniverseDecisionStatus(StrEnum):
    INCLUDED = "INCLUDED"
    EXCLUDED = "EXCLUDED"


class UniverseReasonCode(StrEnum):
    INCLUDED_BOUNDED_RESEARCH_ELIGIBLE = "INCLUDED_BOUNDED_RESEARCH_ELIGIBLE"
    LISTING_AFTER_AS_OF = "LISTING_AFTER_AS_OF"
    MARKET_NOT_ALLOWED = "MARKET_NOT_ALLOWED"
    MISSING_MASTER_EVIDENCE = "MISSING_MASTER_EVIDENCE"
    MISSING_DAILY_EVIDENCE = "MISSING_DAILY_EVIDENCE"
    DAILY_MASTER_PAIRING_MISMATCH = "DAILY_MASTER_PAIRING_MISMATCH"
    NO_TRADE_OR_SUSPENSION_CANDIDATE = "NO_TRADE_OR_SUSPENSION_CANDIDATE"
    SECURITY_TYPE_NOT_ALLOWED = "SECURITY_TYPE_NOT_ALLOWED"
    BELOW_MIN_MARKET_CAP = "BELOW_MIN_MARKET_CAP"
    BELOW_MIN_TRADING_VALUE = "BELOW_MIN_TRADING_VALUE"
    BELOW_MIN_VOLUME = "BELOW_MIN_VOLUME"
    UNSUPPORTED_SOURCE_STATE = "UNSUPPORTED_SOURCE_STATE"


class UniverseEvidenceError(DatasetPublicationIntegrityError):
    """Exact replay lacks usable evidence for the requested as-of date."""

    def __init__(self, reason_codes: tuple[UniverseReasonCode, ...]) -> None:
        self.reason_codes = reason_codes
        rendered = ", ".join(item.value for item in reason_codes)
        super().__init__(f"exact as-of KRX evidence is incomplete: {rendered}")


class UniverseConflictError(RuntimeError):
    """A logical universe/version/as-of key already has different semantics."""


class UniverseIntegrityError(RuntimeError):
    """Persisted universe identity or evidence does not match its exact replay."""


class ResearchRunConflictError(RuntimeError):
    """A ResearchRun ID is already bound to a different immutable input pin."""


class ResearchRunIntegrityError(RuntimeError):
    """A ResearchRun pin does not match the exact published Universe and dataset."""


def _validate_symbol(value: str, *, field_name: str) -> str:
    normalized = value.strip()
    if not normalized or not _SYMBOL_RE.fullmatch(normalized):
        raise ValueError(f"{field_name} must be a non-empty symbolic identifier")
    return normalized


def _validate_sha256(value: str, *, field_name: str) -> str:
    if not _SHA256_RE.fullmatch(value):
        raise ValueError(f"{field_name} must be lowercase SHA-256 hex")
    return value


class UniverseDefinition(ContractModel):
    """Versioned membership rules tied to one exact published dataset pin."""

    contract_version: Literal["p3-universe-v1"] = "p3-universe-v1"
    universe_id: str
    universe_version: str
    pinned_dataset: PinnedDatasetRef
    as_of_date: date
    selected_markets: tuple[KrxMarket, ...]
    rule_version: str
    allowed_security_type_labels: tuple[str, ...] | None = None
    min_market_cap: int | None = Field(default=None, ge=0)
    min_trading_value: int | None = Field(default=None, ge=0)
    min_volume: int | None = Field(default=None, ge=0)

    @field_validator("universe_id", "universe_version", "rule_version")
    @classmethod
    def validate_symbol_fields(cls, value: str, info: ValidationInfo) -> str:
        if info.field_name is None:
            raise ValueError("field context is required")
        return _validate_symbol(value, field_name=info.field_name)

    @field_validator("as_of_date")
    @classmethod
    def validate_as_of_date(cls, value: date) -> date:
        if not isinstance(value, date) or isinstance(value, datetime):
            raise ValueError("as_of_date must be a date")
        return value

    @field_validator("selected_markets")
    @classmethod
    def validate_selected_markets(cls, values: tuple[KrxMarket, ...]) -> tuple[KrxMarket, ...]:
        if not values:
            raise ValueError("selected_markets must not be empty")
        if len(set(values)) != len(values):
            raise ValueError("selected_markets must be unique")
        return tuple(sorted(values, key=lambda item: item.value))

    @field_validator("allowed_security_type_labels")
    @classmethod
    def validate_security_type_labels(
        cls, values: tuple[str, ...] | None
    ) -> tuple[str, ...] | None:
        if values is None:
            return None
        if not values:
            raise ValueError("an explicit security type allow-list must not be empty")
        if any(not value or not value.strip() for value in values):
            raise ValueError("security type labels must not be blank")
        if len(set(values)) != len(values):
            raise ValueError("security type labels must be unique")
        # Labels are opaque provider text. Preserve their exact value and match exactly.
        return tuple(sorted(values))

    @property
    def rule_configuration(self) -> dict[str, object]:
        return {
            "rule_version": self.rule_version,
            "selected_markets": self.selected_markets,
            "allowed_security_type_labels": self.allowed_security_type_labels,
            "min_market_cap": self.min_market_cap,
            "min_trading_value": self.min_trading_value,
            "min_volume": self.min_volume,
        }

    @property
    def rule_config_sha256(self) -> str:
        return canonical_sha256(self.rule_configuration)


class UniverseDecisionEvidence(ContractModel):
    """Persisted row-level evidence references and bounded filter observations."""

    pinned_dataset: PinnedDatasetRef
    as_of_date: date
    source_snapshot_sha256: str
    daily_capture_id: UUID | None = None
    daily_artifact_sha256: str | None = None
    daily_row_sha256: str | None = None
    master_capture_id: UUID | None = None
    master_artifact_sha256: str | None = None
    master_row_sha256: str | None = None
    listing_date: date | None = None
    source_security_type_label: str | None = None
    market_cap: int | None = None
    trading_value: int | None = None
    volume: int | None = None
    trade_activity: KrxTradeActivity | None = None
    tradability: KrxTradability | None = None

    @field_validator(
        "source_snapshot_sha256",
        "daily_artifact_sha256",
        "daily_row_sha256",
        "master_artifact_sha256",
        "master_row_sha256",
    )
    @classmethod
    def validate_evidence_hashes(cls, value: str | None, info: ValidationInfo) -> str | None:
        if value is None:
            return None
        if info.field_name is None:
            raise ValueError("field context is required")
        return _validate_sha256(value, field_name=info.field_name)

    @model_validator(mode="after")
    def validate_evidence_shape(self) -> Self:
        if (self.daily_capture_id is None) != (self.daily_artifact_sha256 is None):
            raise ValueError("daily capture and artifact identity must be present together")
        if (self.master_capture_id is None) != (self.master_artifact_sha256 is None):
            raise ValueError("master capture and artifact identity must be present together")
        if self.daily_capture_id is None and self.master_capture_id is None:
            raise ValueError("a membership decision requires at least one source observation")
        if self.daily_capture_id is None and self.daily_row_sha256 is not None:
            raise ValueError("daily row identity requires daily source evidence")
        if self.master_capture_id is None and self.master_row_sha256 is not None:
            raise ValueError("master row identity requires master source evidence")
        if any(
            value is not None and value < 0
            for value in (self.market_cap, self.trading_value, self.volume)
        ):
            raise ValueError("bounded source metrics must be non-negative")
        return self


class UniverseMembershipDecision(ContractModel):
    """One included or excluded security with machine-readable reasons."""

    as_of_date: date
    market: KrxMarket
    short_code: str
    standard_code: str | None = None
    status: UniverseDecisionStatus
    reason_codes: tuple[UniverseReasonCode, ...]
    evidence: UniverseDecisionEvidence

    @field_validator("short_code", "standard_code")
    @classmethod
    def validate_security_codes(cls, value: str | None, info: ValidationInfo) -> str | None:
        if value is None:
            return None
        if not value or not value.strip():
            raise ValueError(f"{info.field_name or 'security code'} must not be blank")
        return value

    @field_validator("reason_codes")
    @classmethod
    def validate_reason_codes(
        cls, values: tuple[UniverseReasonCode, ...]
    ) -> tuple[UniverseReasonCode, ...]:
        if not values:
            raise ValueError("every universe decision requires at least one reason code")
        if len(set(values)) != len(values):
            raise ValueError("reason codes must be unique")
        return tuple(sorted(values, key=lambda item: item.value))

    @model_validator(mode="after")
    def validate_status_reasons(self) -> Self:
        included_reason = UniverseReasonCode.INCLUDED_BOUNDED_RESEARCH_ELIGIBLE
        if self.status is UniverseDecisionStatus.INCLUDED:
            if self.reason_codes != (included_reason,):
                raise ValueError("included decisions require the bounded eligibility reason")
        elif included_reason in self.reason_codes:
            raise ValueError("excluded decisions cannot carry an inclusion reason")
        if self.evidence.as_of_date != self.as_of_date:
            raise ValueError("decision and evidence as-of dates must match")
        return self

    @property
    def decision_sha256(self) -> str:
        return canonical_sha256(
            {
                "contract_version": "p3-universe-decision-v1",
                "as_of_date": self.as_of_date,
                "market": self.market,
                "short_code": self.short_code,
                "standard_code": self.standard_code,
                "status": self.status,
                "reason_codes": self.reason_codes,
                "evidence": self.evidence,
            }
        )

    @property
    def evidence_sha256(self) -> str:
        return canonical_sha256(self.evidence)


class UniverseSnapshot(ContractModel):
    """Immutable semantic result, deliberately graded as bounded research only."""

    universe_type: Literal["BOUNDED_RESEARCH_UNIVERSE"] = "BOUNDED_RESEARCH_UNIVERSE"
    definition: UniverseDefinition
    source_materialization_sha256: str
    decisions: tuple[UniverseMembershipDecision, ...]

    @field_validator("source_materialization_sha256")
    @classmethod
    def validate_materialization_hash(cls, value: str) -> str:
        return _validate_sha256(value, field_name="source_materialization_sha256")

    @field_validator("decisions")
    @classmethod
    def sort_decisions(
        cls, values: tuple[UniverseMembershipDecision, ...]
    ) -> tuple[UniverseMembershipDecision, ...]:
        return tuple(sorted(values, key=lambda item: (item.market.value, item.short_code)))

    @model_validator(mode="after")
    def validate_decisions(self) -> Self:
        keys = [(item.market, item.short_code) for item in self.decisions]
        if len(set(keys)) != len(keys):
            raise ValueError("duplicate security decision is forbidden")
        if not self.decisions:
            raise ValueError("a universe snapshot requires at least one evidence-backed decision")
        if any(item.as_of_date != self.definition.as_of_date for item in self.decisions):
            raise ValueError("all universe decisions must use the exact definition as-of date")
        return self

    @property
    def included_count(self) -> int:
        return sum(item.status is UniverseDecisionStatus.INCLUDED for item in self.decisions)

    @property
    def excluded_count(self) -> int:
        return len(self.decisions) - self.included_count

    @property
    def universe_sha256(self) -> str:
        return canonical_sha256(
            {
                "contract_version": UNIVERSE_CONTRACT_VERSION,
                "universe_id": self.definition.universe_id,
                "universe_version": self.definition.universe_version,
                "pinned_dataset": self.definition.pinned_dataset,
                "source_manifest_sha256": self.definition.pinned_dataset.manifest_sha256,
                "source_materialization_sha256": self.source_materialization_sha256,
                "as_of_date": self.definition.as_of_date,
                "selected_markets": self.definition.selected_markets,
                "rule_version": self.definition.rule_version,
                "rule_config_sha256": self.definition.rule_config_sha256,
                "decisions": tuple(item.decision_sha256 for item in self.decisions),
            }
        )


class UniverseRef(ContractModel):
    universe_id: str
    universe_version: str
    as_of_date: date
    universe_sha256: str

    @field_validator("universe_id", "universe_version")
    @classmethod
    def validate_symbols(cls, value: str, info: ValidationInfo) -> str:
        if info.field_name is None:
            raise ValueError("field context is required")
        return _validate_symbol(value, field_name=info.field_name)

    @field_validator("universe_sha256")
    @classmethod
    def validate_hash(cls, value: str) -> str:
        return _validate_sha256(value, field_name="universe_sha256")


class ResearchRunInputPin(ContractModel):
    """Phase 3 minimum exact input identity for a future research computation."""

    research_run_id: UUID
    pinned_dataset: PinnedDatasetRef
    universe: UniverseRef
    code_git_sha: str
    research_config_version: str
    research_config_sha256: str

    @field_validator("code_git_sha")
    @classmethod
    def validate_git_sha(cls, value: str) -> str:
        if not _GIT_SHA_RE.fullmatch(value):
            raise ValueError("code_git_sha must be lowercase 40-character hex")
        return value

    @field_validator("research_config_version")
    @classmethod
    def validate_config_version(cls, value: str) -> str:
        return _validate_symbol(value, field_name="research_config_version")

    @field_validator("research_config_sha256")
    @classmethod
    def validate_config_hash(cls, value: str) -> str:
        return _validate_sha256(value, field_name="research_config_sha256")

    @property
    def input_pin_sha256(self) -> str:
        return canonical_sha256(self)


@dataclass(frozen=True)
class UniversePublicationResult:
    snapshot: UniverseSnapshot
    reused: bool


@dataclass(frozen=True)
class ResearchRunPinResult:
    input_pin: ResearchRunInputPin
    input_pin_sha256: str
    reused: bool


def _exact_daily_results(
    materialization: DatasetMaterialization, as_of_date: date
) -> dict[KrxMarket, KrxDailyNormalizationResult]:
    selected: dict[KrxMarket, KrxDailyNormalizationResult] = {}
    for result in materialization.krx_daily:
        if result.lineage.requested_business_date != as_of_date:
            continue
        if any(row.session_date != as_of_date for row in result.observations):
            raise UniverseEvidenceError((UniverseReasonCode.UNSUPPORTED_SOURCE_STATE,))
        if result.market in selected:
            raise UniverseEvidenceError((UniverseReasonCode.UNSUPPORTED_SOURCE_STATE,))
        selected[result.market] = result
    return selected


def _exact_master_results(
    materialization: DatasetMaterialization, as_of_date: date
) -> dict[KrxMarket, KrxMasterNormalizationResult]:
    selected: dict[KrxMarket, KrxMasterNormalizationResult] = {}
    for result in materialization.krx_master:
        if result.lineage.requested_business_date != as_of_date:
            continue
        if result.market in selected:
            raise UniverseEvidenceError((UniverseReasonCode.UNSUPPORTED_SOURCE_STATE,))
        selected[result.market] = result
    return selected


def _daily_snapshot_sha256(
    result: KrxDailyNormalizationResult | None,
    *,
    materialization_sha256: str,
) -> str | None:
    if result is None:
        return None
    return canonical_sha256(
        {
            "kind": "KRX_DAILY",
            "materialization_sha256": materialization_sha256,
            "market": result.market,
            "as_of_date": result.lineage.requested_business_date,
            "resource": result.lineage.resource,
            "capture_id": result.lineage.capture_id,
            "content_sha256": result.lineage.content_sha256,
            "content_length": result.lineage.content_length,
            "normalization_version": result.lineage.normalization_version,
            "validation_rule_set_fingerprint": result.lineage.validation_rule_set_fingerprint,
            "short_codes": tuple(sorted(row.short_code for row in result.observations)),
        }
    )


def _master_snapshot_sha256(
    result: KrxMasterNormalizationResult | None,
    *,
    materialization_sha256: str,
) -> str | None:
    if result is None:
        return None
    return canonical_sha256(
        {
            "kind": "KRX_MASTER",
            "materialization_sha256": materialization_sha256,
            "market": result.market,
            "as_of_date": result.lineage.requested_business_date,
            "resource": result.lineage.resource,
            "capture_id": result.lineage.capture_id,
            "content_sha256": result.lineage.content_sha256,
            "content_length": result.lineage.content_length,
            "normalization_version": result.lineage.normalization_version,
            "validation_rule_set_fingerprint": result.lineage.validation_rule_set_fingerprint,
            "short_codes": tuple(sorted(row.short_code for row in result.observations)),
        }
    )


def _make_decision_evidence(
    *,
    definition: UniverseDefinition,
    materialization_sha256: str,
    daily_result: KrxDailyNormalizationResult | None,
    master_result: KrxMasterNormalizationResult | None,
    daily_row: KrxDailyObservation | None,
    master_row: KrxMasterObservation | None,
    short_code: str,
) -> UniverseDecisionEvidence:
    daily_snapshot = _daily_snapshot_sha256(
        daily_result, materialization_sha256=materialization_sha256
    )
    master_snapshot = _master_snapshot_sha256(
        master_result, materialization_sha256=materialization_sha256
    )
    if daily_result is not None:
        market = daily_result.market
    elif master_result is not None:
        market = master_result.market
    else:
        raise ValueError("source snapshot evidence is missing")
    source_snapshot = canonical_sha256(
        {
            "as_of_date": definition.as_of_date,
            "market": market,
            "daily_snapshot_sha256": daily_snapshot,
            "master_snapshot_sha256": master_snapshot,
        }
    )
    daily_row_hash = (
        canonical_sha256(
            {
                "snapshot_sha256": daily_snapshot,
                "short_code": short_code,
                "market_cap": daily_row.market_cap,
                "trading_value": daily_row.trading_value,
                "volume": daily_row.volume,
                "trade_activity": daily_row.trade_activity,
                "status_annotation": daily_row.status_annotation,
                "tradability": daily_row.tradability,
            }
        )
        if daily_row is not None and daily_snapshot is not None
        else None
    )
    master_row_hash = (
        canonical_sha256(
            {
                "snapshot_sha256": master_snapshot,
                "short_code": short_code,
                "standard_code": master_row.standard_code,
                "listing_date": master_row.listing_date,
                "source_security_type_label": master_row.source_security_type_label,
            }
        )
        if master_row is not None and master_snapshot is not None
        else None
    )
    return UniverseDecisionEvidence(
        pinned_dataset=definition.pinned_dataset,
        as_of_date=definition.as_of_date,
        source_snapshot_sha256=source_snapshot,
        daily_capture_id=(
            daily_result.lineage.capture_id
            if daily_result is not None and daily_row is not None
            else None
        ),
        daily_artifact_sha256=(
            daily_result.lineage.content_sha256
            if daily_result is not None and daily_row is not None
            else None
        ),
        daily_row_sha256=daily_row_hash,
        master_capture_id=(
            master_result.lineage.capture_id
            if master_result is not None and master_row is not None
            else None
        ),
        master_artifact_sha256=(
            master_result.lineage.content_sha256
            if master_result is not None and master_row is not None
            else None
        ),
        master_row_sha256=master_row_hash,
        listing_date=master_row.listing_date if master_row is not None else None,
        source_security_type_label=(
            master_row.source_security_type_label if master_row is not None else None
        ),
        market_cap=daily_row.market_cap if daily_row is not None else None,
        trading_value=daily_row.trading_value if daily_row is not None else None,
        volume=daily_row.volume if daily_row is not None else None,
        trade_activity=daily_row.trade_activity if daily_row is not None else None,
        tradability=daily_row.tradability if daily_row is not None else None,
    )


def _derive_decisions(
    *,
    definition: UniverseDefinition,
    materialization: DatasetMaterialization,
    materialization_sha256: str,
) -> tuple[UniverseMembershipDecision, ...]:
    as_of_date = definition.as_of_date
    daily_results = _exact_daily_results(materialization, as_of_date)
    master_results = _exact_master_results(materialization, as_of_date)
    selected = set(definition.selected_markets)
    for market in selected:
        if market not in daily_results and market not in master_results:
            raise UniverseEvidenceError(
                (
                    UniverseReasonCode.MISSING_DAILY_EVIDENCE,
                    UniverseReasonCode.MISSING_MASTER_EVIDENCE,
                )
            )

    decisions: list[UniverseMembershipDecision] = []
    exact_markets = set(daily_results) | set(master_results)
    for market in sorted(exact_markets, key=lambda item: item.value):
        daily_result = daily_results.get(market)
        master_result = master_results.get(market)
        daily_by_code = (
            {row.short_code: row for row in daily_result.observations}
            if daily_result is not None
            else {}
        )
        master_by_code = (
            {row.short_code: row for row in master_result.observations}
            if master_result is not None
            else {}
        )
        codes = sorted(set(daily_by_code) | set(master_by_code))
        for short_code in codes:
            daily_row = daily_by_code.get(short_code)
            master_row = master_by_code.get(short_code)
            evidence = _make_decision_evidence(
                definition=definition,
                materialization_sha256=materialization_sha256,
                daily_result=daily_result,
                master_result=master_result,
                daily_row=daily_row,
                master_row=master_row,
                short_code=short_code,
            )
            reasons: list[UniverseReasonCode] = []
            if market not in selected:
                reasons.append(UniverseReasonCode.MARKET_NOT_ALLOWED)
            else:
                if daily_row is None:
                    reasons.append(UniverseReasonCode.MISSING_DAILY_EVIDENCE)
                if master_row is None:
                    reasons.append(UniverseReasonCode.MISSING_MASTER_EVIDENCE)
                if (daily_result is not None and master_result is not None) and (
                    (daily_row is None) != (master_row is None)
                ):
                    reasons.append(UniverseReasonCode.DAILY_MASTER_PAIRING_MISMATCH)
                if master_row is not None and master_row.listing_date > as_of_date:
                    reasons.append(UniverseReasonCode.LISTING_AFTER_AS_OF)
                if daily_row is not None:
                    if daily_row.tradability is not KrxTradability.UNKNOWN:
                        reasons.append(UniverseReasonCode.UNSUPPORTED_SOURCE_STATE)
                    if (
                        daily_row.trade_activity is KrxTradeActivity.NO_TRADE
                        or daily_row.status_annotation == "NO_TRADE_OR_SUSPENSION_CANDIDATE"
                    ):
                        reasons.append(UniverseReasonCode.NO_TRADE_OR_SUSPENSION_CANDIDATE)
                    if (
                        master_row is not None
                        and definition.allowed_security_type_labels is not None
                        and master_row.source_security_type_label
                        not in definition.allowed_security_type_labels
                    ):
                        reasons.append(UniverseReasonCode.SECURITY_TYPE_NOT_ALLOWED)
                    if (
                        definition.min_market_cap is not None
                        and daily_row.market_cap < definition.min_market_cap
                    ):
                        reasons.append(UniverseReasonCode.BELOW_MIN_MARKET_CAP)
                    if (
                        definition.min_trading_value is not None
                        and daily_row.trading_value < definition.min_trading_value
                    ):
                        reasons.append(UniverseReasonCode.BELOW_MIN_TRADING_VALUE)
                    if (
                        definition.min_volume is not None
                        and daily_row.volume < definition.min_volume
                    ):
                        reasons.append(UniverseReasonCode.BELOW_MIN_VOLUME)

            if reasons:
                status = UniverseDecisionStatus.EXCLUDED
                reason_codes = tuple(sorted(set(reasons), key=lambda item: item.value))
            else:
                status = UniverseDecisionStatus.INCLUDED
                reason_codes = (UniverseReasonCode.INCLUDED_BOUNDED_RESEARCH_ELIGIBLE,)
            decisions.append(
                UniverseMembershipDecision(
                    as_of_date=as_of_date,
                    market=market,
                    short_code=short_code,
                    standard_code=master_row.standard_code if master_row is not None else None,
                    status=status,
                    reason_codes=reason_codes,
                    evidence=evidence,
                )
            )
    return tuple(sorted(decisions, key=lambda item: (item.market.value, item.short_code)))


def _derive_snapshot(
    *,
    definition: UniverseDefinition,
    manifest: DatasetPublicationManifest,
    materialization: DatasetMaterialization,
) -> UniverseSnapshot:
    if manifest.dataset != definition.pinned_dataset.dataset:
        raise DatasetPublicationIntegrityError(
            "universe pin dataset identity does not match replay"
        )
    if not (manifest.coverage_start <= definition.as_of_date <= manifest.coverage_end):
        raise UniverseEvidenceError(
            (
                UniverseReasonCode.MISSING_DAILY_EVIDENCE,
                UniverseReasonCode.MISSING_MASTER_EVIDENCE,
            )
        )
    if not set(definition.selected_markets).issubset(set(manifest.markets)):
        raise UniverseEvidenceError(
            (
                UniverseReasonCode.MISSING_DAILY_EVIDENCE,
                UniverseReasonCode.MISSING_MASTER_EVIDENCE,
            )
        )
    materialization_sha256 = dataset_materialization_sha256(materialization)
    if materialization_sha256 != manifest.materialization_sha256:
        raise DatasetPublicationIntegrityError(
            "replayed materialization digest differs from the pinned manifest"
        )
    decisions = _derive_decisions(
        definition=definition,
        materialization=materialization,
        materialization_sha256=materialization_sha256,
    )
    return UniverseSnapshot(
        definition=definition,
        source_materialization_sha256=materialization_sha256,
        decisions=decisions,
    )


def _lock_universe_key(connection: Connection, definition: UniverseDefinition) -> None:
    connection.execute(
        text("SELECT pg_advisory_xact_lock(hashtext(:universe_id), hashtext(:key))"),
        {
            "universe_id": definition.universe_id,
            "key": f"{definition.universe_version}:{definition.as_of_date.isoformat()}",
        },
    )


def _decision_values(
    snapshot: UniverseSnapshot, decision: UniverseMembershipDecision
) -> dict[str, object]:
    return {
        "universe_id": snapshot.definition.universe_id,
        "universe_version": snapshot.definition.universe_version,
        "as_of_date": snapshot.definition.as_of_date,
        "market": decision.market.value,
        "short_code": decision.short_code,
        "standard_code": decision.standard_code,
        "status": decision.status.value,
        "reason_codes": [item.value for item in decision.reason_codes],
        "decision_sha256": decision.decision_sha256,
        "evidence_sha256": decision.evidence_sha256,
        "canonical_evidence": canonical_json_bytes(decision.evidence),
    }


def _verify_persisted_snapshot(
    connection: Connection,
    *,
    snapshot: UniverseSnapshot,
) -> None:
    definition = snapshot.definition
    stored_snapshot = (
        connection.execute(
            select(universe_snapshots).where(
                universe_snapshots.c.universe_id == definition.universe_id,
                universe_snapshots.c.universe_version == definition.universe_version,
                universe_snapshots.c.as_of_date == definition.as_of_date,
            )
        )
        .mappings()
        .one_or_none()
    )
    if stored_snapshot is None:
        raise UniverseIntegrityError("published universe snapshot is missing")
    expected_snapshot_fields = {
        "source_dataset_id": definition.pinned_dataset.dataset.dataset_id,
        "source_dataset_version": definition.pinned_dataset.dataset.dataset_version,
        "source_manifest_sha256": definition.pinned_dataset.manifest_sha256,
        "source_materialization_sha256": snapshot.source_materialization_sha256,
        "selected_markets": [item.value for item in definition.selected_markets],
        "rule_version": definition.rule_version,
        "rule_config_sha256": definition.rule_config_sha256,
        "rule_config": canonical_json_bytes(definition.rule_configuration),
        "canonical_definition": canonical_json_bytes(definition),
        "universe_sha256": snapshot.universe_sha256,
        "included_count": snapshot.included_count,
        "excluded_count": snapshot.excluded_count,
        "publication_state": "PUBLISHED",
    }
    if stored_snapshot["published_at"] is None or any(
        stored_snapshot[field] != value for field, value in expected_snapshot_fields.items()
    ):
        raise UniverseIntegrityError("published universe snapshot metadata changed")

    key = (
        universe_membership_decisions.c.universe_id == snapshot.definition.universe_id,
        universe_membership_decisions.c.universe_version == snapshot.definition.universe_version,
        universe_membership_decisions.c.as_of_date == snapshot.definition.as_of_date,
    )
    rows = (
        connection.execute(
            select(universe_membership_decisions)
            .where(*key)
            .order_by(
                universe_membership_decisions.c.market,
                universe_membership_decisions.c.short_code,
            )
        )
        .mappings()
        .all()
    )
    expected = [_decision_values(snapshot, item) for item in snapshot.decisions]
    if len(rows) != len(expected):
        raise UniverseIntegrityError("published universe decision count changed")
    for row, wanted in zip(rows, expected, strict=True):
        if any(row[field] != wanted[field] for field in wanted):
            raise UniverseIntegrityError("published universe decision evidence changed")


def _save_snapshot(connection: Connection, snapshot: UniverseSnapshot) -> UniversePublicationResult:
    definition = snapshot.definition
    existing = (
        connection.execute(
            select(universe_snapshots)
            .where(
                universe_snapshots.c.universe_id == definition.universe_id,
                universe_snapshots.c.universe_version == definition.universe_version,
                universe_snapshots.c.as_of_date == definition.as_of_date,
            )
            .with_for_update()
        )
        .mappings()
        .one_or_none()
    )
    if existing is not None:
        if existing["universe_sha256"] != snapshot.universe_sha256:
            raise UniverseConflictError(
                "universe ID/version/as-of already names conflicting semantics"
            )
        if existing["publication_state"] != "PUBLISHED":
            raise UniverseIntegrityError("existing universe snapshot is not published")
        _verify_persisted_snapshot(connection, snapshot=snapshot)
        return UniversePublicationResult(snapshot=snapshot, reused=True)

    rule_bytes = canonical_json_bytes(definition.rule_configuration)
    connection.execute(
        insert(universe_snapshots).values(
            universe_id=definition.universe_id,
            universe_version=definition.universe_version,
            as_of_date=definition.as_of_date,
            source_dataset_id=definition.pinned_dataset.dataset.dataset_id,
            source_dataset_version=definition.pinned_dataset.dataset.dataset_version,
            source_manifest_sha256=definition.pinned_dataset.manifest_sha256,
            source_materialization_sha256=snapshot.source_materialization_sha256,
            selected_markets=[item.value for item in definition.selected_markets],
            rule_version=definition.rule_version,
            rule_config_sha256=definition.rule_config_sha256,
            rule_config=rule_bytes,
            canonical_definition=canonical_json_bytes(definition),
            universe_sha256=snapshot.universe_sha256,
            included_count=snapshot.included_count,
            excluded_count=snapshot.excluded_count,
            publication_state="DRAFT",
            created_at=func.now(),
            published_at=None,
        )
    )
    if snapshot.decisions:
        connection.execute(
            insert(universe_membership_decisions),
            [_decision_values(snapshot, item) for item in snapshot.decisions],
        )
    connection.execute(
        update(universe_snapshots)
        .where(
            universe_snapshots.c.universe_id == definition.universe_id,
            universe_snapshots.c.universe_version == definition.universe_version,
            universe_snapshots.c.as_of_date == definition.as_of_date,
            universe_snapshots.c.publication_state == "DRAFT",
        )
        .values(publication_state="PUBLISHED", published_at=func.now())
    )
    return UniversePublicationResult(snapshot=snapshot, reused=False)


def build_research_universe(
    *,
    engine: Engine,
    store: TemporaryLocalArtifactStore,
    definition: UniverseDefinition,
) -> UniversePublicationResult:
    """Replay an exact published P2-09 pin and atomically publish its decisions."""

    if not isinstance(engine, Engine):
        raise TypeError("engine must be a SQLAlchemy Engine")
    if not isinstance(store, TemporaryLocalArtifactStore):
        raise TypeError("store must be a TemporaryLocalArtifactStore")
    if not isinstance(definition, UniverseDefinition):
        raise TypeError("definition must be a UniverseDefinition")
    with engine.begin() as connection:
        _lock_universe_key(connection, definition)
        manifest, materialization = replay_published_dataset(
            engine=engine,
            store=store,
            pinned_dataset=definition.pinned_dataset,
            connection=connection,
        )
        snapshot = _derive_snapshot(
            definition=definition,
            manifest=manifest,
            materialization=materialization,
        )
        return _save_snapshot(connection, snapshot)


def _definition_from_bytes(payload: bytes) -> UniverseDefinition:
    from core.market_data.canonical import decode_canonical_json_bytes

    decoded = decode_canonical_json_bytes(payload)
    if not isinstance(decoded, dict):
        raise UniverseIntegrityError("persisted universe definition is not canonical")
    values: dict[str, object] = dict(decoded)
    pin = values.get("pinned_dataset")
    if not isinstance(pin, dict) or not isinstance(pin.get("dataset"), dict):
        raise UniverseIntegrityError("persisted universe definition has no exact dataset pin")
    if set(pin) != {"dataset", "manifest_sha256"}:
        raise UniverseIntegrityError("persisted universe definition contains unexpected pin fields")
    dataset = pin["dataset"]
    if set(dataset) != {"dataset_id", "dataset_version"}:
        raise UniverseIntegrityError(
            "persisted universe definition contains unexpected dataset fields"
        )
    manifest_sha256 = pin.get("manifest_sha256")
    if not isinstance(manifest_sha256, str):
        raise UniverseIntegrityError("persisted universe definition has no manifest digest")
    values["pinned_dataset"] = PinnedDatasetRef(
        dataset=DatasetVersionRef.model_validate(pin["dataset"], strict=True),
        manifest_sha256=manifest_sha256,
    )
    markets = values.get("selected_markets")
    if not isinstance(markets, list) or any(not isinstance(item, str) for item in markets):
        raise UniverseIntegrityError("persisted universe definition has invalid selected markets")
    values["selected_markets"] = tuple(KrxMarket(item) for item in markets)
    labels = values.get("allowed_security_type_labels")
    if labels is not None:
        if not isinstance(labels, list) or any(not isinstance(item, str) for item in labels):
            raise UniverseIntegrityError("persisted universe definition has invalid source labels")
        values["allowed_security_type_labels"] = tuple(labels)
    try:
        definition = UniverseDefinition.model_validate(values, strict=True)
    except ValueError as exc:
        raise UniverseIntegrityError("persisted universe definition failed validation") from exc
    if canonical_json_bytes(definition) != payload:
        raise UniverseIntegrityError("persisted universe definition is not canonical")
    return definition


def pin_research_run(
    *,
    engine: Engine,
    store: TemporaryLocalArtifactStore,
    input_pin: ResearchRunInputPin,
) -> ResearchRunPinResult:
    """Bind a run ID to an exact, rights-replayed dataset and immutable Universe."""

    if not isinstance(engine, Engine):
        raise TypeError("engine must be a SQLAlchemy Engine")
    if not isinstance(store, TemporaryLocalArtifactStore):
        raise TypeError("store must be a TemporaryLocalArtifactStore")
    if not isinstance(input_pin, ResearchRunInputPin):
        raise TypeError("input_pin must be a ResearchRunInputPin")
    with engine.begin() as connection:
        connection.execute(
            text("SELECT pg_advisory_xact_lock(hashtext('research-run'), hashtext(:run_id))"),
            {"run_id": str(input_pin.research_run_id)},
        )
        stored = (
            connection.execute(
                select(universe_snapshots)
                .where(
                    universe_snapshots.c.universe_id == input_pin.universe.universe_id,
                    universe_snapshots.c.universe_version == input_pin.universe.universe_version,
                    universe_snapshots.c.as_of_date == input_pin.universe.as_of_date,
                    universe_snapshots.c.universe_sha256 == input_pin.universe.universe_sha256,
                    universe_snapshots.c.publication_state == "PUBLISHED",
                )
                .with_for_update()
            )
            .mappings()
            .one_or_none()
        )
        if stored is None:
            raise ResearchRunIntegrityError("exact published universe reference was not found")
        if (
            stored["source_dataset_id"] != input_pin.pinned_dataset.dataset.dataset_id
            or stored["source_dataset_version"] != input_pin.pinned_dataset.dataset.dataset_version
            or stored["source_manifest_sha256"] != input_pin.pinned_dataset.manifest_sha256
        ):
            raise ResearchRunIntegrityError("ResearchRun dataset pin differs from Universe source")

        manifest, materialization = replay_published_dataset(
            engine=engine,
            store=store,
            pinned_dataset=input_pin.pinned_dataset,
            connection=connection,
        )
        definition = _definition_from_bytes(stored["canonical_definition"])
        replayed_snapshot = _derive_snapshot(
            definition=definition,
            manifest=manifest,
            materialization=materialization,
        )
        if replayed_snapshot.universe_sha256 != input_pin.universe.universe_sha256:
            raise ResearchRunIntegrityError("exact replay does not reproduce the pinned Universe")
        _verify_persisted_snapshot(connection, snapshot=replayed_snapshot)

        existing = (
            connection.execute(
                select(research_run_input_pins).where(
                    research_run_input_pins.c.research_run_id == input_pin.research_run_id
                )
            )
            .mappings()
            .one_or_none()
        )
        if existing is not None:
            expected_pin_fields = {
                "dataset_id": input_pin.pinned_dataset.dataset.dataset_id,
                "dataset_version": input_pin.pinned_dataset.dataset.dataset_version,
                "manifest_sha256": input_pin.pinned_dataset.manifest_sha256,
                "universe_id": input_pin.universe.universe_id,
                "universe_version": input_pin.universe.universe_version,
                "as_of_date": input_pin.universe.as_of_date,
                "universe_sha256": input_pin.universe.universe_sha256,
                "code_git_sha": input_pin.code_git_sha,
                "research_config_version": input_pin.research_config_version,
                "research_config_sha256": input_pin.research_config_sha256,
                "input_pin_sha256": input_pin.input_pin_sha256,
            }
            if any(existing[field] != value for field, value in expected_pin_fields.items()):
                if existing["input_pin_sha256"] != input_pin.input_pin_sha256:
                    raise ResearchRunConflictError(
                        "ResearchRun ID is bound to conflicting input pins"
                    )
                raise ResearchRunIntegrityError("persisted ResearchRun input pin changed")
            return ResearchRunPinResult(
                input_pin=input_pin,
                input_pin_sha256=input_pin.input_pin_sha256,
                reused=True,
            )

        connection.execute(
            insert(research_run_input_pins).values(
                research_run_id=input_pin.research_run_id,
                dataset_id=input_pin.pinned_dataset.dataset.dataset_id,
                dataset_version=input_pin.pinned_dataset.dataset.dataset_version,
                manifest_sha256=input_pin.pinned_dataset.manifest_sha256,
                universe_id=input_pin.universe.universe_id,
                universe_version=input_pin.universe.universe_version,
                as_of_date=input_pin.universe.as_of_date,
                universe_sha256=input_pin.universe.universe_sha256,
                code_git_sha=input_pin.code_git_sha,
                research_config_version=input_pin.research_config_version,
                research_config_sha256=input_pin.research_config_sha256,
                input_pin_sha256=input_pin.input_pin_sha256,
                created_at=func.now(),
            )
        )
        return ResearchRunPinResult(
            input_pin=input_pin,
            input_pin_sha256=input_pin.input_pin_sha256,
            reused=False,
        )


__all__ = [
    "UNIVERSE_CONTRACT_VERSION",
    "ResearchRunConflictError",
    "ResearchRunInputPin",
    "ResearchRunIntegrityError",
    "ResearchRunPinResult",
    "UniverseConflictError",
    "UniverseDecisionEvidence",
    "UniverseDecisionStatus",
    "UniverseDefinition",
    "UniverseEvidenceError",
    "UniverseMembershipDecision",
    "UniversePublicationResult",
    "UniverseReasonCode",
    "UniverseRef",
    "UniverseSnapshot",
    "UniverseIntegrityError",
    "build_research_universe",
    "pin_research_run",
]
