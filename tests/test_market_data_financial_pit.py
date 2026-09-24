"""P2-08B bounded financial PIT selection and Q2/Q3 reconstruction tests."""

from __future__ import annotations

import inspect
from datetime import UTC, date, datetime
from decimal import Decimal
from uuid import uuid4
from zoneinfo import ZoneInfo

import pytest

from core.market_data import financial_pit as pit
from core.market_data.canonical import canonical_sha256
from core.market_data.contracts import RightsDecisionCode
from core.market_data.krx_normalization import KrxMarket
from core.market_data.krx_session import (
    SYNTHETIC_KRX_SESSION_MANIFEST,
    KrxSessionEntry,
    KrxSessionManifest,
    KrxSessionStatus,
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
)
from core.market_data.validation import ValidationRightsDeniedError

SEOUL = ZoneInfo("Asia/Seoul")
RECEIPT_O = "20241112000001"
RECEIPT_C = "20241113000001"
RECEIPT_D = "20241113000002"


def _source_lineage(seed: str) -> FinancialSourceLineage:
    digest = canonical_sha256(seed)
    return FinancialSourceLineage(
        discovery_capture_id=uuid4(),
        discovery_run_id=uuid4(),
        discovery_request_sha256="1" * 64,
        discovery_validation_token=uuid4(),
        discovery_validation_rule_set_fingerprint="2" * 64,
        content_capture_id=uuid4(),
        content_run_id=uuid4(),
        content_request_sha256="3" * 64,
        content_sha256=digest,
        content_length=1,
        content_fetched_at=datetime(2024, 11, 12, 1, tzinfo=UTC),
        content_validation_token=uuid4(),
        content_validation_rule_set_fingerprint="4" * 64,
        xbrl_instance_member="instance/synthetic.xbrl",
        xbrl_instance_sha256="5" * 64,
    )


def _fact(
    *,
    lineage: FinancialSourceLineage,
    receipt: str,
    report_type: FinancialReportType,
    value: Decimal | str,
    concept: CanonicalFinancialConcept = CanonicalFinancialConcept.REVENUE,
    start: date = date(2024, 1, 1),
    end: date = date(2024, 12, 31),
    entity: str = "SYNTHETIC-ENTITY-1",
    dimensions: tuple = (),
    market: FinancialMarket = FinancialMarket.KOSPI,
    corp_code: str = "00001234",
    period_kind: XbrlPeriodKind = XbrlPeriodKind.DURATION,
    instant_date: date | None = None,
) -> DirectFinancialFact:
    decimal_value = value if isinstance(value, Decimal) else Decimal(value)
    context = FinancialContextSemantics(
        entity_identifier=entity,
        entity_scheme="https://example.invalid/entity",
        period_kind=period_kind,
        start_date=start if period_kind is XbrlPeriodKind.DURATION else None,
        end_date=end if period_kind is XbrlPeriodKind.DURATION else None,
        instant_date=(instant_date or end) if period_kind is XbrlPeriodKind.INSTANT else None,
        explicit_dimensions=dimensions,
    )
    return DirectFinancialFact(
        corp_code=corp_code,
        corp_cls="Y",
        market=market,
        rcept_no=receipt,
        content_capture_id=lineage.content_capture_id,
        reprt_code={
            FinancialReportType.Q1: "11013",
            FinancialReportType.H1: "11012",
            FinancialReportType.Q3: "11014",
            FinancialReportType.ANNUAL: "11011",
        }[report_type],
        report_type=report_type,
        canonical_concept=concept,
        source_expanded_qname="{urn:synthetic}Revenue",
        source_namespace_uri="urn:synthetic",
        source_local_name="Revenue",
        schema_refs=("entity00001234.xsd",),
        context_ref="duration-context",
        context_semantic_signature=canonical_sha256(context),
        context=context,
        unit_ref="uKRW",
        canonical_unit_identity="currency:KRW",
        raw_numeric_lexical=str(decimal_value),
        value=decimal_value,
        decimals="INF",
        source_occurrence_ordinal=1,
        source_lineage=lineage,
    )


def _normalization(
    *,
    receipt: str = RECEIPT_O,
    filing_date: date = date(2024, 11, 12),
    report_type: FinancialReportType = FinancialReportType.ANNUAL,
    facts: tuple[DirectFinancialFact, ...] | None = None,
    value: Decimal | str = "100",
    concept: CanonicalFinancialConcept = CanonicalFinancialConcept.REVENUE,
    start: date = date(2024, 1, 1),
    end: date = date(2024, 12, 31),
    market: FinancialMarket = FinancialMarket.KOSPI,
    corp_code: str = "00001234",
    reprt_code: str | None = None,
    period_kind: XbrlPeriodKind = XbrlPeriodKind.DURATION,
    instant_date: date | None = None,
) -> FinancialNormalizationResult:
    lineage = _source_lineage(receipt + filing_date.isoformat())
    direct_facts = (
        (
            _fact(
                lineage=lineage,
                receipt=receipt,
                report_type=report_type,
                value=value,
                concept=concept,
                start=start,
                end=end,
                market=market,
                corp_code=corp_code,
                period_kind=period_kind,
                instant_date=instant_date,
            ),
        )
        if facts is None
        else facts
    )
    if reprt_code is not None:
        direct_facts = tuple(
            fact.model_copy(update={"reprt_code": reprt_code}) for fact in direct_facts
        )
    return FinancialNormalizationResult(
        corp_code=corp_code,
        corp_cls="Y",
        market=market,
        rcept_no=receipt,
        source_filing_date=filing_date,
        content_capture_id=lineage.content_capture_id,
        reprt_code=(
            direct_facts[0].reprt_code
            if direct_facts
            else reprt_code
            or {
                FinancialReportType.Q1: "11013",
                FinancialReportType.H1: "11012",
                FinancialReportType.Q3: "11014",
                FinancialReportType.ANNUAL: "11011",
            }[report_type]
        ),
        report_type=report_type,
        source_lineage=lineage,
        facts=direct_facts,
    )


def _candidate(
    normalization: FinancialNormalizationResult,
    *,
    cutoff: datetime,
    clear: bool = True,
) -> pit.FinancialPITCandidate:
    return pit._build_candidate(
        normalization,
        normalization.facts[0],
        cutoff=cutoff,
        withdrawal=(
            pit.WithdrawalResolution.CLEAR if clear else pit.WithdrawalResolution.UNRESOLVED
        ),
        manifest=SYNTHETIC_KRX_SESSION_MANIFEST,
    )


