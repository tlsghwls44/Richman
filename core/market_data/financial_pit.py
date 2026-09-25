"""Bounded point-in-time selection and Q2/Q3 reconstruction for P2-08B.

This module deliberately accepts only P2-07 capture/query identifiers as financial
authority. Its synthetic version and withdrawal evidence contracts are fixture-only.
"""

from __future__ import annotations

from calendar import monthrange
from collections import defaultdict
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from enum import StrEnum
from typing import Final, Literal, Self
from uuid import UUID
from zoneinfo import ZoneInfo

from pydantic import Field, model_validator
from sqlalchemy.engine import Connection, Engine

from core.market_data import krx_session as _krx_session
from core.market_data.artifact_store import TemporaryLocalArtifactStore
from core.market_data.canonical import canonical_sha256
from core.market_data.contracts import ContractModel
from core.market_data.krx_normalization import KrxMarket
from core.market_data.krx_session import (
    KrxSessionManifest,
    KrxSessionResolutionError,
    next_verified_session_after,
)
from core.market_data.opendart_financial import (
    CanonicalFinancialConcept,
    DirectFinancialFact,
    FinancialContextSemantics,
    FinancialMarket,
    FinancialNormalizationResult,
    FinancialReportType,
    FinancialSourceLineage,
    XbrlPeriodKind,
    normalize_opendart_financial_capture,
)
from core.market_data.validation import ValidationRightsDeniedError

P2_08_AVAILABILITY_RULE_VERSION: Final = "p2-08-availability-v1"
P2_08_RECONSTRUCTION_RULE_VERSION: Final = "p2-08-reconstruction-v1"
P2_08_SESSION_MANIFEST_VERSION: Final = "p2-06-session-fixtures-v1"
P2_08_SESSION_MANIFEST_SHA256: Final = (
    "548e1fb2184b183c14d4a55ab21a5be9b6da237a5c751558191edd6209657e80"
)
SYNTHETIC_VERSION_EVIDENCE_VERSION: Final = "synthetic-financial-version-v1"
SYNTHETIC_WITHDRAWAL_EVIDENCE_VERSION: Final = "synthetic-financial-withdrawal-v1"
_SEOUL = ZoneInfo("Asia/Seoul")


class FinancialPitReasonCode(StrEnum):
    UNVERIFIED_TRADING_SESSION = "UNVERIFIED_TRADING_SESSION"
    UNVERIFIED_SESSION_OPEN_TIME = "UNVERIFIED_SESSION_OPEN_TIME"
    RIGHTS_NOT_ELIGIBLE = "RIGHTS_NOT_ELIGIBLE"
    CORRECTION_CHAIN_UNRESOLVED = "CORRECTION_CHAIN_UNRESOLVED"
    WITHDRAWAL_STATE_UNRESOLVED = "WITHDRAWAL_STATE_UNRESOLVED"
    DERIVED_INPUT_NOT_PIT_ELIGIBLE = "DERIVED_INPUT_NOT_PIT_ELIGIBLE"
    RESTATEMENT_VERSION_MISMATCH = "RESTATEMENT_VERSION_MISMATCH"
    RECONSTRUCTION_COMPARATOR_UNAVAILABLE = "RECONSTRUCTION_COMPARATOR_UNAVAILABLE"
    UNSUPPORTED_RECONSTRUCTION = "UNSUPPORTED_RECONSTRUCTION"
    FISCAL_PERIOD_INCOMPATIBLE = "FISCAL_PERIOD_INCOMPATIBLE"
    SESSION_MANIFEST_PIN_MISMATCH = "SESSION_MANIFEST_PIN_MISMATCH"
    NOT_AVAILABLE_AT_CUTOFF = "NOT_AVAILABLE_AT_CUTOFF"
    CUTOFF_TIMEZONE_REQUIRED = "CUTOFF_TIMEZONE_REQUIRED"


class FinancialPitError(ValueError):
    """Value-free failure at a bounded PIT authority boundary."""

    def __init__(self, reason_code: FinancialPitReasonCode) -> None:
        self.reason_code = reason_code
        super().__init__(reason_code.value)


class FinancialCaptureQuery(ContractModel):
    """P2-07 replay identifiers and original query fields, never financial data."""

    discovery_capture_id: UUID
    discovery_corp_code: str = Field(pattern=r"^[0-9]{8}$")
    discovery_bgn_de: date
    discovery_end_de: date
    discovery_pblntf_detail_ty: str = Field(min_length=1, max_length=4)
    discovery_evaluation_token: UUID
    rcept_no: str = Field(pattern=r"^[0-9]{14}$")
    reprt_code: str = Field(pattern=r"^[0-9]{5}$")
    content_capture_id: UUID
    content_evaluation_token: UUID

    @model_validator(mode="after")
    def validate_discovery_range(self) -> Self:
        if self.discovery_bgn_de > self.discovery_end_de:
            raise ValueError("capture query date range is reversed")
        return self


class SyntheticFinancialVersionEvidence(ContractModel):
    """Explicit synthetic correction edge for bounded tests; not provider evidence."""

    predecessor_rcept_no: str = Field(pattern=r"^[0-9]{14}$")
    successor_rcept_no: str = Field(pattern=r"^[0-9]{14}$")
    relation_type: Literal["CORRECTION"]
    evidence_kind: Literal["SYNTHETIC_FIXTURE"]
    version: Literal["synthetic-financial-version-v1"] = SYNTHETIC_VERSION_EVIDENCE_VERSION

    @model_validator(mode="after")
    def validate_distinct_receipts(self) -> Self:
        if self.predecessor_rcept_no == self.successor_rcept_no:
            raise ValueError("synthetic correction endpoints must differ")
        return self


class SyntheticWithdrawalState(StrEnum):
    CLEAR = "CLEAR"
    UNRESOLVED = "UNRESOLVED"


