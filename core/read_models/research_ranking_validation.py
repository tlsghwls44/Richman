"""Persisted Ranking lineage and canonical child-row verification."""

from __future__ import annotations

import hashlib
from collections import defaultdict
from datetime import date
from typing import Any

from pydantic import ValidationError
from sqlalchemy import ColumnElement, and_, select
from sqlalchemy.engine.row import RowMapping
from sqlalchemy.orm import Session
from sqlalchemy.sql import FromClause
from sqlalchemy.sql.selectable import NamedFromClause

from core.market_data.canonical import canonical_json_bytes, decode_canonical_json_bytes
from core.market_data.contracts import DatasetVersionRef, PinnedDatasetRef
from core.market_data.factors import (
    FACTOR_SET_V1,
    FactorObservation,
    FactorSetDefinition,
    FactorSnapshot,
)
from core.market_data.persistence import (
    dataset_versions,
    factor_observations,
    factor_snapshots,
    ranking_entries,
    ranking_factor_contributions,
    ranking_snapshots,
    universe_snapshots,
)
from core.market_data.ranking import (
    RANKING_CONTRIBUTION_CONTRACT_VERSION,
    RANKING_ENTRY_CONTRACT_VERSION,
    FactorContribution,
    RankingDefinition,
    RankingEntry,
    RankingSnapshot,
)
from core.market_data.universe import UniverseRef
from core.read_models.research_common import (
    _MAX_FACTOR_OBSERVATIONS,
    _MAX_RANKING_ENTRIES,
    RankingDetail,
    ResearchIntegrityError,
    ResearchNotFound,
    RowData,
    UniverseDetail,
    _as_bytes,
    _as_count,
    _canonical_model,
    _now,
    _require_sha,
    _rows,
    _same,
)
from core.read_models.research_universes import get_universe_detail
from core.read_models.rights import datasets_displayable


def _prefixed_row(row: RowData, table: FromClause, prefix: str) -> dict[str, object]:
    return {column.name: row[f"{prefix}{column.name}"] for column in table.c}


def _ranking_lineage_query() -> tuple[
    FromClause,
    list[ColumnElement[Any]],
    NamedFromClause,
    NamedFromClause,
    NamedFromClause,
]:
    ranking_dataset = dataset_versions.alias("ranking_dataset")
    factor_dataset = dataset_versions.alias("factor_dataset")
    universe_dataset = dataset_versions.alias("universe_dataset")
    joined = (
        ranking_snapshots.join(
            factor_snapshots,
            and_(
                ranking_snapshots.c.factor_snapshot_sha256
                == factor_snapshots.c.factor_snapshot_sha256,
                ranking_snapshots.c.research_run_id == factor_snapshots.c.research_run_id,
                ranking_snapshots.c.input_pin_sha256 == factor_snapshots.c.input_pin_sha256,
                ranking_snapshots.c.universe_id == factor_snapshots.c.universe_id,
                ranking_snapshots.c.universe_version == factor_snapshots.c.universe_version,
                ranking_snapshots.c.as_of_date == factor_snapshots.c.as_of_date,
                ranking_snapshots.c.universe_sha256 == factor_snapshots.c.universe_sha256,
            ),
        )
        .join(
            universe_snapshots,
            and_(
                ranking_snapshots.c.universe_id == universe_snapshots.c.universe_id,
                ranking_snapshots.c.universe_version == universe_snapshots.c.universe_version,
                ranking_snapshots.c.as_of_date == universe_snapshots.c.as_of_date,
                ranking_snapshots.c.universe_sha256 == universe_snapshots.c.universe_sha256,
            ),
        )
        .join(
            ranking_dataset,
            and_(
                ranking_snapshots.c.dataset_id == ranking_dataset.c.dataset_id,
                ranking_snapshots.c.dataset_version == ranking_dataset.c.dataset_version,
            ),
        )
        .join(
            factor_dataset,
            and_(
                factor_snapshots.c.dataset_id == factor_dataset.c.dataset_id,
                factor_snapshots.c.dataset_version == factor_dataset.c.dataset_version,
            ),
        )
        .join(
            universe_dataset,
            and_(
                universe_snapshots.c.source_dataset_id == universe_dataset.c.dataset_id,
                universe_snapshots.c.source_dataset_version == universe_dataset.c.dataset_version,
            ),
        )
    )
    columns: list[ColumnElement[Any]] = [
        *ranking_snapshots.c,
        *[column.label(f"factor_{column.name}") for column in factor_snapshots.c],
        *[column.label(f"universe_{column.name}") for column in universe_snapshots.c],
        ranking_dataset.c.manifest_sha256.label("ranking_dataset_manifest_sha256"),
        ranking_dataset.c.publication_state.label("ranking_dataset_publication_state"),
        ranking_dataset.c.research_grade.label("ranking_bounded_grade"),
        ranking_dataset.c.canonical_manifest.label("ranking_dataset_canonical_manifest"),
        factor_dataset.c.manifest_sha256.label("factor_dataset_manifest_sha256"),
        factor_dataset.c.publication_state.label("factor_dataset_publication_state"),
        factor_dataset.c.canonical_manifest.label("factor_dataset_canonical_manifest"),
        universe_dataset.c.manifest_sha256.label("universe_dataset_manifest_sha256"),
        universe_dataset.c.publication_state.label("universe_dataset_publication_state"),
        universe_dataset.c.canonical_manifest.label("universe_dataset_canonical_manifest"),
    ]
    return joined, columns, ranking_dataset, factor_dataset, universe_dataset