def _all_candidates(
    normalizations: tuple[FinancialNormalizationResult, ...],
    cutoff: datetime,
    receipt_states: dict[str, pit._ReceiptCutoffState],
    manifest: KrxSessionManifest,
) -> tuple[pit.FinancialPITCandidate, ...]:
    candidates = []
    for normalization in normalizations:
        for fact in normalization.facts:
            candidates.append(
                pit._build_candidate(
                    normalization,
                    fact,
                    cutoff=cutoff,
                    withdrawal=receipt_states[normalization.rcept_no].receipt.withdrawal_resolution,
                    manifest=manifest,
                )
            )
    return tuple(candidates)


def _selections(
    normalizations: tuple[FinancialNormalizationResult, ...],
    cutoff: datetime,
    edges: tuple[pit.SyntheticFinancialVersionEvidence, ...] = (),
    withdrawal_states: dict[str, pit.SyntheticWithdrawalState] | None = None,
    manifest: KrxSessionManifest = SYNTHETIC_KRX_SESSION_MANIFEST,
) -> tuple[pit.FinancialPITSelection, ...]:
    requested_withdrawals = withdrawal_states or {
        normalization.rcept_no: pit.SyntheticWithdrawalState.CLEAR
        for normalization in normalizations
    }
    resolved_withdrawals = {
        receipt_id: (
            pit.WithdrawalResolution.CLEAR
            if state is pit.SyntheticWithdrawalState.CLEAR
            else pit.WithdrawalResolution.UNRESOLVED
        )
        for receipt_id, state in requested_withdrawals.items()
    }
    receipt_states = pit._resolve_receipt_versions(
        normalizations,
        cutoff=cutoff,
        version_evidence=edges,
        withdrawal_states=resolved_withdrawals,
        manifest=manifest,
    )
    grouped: dict[str, list[pit.FinancialPITCandidate]] = {}
    for candidate in _all_candidates(normalizations, cutoff, receipt_states, manifest):
        key = pit._semantic_observation_key(candidate.fact)
        grouped.setdefault(key, []).append(candidate)
    return tuple(
        pit._select_semantic_group(tuple(group), receipt_states=receipt_states)
        for _, group in sorted(grouped.items())
    )


def _edge(before: str, after: str) -> pit.SyntheticFinancialVersionEvidence:
    return pit.SyntheticFinancialVersionEvidence(
        predecessor_rcept_no=before,
        successor_rcept_no=after,
        relation_type="CORRECTION",
        evidence_kind="SYNTHETIC_FIXTURE",
    )


def _withdrawal(receipt: str) -> pit.SyntheticFinancialWithdrawalEvidence:
    return pit.SyntheticFinancialWithdrawalEvidence(
        rcept_no=receipt,
        state=pit.SyntheticWithdrawalState.CLEAR,
        evidence_kind="SYNTHETIC_FIXTURE",
    )


def _selection_for(
    selections: tuple[pit.FinancialPITSelection, ...],
    concept: CanonicalFinancialConcept,
) -> pit.FinancialPITSelection:
    return next(
        selection
        for selection in selections
        if selection.candidates[0].fact.canonical_concept is concept
    )


def _extended_session_manifest() -> KrxSessionManifest:
    extra_entries = tuple(
        KrxSessionEntry(
            venue="KRX",
            market=market,
            calendar_date=date(2024, 11, 15),
            timezone="Asia/Seoul",
            session_status=KrxSessionStatus.TRADING,
            date_verified=True,
            time_verified=True,
            regular_open_at=datetime(2024, 11, 15, 9, tzinfo=SEOUL),
            regular_close_at=datetime(2024, 11, 15, 15, 30, tzinfo=SEOUL),
            evidence_references=("synthetic-test:verified-session",),
            rule_version="internal-test-only",
            exception_kind=None,
        )
        for market in (KrxMarket.KOSPI, KrxMarket.KOSDAQ)
    )
    return KrxSessionManifest(
        manifest_version="internal-test-only",
        entries=(*SYNTHETIC_KRX_SESSION_MANIFEST.entries, *extra_entries),
    )


def test_pinned_session_manifest_matches_exact_version_and_sha256() -> None:
    assert SYNTHETIC_KRX_SESSION_MANIFEST.manifest_version == pit.P2_08_SESSION_MANIFEST_VERSION
    assert SYNTHETIC_KRX_SESSION_MANIFEST.content_sha256 == pit.P2_08_SESSION_MANIFEST_SHA256
    assert pit.P2_08_SESSION_MANIFEST_SHA256 == (
        "548e1fb2184b183c14d4a55ab21a5be9b6da237a5c751558191edd6209657e80"
    )


@pytest.mark.parametrize(
    ("filing_date", "expected"),
    [
        (date(2024, 11, 12), datetime(2024, 11, 13, 9, tzinfo=SEOUL)),
        (date(2024, 11, 13), datetime(2024, 11, 14, 10, tzinfo=SEOUL)),
        (date(2025, 1, 1), datetime(2025, 1, 2, 10, tzinfo=SEOUL)),
    ],
)
def test_available_at_uses_only_pinned_verified_sessions(
    filing_date: date, expected: datetime
) -> None:
    normalization = _normalization(filing_date=filing_date)
    available_at, reason = pit._resolve_available_at_with_manifest(
        normalization, SYNTHETIC_KRX_SESSION_MANIFEST
    )
    assert reason is None
    assert available_at == expected
    assert available_at.astimezone(UTC) == expected.astimezone(UTC)


def test_unverified_gap_fails_closed_without_calendar_inference() -> None:
    normalization = _normalization(filing_date=date(2024, 11, 14))
    available_at, reason = pit._resolve_available_at_with_manifest(
        normalization, SYNTHETIC_KRX_SESSION_MANIFEST
    )
    assert available_at is None
    assert reason is pit.FinancialPitReasonCode.UNVERIFIED_TRADING_SESSION


def test_authoritative_kosdaq_market_maps_directly_to_pinned_kosdaq_sessions() -> None:
    normalization = _normalization(filing_date=date(2024, 11, 12), market=FinancialMarket.KOSDAQ)
    available_at, reason = pit._resolve_available_at_with_manifest(
        normalization, SYNTHETIC_KRX_SESSION_MANIFEST
    )
    assert reason is None
    assert available_at == datetime(2024, 11, 13, 9, tzinfo=SEOUL)