class SyntheticFinancialWithdrawalEvidence(ContractModel):
    """Explicit bounded synthetic withdrawal state; absence always means unresolved."""

    rcept_no: str = Field(pattern=r"^[0-9]{14}$")
    state: SyntheticWithdrawalState
    evidence_kind: Literal["SYNTHETIC_FIXTURE"]
    version: Literal["synthetic-financial-withdrawal-v1"] = SYNTHETIC_WITHDRAWAL_EVIDENCE_VERSION


class PITEligibility(StrEnum):
    ELIGIBLE = "ELIGIBLE"
    INELIGIBLE = "INELIGIBLE"


class WithdrawalResolution(StrEnum):
    CLEAR = "CLEAR"
    UNRESOLVED = "UNRESOLVED"


class FinancialPITCandidate(ContractModel):
    """One direct fact with separate normalization, mapping, withdrawal and PIT states."""

    fact: DirectFinancialFact
    source_filing_date: date
    published_at_precision: Literal["DATE"] = "DATE"
    source_published_at: None = None
    structural_normalization: Literal["NORMALIZED"] = "NORMALIZED"
    rights_resolution: Literal["ELIGIBLE"] = "ELIGIBLE"
    source_bound_normalization_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    financial_semantic_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    available_at: datetime | None
    availability_rule_version: Literal["p2-08-availability-v1"] = P2_08_AVAILABILITY_RULE_VERSION
    session_manifest_version: Literal["p2-06-session-fixtures-v1"] = P2_08_SESSION_MANIFEST_VERSION
    session_manifest_sha256: Literal[
        "548e1fb2184b183c14d4a55ab21a5be9b6da237a5c751558191edd6209657e80"
    ] = P2_08_SESSION_MANIFEST_SHA256
    mapping_resolution: Literal["RESOLVED"] = "RESOLVED"
    withdrawal_resolution: WithdrawalResolution
    eligibility: PITEligibility
    reason_code: FinancialPitReasonCode | None = None
    cutoff: datetime

    @property
    def available_at_utc(self) -> datetime | None:
        return self.available_at.astimezone(UTC) if self.available_at is not None else None

    @model_validator(mode="after")
    def validate_candidate_state(self) -> Self:
        _require_aware(self.cutoff)
        if self.available_at is not None:
            _require_aware(self.available_at)
        if self.eligibility is PITEligibility.ELIGIBLE:
            if (
                self.reason_code is not None
                or self.available_at is None
                or self.withdrawal_resolution is not WithdrawalResolution.CLEAR
                or self.available_at.astimezone(UTC) > self.cutoff.astimezone(UTC)
            ):
                raise ValueError("eligible PIT candidate state is inconsistent")
        elif self.reason_code is None:
            raise ValueError("ineligible PIT candidate requires a symbolic reason")
        return self


class FinancialPITSelection(ContractModel):
    """As-of choice for one normalized semantic observation identity."""

    semantic_observation_key: str
    selected: FinancialPITCandidate | None
    candidates: tuple[FinancialPITCandidate, ...]
    eligibility: PITEligibility
    reason_code: FinancialPitReasonCode | None = None
    availability_rule_version: Literal["p2-08-availability-v1"] = P2_08_AVAILABILITY_RULE_VERSION
    session_manifest_version: Literal["p2-06-session-fixtures-v1"] = P2_08_SESSION_MANIFEST_VERSION
    session_manifest_sha256: Literal[
        "548e1fb2184b183c14d4a55ab21a5be9b6da237a5c751558191edd6209657e80"
    ] = P2_08_SESSION_MANIFEST_SHA256

    @model_validator(mode="after")
    def validate_selection_state(self) -> Self:
        if self.eligibility is PITEligibility.ELIGIBLE:
            if self.selected is None or self.reason_code is not None:
                raise ValueError("eligible PIT selection requires one selected candidate")
        elif self.selected is not None or self.reason_code is None:
            raise ValueError("ineligible PIT selection requires a reason and no selected candidate")
        return self

    @property
    def pit_semantic_sha256(self) -> str:
        return canonical_sha256(
            {
                "semantic_observation_key": self.semantic_observation_key,
                "availability_rule_version": self.availability_rule_version,
                "session_manifest_version": self.session_manifest_version,
                "session_manifest_sha256": self.session_manifest_sha256,
                "selected_semantic_sha256": (
                    self.selected.financial_semantic_sha256 if self.selected is not None else None
                ),
                "available_at": self.selected.available_at if self.selected is not None else None,
            }
        )


class ReconstructionPeriod(StrEnum):
    Q2 = "Q2"
    Q3 = "Q3"
    Q4 = "Q4"


class FinancialFactLineage(ContractModel):
    """Source-bound lineage for one input or direct comparator fact."""

    rcept_no: str = Field(pattern=r"^[0-9]{14}$")
    source_content_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    source_bound_normalization_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    financial_semantic_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    source_lineage: FinancialSourceLineage


class FinancialDerivedFact(ContractModel):
    """A bounded derived direct-flow comparator with complete input lineage."""

    fact_kind: Literal["DERIVED"] = "DERIVED"
    corp_code: str
    canonical_concept: CanonicalFinancialConcept
    fs_scope: Literal["CFS"] = "CFS"
    currency: Literal["KRW"] = "KRW"
    value: Decimal = Field(repr=False)
    context: FinancialContextSemantics
    formula: Literal["H1_YTD - Q1_YTD", "Q3_YTD - H1_YTD"]
    input_fact_identities: tuple[str, ...]
    input_receipt_content_lineage: tuple[FinancialFactLineage, ...]
    direct_comparator_lineage: FinancialFactLineage
    availability_rule_version: Literal["p2-08-availability-v1"] = P2_08_AVAILABILITY_RULE_VERSION
    session_manifest_version: Literal["p2-06-session-fixtures-v1"] = P2_08_SESSION_MANIFEST_VERSION
    session_manifest_sha256: Literal[
        "548e1fb2184b183c14d4a55ab21a5be9b6da237a5c751558191edd6209657e80"
    ] = P2_08_SESSION_MANIFEST_SHA256
    reconstruction_rule_version: Literal["p2-08-reconstruction-v1"] = (
        P2_08_RECONSTRUCTION_RULE_VERSION
    )
    available_at: datetime
    eligibility: PITEligibility
    reason_code: FinancialPitReasonCode | None = None

    @model_validator(mode="after")
    def validate_derived_fact(self) -> Self:
        _require_aware(self.available_at)
        if not self.value.is_finite():
            raise ValueError("derived fact value must be finite")
        if len(self.input_fact_identities) != 2 or len(self.input_receipt_content_lineage) != 2:
            raise ValueError("derived fact requires two input fact lineages")
        if self.eligibility is not PITEligibility.ELIGIBLE or self.reason_code is not None:
            raise ValueError("a derived fact must carry eligible state")
        return self

    @property
    def available_at_utc(self) -> datetime:
        return self.available_at.astimezone(UTC)