def _ranking_rows(
    session: Session,
    *,
    snapshot_sha256: str | None = None,
    limit: int | None = None,
    ranking_id: str | None = None,
    ranking_version: str | None = None,
    as_of_date: date | None = None,
) -> list[RowMapping]:
    joined, columns, ranking_dataset, factor_dataset, universe_dataset = _ranking_lineage_query()
    statement = (
        select(*columns)
        .select_from(joined)
        .where(
            ranking_snapshots.c.publication_state == "PUBLISHED",
            factor_snapshots.c.publication_state == "PUBLISHED",
            universe_snapshots.c.publication_state == "PUBLISHED",
            ranking_dataset.c.publication_state == "PUBLISHED",
            factor_dataset.c.publication_state == "PUBLISHED",
            universe_dataset.c.publication_state == "PUBLISHED",
        )
    )
    if snapshot_sha256 is not None:
        statement = statement.where(ranking_snapshots.c.ranking_snapshot_sha256 == snapshot_sha256)
    if ranking_id is not None:
        statement = statement.where(ranking_snapshots.c.ranking_id == ranking_id)
    if ranking_version is not None:
        statement = statement.where(ranking_snapshots.c.ranking_version == ranking_version)
    if as_of_date is not None:
        statement = statement.where(ranking_snapshots.c.as_of_date == as_of_date)
    statement = statement.order_by(
        ranking_snapshots.c.as_of_date.desc(),
        ranking_snapshots.c.published_at.desc(),
        ranking_snapshots.c.ranking_snapshot_sha256.asc(),
    )
    if limit is not None:
        statement = statement.limit(limit)
    return _rows(session, statement)


def _dataset_manifest_valid(row: RowData, *, bytes_key: str, sha_key: str) -> bool:
    try:
        payload = _as_bytes(row[bytes_key])
        if canonical_json_bytes(decode_canonical_json_bytes(payload)) != payload:
            return False
        return hashlib.sha256(payload).hexdigest() == str(row[sha_key])
    except (TypeError, ValueError, RecursionError):
        return False