def test_known_session_date_without_verified_open_fails_closed_in_internal_rule() -> None:
    entry = next(
        item
        for item in SYNTHETIC_KRX_SESSION_MANIFEST.entries
        if item.market is KrxMarket.KOSPI and item.calendar_date == date(2024, 11, 13)
    )
    unverified = KrxSessionEntry(
        venue=entry.venue,
        market=entry.market,
        calendar_date=entry.calendar_date,
        timezone=entry.timezone,
        session_status=KrxSessionStatus.TRADING,
        date_verified=True,
        time_verified=False,
        regular_open_at=None,
        regular_close_at=None,
        evidence_references=("synthetic-test:date-only",),
        rule_version=entry.rule_version,
        exception_kind=None,
    )
    test_manifest = KrxSessionManifest(
        manifest_version="internal-test-only",
        entries=(unverified,),
    )
    normalization = _normalization(filing_date=date(2024, 11, 12))
    available_at, reason = pit._resolve_available_at_with_manifest(normalization, test_manifest)
    assert available_at is None
    assert reason is pit.FinancialPitReasonCode.UNVERIFIED_SESSION_OPEN_TIME


def test_public_api_cannot_accept_arbitrary_manifest_or_normalization() -> None:
    signature = inspect.signature(pit.select_financial_facts_as_of)
    assert "manifest" not in signature.parameters
    assert "normalization" not in signature.parameters
    assert "facts" not in signature.parameters


def test_runtime_pin_mismatch_fails_closed_before_capture_replay(monkeypatch) -> None:
    monkeypatch.setattr(
        pit._krx_session,
        "SYNTHETIC_KRX_SESSION_MANIFEST",
        KrxSessionManifest(manifest_version="untrusted", entries=()),
    )
    with pytest.raises(pit.FinancialPitError) as exc_info:
        pit.select_financial_facts_as_of(
            engine=None,  # type: ignore[arg-type]
            store=None,  # type: ignore[arg-type]
            captures=(),
            cutoff=datetime(2024, 11, 13, 9, tzinfo=SEOUL),
        )
    assert exc_info.value.reason_code is pit.FinancialPitReasonCode.SESSION_MANIFEST_PIN_MISMATCH


def test_same_filing_day_is_ineligible_and_cutoff_must_be_aware() -> None:
    normalization = _normalization(filing_date=date(2024, 11, 12))
    candidate = _candidate(normalization, cutoff=datetime(2024, 11, 12, 23, 59, tzinfo=SEOUL))
    assert candidate.eligibility is pit.PITEligibility.INELIGIBLE
    assert candidate.reason_code is pit.FinancialPitReasonCode.NOT_AVAILABLE_AT_CUTOFF
    with pytest.raises(pit.FinancialPitError) as exc_info:
        pit._build_candidate(
            normalization,
            normalization.facts[0],
            cutoff=datetime(2024, 11, 13, 9),
            withdrawal=pit.WithdrawalResolution.CLEAR,
            manifest=SYNTHETIC_KRX_SESSION_MANIFEST,
        )
    assert exc_info.value.reason_code is pit.FinancialPitReasonCode.CUTOFF_TIMEZONE_REQUIRED


def test_cutoff_before_and_at_available_at() -> None:
    normalization = _normalization(filing_date=date(2024, 11, 12))
    before = _candidate(normalization, cutoff=datetime(2024, 11, 13, 8, 59, tzinfo=SEOUL))
    at = _candidate(normalization, cutoff=datetime(2024, 11, 13, 9, tzinfo=SEOUL))
    assert before.eligibility is pit.PITEligibility.INELIGIBLE
    assert before.reason_code is pit.FinancialPitReasonCode.NOT_AVAILABLE_AT_CUTOFF
    assert at.eligibility is pit.PITEligibility.ELIGIBLE
    assert at.available_at_utc == datetime(2024, 11, 13, 0, tzinfo=UTC)
    assert at.published_at_precision == "DATE"
    assert at.source_published_at is None


def test_missing_withdrawal_state_is_unresolved_and_only_explicit_clear_proceeds() -> None:
    normalization = _normalization()
    cutoff = datetime(2024, 11, 13, 9, tzinfo=SEOUL)
    missing = _candidate(normalization, cutoff=cutoff, clear=False)
    clear = _candidate(normalization, cutoff=cutoff, clear=True)
    assert missing.eligibility is pit.PITEligibility.INELIGIBLE
    assert missing.reason_code is pit.FinancialPitReasonCode.WITHDRAWAL_STATE_UNRESOLVED
    assert missing.withdrawal_resolution is pit.WithdrawalResolution.UNRESOLVED
    assert clear.eligibility is pit.PITEligibility.ELIGIBLE


def test_public_api_rebuilds_authoritative_normalization_from_capture_query(monkeypatch) -> None:
    normalized = _normalization()
    seen: list[tuple[object, ...]] = []

    def replay(**kwargs) -> FinancialNormalizationResult:
        seen.append(tuple(kwargs))
        return normalized

    monkeypatch.setattr(pit, "normalize_opendart_financial_capture", replay)
    query = pit.FinancialCaptureQuery(
        discovery_capture_id=uuid4(),
        discovery_corp_code="00001234",
        discovery_bgn_de=date(2024, 11, 1),
        discovery_end_de=date(2024, 11, 30),
        discovery_pblntf_detail_ty="A001",
        discovery_evaluation_token=uuid4(),
        rcept_no=RECEIPT_O,
        reprt_code="11011",
        content_capture_id=uuid4(),
        content_evaluation_token=uuid4(),
    )
    result = pit.select_financial_facts_as_of(
        engine=None,  # type: ignore[arg-type]
        store=None,  # type: ignore[arg-type]
        captures=(query,),
        cutoff=datetime(2024, 11, 13, 9, tzinfo=SEOUL),
        withdrawal_evidence=(_withdrawal(RECEIPT_O),),
    )
    assert len(seen) == 1
    assert "payload" not in seen[0]
    assert result[0].selected is not None
    assert result[0].selected.fact.value == Decimal("100")
    unresolved = pit.select_financial_facts_as_of(
        engine=None,  # type: ignore[arg-type]
        store=None,  # type: ignore[arg-type]
        captures=(query,),
        cutoff=datetime(2024, 11, 13, 9, tzinfo=SEOUL),
    )
    assert unresolved[0].selected is None
    assert unresolved[0].reason_code is pit.FinancialPitReasonCode.WITHDRAWAL_STATE_UNRESOLVED