class FinancialReconstructionResult(ContractModel):
    """Independent derived eligibility result; direct candidates remain usable."""

    period: ReconstructionPeriod
    canonical_concept: CanonicalFinancialConcept
    derived_fact: FinancialDerivedFact | None
    eligibility: PITEligibility
    reason_code: FinancialPitReasonCode | None = None
    availability_rule_version: Literal["p2-08-availability-v1"] = P2_08_AVAILABILITY_RULE_VERSION
    session_manifest_version: Literal["p2-06-session-fixtures-v1"] = P2_08_SESSION_MANIFEST_VERSION
    session_manifest_sha256: Literal[
        "548e1fb2184b183c14d4a55ab21a5be9b6da237a5c751558191edd6209657e80"
    ] = P2_08_SESSION_MANIFEST_SHA256
    reconstruction_rule_version: Literal["p2-08-reconstruction-v1"] = (
        P2_08_RECONSTRUCTION_RULE_VERSION
    )

    @model_validator(mode="after")
    def validate_reconstruction_state(self) -> Self:
        if self.eligibility is PITEligibility.ELIGIBLE:
            if self.derived_fact is None or self.reason_code is not None:
                raise ValueError("eligible reconstruction requires one derived fact")
        elif self.derived_fact is not None or self.reason_code is None:
            raise ValueError("ineligible reconstruction requires a reason and no derived fact")
        return self

    @property
    def derived_semantic_sha256(self) -> str:
        return canonical_sha256(
            {
                "period": self.period,
                "canonical_concept": self.canonical_concept,
                "availability_rule_version": self.availability_rule_version,
                "session_manifest_version": self.session_manifest_version,
                "session_manifest_sha256": self.session_manifest_sha256,
                "reconstruction_rule_version": self.reconstruction_rule_version,
                "eligibility": self.eligibility,
                "reason_code": self.reason_code,
                "formula": self.derived_fact.formula if self.derived_fact else None,
                "value": self.derived_fact.value if self.derived_fact else None,
                "inputs": self.derived_fact.input_fact_identities if self.derived_fact else (),
                "available_at": self.derived_fact.available_at if self.derived_fact else None,
            }
        )


_SUPPORTED_RECONSTRUCTION_CONCEPTS = frozenset(
    {
        CanonicalFinancialConcept.REVENUE,
        CanonicalFinancialConcept.OPERATING_INCOME_LOSS,
        CanonicalFinancialConcept.PROFIT_LOSS,
    }
)


def _require_aware(value: datetime) -> None:
    if value.tzinfo is None or value.utcoffset() is None:
        raise FinancialPitError(FinancialPitReasonCode.CUTOFF_TIMEZONE_REQUIRED)


def _verify_pinned_manifest(manifest: KrxSessionManifest) -> None:
    if (
        manifest.manifest_version != P2_08_SESSION_MANIFEST_VERSION
        or manifest.content_sha256 != P2_08_SESSION_MANIFEST_SHA256
    ):
        raise FinancialPitError(FinancialPitReasonCode.SESSION_MANIFEST_PIN_MISMATCH)


def _krx_market(market: FinancialMarket) -> KrxMarket:
    if market is FinancialMarket.KOSPI:
        return KrxMarket.KOSPI
    if market is FinancialMarket.KOSDAQ:
        return KrxMarket.KOSDAQ
    raise ValueError("authoritative financial market is unsupported")


def _resolve_available_at_with_manifest(
    normalization: FinancialNormalizationResult,
    manifest: KrxSessionManifest,
) -> tuple[datetime | None, FinancialPitReasonCode | None]:
    """Internal rule seam; arbitrary manifests never enter a public PIT API."""

    try:
        entry = next_verified_session_after(
            manifest,
            market=_krx_market(normalization.market),
            after_date=normalization.source_filing_date,
            require_open_time=True,
        )
    except KrxSessionResolutionError as exc:
        if exc.reason_code == FinancialPitReasonCode.UNVERIFIED_SESSION_OPEN_TIME.value:
            return None, FinancialPitReasonCode.UNVERIFIED_SESSION_OPEN_TIME
        return None, FinancialPitReasonCode.UNVERIFIED_TRADING_SESSION
    if not entry.date_verified:
        return None, FinancialPitReasonCode.UNVERIFIED_TRADING_SESSION
    if not entry.time_verified or entry.regular_open_at is None:
        return None, FinancialPitReasonCode.UNVERIFIED_SESSION_OPEN_TIME
    return entry.regular_open_at, None


def _cutoff_is_after_filing_date(cutoff: datetime, filing_date: date) -> bool:
    _require_aware(cutoff)
    return cutoff.astimezone(_SEOUL).date() > filing_date


def _reporting_period_end(normalization: FinancialNormalizationResult) -> date:
    """Return the one period end proven by every direct fact in a normalization."""

    if not normalization.facts:
        raise FinancialPitError(FinancialPitReasonCode.CORRECTION_CHAIN_UNRESOLVED)

    period_ends: set[date] = set()
    for fact in normalization.facts:
        context = fact.context
        if context.period_kind is XbrlPeriodKind.DURATION:
            period_end = context.end_date
        else:
            period_end = context.instant_date
        if period_end is None:
            raise FinancialPitError(FinancialPitReasonCode.FISCAL_PERIOD_INCOMPATIBLE)
        period_ends.add(period_end)

    if len(period_ends) != 1:
        raise FinancialPitError(FinancialPitReasonCode.FISCAL_PERIOD_INCOMPATIBLE)
    return next(iter(period_ends))


