"""P2-09A typed replay, manifest, canonical decode, and semantic hash contracts."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta, timezone
from decimal import Decimal, localcontext
from typing import get_args
from uuid import UUID, uuid4

import pytest
from pydantic import ValidationError

from core.market_data.canonical import (
    canonical_json_bytes,
    canonical_sha256,
    decode_canonical_json_bytes,
    decode_p2_09_manifest,
    manifest_sha256,
)
from core.market_data.contracts import (
    ArtifactCaptureRef,
    DatasetGrade,
    DatasetManifest,
    DatasetVersionRef,
    IngestionRunIdentity,
    PublicationState,
    RawArtifactIdentity,
    SourcePolicyRef,
    SourceResource,
)
from core.market_data.dataset_publication import (
    P2_09_MANIFEST_SCHEMA_VERSION,
    P2_09_MATERIALIZATION_DECIMAL_IDENTITY_VERSION,
    P2_09_MATERIALIZATION_VERSION,
    P2_09_REPLAY_RECIPE_VERSION,
    DatasetKnownGapCode,
    DatasetMaterialization,
    DatasetPublicationManifest,
    DatasetReplayRecipe,
    DatasetRestrictionCode,
    FinancialPitReplayInput,
    KrxDailyReplayInput,
    KrxMasterReplayInput,
    dataset_materialization_sha256,
)
from core.market_data.financial_pit import (
    P2_08_AVAILABILITY_RULE_VERSION,
    P2_08_RECONSTRUCTION_RULE_VERSION,
    P2_08_SESSION_MANIFEST_SHA256,
    P2_08_SESSION_MANIFEST_VERSION,
    FinancialCaptureQuery,
    FinancialDerivedFact,
    FinancialFactLineage,
    FinancialPITCandidate,
    FinancialPitReasonCode,
    FinancialPITSelection,
    FinancialReconstructionResult,
    PITEligibility,
    ReconstructionPeriod,
    SyntheticFinancialVersionEvidence,
    SyntheticFinancialWithdrawalEvidence,
    SyntheticWithdrawalState,
    WithdrawalResolution,
)
from core.market_data.krx_normalization import (
    KrxDailyNormalizationResult,
    KrxDailyObservation,
    KrxMarket,
    KrxMasterNormalizationResult,
    KrxMasterObservation,
    KrxNormalizationLineage,
    KrxTradability,
    KrxTradeActivity,
)
from core.market_data.opendart_financial import (
    CanonicalFinancialConcept,
    DirectFinancialFact,
    FinancialContextSemantics,
    FinancialMarket,
    FinancialReportType,
    FinancialSourceLineage,
    XbrlExplicitDimension,
    XbrlPeriodKind,
)

NOW = datetime(2026, 9, 24, 3, 0, 0, 123456, tzinfo=UTC)
SHA_A = "a" * 64
SHA_B = "b" * 64
GIT_SHA = "c" * 40
VALIDATION_TOKEN = UUID("00000000-0000-0000-0000-000000000123")


def _capture(*, capture_id: UUID | None = None) -> ArtifactCaptureRef:
    run = IngestionRunIdentity(
        run_id=uuid4(),
        policy=SourcePolicyRef(source_key="krx", policy_version="p2-05-v1"),
        started_at=NOW - timedelta(minutes=1),
        request_set_sha256=SHA_A,
    )
    return ArtifactCaptureRef(
        capture_id=capture_id or uuid4(),
        run=run,
        resource=SourceResource(source_key="krx", resource_key="kospi_daily_trading"),
        request_sha256=SHA_A,
        artifact=RawArtifactIdentity(content_sha256=SHA_B, content_length=12),
        fetched_at=NOW,
        source_revision=None,
        artifact_format="json",
    )


def _recipe() -> DatasetReplayRecipe:
    return DatasetReplayRecipe(
        krx_daily_inputs=(
            KrxDailyReplayInput(
                capture_id=UUID("00000000-0000-0000-0000-000000000001"),
                resource_key="kospi_daily_trading",
                business_date=date(2025, 1, 2),
                validation_evaluation_token=VALIDATION_TOKEN,
            ),
        )
    )


def _manifest(**overrides: object) -> DatasetPublicationManifest:
    values: dict[str, object] = {
        "dataset": DatasetVersionRef(dataset_id="krx.daily", dataset_version="v1"),
        "created_at": NOW,
        "git_sha": GIT_SHA,
        "dependency_lock_sha256": SHA_A,
        "replay_recipe": _recipe(),
        "authoritative_captures": (_capture(),),
        "validation_finding_ids": (uuid4(),),
        "materialization_sha256": SHA_B,
        "coverage_start": date(2025, 1, 2),
        "coverage_end": date(2025, 1, 2),
        "markets": (KrxMarket.KOSPI,),
        "restrictions": tuple(DatasetRestrictionCode),
        "known_gaps": tuple(DatasetKnownGapCode),
        "observation_count": 1,
        "excluded_observation_count": 0,
        "quarantine_count": 0,
        "research_grade": DatasetGrade.NOT_BACKTEST_GRADE,
        "publication_state": PublicationState.PUBLISHED,
    }
    values.update(overrides)
    return DatasetPublicationManifest.model_validate(values)


def _daily_observation(short_code: str, *, close: int = 100) -> KrxDailyObservation:
    return KrxDailyObservation(
        session_date=date(2025, 1, 2),
        short_code=short_code,
        source_name=f"Synthetic {short_code}",
        provider_market_label="KOSPI",
        provider_sector_label="Synthetic sector",
        close=close,
        previous_day_difference=1,
        fluctuation_rate=Decimal("1.01"),
        open=99,
        high=max(101, close),
        low=min(98, close),
        volume=1000,
        trading_value=100000,
        market_cap=1000000,
        listed_shares=10000,
        trade_activity=KrxTradeActivity.TRADED,
        status_annotation=None,
        tradability=KrxTradability.UNKNOWN,
    )


def _daily_result(
    observations: tuple[KrxDailyObservation, ...], *, capture_id: UUID | None = None
) -> KrxDailyNormalizationResult:
    lineage = KrxNormalizationLineage(
        capture_id=capture_id or uuid4(),
        content_sha256=SHA_A,
        content_length=42,
        resource="kospi_daily_trading",
        requested_business_date=date(2025, 1, 2),
        normalization_version="p2-06-v1",
        validation_evaluation_token=uuid4(),
        validation_rule_set_fingerprint=SHA_B,
    )
    return KrxDailyNormalizationResult(
        market=KrxMarket.KOSPI, lineage=lineage, observations=observations
    )


def _master_result() -> KrxMasterNormalizationResult:
    observation = KrxMasterObservation(
        standard_code="KR7000000001",
        short_code="000001",
        source_name="Synthetic issuer",
        source_abbreviation="SYN",
        source_english_name="Synthetic Issuer Inc.",
        listing_date=date(2000, 1, 1),
        provider_market_label="KOSPI",
        source_security_group_label="COMMON",
        source_sector_label="Synthetic sector",
        source_security_type_label="EQUITY",
        par_value_source_text="5000",
        listed_shares=10000,
    )
    lineage = KrxNormalizationLineage(
        capture_id=uuid4(),
        content_sha256=SHA_B,
        content_length=24,
        resource="kospi_security_master",
        requested_business_date=date(2025, 1, 2),
        normalization_version="p2-06-v1",
        validation_evaluation_token=uuid4(),
        validation_rule_set_fingerprint=SHA_A,
    )
    return KrxMasterNormalizationResult(
        market=KrxMarket.KOSPI, lineage=lineage, observations=(observation,)
    )


def _source_lineage(*, fetched_at: datetime = NOW) -> FinancialSourceLineage:
    return FinancialSourceLineage(
        discovery_capture_id=uuid4(),
        discovery_run_id=uuid4(),
        discovery_request_sha256=SHA_A,
        discovery_validation_token=uuid4(),
        discovery_validation_rule_set_fingerprint=SHA_B,
        content_capture_id=uuid4(),
        content_run_id=uuid4(),
        content_request_sha256=SHA_B,
        content_sha256=canonical_sha256(fetched_at.isoformat()),
        content_length=8,
        content_fetched_at=fetched_at,
        content_validation_token=uuid4(),
        content_validation_rule_set_fingerprint=SHA_A,
        xbrl_instance_member="synthetic-instance.xbrl",
        xbrl_instance_sha256=SHA_B,
    )


def _financial_context(
    dimensions: tuple[XbrlExplicitDimension, ...] = (),
) -> FinancialContextSemantics:
    return FinancialContextSemantics(
        entity_identifier="00001234",
        entity_scheme="https://example.invalid/entity",
        period_kind=XbrlPeriodKind.DURATION,
        start_date=date(2024, 1, 1),
        end_date=date(2024, 9, 30),
        instant_date=None,
        explicit_dimensions=dimensions,
    )


def _financial_selection(
    *,
    value: Decimal = Decimal("100"),
    available_at: datetime = datetime(2024, 11, 13, 0, tzinfo=UTC),
    fetched_at: datetime = NOW,
    dimensions: tuple[XbrlExplicitDimension, ...] = (),
) -> FinancialPITSelection:
    lineage = _source_lineage(fetched_at=fetched_at)
    context = _financial_context(dimensions)
    fact = DirectFinancialFact(
        corp_code="00001234",
        corp_cls="Y",
        market=FinancialMarket.KOSPI,
        rcept_no="20241112000001",
        content_capture_id=lineage.content_capture_id,
        reprt_code="11014",
        report_type=FinancialReportType.Q3,
        fs_scope="CFS",
        canonical_concept=CanonicalFinancialConcept.REVENUE,
        source_expanded_qname="{urn:synthetic}Revenue",
        source_namespace_uri="urn:synthetic",
        source_local_name="Revenue",
        schema_refs=("synthetic.xsd",),
        context_ref="duration-1",
        context_semantic_signature=canonical_sha256(context),
        context=context,
        unit_ref="uKRW",
        canonical_unit_identity="currency:KRW",
        currency="KRW",
        raw_numeric_lexical=str(value),
        value=value,
        decimals="INF",
        source_occurrence_ordinal=1,
        source_lineage=lineage,
    )
    cutoff = datetime(2024, 12, 1, tzinfo=UTC)
    candidate = FinancialPITCandidate(
        fact=fact,
        source_filing_date=date(2024, 11, 12),
        source_bound_normalization_sha256=SHA_A,
        financial_semantic_sha256=SHA_B,
        available_at=available_at,
        withdrawal_resolution=WithdrawalResolution.CLEAR,
        eligibility=PITEligibility.ELIGIBLE,
        cutoff=cutoff,
    )
    return FinancialPITSelection(
        semantic_observation_key="synthetic-observation-key",
        selected=candidate,
        candidates=(candidate,),
        eligibility=PITEligibility.ELIGIBLE,
    )


def _derived_result(*, value: Decimal = Decimal("100")) -> FinancialReconstructionResult:
    source = _source_lineage()
    context = _financial_context()

    def fact_lineage(receipt: str) -> FinancialFactLineage:
        return FinancialFactLineage(
            rcept_no=receipt,
            source_content_sha256=SHA_A,
            source_bound_normalization_sha256=SHA_B,
            financial_semantic_sha256=SHA_A,
            source_lineage=source,
        )

    derived = FinancialDerivedFact(
        corp_code="00001234",
        canonical_concept=CanonicalFinancialConcept.REVENUE,
        fs_scope="CFS",
        currency="KRW",
        value=value,
        context=context,
        formula="H1_YTD - Q1_YTD",
        input_fact_identities=("input-a", "input-b"),
        input_receipt_content_lineage=(
            fact_lineage("20241112000001"),
            fact_lineage("20241113000001"),
        ),
        direct_comparator_lineage=fact_lineage("20241114000001"),
        available_at=datetime(2024, 11, 13, tzinfo=UTC),
        eligibility=PITEligibility.ELIGIBLE,
    )
    return FinancialReconstructionResult(
        period=ReconstructionPeriod.Q2,
        canonical_concept=CanonicalFinancialConcept.REVENUE,
        derived_fact=derived,
        eligibility=PITEligibility.ELIGIBLE,
    )


def _query() -> FinancialCaptureQuery:
    return FinancialCaptureQuery(
        discovery_capture_id=UUID("00000000-0000-0000-0000-000000000101"),
        discovery_corp_code="00001234",
        discovery_bgn_de=date(2024, 1, 1),
        discovery_end_de=date(2024, 12, 31),
        discovery_pblntf_detail_ty="A001",
        discovery_evaluation_token=UUID("00000000-0000-0000-0000-000000000102"),
        rcept_no="20241112000001",
        reprt_code="11014",
        content_capture_id=UUID("00000000-0000-0000-0000-000000000103"),
        content_evaluation_token=UUID("00000000-0000-0000-0000-000000000104"),
    )


def test_legacy_manifest_schema_and_mutable_dataset_aliases_remain_unchanged() -> None:
    assert get_args(DatasetManifest.model_fields["manifest_schema_version"].annotation) == (
        "p2-01-v1",
    )
    for alias in ("latest", "current", "head", "default"):
        with pytest.raises(ValidationError):
            DatasetVersionRef(dataset_id="krx.daily", dataset_version=alias)


def test_p2_09_rejects_duplicate_replay_capture_and_finding_references() -> None:
    daily = KrxDailyReplayInput(
        capture_id=UUID("00000000-0000-0000-0000-000000000201"),
        resource_key="kospi_daily_trading",
        business_date=date(2025, 1, 2),
        validation_evaluation_token=VALIDATION_TOKEN,
    )
    with pytest.raises(ValidationError, match="daily replay inputs must be unique"):
        DatasetReplayRecipe(krx_daily_inputs=(daily, daily))

    other_day = daily.model_copy(update={"business_date": date(2025, 1, 3)})
    with pytest.raises(ValidationError, match="capture references must be unique"):
        DatasetReplayRecipe(krx_daily_inputs=(daily, other_day))

    with pytest.raises(ValidationError, match="validation finding references must be unique"):
        _manifest(validation_finding_ids=(UUID(int=1), UUID(int=1)))

    same_capture = _capture(capture_id=UUID(int=9))
    with pytest.raises(ValidationError, match="authoritative capture references must be unique"):
        _manifest(authoritative_captures=(same_capture, same_capture))


def test_p2_09_rejects_duplicate_logical_observations() -> None:
    result = _daily_result((_daily_observation("000001"),), capture_id=UUID(int=11))
    with pytest.raises(ValidationError, match="duplicate logical daily KRX observations"):
        DatasetMaterialization(krx_daily=(result, result))


def test_p2_09_fixed_versions_and_recipe_requires_typed_supported_entries() -> None:
    assert P2_09_MANIFEST_SCHEMA_VERSION == "p2-09-v1"
    assert P2_09_REPLAY_RECIPE_VERSION == "p2-09-replay-v1"
    assert P2_09_MATERIALIZATION_VERSION == "p2-09-materialization-v1"
    assert P2_09_MATERIALIZATION_DECIMAL_IDENTITY_VERSION == "p2-09-decimal-identity-v1"
    with pytest.raises(ValidationError):
        DatasetReplayRecipe()
    with pytest.raises(ValidationError):
        DatasetReplayRecipe(recipe_version="p2-09-replay-v2", krx_daily_inputs=())


def test_krx_replay_preserves_exact_validation_token_and_pins_normalization() -> None:
    replay_input = KrxDailyReplayInput(
        capture_id=uuid4(),
        resource_key="kospi_daily_trading",
        business_date=date(2025, 1, 2),
        validation_evaluation_token=VALIDATION_TOKEN,
    )
    assert replay_input.validation_evaluation_token == VALIDATION_TOKEN
    assert replay_input.normalization_version == "p2-06-v1"
    with pytest.raises(ValidationError):
        KrxMasterReplayInput(
            capture_id=uuid4(),
            resource_key="kospi_security_master",
            business_date=date(2025, 1, 2),
            validation_evaluation_token=VALIDATION_TOKEN,
            normalization_version="p2-06-v2",
        )
    with pytest.raises(ValidationError):
        KrxDailyReplayInput(
            capture_id=uuid4(),
            resource_key="kospi_daily_trading",
            business_date=date(2025, 1, 2),
        )


def test_financial_replay_preserves_public_query_and_synthetic_fixture_evidence() -> None:
    query = _query()
    version_evidence = SyntheticFinancialVersionEvidence(
        predecessor_rcept_no="20241112000001",
        successor_rcept_no="20241113000001",
        relation_type="CORRECTION",
        evidence_kind="SYNTHETIC_FIXTURE",
    )
    withdrawal_evidence = SyntheticFinancialWithdrawalEvidence(
        rcept_no="20241113000001",
        state=SyntheticWithdrawalState.CLEAR,
        evidence_kind="SYNTHETIC_FIXTURE",
    )
    replay_input = FinancialPitReplayInput(
        captures=(query,),
        cutoff=NOW,
        version_evidence=(version_evidence,),
        withdrawal_evidence=(withdrawal_evidence,),
        reconstruction_periods=("Q3", "Q2"),
        reconstruction_concepts=(
            CanonicalFinancialConcept.PROFIT_LOSS,
            CanonicalFinancialConcept.REVENUE,
        ),
    )
    assert replay_input.captures == (query,)
    assert replay_input.captures[0].discovery_evaluation_token == query.discovery_evaluation_token
    assert replay_input.captures[0].content_evaluation_token == query.content_evaluation_token
    assert replay_input.version_evidence[0].evidence_kind == "SYNTHETIC_FIXTURE"
    assert replay_input.withdrawal_evidence[0].evidence_kind == "SYNTHETIC_FIXTURE"
    assert replay_input.reconstruction_periods == ("Q2", "Q3")
    assert replay_input.reconstruction_concepts == (
        CanonicalFinancialConcept.PROFIT_LOSS,
        CanonicalFinancialConcept.REVENUE,
    )
    assert replay_input.financial_normalization_version == "p2-08-v1"
    assert replay_input.financial_mapping_version == "p2-08-mapping-v1"
    assert replay_input.availability_rule_version == P2_08_AVAILABILITY_RULE_VERSION
    assert replay_input.reconstruction_rule_version == P2_08_RECONSTRUCTION_RULE_VERSION
    assert replay_input.session_manifest_version == P2_08_SESSION_MANIFEST_VERSION
    assert replay_input.session_manifest_sha256 == P2_08_SESSION_MANIFEST_SHA256
    with pytest.raises(ValidationError):
        SyntheticFinancialWithdrawalEvidence(
            rcept_no="20241113000001",
            state=SyntheticWithdrawalState.CLEAR,
            evidence_kind="PROVIDER",
        )
    with pytest.raises(ValidationError):
        FinancialPitReplayInput(
            captures=(query,),
            cutoff=NOW,
            availability_rule_version="latest",
        )
    with pytest.raises(ValidationError):
        FinancialPitReplayInput(
            captures=(query,),
            cutoff=NOW,
            reconstruction_periods=("Q4",),  # type: ignore[arg-type]
        )


def test_manifest_is_published_not_backtest_grade_and_requires_limitations() -> None:
    manifest = _manifest()
    assert manifest.manifest_schema_version == "p2-09-v1"
    assert manifest.research_grade is DatasetGrade.NOT_BACKTEST_GRADE
    assert manifest.publication_state is PublicationState.PUBLISHED
    missing_restriction = tuple(
        item
        for item in DatasetRestrictionCode
        if item is not DatasetRestrictionCode.NO_REAL_PROVIDER_TRANSPORT
    )
    with pytest.raises(ValidationError):
        _manifest(restrictions=missing_restriction)
    missing_gap = tuple(
        item
        for item in DatasetKnownGapCode
        if item is not DatasetKnownGapCode.WITHDRAWAL_CHAIN_UNRESOLVED
    )
    with pytest.raises(ValidationError):
        _manifest(known_gaps=missing_gap)
    with pytest.raises(ValidationError):
        _manifest(research_grade=DatasetGrade.BOUNDED_RESEARCH)
    with pytest.raises(ValidationError):
        _manifest(publication_state=PublicationState.DRAFT)
    for alias in ("latest", "current", "head", "default"):
        with pytest.raises(ValidationError):
            _manifest(dataset=DatasetVersionRef(dataset_id="krx.daily", dataset_version=alias))


def test_strict_canonical_decoder_round_trips_supported_scalar_and_container_values() -> None:
    identifier = UUID("12345678-1234-5678-1234-567812345678")
    timestamp = datetime(2025, 1, 2, 9, 30, 1, 456789, tzinfo=timezone(timedelta(hours=9)))
    semantic_value = {
        "id": identifier,
        "timestamp": timestamp,
        "date": date(2025, 1, 2),
        "amount": Decimal("-100.2300"),
        "items": [None, True, 1, "text", {"nested": False}],
    }
    decoded = decode_canonical_json_bytes(canonical_json_bytes(semantic_value))
    assert decoded == {
        "id": identifier,
        "timestamp": datetime(2025, 1, 2, 0, 30, 1, 456789, tzinfo=UTC),
        "date": date(2025, 1, 2),
        "amount": Decimal("-100.23"),
        "items": [None, True, 1, "text", {"nested": False}],
    }


@pytest.mark.parametrize(
    "payload",
    (
        b'{"duplicate":1,"duplicate":2}',
        b'{"float":1.25}',
        b'{"value":{"$uuid":"not-a-uuid"}}',
        b'{"value":{"$datetime":"2025-01-02T00:00:00Z"}}',
        b'{"value":{"$date":"2025-02-30"}}',
        b'{"value":{"$decimal":"NaN"}}',
        b'{"value":{"$decimal":"1e3"}}',
        b'{"value":{"$decimal":"1e999999999"}}',
        b'{"value":{"$unknown":"x"}}',
        b'{"value":{"$uuid":"12345678-1234-5678-1234-567812345678","extra":1}}',
        b'{"value":{"$uuid":[]}}',
        b"\xff",
    ),
)
def test_strict_canonical_decoder_rejects_malformed_inputs(payload: bytes) -> None:
    with pytest.raises((TypeError, ValueError)):
        decode_canonical_json_bytes(payload)


def test_p2_09_manifest_canonical_round_trip_is_exact_and_rejects_reformatted_bytes() -> None:
    manifest = _manifest()
    encoded = canonical_json_bytes(manifest)
    decoded = decode_p2_09_manifest(encoded)
    assert decoded == manifest
    assert canonical_json_bytes(decoded) == encoded
    with pytest.raises(ValueError, match="exact canonical"):
        decode_p2_09_manifest(b" " + encoded)


def test_manifest_hash_is_deterministic_and_created_at_is_manifest_identity() -> None:
    manifest = _manifest(authoritative_captures=(_capture(capture_id=UUID(int=1)),))
    same_identity = manifest.model_copy()
    later_identity = manifest.model_copy(update={"created_at": NOW + timedelta(seconds=1)})
    assert manifest_sha256(manifest) == manifest_sha256(same_identity)
    assert manifest_sha256(manifest) != manifest_sha256(later_identity)


def test_materialization_hash_sorts_semantic_items_and_excludes_provenance() -> None:
    first_daily = _daily_observation("000001", close=100)
    second_daily = _daily_observation("000002", close=200)
    left = DatasetMaterialization(
        krx_daily=(_daily_result((first_daily, second_daily), capture_id=UUID(int=1)),),
        financial_pit=(_financial_selection(fetched_at=NOW),),
    )
    right = DatasetMaterialization(
        krx_daily=(
            _daily_result(
                (second_daily, first_daily),
                capture_id=UUID(int=2),
            ),
        ),
        financial_pit=(_financial_selection(fetched_at=NOW + timedelta(days=2)),),
    )
    assert dataset_materialization_sha256(left) == dataset_materialization_sha256(right)


def test_materialization_hash_sorts_semantic_context_dimensions() -> None:
    first = XbrlExplicitDimension(
        dimension_namespace_uri="urn:synthetic",
        dimension_local_name="ProductAxis",
        member_namespace_uri="urn:synthetic",
        member_local_name="ProductA",
        location="segment",
    )
    second = XbrlExplicitDimension(
        dimension_namespace_uri="urn:synthetic",
        dimension_local_name="RegionAxis",
        member_namespace_uri="urn:synthetic",
        member_local_name="RegionA",
        location="scenario",
    )
    first_order = DatasetMaterialization(
        financial_pit=(_financial_selection(dimensions=(first, second)),)
    )
    reverse_order = DatasetMaterialization(
        financial_pit=(_financial_selection(dimensions=(second, first)),)
    )
    assert dataset_materialization_sha256(first_order) == dataset_materialization_sha256(
        reverse_order
    )


def test_materialization_hash_changes_for_market_value_and_financial_value() -> None:
    baseline = DatasetMaterialization(krx_daily=(_daily_result((_daily_observation("000001"),)),))
    changed_price = DatasetMaterialization(
        krx_daily=(_daily_result((_daily_observation("000001", close=101),)),)
    )
    financial = DatasetMaterialization(financial_pit=(_financial_selection(),))
    changed_financial = DatasetMaterialization(
        financial_pit=(_financial_selection(value=Decimal("101")),)
    )
    assert dataset_materialization_sha256(baseline) != dataset_materialization_sha256(changed_price)
    assert dataset_materialization_sha256(financial) != dataset_materialization_sha256(
        changed_financial
    )


def test_materialization_hash_distinguishes_high_precision_decimal_values() -> None:
    left = DatasetMaterialization(
        financial_pit=(_financial_selection(value=Decimal("12345678901234567890123456789")),)
    )
    right = DatasetMaterialization(
        financial_pit=(_financial_selection(value=Decimal("12345678901234567890123456788")),)
    )
    assert dataset_materialization_sha256(left) != dataset_materialization_sha256(right)


def test_materialization_decimal_identity_is_independent_of_decimal_context() -> None:
    materialization = DatasetMaterialization(
        financial_pit=(_financial_selection(value=Decimal("12345678901234567890123456789")),)
    )
    with localcontext() as context:
        context.prec = 6
        low_precision_hash = dataset_materialization_sha256(materialization)
    with localcontext() as context:
        context.prec = 80
        high_precision_hash = dataset_materialization_sha256(materialization)
    assert low_precision_hash == high_precision_hash


def test_materialization_decimal_scale_variants_have_the_same_identity() -> None:
    hashes = {
        dataset_materialization_sha256(
            DatasetMaterialization(financial_pit=(_financial_selection(value=value),))
        )
        for value in (Decimal("1"), Decimal("1.0"), Decimal("1.00"), Decimal("10e-1"))
    }
    assert len(hashes) == 1


def test_materialization_decimal_large_and_small_exponents_are_exact() -> None:
    large = DatasetMaterialization(
        financial_pit=(_financial_selection(value=Decimal("1E+1000000")),)
    )
    large_scale_variant = DatasetMaterialization(
        financial_pit=(_financial_selection(value=Decimal("10E+999999")),)
    )
    small = DatasetMaterialization(
        financial_pit=(_financial_selection(value=Decimal("1E-1000000")),)
    )
    nearby_small = DatasetMaterialization(
        financial_pit=(_financial_selection(value=Decimal("2E-1000000")),)
    )
    large_hash = dataset_materialization_sha256(large)
    small_hash = dataset_materialization_sha256(small)
    assert large_hash == dataset_materialization_sha256(large_scale_variant)
    assert large_hash != small_hash
    assert small_hash != dataset_materialization_sha256(nearby_small)


def test_materialization_decimal_negative_and_signed_zero_policy_is_deterministic() -> None:
    negative_hashes = {
        dataset_materialization_sha256(
            DatasetMaterialization(financial_pit=(_financial_selection(value=value),))
        )
        for value in (Decimal("-12.34"), Decimal("-12.3400"))
    }
    zero_hashes = {
        dataset_materialization_sha256(
            DatasetMaterialization(financial_pit=(_financial_selection(value=value),))
        )
        for value in (Decimal("0"), Decimal("-0"), Decimal("-0.000"))
    }
    positive_hash = dataset_materialization_sha256(
        DatasetMaterialization(financial_pit=(_financial_selection(value=Decimal("12.34")),))
    )
    assert len(negative_hashes) == 1
    assert len(zero_hashes) == 1
    assert next(iter(negative_hashes)) != positive_hash


def test_financial_available_at_and_direct_versus_derived_change_semantic_hash() -> None:
    direct = DatasetMaterialization(financial_pit=(_financial_selection(),))
    later_availability = DatasetMaterialization(
        financial_pit=(_financial_selection(available_at=datetime(2024, 11, 14, tzinfo=UTC)),)
    )
    derived = DatasetMaterialization(financial_reconstructions=(_derived_result(),))
    assert dataset_materialization_sha256(direct) != dataset_materialization_sha256(
        later_availability
    )
    assert dataset_materialization_sha256(direct) != dataset_materialization_sha256(derived)


def test_materialization_hash_excludes_manifest_creation_time() -> None:
    materialization = DatasetMaterialization(krx_master=(_master_result(),))
    manifest = _manifest(materialization_sha256=dataset_materialization_sha256(materialization))
    later_manifest = manifest.model_copy(update={"created_at": NOW + timedelta(days=1)})
    assert manifest_sha256(manifest) != manifest_sha256(later_manifest)
    assert dataset_materialization_sha256(materialization) == manifest.materialization_sha256


def test_materialization_requires_typed_nonempty_sections_and_q2_q3_only() -> None:
    with pytest.raises(ValidationError):
        DatasetMaterialization()
    q4 = FinancialReconstructionResult(
        period=ReconstructionPeriod.Q4,
        canonical_concept=CanonicalFinancialConcept.REVENUE,
        derived_fact=None,
        eligibility=PITEligibility.INELIGIBLE,
        reason_code=FinancialPitReasonCode.UNSUPPORTED_RECONSTRUCTION,
    )
    with pytest.raises(ValidationError):
        DatasetMaterialization(financial_reconstructions=(q4,))