def test_current_rights_denial_maps_to_symbolic_pit_reason(monkeypatch) -> None:
    def deny(**_kwargs) -> FinancialNormalizationResult:
        raise ValidationRightsDeniedError(RightsDecisionCode.EXPIRED)

    monkeypatch.setattr(pit, "normalize_opendart_financial_capture", deny)
    query = pit.FinancialCaptureQuery(
        discovery_capture_id=uuid4(),
        discovery_corp_code="00001234",
        discovery_bgn_de=date(2024, 11, 1),
        discovery_end_de=date(2024, 11, 30),
        discovery_pblntf_detail_ty="A001",
        discovery_evaluation_token=uuid4(),
        rcept_no=RECEIPT_O,
        reprt_code="11011",
        content_capture_id=uuid4(),
        content_evaluation_token=uuid4(),
    )
    with pytest.raises(pit.FinancialPitError) as exc_info:
        pit.select_financial_facts_as_of(
            engine=None,  # type: ignore[arg-type]
            store=None,  # type: ignore[arg-type]
            captures=(query,),
            cutoff=datetime(2024, 11, 13, 9, tzinfo=SEOUL),
        )
    assert exc_info.value.reason_code is pit.FinancialPitReasonCode.RIGHTS_NOT_ELIGIBLE
    assert str(exc_info.value) == "RIGHTS_NOT_ELIGIBLE"


def test_correction_selection_requires_explicit_complete_linear_synthetic_relation() -> None:
    original = _normalization(receipt=RECEIPT_O, filing_date=date(2024, 11, 12), value="100")
    correction = _normalization(receipt=RECEIPT_C, filing_date=date(2024, 11, 13), value="101")
    t1 = _selections(
        (original, correction),
        datetime(2024, 11, 13, 9, 0, 1, tzinfo=SEOUL),
        (_edge(RECEIPT_O, RECEIPT_C),),
    )
    t2 = _selections(
        (original, correction),
        datetime(2024, 11, 14, 9, 59, 59, tzinfo=SEOUL),
        (_edge(RECEIPT_O, RECEIPT_C),),
    )
    t3 = _selections(
        (original, correction),
        datetime(2024, 11, 14, 10, tzinfo=SEOUL),
        (_edge(RECEIPT_O, RECEIPT_C),),
    )
    assert t1[0].selected is not None and t1[0].selected.fact.rcept_no == RECEIPT_O
    assert t2[0].selected is not None and t2[0].selected.fact.rcept_no == RECEIPT_O
    assert t3[0].selected is not None and t3[0].selected.fact.rcept_no == RECEIPT_C


def test_independent_annual_reporting_periods_resolve_without_correction_edge() -> None:
    fy2023 = _normalization(
        receipt=RECEIPT_O,
        filing_date=date(2024, 11, 12),
        start=date(2023, 1, 1),
        end=date(2023, 12, 31),
    )
    fy2024 = _normalization(
        receipt=RECEIPT_C,
        filing_date=date(2024, 11, 13),
        start=date(2024, 1, 1),
        end=date(2024, 12, 31),
    )

    selections = _selections((fy2023, fy2024), datetime(2024, 11, 14, 10, tzinfo=SEOUL))

    assert len(selections) == 2
    assert {
        selection.selected.fact.rcept_no
        for selection in selections
        if selection.selected is not None
    } == {RECEIPT_O, RECEIPT_C}
    assert all(selection.reason_code is None for selection in selections)


def test_correction_edge_across_reporting_periods_fails_closed() -> None:
    fy2023 = _normalization(
        receipt=RECEIPT_O,
        filing_date=date(2024, 11, 12),
        start=date(2023, 1, 1),
        end=date(2023, 12, 31),
    )
    fy2024 = _normalization(
        receipt=RECEIPT_C,
        filing_date=date(2024, 11, 13),
        start=date(2024, 1, 1),
        end=date(2024, 12, 31),
    )

    selections = _selections(
        (fy2023, fy2024),
        datetime(2024, 11, 14, 10, tzinfo=SEOUL),
        (_edge(RECEIPT_O, RECEIPT_C),),
    )

    assert all(selection.selected is None for selection in selections)
    assert all(
        selection.reason_code is pit.FinancialPitReasonCode.CORRECTION_CHAIN_UNRESOLVED
        for selection in selections
    )


def test_non_december_period_end_is_part_of_family_identity() -> None:
    fy2024 = _normalization(
        receipt=RECEIPT_O,
        filing_date=date(2024, 11, 12),
        start=date(2023, 4, 1),
        end=date(2024, 3, 31),
    )
    fy2025 = _normalization(
        receipt=RECEIPT_C,
        filing_date=date(2024, 11, 13),
        start=date(2024, 4, 1),
        end=date(2025, 3, 31),
    )
    cutoff = datetime(2024, 11, 14, 10, tzinfo=SEOUL)

    independent = _selections((fy2024, fy2025), cutoff)
    assert len(independent) == 2
    assert all(selection.selected is not None for selection in independent)

    same_period_correction = _normalization(
        receipt=RECEIPT_C,
        filing_date=date(2024, 11, 13),
        start=date(2023, 4, 1),
        end=date(2024, 3, 31),
        value="101",
    )
    corrected = _selections(
        (fy2024, same_period_correction),
        cutoff,
        (_edge(RECEIPT_O, RECEIPT_C),),
    )
    assert len(corrected) == 1
    assert corrected[0].selected is not None
    assert corrected[0].selected.fact.rcept_no == RECEIPT_C


def test_reporting_period_end_uses_instant_date_for_instant_facts() -> None:
    normalization = _normalization(
        period_kind=XbrlPeriodKind.INSTANT,
        instant_date=date(2025, 3, 31),
    )

    assert pit._reporting_period_end(normalization) == date(2025, 3, 31)