@dataclass(frozen=True)
class _ReceiptVersion:
    """Receipt-level authority rebuilt from one authoritative normalization."""

    rcept_no: str
    corp_code: str
    reprt_code: str
    report_type: FinancialReportType
    reporting_period_end: date
    source_filing_date: date
    market: FinancialMarket
    available_at: datetime | None
    availability_reason: FinancialPitReasonCode | None
    withdrawal_resolution: WithdrawalResolution

    @property
    def filing_family(self) -> tuple[str, str, FinancialReportType, date]:
        return (
            self.corp_code,
            self.reprt_code,
            self.report_type,
            self.reporting_period_end,
        )


@dataclass(frozen=True)
class _ReceiptCutoffState:
    receipt: _ReceiptVersion
    cutoff_relevant: bool
    active: bool = False
    superseded: bool = False
    block_reason: FinancialPitReasonCode | None = None


def _receipt_block_reason(receipt: _ReceiptVersion) -> FinancialPitReasonCode | None:
    if receipt.availability_reason is not None:
        return receipt.availability_reason
    if receipt.withdrawal_resolution is WithdrawalResolution.UNRESOLVED:
        return FinancialPitReasonCode.WITHDRAWAL_STATE_UNRESOLVED
    return None


def _resolve_receipt_versions(
    normalizations: tuple[FinancialNormalizationResult, ...],
    *,
    cutoff: datetime,
    version_evidence: tuple[SyntheticFinancialVersionEvidence, ...],
    withdrawal_states: dict[str, WithdrawalResolution],
    manifest: KrxSessionManifest,
) -> dict[str, _ReceiptCutoffState]:
    """Resolve explicit correction authority across complete receipt states first."""

    _require_aware(cutoff)
    receipts: dict[str, _ReceiptVersion] = {}
    for normalization in normalizations:
        if normalization.rcept_no in receipts:
            raise FinancialPitError(FinancialPitReasonCode.CORRECTION_CHAIN_UNRESOLVED)
        reporting_period_end = _reporting_period_end(normalization)
        available_at, availability_reason = _resolve_available_at_with_manifest(
            normalization, manifest
        )
        receipts[normalization.rcept_no] = _ReceiptVersion(
            rcept_no=normalization.rcept_no,
            corp_code=normalization.corp_code,
            reprt_code=normalization.reprt_code,
            report_type=normalization.report_type,
            reporting_period_end=reporting_period_end,
            source_filing_date=normalization.source_filing_date,
            market=normalization.market,
            available_at=available_at,
            availability_reason=availability_reason,
            withdrawal_resolution=withdrawal_states.get(
                normalization.rcept_no, WithdrawalResolution.UNRESOLVED
            ),
        )

    families: dict[tuple[str, str, FinancialReportType, date], set[str]] = defaultdict(set)
    for receipt in receipts.values():
        families[receipt.filing_family].add(receipt.rcept_no)

    edges_by_family: dict[
        tuple[str, str, FinancialReportType, date], list[SyntheticFinancialVersionEvidence]
    ] = defaultdict(list)
    invalid_families: set[tuple[str, str, FinancialReportType, date]] = set()
    for edge in version_evidence:
        predecessor = receipts.get(edge.predecessor_rcept_no)
        successor = receipts.get(edge.successor_rcept_no)
        if predecessor is None or successor is None:
            raise FinancialPitError(FinancialPitReasonCode.CORRECTION_CHAIN_UNRESOLVED)
        if (
            predecessor.filing_family != successor.filing_family
            or predecessor.market is not successor.market
        ):
            invalid_families.add(predecessor.filing_family)
            invalid_families.add(successor.filing_family)
            continue
        edges_by_family[predecessor.filing_family].append(edge)

    result: dict[str, _ReceiptCutoffState] = {}
    for receipt in receipts.values():
        cutoff_relevant = (
            receipt.available_at.astimezone(UTC) <= cutoff.astimezone(UTC)
            if receipt.available_at is not None
            else _cutoff_is_after_filing_date(cutoff, receipt.source_filing_date)
        )
        result[receipt.rcept_no] = _ReceiptCutoffState(
            receipt=receipt,
            cutoff_relevant=cutoff_relevant,
        )

    for family, family_receipt_ids in families.items():
        ids = tuple(sorted(family_receipt_ids))
        family_states = [result[rcept_no] for rcept_no in ids]
        markets = {state.receipt.market for state in family_states}
        if family in invalid_families or len(markets) != 1:
            for state in family_states:
                result[state.receipt.rcept_no] = _ReceiptCutoffState(
                    receipt=state.receipt,
                    cutoff_relevant=state.cutoff_relevant,
                    block_reason=FinancialPitReasonCode.CORRECTION_CHAIN_UNRESOLVED,
                )
            continue

        edges = edges_by_family.get(family, [])
        outgoing: dict[str, list[str]] = defaultdict(list)
        incoming: dict[str, list[str]] = defaultdict(list)
        for edge in edges:
            outgoing[edge.predecessor_rcept_no].append(edge.successor_rcept_no)
            incoming[edge.successor_rcept_no].append(edge.predecessor_rcept_no)

        malformed = any(len(items) > 1 for items in outgoing.values()) or any(
            len(items) > 1 for items in incoming.values()
        )
        for receipt_id in ids:
            current = receipt_id
            path: set[str] = set()
            while current in outgoing and outgoing[current]:
                if current in path:
                    malformed = True
                    break
                path.add(current)
                current = outgoing[current][0]
            if current in path:
                malformed = True
        if malformed:
            for state in family_states:
                result[state.receipt.rcept_no] = _ReceiptCutoffState(
                    receipt=state.receipt,
                    cutoff_relevant=state.cutoff_relevant,
                    block_reason=FinancialPitReasonCode.CORRECTION_CHAIN_UNRESOLVED,
                )
            continue

        relevant_ids = tuple(receipt_id for receipt_id in ids if result[receipt_id].cutoff_relevant)
        if not relevant_ids:
            continue
        if len(relevant_ids) == 1:
            state = result[relevant_ids[0]]
            reason = _receipt_block_reason(state.receipt)
            result[relevant_ids[0]] = _ReceiptCutoffState(
                receipt=state.receipt,
                cutoff_relevant=True,
                active=reason is None,
                block_reason=reason,
            )
            continue

        relevant_set = set(relevant_ids)
        relevant_edges = tuple(
            edge
            for edge in edges
            if edge.predecessor_rcept_no in relevant_set and edge.successor_rcept_no in relevant_set
        )
        relevant_outgoing: dict[str, list[str]] = defaultdict(list)
        relevant_incoming: dict[str, list[str]] = defaultdict(list)
        for edge in relevant_edges:
            relevant_outgoing[edge.predecessor_rcept_no].append(edge.successor_rcept_no)
            relevant_incoming[edge.successor_rcept_no].append(edge.predecessor_rcept_no)
        roots = tuple(item for item in relevant_ids if not relevant_incoming.get(item))
        terminals = tuple(item for item in relevant_ids if not relevant_outgoing.get(item))
        chain: list[str] = []
        current = roots[0] if len(roots) == 1 else ""
        while current and current not in chain:
            chain.append(current)
            successors = relevant_outgoing.get(current, [])
            current = successors[0] if successors else ""
        if (
            len(relevant_edges) != len(relevant_ids) - 1
            or len(roots) != 1
            or len(terminals) != 1
            or len(chain) != len(relevant_ids)
            or chain[-1] != terminals[0]
        ):
            for receipt_id in relevant_ids:
                state = result[receipt_id]
                result[receipt_id] = _ReceiptCutoffState(
                    receipt=state.receipt,
                    cutoff_relevant=True,
                    block_reason=FinancialPitReasonCode.CORRECTION_CHAIN_UNRESOLVED,
                )
            continue

        unsafe_reason = next(
            (
                reason
                for receipt_id in chain
                if (reason := _receipt_block_reason(result[receipt_id].receipt)) is not None
            ),
            None,
        )
        if unsafe_reason is not None:
            for receipt_id in relevant_ids:
                state = result[receipt_id]
                result[receipt_id] = _ReceiptCutoffState(
                    receipt=state.receipt,
                    cutoff_relevant=True,
                    block_reason=unsafe_reason,
                )
            continue

        active_receipt = chain[-1]
        superseded_ids = set(chain[:-1])
        for receipt_id in relevant_ids:
            state = result[receipt_id]
            result[receipt_id] = _ReceiptCutoffState(
                receipt=state.receipt,
                cutoff_relevant=True,
                active=receipt_id == active_receipt,
                superseded=receipt_id in superseded_ids,
            )
    return result


