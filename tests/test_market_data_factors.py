"""Phase 4 bounded raw-factor contract tests."""

from __future__ import annotations

from datetime import date
from inspect import signature
from uuid import uuid4

import pytest
from pydantic import ValidationError
from sqlalchemy import create_engine, event

from core.market_data.artifact_store import TemporaryLocalArtifactStore
from core.market_data.contracts import DatasetVersionRef, PinnedDatasetRef
from core.market_data.factors import (
    FACTOR_SET_V1,
    FactorDefinition,
    FactorEvidenceError,
    FactorId,
    FactorObservation,
    FactorSetDefinition,
    FactorSnapshot,
    FactorSourceMetric,
    _derive_factor_snapshot,
    build_factor_snapshot,
)
from core.market_data.krx_normalization import KrxMarket
from core.market_data.universe import (
    ResearchRunInputPin,
    UniverseDecisionEvidence,
    UniverseDecisionStatus,
    UniverseDefinition,
    UniverseMembershipDecision,
    UniverseReasonCode,
    UniverseRef,
    UniverseSnapshot,
)

AS_OF = date(2025, 3, 6)
PIN = PinnedDatasetRef(
    dataset=DatasetVersionRef(dataset_id="synthetic.factor-contract", dataset_version="v1"),
    manifest_sha256="a" * 64,
)


def _decision(
    short_code: str,
    *,
    included: bool = True,
    market_cap: int | None = 5_000_000,
    trading_value: int | None = 101_000,
    volume: int | None = 1_000,
) -> UniverseMembershipDecision:
    evidence = UniverseDecisionEvidence(
        pinned_dataset=PIN,
        as_of_date=AS_OF,
        source_snapshot_sha256="b" * 64,
        daily_capture_id=uuid4(),
        daily_artifact_sha256="c" * 64,
        daily_row_sha256="d" * 64,
        master_capture_id=uuid4(),
        master_artifact_sha256="e" * 64,
        master_row_sha256="f" * 64,
        listing_date=date(2020, 1, 2),
        source_security_type_label="COMMON",
        market_cap=market_cap,
        trading_value=trading_value,
        volume=volume,
    )
    status = UniverseDecisionStatus.INCLUDED if included else UniverseDecisionStatus.EXCLUDED
    reasons = (
        (UniverseReasonCode.INCLUDED_BOUNDED_RESEARCH_ELIGIBLE,)
        if included
        else (UniverseReasonCode.MARKET_NOT_ALLOWED,)
    )
    return UniverseMembershipDecision(
        as_of_date=AS_OF,
        market=KrxMarket.KOSPI,
        short_code=short_code,
        standard_code=f"STANDARD-{short_code}",
        status=status,
        reason_codes=reasons,
        evidence=evidence,
    )


def _authority(
    decisions: tuple[UniverseMembershipDecision, ...] | None = None,
) -> tuple[ResearchRunInputPin, UniverseSnapshot]:
    definition = UniverseDefinition(
        universe_id="factor-test-universe",
        universe_version="v1",
        pinned_dataset=PIN,
        as_of_date=AS_OF,
        selected_markets=(KrxMarket.KOSPI,),
        rule_version="p3-bounded-v1",
    )
    snapshot = UniverseSnapshot(
        definition=definition,
        source_materialization_sha256="1" * 64,
        decisions=decisions
        or (
            _decision("000001", market_cap=10**80 + 5, trading_value=2**70 + 11, volume=2**65 + 3),
            _decision("000002", included=False, market_cap=None, trading_value=None, volume=None),
        ),
    )
    input_pin = ResearchRunInputPin(
        research_run_id=uuid4(),
        pinned_dataset=PIN,
        universe=UniverseRef(
            universe_id=definition.universe_id,
            universe_version=definition.universe_version,
            as_of_date=AS_OF,
            universe_sha256=snapshot.universe_sha256,
        ),
        code_git_sha="1" * 40,
        research_config_version="phase4-test-v1",
        research_config_sha256="2" * 64,
    )
    return input_pin, snapshot


def test_v1_factor_set_has_only_exact_raw_integer_metrics() -> None:
    assert {item.factor_id for item in FACTOR_SET_V1.factors} == set(FactorId)
    assert {item.factor_id: item.source_metric for item in FACTOR_SET_V1.factors} == {
        FactorId.SIZE_MARKET_CAP_RAW: FactorSourceMetric.MARKET_CAP,
        FactorId.LIQUIDITY_TRADING_VALUE_RAW: FactorSourceMetric.TRADING_VALUE,
        FactorId.ACTIVITY_VOLUME_RAW: FactorSourceMetric.VOLUME,
    }
    assert all(item.value_semantics == "NON_NEGATIVE_INTEGER" for item in FACTOR_SET_V1.factors)
    for deferred in ("MOMENTUM", "VALUE", "QUALITY"):
        with pytest.raises(ValueError):
            FactorId(deferred)