def test_inconsistent_direct_fact_period_ends_fail_closed() -> None:
    lineage = _source_lineage("inconsistent-period-ends")
    normalization = _normalization(
        facts=(
            _fact(
                lineage=lineage,
                receipt=RECEIPT_O,
                report_type=FinancialReportType.ANNUAL,
                value="100",
                end=date(2023, 12, 31),
            ),
            _fact(
                lineage=lineage,
                receipt=RECEIPT_O,
                report_type=FinancialReportType.ANNUAL,
                value="500",
                concept=CanonicalFinancialConcept.ASSETS,
                end=date(2024, 12, 31),
            ),
        )
    )

    with pytest.raises(pit.FinancialPitError) as exc_info:
        _selections((normalization,), datetime(2024, 11, 14, 10, tzinfo=SEOUL))

    assert exc_info.value.reason_code is pit.FinancialPitReasonCode.FISCAL_PERIOD_INCOMPATIBLE


def test_zero_direct_fact_receipt_cannot_be_a_correction_endpoint() -> None:
    original = _normalization(receipt=RECEIPT_O, filing_date=date(2024, 11, 12))
    empty = _normalization(
        receipt=RECEIPT_C,
        filing_date=date(2024, 11, 13),
        facts=(),
    )

    with pytest.raises(pit.FinancialPitError) as exc_info:
        _selections(
            (original, empty),
            datetime(2024, 11, 14, 10, tzinfo=SEOUL),
            (_edge(RECEIPT_O, RECEIPT_C),),
        )

    assert exc_info.value.reason_code is pit.FinancialPitReasonCode.CORRECTION_CHAIN_UNRESOLVED


def test_cutoff_relevant_unresolved_successor_withdrawal_blocks_predecessor_fallback() -> None:
    original = _normalization(receipt=RECEIPT_O, filing_date=date(2024, 11, 12))
    correction = _normalization(receipt=RECEIPT_C, filing_date=date(2024, 11, 13))
    selections = _selections(
        (original, correction),
        datetime(2024, 11, 14, 10, tzinfo=SEOUL),
        (_edge(RECEIPT_O, RECEIPT_C),),
        withdrawal_states={
            RECEIPT_O: pit.SyntheticWithdrawalState.CLEAR,
            RECEIPT_C: pit.SyntheticWithdrawalState.UNRESOLVED,
        },
    )
    assert selections[0].selected is None
    assert selections[0].reason_code is pit.FinancialPitReasonCode.WITHDRAWAL_STATE_UNRESOLVED


def test_cutoff_relevant_unknown_successor_session_blocks_predecessor_fallback() -> None:
    original = _normalization(receipt=RECEIPT_O, filing_date=date(2024, 11, 12))
    correction = _normalization(receipt=RECEIPT_C, filing_date=date(2024, 11, 14))
    selections = _selections(
        (original, correction),
        datetime(2024, 11, 15, 9, tzinfo=SEOUL),
        (_edge(RECEIPT_O, RECEIPT_C),),
    )
    assert selections[0].selected is None
    assert selections[0].reason_code is pit.FinancialPitReasonCode.UNVERIFIED_TRADING_SESSION


def test_cutoff_relevant_successor_without_verified_open_blocks_predecessor_fallback() -> None:
    verified_date = next(
        entry
        for entry in SYNTHETIC_KRX_SESSION_MANIFEST.entries
        if entry.market is KrxMarket.KOSPI and entry.calendar_date == date(2024, 11, 13)
    )
    unverified_open = KrxSessionEntry(
        venue="KRX",
        market=KrxMarket.KOSPI,
        calendar_date=date(2024, 11, 14),
        timezone="Asia/Seoul",
        session_status=KrxSessionStatus.TRADING,
        date_verified=True,
        time_verified=False,
        regular_open_at=None,
        regular_close_at=None,
        evidence_references=("synthetic-test:date-only",),
        rule_version="internal-test-only",
        exception_kind=None,
    )
    manifest = KrxSessionManifest(
        manifest_version="internal-test-only",
        entries=(verified_date, unverified_open),
    )
    original = _normalization(receipt=RECEIPT_O, filing_date=date(2024, 11, 12))
    correction = _normalization(receipt=RECEIPT_C, filing_date=date(2024, 11, 13))
    selections = _selections(
        (original, correction),
        datetime(2024, 11, 15, 9, tzinfo=SEOUL),
        (_edge(RECEIPT_O, RECEIPT_C),),
        manifest=manifest,
    )
    assert selections[0].selected is None
    assert selections[0].reason_code is pit.FinancialPitReasonCode.UNVERIFIED_SESSION_OPEN_TIME


def test_one_eligible_receipt_cannot_bypass_unlinked_unsafe_family_receipt() -> None:
    original = _normalization(receipt=RECEIPT_O, filing_date=date(2024, 11, 12))
    correction = _normalization(receipt=RECEIPT_C, filing_date=date(2024, 11, 13))
    selections = _selections(
        (original, correction),
        datetime(2024, 11, 14, 10, tzinfo=SEOUL),
        withdrawal_states={
            RECEIPT_O: pit.SyntheticWithdrawalState.UNRESOLVED,
            RECEIPT_C: pit.SyntheticWithdrawalState.CLEAR,
        },
    )
    assert selections[0].selected is None
    assert selections[0].reason_code is pit.FinancialPitReasonCode.CORRECTION_CHAIN_UNRESOLVED


def test_predecessor_only_fact_is_eligible_before_successor_then_fails_closed() -> None:
    original_lineage = _source_lineage("multi-fact-original")
    original = _normalization(
        receipt=RECEIPT_O,
        filing_date=date(2024, 11, 12),
        facts=(
            _fact(
                lineage=original_lineage,
                receipt=RECEIPT_O,
                report_type=FinancialReportType.ANNUAL,
                value="100",
            ),
            _fact(
                lineage=original_lineage,
                receipt=RECEIPT_O,
                report_type=FinancialReportType.ANNUAL,
                value="500",
                concept=CanonicalFinancialConcept.ASSETS,
            ),
        ),
    )
    correction_lineage = _source_lineage("assets-only-correction")
    correction = _normalization(
        receipt=RECEIPT_C,
        filing_date=date(2024, 11, 13),
        facts=(
            _fact(
                lineage=correction_lineage,
                receipt=RECEIPT_C,
                report_type=FinancialReportType.ANNUAL,
                value="510",
                concept=CanonicalFinancialConcept.ASSETS,
            ),
        ),
    )
    edges = (_edge(RECEIPT_O, RECEIPT_C),)
    before = _selections(
        (original, correction), datetime(2024, 11, 14, 9, 59, 59, tzinfo=SEOUL), edges
    )
    after = _selections((original, correction), datetime(2024, 11, 14, 10, tzinfo=SEOUL), edges)
    before_revenue = _selection_for(before, CanonicalFinancialConcept.REVENUE)
    after_revenue = _selection_for(after, CanonicalFinancialConcept.REVENUE)
    assert before_revenue.selected is not None
    assert before_revenue.selected.fact.rcept_no == RECEIPT_O
    assert after_revenue.selected is None
    assert after_revenue.reason_code is pit.FinancialPitReasonCode.CORRECTION_CHAIN_UNRESOLVED