def _factor_snapshot_integrity(
    session: Session,
    row: RowData,
    universe: UniverseDetail,
) -> FactorSnapshot:
    factor = _prefixed_row(row, factor_snapshots, "factor_")
    if factor["publication_state"] != "PUBLISHED" or factor["published_at"] is None:
        raise ResearchIntegrityError("Ranking FactorSnapshot is not published")
    factor_set = _canonical_model(_as_bytes(factor["canonical_factor_set"]), FactorSetDefinition)
    if (
        factor_set.factor_set_id != factor["factor_set_id"]
        or factor_set.factor_set_version != factor["factor_set_version"]
        or factor_set.factor_set_sha256 != factor["factor_set_sha256"]
        or factor_set != FACTOR_SET_V1
    ):
        raise ResearchIntegrityError("FactorSnapshot does not bind the accepted factor set")
    if (
        factor["universe_id"] != universe.universe_id
        or factor["universe_version"] != universe.universe_version
        or factor["as_of_date"] != universe.as_of_date
        or factor["universe_sha256"] != universe.snapshot_sha256
        or factor["dataset_id"] != universe.source_dataset_id
        or factor["dataset_version"] != universe.source_dataset_version
        or factor["manifest_sha256"] != universe.source_manifest_sha256
    ):
        raise ResearchIntegrityError("FactorSnapshot does not match its exact Universe lineage")
    _require_sha(factor["factor_snapshot_sha256"])
    _require_sha(factor["input_pin_sha256"])
    _require_sha(factor["manifest_sha256"])

    observation_rows = _rows(
        session,
        select(*factor_observations.c)
        .where(factor_observations.c.factor_snapshot_sha256 == factor["factor_snapshot_sha256"])
        .order_by(
            factor_observations.c.market,
            factor_observations.c.short_code,
            factor_observations.c.factor_id,
            factor_observations.c.factor_version,
        )
        .limit(_MAX_FACTOR_OBSERVATIONS + 1),
    )
    if len(observation_rows) > _MAX_FACTOR_OBSERVATIONS:
        raise ResearchIntegrityError("FactorSnapshot observations exceed the read bound")
    observations: list[FactorObservation] = []
    for observation_row in observation_rows:
        payload = _as_bytes(observation_row["canonical_observation"])
        wrapper = decode_canonical_json_bytes(payload)
        if (
            not isinstance(wrapper, dict)
            or set(wrapper) != {"contract_version", "observation", "observation_sha256"}
            or wrapper["contract_version"] != "p4-factor-observation-v1"
        ):
            raise ResearchIntegrityError("FactorObservation canonical wrapper is invalid")
        observation = _canonical_model(
            canonical_json_bytes(wrapper["observation"]), FactorObservation
        )
        expected_wrapper = {
            "contract_version": "p4-factor-observation-v1",
            "observation": observation,
            "observation_sha256": observation.observation_sha256,
        }
        if canonical_json_bytes(expected_wrapper) != payload:
            raise ResearchIntegrityError("FactorObservation canonical hash changed")
        expected_values: dict[str, object] = {
            "factor_snapshot_sha256": str(factor["factor_snapshot_sha256"]),
            "research_run_id": factor["research_run_id"],
            "input_pin_sha256": str(factor["input_pin_sha256"]),
            "universe_id": str(factor["universe_id"]),
            "universe_version": str(factor["universe_version"]),
            "as_of_date": factor["as_of_date"],
            "universe_sha256": str(factor["universe_sha256"]),
            "market": observation.market.value,
            "short_code": observation.short_code,
            "standard_code": observation.standard_code,
            "factor_id": observation.factor_id.value,
            "factor_version": observation.factor_version,
            "factor_definition_sha256": observation.factor_definition_sha256,
            "source_metric": observation.source_metric.value,
            "raw_value_integer": str(observation.raw_value),
            "universe_decision_sha256": observation.universe_decision_sha256,
            "source_evidence_sha256": observation.source_evidence_sha256,
            "observation_sha256": observation.observation_sha256,
        }
        if any(not _same(observation_row[key], value) for key, value in expected_values.items()):
            raise ResearchIntegrityError("FactorObservation columns differ from canonical data")
        observations.append(observation)

    try:
        snapshot = FactorSnapshot(
            research_run_id=factor["research_run_id"],  # type: ignore[arg-type]
            input_pin_sha256=str(factor["input_pin_sha256"]),
            pinned_dataset=PinnedDatasetRef(
                dataset=DatasetVersionRef(
                    dataset_id=str(factor["dataset_id"]),
                    dataset_version=str(factor["dataset_version"]),
                ),
                manifest_sha256=str(factor["manifest_sha256"]),
            ),
            universe=UniverseRef(
                universe_id=universe.universe_id,
                universe_version=universe.universe_version,
                as_of_date=universe.as_of_date,
                universe_sha256=universe.snapshot_sha256,
            ),
            factor_set=factor_set,
            observations=tuple(observations),
        )
    except (ValidationError, TypeError, ValueError) as exc:
        raise ResearchIntegrityError("FactorSnapshot child records are inconsistent") from exc
    if (
        snapshot.factor_snapshot_sha256 != factor["factor_snapshot_sha256"]
        or snapshot.observation_count != factor["observation_count"]
    ):
        raise ResearchIntegrityError("FactorSnapshot hash or observation count changed")
    return snapshot