def _assert_factor_set_copy_rejected_before_database_access(
    factor_set: FactorSetDefinition,
    *,
    tmp_path,
    match: str,
) -> None:
    engine = create_engine("sqlite://")
    statements: list[str] = []
    event.listen(
        engine,
        "before_cursor_execute",
        lambda _connection, _cursor, statement, _parameters, _context, _executemany: (
            statements.append(statement)
        ),
    )
    try:
        with pytest.raises(ValidationError, match=match):
            build_factor_snapshot(
                engine=engine,
                store=TemporaryLocalArtifactStore(tmp_path / "artifacts"),
                research_run_id=uuid4(),
                factor_set=factor_set,
            )
        assert statements == []
    finally:
        engine.dispose()


def test_public_factor_builder_rejects_incomplete_model_copy_before_database_access(
    tmp_path,
) -> None:
    invalid_factor_set = FACTOR_SET_V1.model_copy(update={"factors": FACTOR_SET_V1.factors[:2]})

    _assert_factor_set_copy_rejected_before_database_access(
        invalid_factor_set,
        tmp_path=tmp_path,
        match="exactly all three v1 factors",
    )


def test_public_factor_builder_rejects_duplicate_factor_copy_before_database_access(
    tmp_path,
) -> None:
    invalid_factor_set = FACTOR_SET_V1.model_copy(
        update={"factors": (FACTOR_SET_V1.factors[0], *FACTOR_SET_V1.factors[:2])}
    )

    _assert_factor_set_copy_rejected_before_database_access(
        invalid_factor_set,
        tmp_path=tmp_path,
        match="duplicate factor definitions",
    )


def test_public_factor_builder_revalidates_nested_definition_copy_before_database_access(
    tmp_path,
) -> None:
    invalid_definition = FACTOR_SET_V1.factors[0].model_copy(
        update={"source_metric": FactorSourceMetric.MARKET_CAP, "unit": "KRW"}
    )
    invalid_factor_set = FACTOR_SET_V1.model_copy(
        update={"factors": (invalid_definition, *FACTOR_SET_V1.factors[1:])}
    )

    _assert_factor_set_copy_rejected_before_database_access(
        invalid_factor_set,
        tmp_path=tmp_path,
        match="factor source metric and unit must match",
    )


def test_included_members_receive_exact_values_and_excluded_members_receive_none() -> None:
    input_pin, universe = _authority()
    snapshot = _derive_factor_snapshot(
        input_pin=input_pin,
        universe=universe,
        factor_set=FACTOR_SET_V1,
    )

    assert snapshot.observation_count == 3
    assert {(item.market, item.short_code) for item in snapshot.observations} == {
        (KrxMarket.KOSPI.value, "000001")
    }
    by_id = {item.factor_id: item for item in snapshot.observations}
    assert by_id[FactorId.SIZE_MARKET_CAP_RAW].raw_value == 10**80 + 5
    assert by_id[FactorId.LIQUIDITY_TRADING_VALUE_RAW].raw_value == 2**70 + 11
    assert by_id[FactorId.ACTIVITY_VOLUME_RAW].raw_value == 2**65 + 3
    assert all(type(item.raw_value) is int for item in snapshot.observations)
    assert all(
        item.input_pin_sha256 == input_pin.input_pin_sha256 for item in snapshot.observations
    )
    assert all(item.universe_sha256 == universe.universe_sha256 for item in snapshot.observations)


def test_factor_observation_and_snapshot_hashes_are_deterministic_and_order_invariant() -> None:
    input_pin, universe = _authority()
    first = _derive_factor_snapshot(
        input_pin=input_pin,
        universe=universe,
        factor_set=FACTOR_SET_V1,
    )
    reversed_universe = UniverseSnapshot(
        definition=universe.definition,
        source_materialization_sha256=universe.source_materialization_sha256,
        decisions=tuple(reversed(universe.decisions)),
    )
    second = _derive_factor_snapshot(
        input_pin=input_pin,
        universe=reversed_universe,
        factor_set=FACTOR_SET_V1,
    )
    assert first.factor_snapshot_sha256 == second.factor_snapshot_sha256
    assert tuple(item.observation_sha256 for item in first.observations) == tuple(
        item.observation_sha256 for item in second.observations
    )


def test_fresh_equivalent_factor_set_preserves_snapshot_identity() -> None:
    input_pin, universe = _authority()
    equivalent_factor_set = FactorSetDefinition(**FACTOR_SET_V1.model_dump(mode="python"))

    original = _derive_factor_snapshot(
        input_pin=input_pin,
        universe=universe,
        factor_set=FACTOR_SET_V1,
    )
    equivalent = _derive_factor_snapshot(
        input_pin=input_pin,
        universe=universe,
        factor_set=equivalent_factor_set,
    )

    assert equivalent_factor_set == FACTOR_SET_V1
    assert equivalent.factor_snapshot_sha256 == original.factor_snapshot_sha256
    assert tuple(item.observation_sha256 for item in equivalent.observations) == tuple(
        item.observation_sha256 for item in original.observations
    )