def test_successor_added_fact_is_unavailable_before_activation_then_eligible() -> None:
    original_lineage = _source_lineage("assets-original")
    original = _normalization(
        receipt=RECEIPT_O,
        filing_date=date(2024, 11, 12),
        facts=(
            _fact(
                lineage=original_lineage,
                receipt=RECEIPT_O,
                report_type=FinancialReportType.ANNUAL,
                value="500",
                concept=CanonicalFinancialConcept.ASSETS,
            ),
        ),
    )
    correction_lineage = _source_lineage("assets-revenue-correction")
    correction = _normalization(
        receipt=RECEIPT_C,
        filing_date=date(2024, 11, 13),
        facts=(
            _fact(
                lineage=correction_lineage,
                receipt=RECEIPT_C,
                report_type=FinancialReportType.ANNUAL,
                value="510",
                concept=CanonicalFinancialConcept.ASSETS,
            ),
            _fact(
                lineage=correction_lineage,
                receipt=RECEIPT_C,
                report_type=FinancialReportType.ANNUAL,
                value="120",
            ),
        ),
    )
    edges = (_edge(RECEIPT_O, RECEIPT_C),)
    before = _selection_for(
        _selections((original, correction), datetime(2024, 11, 14, 9, 59, 59, tzinfo=SEOUL), edges),
        CanonicalFinancialConcept.REVENUE,
    )
    after = _selection_for(
        _selections((original, correction), datetime(2024, 11, 14, 10, tzinfo=SEOUL), edges),
        CanonicalFinancialConcept.REVENUE,
    )
    assert before.selected is None
    assert before.reason_code is pit.FinancialPitReasonCode.NOT_AVAILABLE_AT_CUTOFF
    assert after.selected is not None and after.selected.fact.rcept_no == RECEIPT_C


@pytest.mark.parametrize(
    "successor_changes",
    [
        {"corp_code": "00004321"},
        {"reprt_code": "99999"},
        {"report_type": FinancialReportType.Q1},
        {"market": FinancialMarket.KOSDAQ},
    ],
    ids=["different-company", "different-report-code", "different-report-type", "different-market"],
)
def test_correction_edge_across_filing_family_is_rejected(successor_changes) -> None:
    original = _normalization(receipt=RECEIPT_O, filing_date=date(2024, 11, 12))
    correction = _normalization(
        receipt=RECEIPT_C,
        filing_date=date(2024, 11, 13),
        **successor_changes,
    )
    selections = _selections(
        (original, correction),
        datetime(2024, 11, 14, 10, tzinfo=SEOUL),
        (_edge(RECEIPT_O, RECEIPT_C),),
    )
    assert selections[0].selected is None
    assert selections[0].reason_code is pit.FinancialPitReasonCode.CORRECTION_CHAIN_UNRESOLVED


def test_three_receipt_chain_advances_only_when_each_successor_is_available() -> None:
    third_receipt = "20241114000001"
    original = _normalization(receipt=RECEIPT_O, filing_date=date(2024, 11, 12), value="100")
    correction_1 = _normalization(receipt=RECEIPT_C, filing_date=date(2024, 11, 13), value="101")
    correction_2 = _normalization(
        receipt=third_receipt, filing_date=date(2024, 11, 14), value="102"
    )
    edges = (_edge(RECEIPT_O, RECEIPT_C), _edge(RECEIPT_C, third_receipt))
    manifest = _extended_session_manifest()

    def selected_receipt(cutoff: datetime) -> str | None:
        result = _selections(
            (original, correction_1, correction_2), cutoff, edges, manifest=manifest
        )[0]
        return result.selected.fact.rcept_no if result.selected is not None else None

    assert selected_receipt(datetime(2024, 11, 13, 9, 0, 1, tzinfo=SEOUL)) == RECEIPT_O
    assert selected_receipt(datetime(2024, 11, 14, 9, 59, 59, tzinfo=SEOUL)) == RECEIPT_O
    assert selected_receipt(datetime(2024, 11, 14, 10, tzinfo=SEOUL)) == RECEIPT_C
    assert selected_receipt(datetime(2024, 11, 15, 8, 59, 59, tzinfo=SEOUL)) == RECEIPT_C
    assert selected_receipt(datetime(2024, 11, 15, 9, tzinfo=SEOUL)) == third_receipt


def test_no_latest_by_date_unresolved_chain_cycle_and_branch_fail_closed() -> None:
    original = _normalization(receipt=RECEIPT_O)
    corrected = _normalization(receipt=RECEIPT_C, filing_date=date(2024, 11, 13))
    third = _normalization(receipt=RECEIPT_D, filing_date=date(2024, 11, 13))
    cutoff = datetime(2024, 11, 14, 10, tzinfo=SEOUL)
    no_edge = _selections((original, corrected), cutoff)[0]
    cycle = _selections(
        (original, corrected), cutoff, (_edge(RECEIPT_O, RECEIPT_C), _edge(RECEIPT_C, RECEIPT_O))
    )[0]
    branch = _selections(
        (original, corrected, third),
        cutoff,
        (_edge(RECEIPT_O, RECEIPT_C), _edge(RECEIPT_O, RECEIPT_D)),
    )[0]
    assert no_edge.reason_code is pit.FinancialPitReasonCode.CORRECTION_CHAIN_UNRESOLVED
    assert cycle.reason_code is pit.FinancialPitReasonCode.CORRECTION_CHAIN_UNRESOLVED
    assert branch.reason_code is pit.FinancialPitReasonCode.CORRECTION_CHAIN_UNRESOLVED


def test_same_semantic_correction_is_not_a_financial_restatement() -> None:
    original = _normalization(receipt=RECEIPT_O, value="100")
    correction = _normalization(receipt=RECEIPT_C, filing_date=date(2024, 11, 13), value="100")
    assert original.financial_semantic_sha256 == correction.financial_semantic_sha256
    assert (
        original.source_bound_normalization_sha256 != correction.source_bound_normalization_sha256
    )
    result = _selections(
        (original, correction),
        datetime(2024, 11, 14, 10, tzinfo=SEOUL),
        (_edge(RECEIPT_O, RECEIPT_C),),
    )[0]
    assert result.selected is not None and result.selected.fact.rcept_no == RECEIPT_C
    assert result.reason_code is None