def _contribution_from_row(row: RowData) -> FactorContribution:
    payload = _as_bytes(row["canonical_contribution"])
    wrapper = decode_canonical_json_bytes(payload)
    if (
        not isinstance(wrapper, dict)
        or set(wrapper) != {"contribution_contract_version", "contribution", "contribution_sha256"}
        or wrapper["contribution_contract_version"] != RANKING_CONTRIBUTION_CONTRACT_VERSION
    ):
        raise ResearchIntegrityError("Ranking contribution canonical wrapper is invalid")
    contribution = _canonical_model(
        canonical_json_bytes(wrapper["contribution"]), FactorContribution
    )
    normalized = contribution.normalized
    expected_values: dict[str, object] = {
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
    }
    if any(not _same(row[key], value) for key, value in expected_values.items()):
        raise ResearchIntegrityError("Ranking contribution columns differ from canonical data")
    expected_wrapper = {
        "contribution_contract_version": RANKING_CONTRIBUTION_CONTRACT_VERSION,
        "contribution": contribution,
        "contribution_sha256": contribution.contribution_sha256,
    }
    if canonical_json_bytes(expected_wrapper) != payload:
        raise ResearchIntegrityError("Ranking contribution hash changed")
    return contribution


def _entry_from_row(row: RowData) -> RankingEntry:
    payload = _as_bytes(row["canonical_entry"])
    wrapper = decode_canonical_json_bytes(payload)
    if (
        not isinstance(wrapper, dict)
        or set(wrapper) != {"entry_contract_version", "entry", "entry_sha256"}
        or wrapper["entry_contract_version"] != RANKING_ENTRY_CONTRACT_VERSION
    ):
        raise ResearchIntegrityError("Ranking entry canonical wrapper is invalid")
    entry = _canonical_model(canonical_json_bytes(wrapper["entry"]), RankingEntry)
    expected_values: dict[str, object] = {
        "ranking_snapshot_sha256": str(row["ranking_snapshot_sha256"]),
        "factor_snapshot_sha256": entry.factor_snapshot_sha256,
        "market": entry.market.value,
        "short_code": entry.short_code,
        "standard_code": entry.standard_code,
        "rank": entry.rank,
        "composite_numerator": str(entry.composite_score.numerator),
        "composite_denominator": str(entry.composite_score.denominator),
        "entry_sha256": entry.entry_sha256,
    }
    if any(not _same(row[key], value) for key, value in expected_values.items()):
        raise ResearchIntegrityError("Ranking entry columns differ from canonical data")
    expected_wrapper = {
        "entry_contract_version": RANKING_ENTRY_CONTRACT_VERSION,
        "entry": entry,
        "entry_sha256": entry.entry_sha256,
    }
    if canonical_json_bytes(expected_wrapper) != payload:
        raise ResearchIntegrityError("Ranking entry hash changed")
    return entry