def test_universe_factor_definition_and_source_changes_change_snapshot_hash() -> None:
    input_pin, universe = _authority()
    original = _derive_factor_snapshot(
        input_pin=input_pin,
        universe=universe,
        factor_set=FACTOR_SET_V1,
    )

    changed_observation = _decision("000001", market_cap=5_000_001)
    changed_universe = UniverseSnapshot(
        definition=universe.definition,
        source_materialization_sha256="3" * 64,
        decisions=(changed_observation, universe.decisions[1]),
    )
    changed_pin = input_pin.model_copy(
        update={
            "universe": input_pin.universe.model_copy(
                update={"universe_sha256": changed_universe.universe_sha256}
            )
        }
    )
    changed_source = _derive_factor_snapshot(
        input_pin=changed_pin,
        universe=changed_universe,
        factor_set=FACTOR_SET_V1,
    )
    assert changed_source.factor_snapshot_sha256 != original.factor_snapshot_sha256

    changed_definitions = tuple(
        item.model_copy(update={"factor_version": "v2"})
        if item.factor_id is FactorId.SIZE_MARKET_CAP_RAW
        else item
        for item in FACTOR_SET_V1.factors
    )
    changed_set = FactorSetDefinition(
        factor_set_id=FACTOR_SET_V1.factor_set_id,
        factor_set_version="v2",
        calculation_contract_version=FACTOR_SET_V1.calculation_contract_version,
        factors=changed_definitions,
    )
    changed_definition_snapshot = _derive_factor_snapshot(
        input_pin=input_pin,
        universe=universe,
        factor_set=changed_set,
    )
    assert changed_definition_snapshot.factor_snapshot_sha256 != original.factor_snapshot_sha256


def test_included_missing_metric_fails_closed_without_imputation() -> None:
    input_pin, universe = _authority(
        (_decision("000001", market_cap=5_000_000, trading_value=None, volume=1_000),)
    )
    with pytest.raises(FactorEvidenceError, match="TRADING_VALUE"):
        _derive_factor_snapshot(
            input_pin=input_pin,
            universe=universe,
            factor_set=FACTOR_SET_V1,
        )


def test_research_run_universe_dataset_mismatch_is_rejected() -> None:
    input_pin, universe = _authority()
    mismatch = input_pin.model_copy(
        update={"universe": input_pin.universe.model_copy(update={"universe_sha256": "9" * 64})}
    )
    with pytest.raises(RuntimeError, match="exact replayed Universe"):
        _derive_factor_snapshot(
            input_pin=mismatch,
            universe=universe,
            factor_set=FACTOR_SET_V1,
        )


def test_float_values_and_duplicate_security_factor_rows_are_rejected() -> None:
    input_pin, universe = _authority()
    snapshot = _derive_factor_snapshot(
        input_pin=input_pin,
        universe=universe,
        factor_set=FACTOR_SET_V1,
    )
    first = snapshot.observations[0]
    with pytest.raises(ValidationError):
        FactorObservation.model_validate({**first.model_dump(), "raw_value": 1.25}, strict=True)

    with pytest.raises(ValueError, match="duplicate security/factor"):
        FactorSnapshot(
            research_run_id=snapshot.research_run_id,
            input_pin_sha256=snapshot.input_pin_sha256,
            pinned_dataset=snapshot.pinned_dataset,
            universe=snapshot.universe,
            factor_set=snapshot.factor_set,
            observations=(*snapshot.observations, first),
        )


def test_mutable_latest_dataset_aliases_and_caller_row_build_api_are_not_supported() -> None:
    for alias in ("latest", "current", "head", "default"):
        with pytest.raises(ValueError):
            PinnedDatasetRef(
                dataset=DatasetVersionRef(
                    dataset_id="synthetic.factor-contract",
                    dataset_version=alias,
                ),
                manifest_sha256="a" * 64,
            )
    parameters = set(signature(build_factor_snapshot).parameters)
    assert parameters == {"engine", "store", "research_run_id", "factor_set"}
    assert not parameters.intersection({"securities", "rows", "observations", "universe"})


def test_factor_definition_rejects_wrong_source_metric_and_units() -> None:
    with pytest.raises(ValidationError):
        FactorDefinition(
            factor_id=FactorId.SIZE_MARKET_CAP_RAW,
            factor_version="v1",
            source_metric=FactorSourceMetric.VOLUME,
            calculation_version="identity-integer-v1",
            unit="SHARES",
        )