def _q2_q3_fixture(*, q1_value: str = "100", include_comparator: bool = True):
    q1_lineage = _source_lineage("q1")
    q1_fact = _fact(
        lineage=q1_lineage,
        receipt=RECEIPT_O,
        report_type=FinancialReportType.Q1,
        value=q1_value,
        start=date(2024, 1, 1),
        end=date(2024, 3, 31),
    )
    q1 = _normalization(
        receipt=RECEIPT_O,
        report_type=FinancialReportType.Q1,
        facts=(q1_fact,),
        start=date(2024, 1, 1),
        end=date(2024, 3, 31),
    )
    h1_lineage = _source_lineage("h1")
    h1_ytd = _fact(
        lineage=h1_lineage,
        receipt=RECEIPT_C,
        report_type=FinancialReportType.H1,
        value="260",
        start=date(2024, 1, 1),
        end=date(2024, 6, 30),
    )
    h1_comparator = _fact(
        lineage=h1_lineage,
        receipt=RECEIPT_C,
        report_type=FinancialReportType.H1,
        value="160",
        start=date(2024, 4, 1),
        end=date(2024, 6, 30),
    )
    h1_facts = (h1_ytd, h1_comparator) if include_comparator else (h1_ytd,)
    h1 = _normalization(
        receipt=RECEIPT_C,
        filing_date=date(2024, 11, 12),
        report_type=FinancialReportType.H1,
        facts=h1_facts,
        start=date(2024, 1, 1),
        end=date(2024, 6, 30),
    )
    q3_lineage = _source_lineage("q3")
    q3_ytd = _fact(
        lineage=q3_lineage,
        receipt=RECEIPT_D,
        report_type=FinancialReportType.Q3,
        value="430",
        start=date(2024, 1, 1),
        end=date(2024, 9, 30),
    )
    q3_comparator = _fact(
        lineage=q3_lineage,
        receipt=RECEIPT_D,
        report_type=FinancialReportType.Q3,
        value="170",
        start=date(2024, 7, 1),
        end=date(2024, 9, 30),
    )
    q3 = _normalization(
        receipt=RECEIPT_D,
        filing_date=date(2024, 11, 12),
        report_type=FinancialReportType.Q3,
        facts=(q3_ytd, q3_comparator),
        start=date(2024, 1, 1),
        end=date(2024, 9, 30),
    )
    return q1, h1, q3


def test_q2_reconstruction_uses_decimal_ytd_difference_and_direct_parity() -> None:
    q1, h1, _ = _q2_q3_fixture(q1_value="100.125")
    h1_facts = tuple(
        fact.model_copy(
            update={
                "value": Decimal("260.375"),
                "raw_numeric_lexical": "260.375",
            }
        )
        if fact.context.start_date == date(2024, 1, 1)
        else fact.model_copy(update={"value": Decimal("160.250"), "raw_numeric_lexical": "160.250"})
        for fact in h1.facts
    )
    h1 = h1.model_copy(update={"facts": h1_facts})
    q1_fact = q1.facts[0].model_copy(
        update={"source_lineage": q1.source_lineage, "value": Decimal("100.125")}
    )
    q1 = q1.model_copy(update={"facts": (q1_fact,)})
    q2_selections = _selections((q1, h1), datetime(2024, 11, 13, 9, tzinfo=SEOUL))
    result = pit._reconstruct_from_selections(
        period=pit.ReconstructionPeriod.Q2,
        concept=CanonicalFinancialConcept.REVENUE,
        selections=q2_selections,
    )
    assert result.eligibility is pit.PITEligibility.ELIGIBLE
    assert result.derived_fact is not None
    assert result.derived_fact.value == Decimal("160.250")
    assert result.derived_fact.formula == "H1_YTD - Q1_YTD"
    assert result.derived_fact.reconstruction_rule_version == "p2-08-reconstruction-v1"


def test_mixed_vintage_q2_rejected_then_explicit_q1_correction_restores_parity() -> None:
    q1, h1, _ = _q2_q3_fixture(q1_value="90")
    corrected = _normalization(
        receipt=RECEIPT_D,
        filing_date=date(2024, 11, 13),
        report_type=FinancialReportType.Q1,
        value="100",
        start=date(2024, 1, 1),
        end=date(2024, 3, 31),
    )
    evidence = (_edge(RECEIPT_O, RECEIPT_D),)
    before = _selections((q1, h1, corrected), datetime(2024, 11, 14, 9, 59, tzinfo=SEOUL), evidence)
    after = _selections((q1, h1, corrected), datetime(2024, 11, 14, 10, tzinfo=SEOUL), evidence)
    rejected = pit._reconstruct_from_selections(
        period=pit.ReconstructionPeriod.Q2,
        concept=CanonicalFinancialConcept.REVENUE,
        selections=before,
    )
    accepted = pit._reconstruct_from_selections(
        period=pit.ReconstructionPeriod.Q2,
        concept=CanonicalFinancialConcept.REVENUE,
        selections=after,
    )
    assert rejected.reason_code is pit.FinancialPitReasonCode.RESTATEMENT_VERSION_MISMATCH
    assert accepted.eligibility is pit.PITEligibility.ELIGIBLE
    assert accepted.derived_fact is not None and accepted.derived_fact.value == Decimal("160")
    # The failed derived result does not mutate the independently selected direct facts.
    assert all(item.selected is not None for item in before)