def _verify_ranking_snapshot(
    session: Session,
    row: RowData,
    universe: UniverseDetail,
    factor: FactorSnapshot,
) -> RankingSnapshot:
    ranking_definition = _canonical_model(
        _as_bytes(row["canonical_ranking_definition"]),
        RankingDefinition,
    )
    if (
        ranking_definition.ranking_id != row["ranking_id"]
        or ranking_definition.ranking_version != row["ranking_version"]
        or ranking_definition.factor_set_id != row["factor_set_id"]
        or ranking_definition.factor_set_version != row["factor_set_version"]
        or ranking_definition.factor_set_sha256 != row["factor_set_sha256"]
        or ranking_definition.ranking_definition_sha256 != row["ranking_definition_sha256"]
        or ranking_definition.factor_set_sha256 != factor.factor_set_sha256
        or row["factor_snapshot_sha256"] != factor.factor_snapshot_sha256
        or row["universe_sha256"] != universe.snapshot_sha256
    ):
        raise ResearchIntegrityError("Ranking definition or parent lineage changed")
    _require_sha(row["ranking_snapshot_sha256"])
    _require_sha(row["input_pin_sha256"])
    _require_sha(row["manifest_sha256"])

    entry_count = _as_count(row["entry_count"])
    if entry_count < 1 or entry_count > _MAX_RANKING_ENTRIES:
        raise ResearchIntegrityError("Ranking entries exceed the read integrity bound")
    entry_rows = _rows(
        session,
        select(*ranking_entries.c)
        .where(ranking_entries.c.ranking_snapshot_sha256 == row["ranking_snapshot_sha256"])
        .order_by(ranking_entries.c.market, ranking_entries.c.short_code)
        .limit(_MAX_RANKING_ENTRIES + 1),
    )
    if len(entry_rows) != entry_count:
        raise ResearchIntegrityError("Ranking entry count changed")
    contribution_rows = _rows(
        session,
        select(*ranking_factor_contributions.c)
        .where(
            ranking_factor_contributions.c.ranking_snapshot_sha256 == row["ranking_snapshot_sha256"]
        )
        .order_by(
            ranking_factor_contributions.c.market,
            ranking_factor_contributions.c.short_code,
            ranking_factor_contributions.c.factor_id,
            ranking_factor_contributions.c.factor_version,
        )
        .limit(_MAX_RANKING_ENTRIES * 3 + 1),
    )
    if len(contribution_rows) != entry_count * 3:
        raise ResearchIntegrityError("Ranking contribution count or coverage changed")

    contributions_by_key: dict[tuple[str, str], list[FactorContribution]] = defaultdict(list)
    for contribution_row in contribution_rows:
        if contribution_row["factor_snapshot_sha256"] != factor.factor_snapshot_sha256:
            raise ResearchIntegrityError("Ranking contribution FactorSnapshot pin changed")
        contributions_by_key[
            (str(contribution_row["market"]), str(contribution_row["short_code"]))
        ].append(_contribution_from_row(contribution_row))

    observation_by_key = {
        (item.market.value, item.short_code, item.factor_id.value, item.factor_version): item
        for item in factor.observations
    }
    entries: list[RankingEntry] = []
    for entry_row in entry_rows:
        entry = _entry_from_row(entry_row)
        key = (entry.market.value, entry.short_code)
        persisted_contributions = tuple(
            sorted(
                contributions_by_key.pop(key, []),
                key=lambda item: item.normalized.factor_id.value,
            )
        )
        if entry.contributions != persisted_contributions:
            raise ResearchIntegrityError("Ranking entry and contribution rows disagree")
        for contribution in persisted_contributions:
            normalized = contribution.normalized
            observation = observation_by_key.get(
                (key[0], key[1], normalized.factor_id.value, normalized.factor_version)
            )
            if (
                observation is None
                or observation.observation_sha256 != normalized.source_factor_observation_sha256
                or observation.raw_value != normalized.raw_value
                or observation.standard_code != normalized.standard_code
            ):
                raise ResearchIntegrityError("Ranking contribution source observation changed")
        entries.append(entry)
    if contributions_by_key:
        raise ResearchIntegrityError("Ranking has contributions without an exact entry")

    try:
        snapshot = RankingSnapshot(
            research_run_id=row["research_run_id"],
            input_pin_sha256=str(row["input_pin_sha256"]),
            pinned_dataset=PinnedDatasetRef(
                dataset=DatasetVersionRef(
                    dataset_id=str(row["dataset_id"]),
                    dataset_version=str(row["dataset_version"]),
                ),
                manifest_sha256=str(row["manifest_sha256"]),
            ),
            universe=UniverseRef(
                universe_id=universe.universe_id,
                universe_version=universe.universe_version,
                as_of_date=universe.as_of_date,
                universe_sha256=universe.snapshot_sha256,
            ),
            as_of_date=row["as_of_date"],
            factor_snapshot_sha256=str(row["factor_snapshot_sha256"]),
            factor_set_sha256=str(row["factor_set_sha256"]),
            ranking_definition=ranking_definition,
            ranking_definition_sha256=str(row["ranking_definition_sha256"]),
            entries=tuple(entries),
        )
    except (ValidationError, TypeError, ValueError) as exc:
        raise ResearchIntegrityError(
            "Ranking entries do not match the persisted definition"
        ) from exc
    if snapshot.ranking_snapshot_sha256 != row["ranking_snapshot_sha256"]:
        raise ResearchIntegrityError("Ranking snapshot SHA changed")
    if row["publication_state"] != "PUBLISHED" or row["published_at"] is None:
        raise ResearchNotFound
    return snapshot