def _semantic_observation_key(fact: DirectFinancialFact) -> str:
    return canonical_sha256(
        {
            "corp_code": fact.corp_code,
            "canonical_concept": fact.canonical_concept,
            "fs_scope": fact.fs_scope,
            "currency": fact.currency,
            "canonical_unit_identity": fact.canonical_unit_identity,
            "context_semantic_signature": fact.context_semantic_signature,
            "context": fact.context,
        }
    )


def _fact_lineage(candidate: FinancialPITCandidate) -> FinancialFactLineage:
    return FinancialFactLineage(
        rcept_no=candidate.fact.rcept_no,
        source_content_sha256=candidate.fact.source_lineage.content_sha256,
        source_bound_normalization_sha256=candidate.source_bound_normalization_sha256,
        financial_semantic_sha256=candidate.financial_semantic_sha256,
        source_lineage=candidate.fact.source_lineage,
    )


def _build_candidate(
    normalization: FinancialNormalizationResult,
    fact: DirectFinancialFact,
    *,
    cutoff: datetime,
    withdrawal: WithdrawalResolution,
    manifest: KrxSessionManifest,
) -> FinancialPITCandidate:
    _require_aware(cutoff)
    available_at, availability_failure = _resolve_available_at_with_manifest(
        normalization, manifest
    )
    reason = availability_failure
    eligible = False
    if reason is not None and not _cutoff_is_after_filing_date(
        cutoff, normalization.source_filing_date
    ):
        reason = FinancialPitReasonCode.NOT_AVAILABLE_AT_CUTOFF
    elif reason is None and available_at is not None:
        if available_at.astimezone(UTC) > cutoff.astimezone(UTC):
            reason = FinancialPitReasonCode.NOT_AVAILABLE_AT_CUTOFF
        elif withdrawal is WithdrawalResolution.UNRESOLVED:
            reason = FinancialPitReasonCode.WITHDRAWAL_STATE_UNRESOLVED
        else:
            eligible = True
    return FinancialPITCandidate(
        fact=fact,
        source_filing_date=normalization.source_filing_date,
        source_bound_normalization_sha256=normalization.source_bound_normalization_sha256,
        financial_semantic_sha256=normalization.financial_semantic_sha256,
        available_at=available_at,
        withdrawal_resolution=withdrawal,
        eligibility=PITEligibility.ELIGIBLE if eligible else PITEligibility.INELIGIBLE,
        reason_code=None
        if eligible
        else reason or FinancialPitReasonCode.DERIVED_INPUT_NOT_PIT_ELIGIBLE,
        cutoff=cutoff,
    )


