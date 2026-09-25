"""Exact bounded Phase 5 Ranking contracts and arithmetic."""

from __future__ import annotations

from datetime import date
from fractions import Fraction
from inspect import signature
from uuid import uuid4

import pytest
from pydantic import ValidationError
from sqlalchemy import create_engine, event

from core.market_data.artifact_store import TemporaryLocalArtifactStore
from core.market_data.canonical import canonical_sha256
from core.market_data.contracts import DatasetVersionRef, PinnedDatasetRef
from core.market_data.factors import FACTOR_SET_V1, FactorId, FactorObservation, FactorSnapshot
from core.market_data.krx_normalization import KrxMarket
from core.market_data.ranking import (
    RANKING_DEFINITION_V1,
    ExactRational,
    ExactRationalScore,
    RankingCoverageError,
    RankingDefinition,
    RankingDirection,
    RankingEntry,
    RankingSnapshot,
    _derive_ranking_snapshot,
    build_ranking_snapshot,
)
from core.market_data.universe import UniverseRef

AS_OF = date(2025, 3, 6)
FACTOR_ORDER = (
    "SIZE_MARKET_CAP_RAW",
    "LIQUIDITY_TRADING_VALUE_RAW",
    "ACTIVITY_VOLUME_RAW",
)


def _factor_snapshot(
    raw_values: dict[str, dict[str, int]],
    *,
    run_id=None,
    input_pin_marker: str = "a",
    universe_marker: str = "b",
) -> FactorSnapshot:
    research_run_id = run_id or uuid4()
    input_pin_sha256 = input_pin_marker * 64
    universe = UniverseRef(
        universe_id="ranking-test-universe",
        universe_version="v1",
        as_of_date=AS_OF,
        universe_sha256=universe_marker * 64,
    )
    pinned_dataset = PinnedDatasetRef(
        dataset=DatasetVersionRef(dataset_id="synthetic.ranking", dataset_version="fixture-v1"),
        manifest_sha256="c" * 64,
    )
    definitions = {item.factor_id.value: item for item in FACTOR_SET_V1.factors}
    observations = tuple(
        FactorObservation(
            as_of_date=AS_OF,
            market=KrxMarket.KOSPI,
            short_code=short_code,
            standard_code=f"STANDARD-{short_code}",
            factor_id=definitions[factor_name].factor_id,
            factor_version=definitions[factor_name].factor_version,
            factor_definition_sha256=definitions[factor_name].factor_definition_sha256,
            source_metric=definitions[factor_name].source_metric,
            raw_value=raw_value,
            research_run_id=research_run_id,
            input_pin_sha256=input_pin_sha256,
            universe_id=universe.universe_id,
            universe_version=universe.universe_version,
            universe_sha256=universe.universe_sha256,
            universe_decision_sha256=canonical_sha256(("decision", short_code)),
            source_evidence_sha256=canonical_sha256(
                ("evidence", short_code, factor_name, raw_value)
            ),
        )
        for short_code, factor_values in raw_values.items()
        for factor_name, raw_value in factor_values.items()
    )
    return FactorSnapshot(
        research_run_id=research_run_id,
        input_pin_sha256=input_pin_sha256,
        pinned_dataset=pinned_dataset,
        universe=universe,
        factor_set=FACTOR_SET_V1,
        observations=observations,
    )


def _values(
    a: tuple[int, int, int], b: tuple[int, int, int], c: tuple[int, int, int]
) -> dict[str, dict[str, int]]:
    return {
        code: dict(zip(FACTOR_ORDER, values, strict=True))
        for code, values in (("000001", a), ("000002", b), ("000003", c))
    }


def _custom_definition(*, weight_overrides: dict[str, int] | None = None, version: str = "v1"):
    overrides = weight_overrides or {}
    data = RANKING_DEFINITION_V1.model_dump(mode="python")
    data["ranking_version"] = version
    data["factors"] = tuple(
        {
            **factor,
            "weight": overrides.get(factor["factor_id"], factor["weight"]),
        }
        for factor in data["factors"]
    )
    return RankingDefinition.model_validate(data)


def test_v1_policy_pins_exact_three_factors_directions_and_equal_integer_weights() -> None:
    assert {item.factor_id.value for item in RANKING_DEFINITION_V1.factors} == {
        "SIZE_MARKET_CAP_RAW",
        "LIQUIDITY_TRADING_VALUE_RAW",
        "ACTIVITY_VOLUME_RAW",
    }
    assert {item.direction for item in RANKING_DEFINITION_V1.factors} == {
        RankingDirection.HIGHER_IS_BETTER
    }
    assert {item.weight for item in RANKING_DEFINITION_V1.factors} == {1}
    assert RANKING_DEFINITION_V1.normalization_version == "PERCENTILE_MIDRANK_V1"
    assert RANKING_DEFINITION_V1.singleton_policy == "SINGLETON_SCORE_HALF_V1"
    assert RANKING_DEFINITION_V1.tie_policy == "COMPETITION_RANK_V1"
    assert RANKING_DEFINITION_V1.missing_policy == "FAIL_CLOSED"
    float_weight_definition = RANKING_DEFINITION_V1.model_dump(mode="python")
    float_weight_definition["factors"] = tuple(
        {**factor, "weight": 1.0} if factor["factor_id"] == FactorId.SIZE_MARKET_CAP_RAW else factor
        for factor in float_weight_definition["factors"]
    )
    with pytest.raises(ValidationError):
        RankingDefinition.model_validate(float_weight_definition)