def _ranking_dataset_keys(row: RowData) -> tuple[tuple[str, str], ...]:
    return (
        (str(row["dataset_id"]), str(row["dataset_version"])),
        (str(row["factor_dataset_id"]), str(row["factor_dataset_version"])),
        (str(row["universe_source_dataset_id"]), str(row["universe_source_dataset_version"])),
    )


def _prepare_ranking_authority(
    session: Session,
    row: RowData,
) -> tuple[RankingDetail, UniverseDetail, FactorSnapshot, RankingSnapshot]:
    if not datasets_displayable(session, _ranking_dataset_keys(row), at=_now()):
        raise ResearchNotFound
    if row["manifest_sha256"] != row["ranking_dataset_manifest_sha256"]:
        raise ResearchIntegrityError("Ranking dataset manifest pin changed")
    if row["factor_manifest_sha256"] != row["factor_dataset_manifest_sha256"]:
        raise ResearchIntegrityError("FactorSnapshot dataset manifest pin changed")
    if row["universe_source_manifest_sha256"] != row["universe_dataset_manifest_sha256"]:
        raise ResearchIntegrityError("Universe dataset manifest pin changed")
    if (
        row["dataset_id"] != row["factor_dataset_id"]
        or row["dataset_version"] != row["factor_dataset_version"]
        or row["manifest_sha256"] != row["factor_manifest_sha256"]
        or row["factor_dataset_id"] != row["universe_source_dataset_id"]
        or row["factor_dataset_version"] != row["universe_source_dataset_version"]
        or row["factor_manifest_sha256"] != row["universe_source_manifest_sha256"]
    ):
        raise ResearchIntegrityError("Ranking lineage dataset pins are inconsistent")
    for bytes_key, sha_key in (
        ("ranking_dataset_canonical_manifest", "manifest_sha256"),
        ("factor_dataset_canonical_manifest", "factor_manifest_sha256"),
        ("universe_dataset_canonical_manifest", "universe_source_manifest_sha256"),
    ):
        if not _dataset_manifest_valid(row, bytes_key=bytes_key, sha_key=sha_key):
            raise ResearchIntegrityError("persisted dataset manifest failed integrity checks")

    universe_sha = str(row["universe_sha256"])
    universe = get_universe_detail(session, universe_sha)
    factor = _factor_snapshot_integrity(session, row, universe)
    snapshot = _verify_ranking_snapshot(session, row, universe, factor)
    detail = RankingDetail(
        snapshot_sha256=str(row["ranking_snapshot_sha256"]),
        ranking_id=str(row["ranking_id"]),
        ranking_version=str(row["ranking_version"]),
        as_of_date=row["as_of_date"],
        published_at=row["published_at"],
        universe_snapshot_sha256=universe_sha,
        factor_snapshot_sha256=str(row["factor_snapshot_sha256"]),
        bounded_grade=str(row["ranking_bounded_grade"]),
        ranking_definition_sha256=str(row["ranking_definition_sha256"]),
        factor_set_id=str(row["factor_set_id"]),
        factor_set_version=str(row["factor_set_version"]),
        dataset_id=str(row["dataset_id"]),
        dataset_version=str(row["dataset_version"]),
        manifest_sha256=str(row["manifest_sha256"]),
        factor_dataset_id=str(row["factor_dataset_id"]),
        factor_dataset_version=str(row["factor_dataset_version"]),
        factor_manifest_sha256=str(row["factor_manifest_sha256"]),
        universe_dataset_id=universe.source_dataset_id,
        universe_dataset_version=universe.source_dataset_version,
        universe_manifest_sha256=universe.source_manifest_sha256,
    )
    return detail, universe, factor, snapshot