def _select_semantic_group(
    candidates: tuple[FinancialPITCandidate, ...],
    *,
    receipt_states: dict[str, _ReceiptCutoffState],
) -> FinancialPITSelection:
    if not candidates:
        raise ValueError("semantic candidate group must not be empty")
    key = _semantic_observation_key(candidates[0].fact)

    blocked_reasons: list[FinancialPitReasonCode] = []
    for candidate in candidates:
        receipt_state = receipt_states.get(candidate.fact.rcept_no)
        if receipt_state is not None and receipt_state.block_reason is not None:
            blocked_reasons.append(receipt_state.block_reason)
    if blocked_reasons:
        reason = next(
            (
                item
                for item in blocked_reasons
                if item is FinancialPitReasonCode.WITHDRAWAL_STATE_UNRESOLVED
            ),
            blocked_reasons[0],
        )
        return _unresolved_selection(key, candidates, reason=reason)

    active = tuple(
        item
        for item in candidates
        if item.fact.rcept_no in receipt_states and receipt_states[item.fact.rcept_no].active
    )
    if len(active) == 1:
        if active[0].eligibility is PITEligibility.ELIGIBLE:
            return FinancialPITSelection(
                semantic_observation_key=key,
                selected=active[0],
                candidates=candidates,
                eligibility=PITEligibility.ELIGIBLE,
            )
        return _unresolved_selection(
            key,
            candidates,
            reason=active[0].reason_code or FinancialPitReasonCode.DERIVED_INPUT_NOT_PIT_ELIGIBLE,
        )
    if len(active) > 1:
        return _unresolved_selection(key, candidates)

    if any(
        item.fact.rcept_no in receipt_states and receipt_states[item.fact.rcept_no].superseded
        for item in candidates
    ):
        return _unresolved_selection(key, candidates)

    eligible = tuple(item for item in candidates if item.eligibility is PITEligibility.ELIGIBLE)
    if not eligible:
        if any(
            item.reason_code is FinancialPitReasonCode.WITHDRAWAL_STATE_UNRESOLVED
            for item in candidates
        ):
            reason = FinancialPitReasonCode.WITHDRAWAL_STATE_UNRESOLVED
        elif any(
            item.reason_code
            in {
                FinancialPitReasonCode.UNVERIFIED_TRADING_SESSION,
                FinancialPitReasonCode.UNVERIFIED_SESSION_OPEN_TIME,
            }
            for item in candidates
        ):
            reason = next(
                item.reason_code
                for item in candidates
                if item.reason_code
                in {
                    FinancialPitReasonCode.UNVERIFIED_TRADING_SESSION,
                    FinancialPitReasonCode.UNVERIFIED_SESSION_OPEN_TIME,
                }
            )
        elif any(
            item.reason_code is FinancialPitReasonCode.NOT_AVAILABLE_AT_CUTOFF
            for item in candidates
        ):
            reason = FinancialPitReasonCode.NOT_AVAILABLE_AT_CUTOFF
        else:
            reason = FinancialPitReasonCode.DERIVED_INPUT_NOT_PIT_ELIGIBLE
        return FinancialPITSelection(
            semantic_observation_key=key,
            selected=None,
            candidates=candidates,
            eligibility=PITEligibility.INELIGIBLE,
            reason_code=reason,
        )
    if len(eligible) == 1:
        # An eligible candidate without receipt-level active authority must not bypass
        # another cutoff-relevant version or an unresolved family graph.
        relevant_receipts = {
            receipt_id
            for receipt_id, state in receipt_states.items()
            if state.cutoff_relevant
            and state.receipt.filing_family
            == receipt_states[eligible[0].fact.rcept_no].receipt.filing_family
        }
        if relevant_receipts == {eligible[0].fact.rcept_no}:
            return FinancialPITSelection(
                semantic_observation_key=key,
                selected=eligible[0],
                candidates=candidates,
                eligibility=PITEligibility.ELIGIBLE,
            )
    return _unresolved_selection(key, candidates)


def _unresolved_selection(
    key: str,
    candidates: tuple[FinancialPITCandidate, ...],
    *,
    reason: FinancialPitReasonCode = FinancialPitReasonCode.CORRECTION_CHAIN_UNRESOLVED,
) -> FinancialPITSelection:
    return FinancialPITSelection(
        semantic_observation_key=key,
        selected=None,
        candidates=candidates,
        eligibility=PITEligibility.INELIGIBLE,
        reason_code=reason,
    )


def _normalize_query(
    *,
    engine: Engine,
    store: TemporaryLocalArtifactStore,
    query: FinancialCaptureQuery,
    connection: Connection | None = None,
) -> FinancialNormalizationResult:
    try:
        return normalize_opendart_financial_capture(
            engine=engine,
            store=store,
            discovery_capture_id=query.discovery_capture_id,
            discovery_corp_code=query.discovery_corp_code,
            discovery_bgn_de=query.discovery_bgn_de,
            discovery_end_de=query.discovery_end_de,
            discovery_pblntf_detail_ty=query.discovery_pblntf_detail_ty,
            discovery_evaluation_token=query.discovery_evaluation_token,
            rcept_no=query.rcept_no,
            reprt_code=query.reprt_code,
            content_capture_id=query.content_capture_id,
            content_evaluation_token=query.content_evaluation_token,
            connection=connection,
        )
    except ValidationRightsDeniedError as exc:
        raise FinancialPitError(FinancialPitReasonCode.RIGHTS_NOT_ELIGIBLE) from exc