def test_exact_rational_reduces_equivalent_forms_and_rejects_float_or_invalid_range() -> None:
    left = ExactRationalScore(numerator=2, denominator=4)
    right = ExactRationalScore(numerator=1, denominator=2)
    assert left == right
    assert canonical_sha256(left) == canonical_sha256(right)
    assert ExactRational(numerator=0, denominator=12) == ExactRational(numerator=0, denominator=1)
    with pytest.raises(ValidationError):
        ExactRationalScore.model_validate({"numerator": 0.5, "denominator": 1})
    with pytest.raises(ValidationError):
        ExactRationalScore(numerator=1, denominator=0)
    with pytest.raises(ValidationError):
        ExactRationalScore(numerator=3, denominator=2)
    with pytest.raises(ValidationError):
        ExactRationalScore.model_validate({"numerator": True, "denominator": 1})


def test_percentile_midranks_are_exact_and_equal_raw_values_keep_equal_scores() -> None:
    factor_snapshot = _factor_snapshot(_values((10, 20, 30), (20, 10, 30), (30, 40, 10)))
    result = _derive_ranking_snapshot(
        factor_snapshot=factor_snapshot,
        ranking_definition=RANKING_DEFINITION_V1,
    )
    entries = {item.short_code: item for item in result.entries}
    scores = {
        item.normalized.factor_id.value: item.normalized.normalized_score
        for item in entries["000001"].contributions
    }
    tied_activity_scores = {
        next(
            item.normalized.normalized_score
            for item in entry.contributions
            if item.normalized.factor_id.value == "ACTIVITY_VOLUME_RAW"
        )
        for entry in (entries["000001"], entries["000002"])
    }
    assert scores["SIZE_MARKET_CAP_RAW"] == ExactRationalScore(numerator=1, denominator=6)
    assert scores["LIQUIDITY_TRADING_VALUE_RAW"] == ExactRationalScore(numerator=1, denominator=2)
    assert tied_activity_scores == {ExactRationalScore(numerator=2, denominator=3)}
    assert entries["000003"].rank == 1
    assert entries["000001"].rank == entries["000002"].rank == 2
    for entry in result.entries:
        exact_sum = sum(
            (
                Fraction(
                    item.weighted_contribution.numerator,
                    item.weighted_contribution.denominator,
                )
                for item in entry.contributions
            ),
            Fraction(0, 1),
        )
        assert exact_sum == Fraction(
            entry.composite_score.numerator,
            entry.composite_score.denominator,
        )


def test_singleton_has_versioned_half_score_for_each_factor() -> None:
    factor_snapshot = _factor_snapshot({"000001": dict(zip(FACTOR_ORDER, (7, 8, 9), strict=True))})
    result = _derive_ranking_snapshot(
        factor_snapshot=factor_snapshot,
        ranking_definition=RANKING_DEFINITION_V1,
    )
    assert result.entry_count == 1
    assert result.entries[0].rank == 1
    assert all(
        item.normalized.normalized_score == ExactRationalScore(numerator=1, denominator=2)
        for item in result.entries[0].contributions
    )


def test_input_observation_order_does_not_change_snapshot_or_ranking_identity() -> None:
    original = _factor_snapshot(_values((10, 20, 30), (20, 10, 30), (30, 40, 10)))
    reordered = FactorSnapshot(
        research_run_id=original.research_run_id,
        input_pin_sha256=original.input_pin_sha256,
        pinned_dataset=original.pinned_dataset,
        universe=original.universe,
        factor_set=original.factor_set,
        observations=tuple(reversed(original.observations)),
    )
    left = _derive_ranking_snapshot(
        factor_snapshot=original,
        ranking_definition=RANKING_DEFINITION_V1,
    )
    right = _derive_ranking_snapshot(
        factor_snapshot=reordered,
        ranking_definition=RANKING_DEFINITION_V1,
    )
    assert original.factor_snapshot_sha256 == reordered.factor_snapshot_sha256
    assert left.ranking_snapshot_sha256 == right.ranking_snapshot_sha256
    assert [(item.market.value, item.short_code) for item in left.entries] == [
        ("KOSPI", "000001"),
        ("KOSPI", "000002"),
        ("KOSPI", "000003"),
    ]