def test_q3_reconstruction_exact_parity_and_missing_or_ambiguous_comparator_fail_closed() -> None:
    _, h1, q3 = _q2_q3_fixture()
    selections = _selections((h1, q3), datetime(2024, 11, 13, 9, tzinfo=SEOUL))
    result = pit._reconstruct_from_selections(
        period=pit.ReconstructionPeriod.Q3,
        concept=CanonicalFinancialConcept.REVENUE,
        selections=selections,
    )
    assert result.eligibility is pit.PITEligibility.ELIGIBLE
    assert result.derived_fact is not None
    assert result.derived_fact.value == Decimal("170")
    assert result.derived_fact.formula == "Q3_YTD - H1_YTD"

    _, h1_no_comparator, _ = _q2_q3_fixture(include_comparator=False)
    q1, _, _ = _q2_q3_fixture()
    missing = pit._reconstruct_from_selections(
        period=pit.ReconstructionPeriod.Q2,
        concept=CanonicalFinancialConcept.REVENUE,
        selections=_selections((q1, h1_no_comparator), datetime(2024, 11, 13, 9, tzinfo=SEOUL)),
    )
    assert missing.reason_code is pit.FinancialPitReasonCode.RECONSTRUCTION_COMPARATOR_UNAVAILABLE

    _, h1_with_comparator, _ = _q2_q3_fixture()
    q2_selections = _selections((q1, h1_with_comparator), datetime(2024, 11, 13, 9, tzinfo=SEOUL))
    selected_comparator = next(
        item
        for item in q2_selections
        if item.selected is not None and item.selected.fact.context.start_date == date(2024, 4, 1)
    )
    ambiguous = pit._reconstruct_from_selections(
        period=pit.ReconstructionPeriod.Q2,
        concept=CanonicalFinancialConcept.REVENUE,
        selections=(*q2_selections, selected_comparator),
    )
    assert ambiguous.reason_code is pit.FinancialPitReasonCode.RECONSTRUCTION_COMPARATOR_UNAVAILABLE


@pytest.mark.parametrize(
    ("period", "short_type", "long_type", "short_start", "short_end", "long_end", "quarter_start"),
    [
        (
            pit.ReconstructionPeriod.Q2,
            FinancialReportType.Q1,
            FinancialReportType.H1,
            date(2024, 4, 1),
            date(2024, 6, 30),
            date(2024, 9, 30),
            date(2024, 7, 1),
        ),
        (
            pit.ReconstructionPeriod.Q3,
            FinancialReportType.H1,
            FinancialReportType.Q3,
            date(2024, 4, 1),
            date(2024, 9, 30),
            date(2024, 12, 31),
            date(2024, 10, 1),
        ),
    ],
)
def test_non_december_fiscal_periods_use_actual_context_dates(
    period: pit.ReconstructionPeriod,
    short_type: FinancialReportType,
    long_type: FinancialReportType,
    short_start: date,
    short_end: date,
    long_end: date,
    quarter_start: date,
) -> None:
    short_receipt = RECEIPT_O
    long_receipt = RECEIPT_C
    short_lineage = _source_lineage("non-december-short")
    long_lineage = _source_lineage("non-december-long")
    short = _normalization(
        receipt=short_receipt,
        report_type=short_type,
        facts=(
            _fact(
                lineage=short_lineage,
                receipt=short_receipt,
                report_type=short_type,
                value="100",
                start=short_start,
                end=short_end,
            ),
        ),
        start=short_start,
        end=short_end,
    )
    long_ytd = _fact(
        lineage=long_lineage,
        receipt=long_receipt,
        report_type=long_type,
        value="260",
        start=short_start,
        end=long_end,
    )
    comparator = _fact(
        lineage=long_lineage,
        receipt=long_receipt,
        report_type=long_type,
        value="160",
        start=quarter_start,
        end=long_end,
    )
    long = _normalization(
        receipt=long_receipt,
        report_type=long_type,
        facts=(long_ytd, comparator),
        start=short_start,
        end=long_end,
    )
    result = pit._reconstruct_from_selections(
        period=period,
        concept=CanonicalFinancialConcept.REVENUE,
        selections=_selections((short, long), datetime(2024, 11, 13, 9, tzinfo=SEOUL)),
    )
    assert result.eligibility is pit.PITEligibility.ELIGIBLE
    assert result.derived_fact is not None and result.derived_fact.value == Decimal("160")


def test_fiscal_year_start_change_fails_closed() -> None:
    q1, h1, _ = _q2_q3_fixture()
    q1_fact = q1.facts[0].model_copy(
        update={"context": q1.facts[0].context.model_copy(update={"start_date": date(2023, 10, 1)})}
    )
    changed_q1 = q1.model_copy(update={"facts": (q1_fact,)})
    result = pit._reconstruct_from_selections(
        period=pit.ReconstructionPeriod.Q2,
        concept=CanonicalFinancialConcept.REVENUE,
        selections=_selections((changed_q1, h1), datetime(2024, 11, 13, 9, tzinfo=SEOUL)),
    )
    assert result.reason_code is pit.FinancialPitReasonCode.FISCAL_PERIOD_INCOMPATIBLE


@pytest.mark.parametrize("h1_end", [date(2024, 6, 29), date(2024, 7, 1)])
def test_shortened_or_extended_h1_period_fails_closed(h1_end: date) -> None:
    q1, h1, _ = _q2_q3_fixture()
    facts = tuple(
        fact.model_copy(update={"context": fact.context.model_copy(update={"end_date": h1_end})})
        for fact in h1.facts
    )
    changed_h1 = h1.model_copy(update={"facts": facts})
    result = pit._reconstruct_from_selections(
        period=pit.ReconstructionPeriod.Q2,
        concept=CanonicalFinancialConcept.REVENUE,
        selections=_selections((q1, changed_h1), datetime(2024, 11, 13, 9, tzinfo=SEOUL)),
    )
    assert result.reason_code is pit.FinancialPitReasonCode.FISCAL_PERIOD_INCOMPATIBLE


def test_q4_cash_flow_fiscal_change_and_reason_values_fail_closed() -> None:
    selections: tuple[pit.FinancialPITSelection, ...] = ()
    q4 = pit._reconstruct_from_selections(
        period=pit.ReconstructionPeriod.Q4,
        concept=CanonicalFinancialConcept.REVENUE,
        selections=selections,
    )
    cash_flow = pit._reconstruct_from_selections(
        period=pit.ReconstructionPeriod.Q2,
        concept=CanonicalFinancialConcept.OPERATING_CASH_FLOW,
        selections=selections,
    )
    assert q4.reason_code is pit.FinancialPitReasonCode.UNSUPPORTED_RECONSTRUCTION
    assert cash_flow.reason_code is pit.FinancialPitReasonCode.UNSUPPORTED_RECONSTRUCTION
    assert pit.P2_08_RECONSTRUCTION_RULE_VERSION == "p2-08-reconstruction-v1"
    assert all(
        source_value not in str(q4.reason_code)
        for source_value in ("100", "2024", "00001234", "Revenue")
    )