def _load_selections(
    *,
    engine: Engine,
    store: TemporaryLocalArtifactStore,
    captures: tuple[FinancialCaptureQuery, ...],
    cutoff: datetime,
    version_evidence: tuple[SyntheticFinancialVersionEvidence, ...],
    withdrawal_evidence: tuple[SyntheticFinancialWithdrawalEvidence, ...],
    manifest: KrxSessionManifest,
    connection: Connection | None = None,
) -> tuple[FinancialPITSelection, ...]:
    _require_aware(cutoff)
    _verify_pinned_manifest(manifest)
    states = {item.rcept_no: item.state for item in withdrawal_evidence}
    if len(states) != len(withdrawal_evidence):
        raise ValueError("synthetic withdrawal evidence must be unique by receipt")
    normalizations_by_receipt: dict[str, FinancialNormalizationResult] = {}
    for query in captures:
        normalized = _normalize_query(
            engine=engine, store=store, query=query, connection=connection
        )
        if (
            normalized.rcept_no != query.rcept_no
            or normalized.corp_code != query.discovery_corp_code
            or normalized.reprt_code != query.reprt_code
        ):
            raise FinancialPitError(FinancialPitReasonCode.CORRECTION_CHAIN_UNRESOLVED)
        if normalized.rcept_no in normalizations_by_receipt:
            raise FinancialPitError(FinancialPitReasonCode.CORRECTION_CHAIN_UNRESOLVED)
        if any(
            fact.rcept_no != normalized.rcept_no
            or fact.corp_code != normalized.corp_code
            or fact.reprt_code != normalized.reprt_code
            or fact.report_type is not normalized.report_type
            or fact.market is not normalized.market
            for fact in normalized.facts
        ):
            raise FinancialPitError(FinancialPitReasonCode.CORRECTION_CHAIN_UNRESOLVED)
        normalizations_by_receipt[normalized.rcept_no] = normalized

    known_receipts = set(normalizations_by_receipt)
    if any(evidence.rcept_no not in known_receipts for evidence in withdrawal_evidence):
        raise FinancialPitError(FinancialPitReasonCode.WITHDRAWAL_STATE_UNRESOLVED)
    withdrawal_resolutions = {
        receipt_id: (
            WithdrawalResolution.CLEAR
            if state is SyntheticWithdrawalState.CLEAR
            else WithdrawalResolution.UNRESOLVED
        )
        for receipt_id, state in states.items()
    }
    receipt_states = _resolve_receipt_versions(
        tuple(normalizations_by_receipt.values()),
        cutoff=cutoff,
        version_evidence=version_evidence,
        withdrawal_states=withdrawal_resolutions,
        manifest=manifest,
    )

    candidates_by_key: dict[str, list[FinancialPITCandidate]] = defaultdict(list)
    for normalized in normalizations_by_receipt.values():
        withdrawal = receipt_states[normalized.rcept_no].receipt.withdrawal_resolution
        for fact in normalized.facts:
            candidate = _build_candidate(
                normalized,
                fact,
                cutoff=cutoff,
                withdrawal=withdrawal,
                manifest=manifest,
            )
            candidates_by_key[_semantic_observation_key(fact)].append(candidate)
    selections = [
        _select_semantic_group(
            tuple(sorted(group, key=lambda item: item.fact.rcept_no)),
            receipt_states=receipt_states,
        )
        for _, group in sorted(candidates_by_key.items())
    ]
    return tuple(selections)


def select_financial_facts_as_of(
    *,
    engine: Engine,
    store: TemporaryLocalArtifactStore,
    captures: tuple[FinancialCaptureQuery, ...],
    cutoff: datetime,
    version_evidence: tuple[SyntheticFinancialVersionEvidence, ...] = (),
    withdrawal_evidence: tuple[SyntheticFinancialWithdrawalEvidence, ...] = (),
    connection: Connection | None = None,
) -> tuple[FinancialPITSelection, ...]:
    """Rebuild P2-08A authority and select direct facts as-of a timezone-aware cutoff."""

    return _load_selections(
        engine=engine,
        store=store,
        captures=captures,
        cutoff=cutoff,
        version_evidence=version_evidence,
        withdrawal_evidence=withdrawal_evidence,
        manifest=_krx_session.SYNTHETIC_KRX_SESSION_MANIFEST,
        connection=connection,
    )


def _same_context_except_period(left: DirectFinancialFact, right: DirectFinancialFact) -> bool:
    return (
        left.corp_code == right.corp_code
        and left.canonical_concept is right.canonical_concept
        and left.fs_scope == right.fs_scope
        and left.currency == right.currency == "KRW"
        and left.canonical_unit_identity == right.canonical_unit_identity
        and left.context.entity_identifier == right.context.entity_identifier
        and left.context.entity_scheme == right.context.entity_scheme
        and left.context.explicit_dimensions == right.context.explicit_dimensions
        and left.context.period_kind is XbrlPeriodKind.DURATION
        and right.context.period_kind is XbrlPeriodKind.DURATION
    )


def _fact_identity(candidate: FinancialPITCandidate) -> str:
    fact = candidate.fact
    return canonical_sha256(
        {
            "semantic_key": _semantic_observation_key(fact),
            "value": fact.value,
            "financial_semantic_sha256": candidate.financial_semantic_sha256,
            "source_filing_date": candidate.source_filing_date,
            "available_at": candidate.available_at,
        }
    )


def _add_calendar_months(value: date, months: int) -> date:
    month_index = value.year * 12 + (value.month - 1) + months
    year, zero_month = divmod(month_index, 12)
    month = zero_month + 1
    return date(year, month, min(value.day, monthrange(year, month)[1]))


def _expected_period_end(fiscal_start: date, months: int) -> date:
    return _add_calendar_months(fiscal_start, months) - timedelta(days=1)


def _failed_reconstruction(
    period: ReconstructionPeriod,
    concept: CanonicalFinancialConcept,
    reason: FinancialPitReasonCode,
) -> FinancialReconstructionResult:
    return FinancialReconstructionResult(
        period=period,
        canonical_concept=concept,
        derived_fact=None,
        eligibility=PITEligibility.INELIGIBLE,
        reason_code=reason,
    )