def test_snapshot_identity_changes_with_factor_pin_weight_and_definition_version() -> None:
    base_factor_snapshot = _factor_snapshot(_values((10, 20, 30), (20, 10, 30), (30, 40, 10)))
    base = _derive_ranking_snapshot(
        factor_snapshot=base_factor_snapshot,
        ranking_definition=RANKING_DEFINITION_V1,
    )
    changed_factor_snapshot = _factor_snapshot(
        _values((11, 20, 30), (20, 10, 30), (30, 40, 10)),
        run_id=base_factor_snapshot.research_run_id,
    )
    changed_weight = _custom_definition(weight_overrides={"SIZE_MARKET_CAP_RAW": 2})
    changed_version = _custom_definition(version="v2")
    factor_changed = _derive_ranking_snapshot(
        factor_snapshot=changed_factor_snapshot,
        ranking_definition=RANKING_DEFINITION_V1,
    )
    weight_changed = _derive_ranking_snapshot(
        factor_snapshot=base_factor_snapshot,
        ranking_definition=changed_weight,
    )
    version_changed = _derive_ranking_snapshot(
        factor_snapshot=base_factor_snapshot,
        ranking_definition=changed_version,
    )
    assert (
        len(
            {
                base.ranking_snapshot_sha256,
                factor_changed.ranking_snapshot_sha256,
                weight_changed.ranking_snapshot_sha256,
                version_changed.ranking_snapshot_sha256,
            }
        )
        == 4
    )


def test_missing_factor_coverage_fails_without_imputation() -> None:
    factor_snapshot = _factor_snapshot(_values((10, 20, 30), (20, 10, 30), (30, 40, 10)))
    missing = factor_snapshot.model_copy(
        update={
            "observations": tuple(
                item
                for item in factor_snapshot.observations
                if not (
                    item.short_code == "000002" and item.factor_id.value == "ACTIVITY_VOLUME_RAW"
                )
            )
        }
    )
    with pytest.raises(RankingCoverageError, match="all three raw factors"):
        _derive_ranking_snapshot(
            factor_snapshot=missing,
            ranking_definition=RANKING_DEFINITION_V1,
        )


def test_duplicate_entry_and_duplicate_contribution_are_rejected() -> None:
    ranking = _derive_ranking_snapshot(
        factor_snapshot=_factor_snapshot(_values((10, 20, 30), (20, 10, 30), (30, 40, 10))),
        ranking_definition=RANKING_DEFINITION_V1,
    )
    entry = ranking.entries[0]
    with pytest.raises(ValidationError, match="duplicate factor contribution"):
        RankingEntry.model_validate(
            {
                **entry.model_dump(mode="python"),
                "contributions": (entry.contributions[0], *entry.contributions),
            }
        )
    with pytest.raises(ValidationError, match="duplicate ranking entry"):
        RankingSnapshot.model_validate(
            {
                **ranking.model_dump(mode="python"),
                "entries": (entry, entry),
            }
        )


@pytest.mark.parametrize(
    "invalid_copy",
    (
        "incomplete_factors",
        "duplicate_factor",
        "invalid_direction",
        "invalid_weight",
        "invalid_factor_version",
        "invalid_normalization",
    ),
)
def test_public_builder_revalidates_copied_definition_before_database_access(
    tmp_path, invalid_copy: str
) -> None:
    base = RANKING_DEFINITION_V1
    factors = base.factors
    if invalid_copy == "incomplete_factors":
        invalid_definition = base.model_copy(update={"factors": factors[:-1]})
    elif invalid_copy == "duplicate_factor":
        invalid_definition = base.model_copy(update={"factors": (factors[0], *factors)})
    elif invalid_copy in ("invalid_direction", "invalid_weight", "invalid_factor_version"):
        update: dict[str, object]
        if invalid_copy == "invalid_direction":
            update = {"direction": "LOWER_IS_BETTER"}
        elif invalid_copy == "invalid_weight":
            update = {"weight": 0}
        else:
            update = {"factor_version": "v2"}
        policy = factors[0].model_copy(update=update)
        invalid_definition = base.model_copy(update={"factors": (policy, *factors[1:])})
    else:
        invalid_definition = base.model_copy(update={"normalization_version": "latest"})

    engine = create_engine("sqlite+pysqlite:///:memory:")
    statements: list[str] = []
    event.listen(engine, "before_cursor_execute", lambda *_args: statements.append("query"))
    try:
        with pytest.raises(ValidationError):
            build_ranking_snapshot(
                engine=engine,
                store=TemporaryLocalArtifactStore(tmp_path / "artifacts"),
                research_run_id=uuid4(),
                ranking_definition=invalid_definition,
            )
        assert statements == []
    finally:
        engine.dispose()


def test_public_builder_has_no_caller_factor_or_snapshot_authority_parameters() -> None:
    assert set(signature(build_ranking_snapshot).parameters) == {
        "engine",
        "store",
        "research_run_id",
        "ranking_definition",
    }


def test_direction_is_part_of_versioned_definition_identity() -> None:
    original = RANKING_DEFINITION_V1.model_dump(mode="python")
    changed_direction = RANKING_DEFINITION_V1.model_dump(mode="python")
    changed_direction["factors"] = tuple(
        {**factor, "direction": "LOWER_IS_BETTER"}
        if factor["factor_id"] == FactorId.SIZE_MARKET_CAP_RAW
        else factor
        for factor in changed_direction["factors"]
    )
    assert canonical_sha256(original) != canonical_sha256(changed_direction)