def _reconstruct_from_selections(
    *,
    period: ReconstructionPeriod,
    concept: CanonicalFinancialConcept,
    selections: tuple[FinancialPITSelection, ...],
) -> FinancialReconstructionResult:
    if period is ReconstructionPeriod.Q4 or concept not in _SUPPORTED_RECONSTRUCTION_CONCEPTS:
        return _failed_reconstruction(
            period, concept, FinancialPitReasonCode.UNSUPPORTED_RECONSTRUCTION
        )
    selected = tuple(item.selected for item in selections if item.selected is not None)
    if any(
        item.reason_code is FinancialPitReasonCode.CORRECTION_CHAIN_UNRESOLVED
        for item in selections
    ):
        return _failed_reconstruction(
            period, concept, FinancialPitReasonCode.CORRECTION_CHAIN_UNRESOLVED
        )
    selected_concept = tuple(item for item in selected if item.fact.canonical_concept is concept)
    if period is ReconstructionPeriod.Q2:
        formula: Literal["H1_YTD - Q1_YTD", "Q3_YTD - H1_YTD"] = "H1_YTD - Q1_YTD"
        long_type = FinancialReportType.H1
        short_type = FinancialReportType.Q1
        comparator_report = FinancialReportType.H1
    else:
        formula = "Q3_YTD - H1_YTD"
        long_type = FinancialReportType.Q3
        short_type = FinancialReportType.H1
        comparator_report = FinancialReportType.Q3
    short_period_months = 3 if period is ReconstructionPeriod.Q2 else 6
    long_period_months = 6 if period is ReconstructionPeriod.Q2 else 9
    long_facts = tuple(
        item
        for item in selected_concept
        if item.fact.report_type is long_type
        and item.fact.context.period_kind is XbrlPeriodKind.DURATION
    )
    short_facts = tuple(
        item
        for item in selected_concept
        if item.fact.report_type is short_type
        and item.fact.context.period_kind is XbrlPeriodKind.DURATION
    )
    if not long_facts or not short_facts:
        return _failed_reconstruction(
            period, concept, FinancialPitReasonCode.DERIVED_INPUT_NOT_PIT_ELIGIBLE
        )
    compatible_pairs = tuple(
        (long, short)
        for long in long_facts
        for short in short_facts
        if _same_context_except_period(long.fact, short.fact)
        and long.fact.context.start_date == short.fact.context.start_date
        and long.fact.context.start_date is not None
        and short.fact.context.start_date is not None
        and long.fact.context.end_date is not None
        and short.fact.context.end_date is not None
        and short.fact.context.end_date < long.fact.context.end_date
        and short.fact.context.end_date
        == _expected_period_end(short.fact.context.start_date, short_period_months)
        and long.fact.context.end_date
        == _expected_period_end(long.fact.context.start_date, long_period_months)
    )
    if len(compatible_pairs) != 1:
        return _failed_reconstruction(
            period, concept, FinancialPitReasonCode.FISCAL_PERIOD_INCOMPATIBLE
        )
    long, short = compatible_pairs[0]
    long_context = long.fact.context
    short_context = short.fact.context
    assert long_context.end_date is not None
    assert short_context.end_date is not None
    comparator_candidates = tuple(
        item
        for item in selected_concept
        if item.fact.report_type is comparator_report
        and item.fact.rcept_no == long.fact.rcept_no
        and item.fact.context.period_kind is XbrlPeriodKind.DURATION
        and item.fact.context.end_date == long_context.end_date
        and item.fact.context.start_date == short_context.end_date + timedelta(days=1)
        and _same_context_except_period(item.fact, long.fact)
    )
    if len(comparator_candidates) != 1:
        return _failed_reconstruction(
            period, concept, FinancialPitReasonCode.RECONSTRUCTION_COMPARATOR_UNAVAILABLE
        )
    comparator = comparator_candidates[0]
    derived_value = long.fact.value - short.fact.value
    if derived_value != comparator.fact.value:
        return _failed_reconstruction(
            period, concept, FinancialPitReasonCode.RESTATEMENT_VERSION_MISMATCH
        )
    assert long.available_at is not None and short.available_at is not None
    assert comparator.available_at is not None
    available_at = max(long.available_at, short.available_at, comparator.available_at)
    lineage = FinancialDerivedFact(
        corp_code=long.fact.corp_code,
        canonical_concept=concept,
        value=derived_value,
        context=comparator.fact.context,
        formula=formula,
        input_fact_identities=(_fact_identity(long), _fact_identity(short)),
        input_receipt_content_lineage=(_fact_lineage(long), _fact_lineage(short)),
        direct_comparator_lineage=_fact_lineage(comparator),
        available_at=available_at,
        eligibility=PITEligibility.ELIGIBLE,
    )
    return FinancialReconstructionResult(
        period=period,
        canonical_concept=concept,
        derived_fact=lineage,
        eligibility=PITEligibility.ELIGIBLE,
    )


def reconstruct_financial_observations_as_of(
    *,
    engine: Engine,
    store: TemporaryLocalArtifactStore,
    captures: tuple[FinancialCaptureQuery, ...],
    cutoff: datetime,
    period: ReconstructionPeriod,
    concepts: tuple[CanonicalFinancialConcept, ...] = (
        CanonicalFinancialConcept.REVENUE,
        CanonicalFinancialConcept.OPERATING_INCOME_LOSS,
        CanonicalFinancialConcept.PROFIT_LOSS,
    ),
    version_evidence: tuple[SyntheticFinancialVersionEvidence, ...] = (),
    withdrawal_evidence: tuple[SyntheticFinancialWithdrawalEvidence, ...] = (),
    connection: Connection | None = None,
) -> tuple[FinancialReconstructionResult, ...]:
    """Rebuild authoritative captures, select inputs, and attempt bounded Q2/Q3 parity."""

    selections = _load_selections(
        engine=engine,
        store=store,
        captures=captures,
        cutoff=cutoff,
        version_evidence=version_evidence,
        withdrawal_evidence=withdrawal_evidence,
        manifest=_krx_session.SYNTHETIC_KRX_SESSION_MANIFEST,
        connection=connection,
    )
    return tuple(
        _reconstruct_from_selections(period=period, concept=concept, selections=selections)
        for concept in concepts
    )


__all__ = [
    "P2_08_AVAILABILITY_RULE_VERSION",
    "P2_08_RECONSTRUCTION_RULE_VERSION",
    "P2_08_SESSION_MANIFEST_SHA256",
    "P2_08_SESSION_MANIFEST_VERSION",
    "FinancialCaptureQuery",
    "FinancialDerivedFact",
    "FinancialFactLineage",
    "FinancialPITCandidate",
    "FinancialPITSelection",
    "FinancialPitError",
    "FinancialPitReasonCode",
    "FinancialReconstructionResult",
    "PITEligibility",
    "ReconstructionPeriod",
    "SyntheticFinancialVersionEvidence",
    "SyntheticFinancialWithdrawalEvidence",
    "SyntheticWithdrawalState",
    "WithdrawalResolution",
    "reconstruct_financial_observations_as_of",
    "select_financial_facts_as_of",
]
