"""Exact, read-only Sector / Regime publication and child-page validation."""

from __future__ import annotations

import hashlib
import re
from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import and_, select
from sqlalchemy.engine.row import RowMapping
from sqlalchemy.orm import Session

from core.market_data.canonical import canonical_json_bytes
from core.market_data.persistence import (
    dataset_versions,
    sector_assignments,
    sector_breadth_observations,
    sector_exposures,
    sector_regime_snapshots,
)
from core.market_data.sector_regime import (
    BreadthObservation,
    SectorAssignment,
    SectorExposure,
    SectorRegimeDefinition,
    SectorRegimeSnapshot,
)
from core.read_models.research_common import (
    _MAX_HISTORY,
    _MAX_RANKING_ENTRIES,
    ExactRationalValue,
    ResearchIntegrityError,
    ResearchNotFound,
    RowData,
    SignedExactRationalValue,
    _as_bytes,
    _as_count,
    _canonical_model,
    _cursor_decode,
    _cursor_encode,
    _normalized_text,
    _now,
    _require_sha,
    _rows,
    _same,
)
from core.read_models.research_ranking_validation import (
    _prepare_ranking_authority,
    _ranking_rows,
)
from core.read_models.rights import datasets_displayable

_SHA256 = re.compile(r"^[0-9a-f]{64}$")
_MAX_SECTOR_CHILDREN = _MAX_RANKING_ENTRIES


class SectorHistoryItem(BaseModel):
    model_config = ConfigDict(frozen=True)

    snapshot_sha256: str = Field(pattern=_SHA256.pattern)
    ranking_snapshot_sha256: str = Field(pattern=_SHA256.pattern)
    definition_id: str
    definition_version: str
    as_of_date: date
    published_at: datetime
    result_grade: Literal["BOUNDED_SECTOR_REGIME_RESEARCH"]


class SectorHistory(BaseModel):
    model_config = ConfigDict(frozen=True)

    items: tuple[SectorHistoryItem, ...]


class SectorBreadthSummaryValue(BaseModel):
    model_config = ConfigDict(frozen=True)

    advancing_count: str = Field(pattern=r"^(0|[1-9][0-9]*)$")
    unchanged_count: str = Field(pattern=r"^(0|[1-9][0-9]*)$")
    declining_count: str = Field(pattern=r"^(0|[1-9][0-9]*)$")
    net_breadth: SignedExactRationalValue
    positive_threshold: ExactRationalValue
    negative_threshold: SignedExactRationalValue
    regime_classification: Literal["POSITIVE_BREADTH", "MIXED_BREADTH", "NEGATIVE_BREADTH"]


class SectorDetail(BaseModel):
    model_config = ConfigDict(frozen=True)

    sector_regime_snapshot_sha256: str = Field(pattern=_SHA256.pattern)
    ranking_snapshot_sha256: str = Field(pattern=_SHA256.pattern)
    definition_id: str
    definition_version: str
    definition_sha256: str = Field(pattern=_SHA256.pattern)
    as_of_date: date
    published_at: datetime
    result_grade: Literal["BOUNDED_SECTOR_REGIME_RESEARCH"]
    dataset_id: str
    dataset_version: str
    manifest_sha256: str = Field(pattern=_SHA256.pattern)
    breadth: SectorBreadthSummaryValue


class SectorAssignmentValue(BaseModel):
    model_config = ConfigDict(frozen=True)

    market: Literal["KOSPI", "KOSDAQ"]
    short_code: str
    standard_code: str
    source_sector_label: str
    ranking_entry_sha256: str = Field(pattern=_SHA256.pattern)


class SectorAssignmentPage(BaseModel):
    model_config = ConfigDict(frozen=True)

    items: tuple[SectorAssignmentValue, ...]
    next_cursor: str | None


class SectorExposureValue(BaseModel):
    model_config = ConfigDict(frozen=True)

    source_sector_label: str
    member_count: str = Field(pattern=r"^[1-9][0-9]*$")
    member_share: ExactRationalValue
    threshold: ExactRationalValue
    threshold_status: Literal["AT_OR_BELOW_THRESHOLD", "ABOVE_THRESHOLD"]


class SectorExposurePage(BaseModel):
    model_config = ConfigDict(frozen=True)

    items: tuple[SectorExposureValue, ...]
    next_cursor: str | None


def _sector_rows(
    session: Session,
    *,
    snapshot_sha256: str | None = None,
    limit: int | None = None,
    definition_id: str | None = None,
    definition_version: str | None = None,
    ranking_snapshot_sha256: str | None = None,
    as_of_date: date | None = None,
) -> list[RowMapping]:
    sector_dataset = dataset_versions.alias("sector_dataset")
    joined = sector_regime_snapshots.join(
        sector_dataset,
        and_(
            sector_regime_snapshots.c.dataset_id == sector_dataset.c.dataset_id,
            sector_regime_snapshots.c.dataset_version == sector_dataset.c.dataset_version,
        ),
    )
    columns = [
        *[column.label(f"sector_{column.name}") for column in sector_regime_snapshots.c],
        sector_dataset.c.manifest_sha256.label("sector_dataset_manifest_sha256"),
        sector_dataset.c.publication_state.label("sector_dataset_publication_state"),
        sector_dataset.c.canonical_manifest.label("sector_dataset_canonical_manifest"),
    ]
    statement = (
        select(*columns)
        .select_from(joined)
        .where(
            sector_regime_snapshots.c.publication_state == "PUBLISHED",
            sector_dataset.c.publication_state == "PUBLISHED",
        )
    )
    if snapshot_sha256 is not None:
        statement = statement.where(
            sector_regime_snapshots.c.sector_regime_snapshot_sha256 == snapshot_sha256
        )
    if definition_id is not None:
        statement = statement.where(sector_regime_snapshots.c.definition_id == definition_id)
    if definition_version is not None:
        statement = statement.where(
            sector_regime_snapshots.c.definition_version == definition_version
        )
    if ranking_snapshot_sha256 is not None:
        statement = statement.where(
            sector_regime_snapshots.c.ranking_snapshot_sha256 == ranking_snapshot_sha256
        )
    if as_of_date is not None:
        statement = statement.where(sector_regime_snapshots.c.as_of_date == as_of_date)
    statement = statement.order_by(
        sector_regime_snapshots.c.as_of_date.desc(),
        sector_regime_snapshots.c.published_at.desc(),
        sector_regime_snapshots.c.sector_regime_snapshot_sha256.asc(),
    )
    if limit is not None:
        statement = statement.limit(limit)
    return _rows(session, statement)


def _parse_child(
    payload: bytes,
    *,
    wrapper_field: str,
    hash_field: str,
    contract: type[SectorAssignment] | type[SectorExposure] | type[BreadthObservation],
) -> SectorAssignment | SectorExposure | BreadthObservation:
    from core.market_data.canonical import decode_canonical_json_bytes

    wrapper = decode_canonical_json_bytes(payload)
    if (
        not isinstance(wrapper, dict)
        or set(wrapper) != {wrapper_field, hash_field}
        or not isinstance(wrapper[hash_field], str)
    ):
        raise ResearchIntegrityError("Sector / Regime child wrapper is invalid")
    child = _canonical_model(canonical_json_bytes(wrapper[wrapper_field]), contract)
    expected = {wrapper_field: child, hash_field: getattr(child, hash_field)}
    if canonical_json_bytes(expected) != payload:
        raise ResearchIntegrityError("Sector / Regime child hash or canonical encoding changed")
    if getattr(child, hash_field) != wrapper[hash_field]:
        raise ResearchIntegrityError("Sector / Regime child digest differs from its model")
    return child


def _verify_assignments(
    session: Session,
    snapshot: SectorRegimeSnapshot,
) -> tuple[SectorAssignment, ...]:
    rows = _rows(
        session,
        select(*sector_assignments.c)
        .where(
            sector_assignments.c.sector_regime_snapshot_sha256
            == snapshot.sector_regime_snapshot_sha256
        )
        .order_by(sector_assignments.c.market, sector_assignments.c.short_code)
        .limit(_MAX_SECTOR_CHILDREN + 1),
    )
    if len(rows) > _MAX_SECTOR_CHILDREN or len(rows) != len(snapshot.assignments):
        raise ResearchIntegrityError("Sector assignment count differs from the complete snapshot")
    children: list[SectorAssignment] = []
    for row in rows:
        item = _parse_child(
            _as_bytes(row["canonical_assignment"]),
            wrapper_field="assignment",
            hash_field="assignment_sha256",
            contract=SectorAssignment,
        )
        if not isinstance(item, SectorAssignment):
            raise ResearchIntegrityError("Sector assignment model is invalid")
        expected: dict[str, object] = {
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
        }
        if any(not _same(row[key], value) for key, value in expected.items()):
            raise ResearchIntegrityError("Sector assignment columns differ from canonical data")
        children.append(item)
    result = tuple(children)
    if result != snapshot.assignments:
        raise ResearchIntegrityError("Sector assignments differ from the complete snapshot")
    return result


def _verify_exposures(
    session: Session,
    snapshot: SectorRegimeSnapshot,
) -> tuple[SectorExposure, ...]:
    rows = _rows(
        session,
        select(*sector_exposures.c)
        .where(
            sector_exposures.c.sector_regime_snapshot_sha256
            == snapshot.sector_regime_snapshot_sha256
        )
        .order_by(sector_exposures.c.source_sector_label)
        .limit(_MAX_SECTOR_CHILDREN + 1),
    )
    if len(rows) > _MAX_SECTOR_CHILDREN or len(rows) != len(snapshot.exposures):
        raise ResearchIntegrityError("Sector exposure count differs from the complete snapshot")
    children: list[SectorExposure] = []
    for row in rows:
        item = _parse_child(
            _as_bytes(row["canonical_exposure"]),
            wrapper_field="exposure",
            hash_field="exposure_sha256",
            contract=SectorExposure,
        )
        if not isinstance(item, SectorExposure):
            raise ResearchIntegrityError("Sector exposure model is invalid")
        expected: dict[str, object] = {
            "sector_regime_snapshot_sha256": snapshot.sector_regime_snapshot_sha256,
            "source_sector_label": item.source_sector_label,
            "member_count": item.member_count,
            "share_numerator": str(item.member_share.numerator),
            "share_denominator": str(item.member_share.denominator),
            "threshold_numerator": str(item.threshold.numerator),
            "threshold_denominator": str(item.threshold.denominator),
            "threshold_status": item.threshold_status.value,
            "exposure_sha256": item.exposure_sha256,
        }
        if any(not _same(row[key], value) for key, value in expected.items()):
            raise ResearchIntegrityError("Sector exposure columns differ from canonical data")
        children.append(item)
    children.sort(key=lambda item: item.source_sector_label)
    result = tuple(children)
    if result != snapshot.exposures:
        raise ResearchIntegrityError("Sector exposures differ from the complete snapshot")
    return result


def _verify_breadth(
    session: Session,
    snapshot: SectorRegimeSnapshot,
) -> tuple[BreadthObservation, ...]:
    rows = _rows(
        session,
        select(*sector_breadth_observations.c)
        .where(
            sector_breadth_observations.c.sector_regime_snapshot_sha256
            == snapshot.sector_regime_snapshot_sha256
        )
        .order_by(
            sector_breadth_observations.c.market,
            sector_breadth_observations.c.short_code,
        )
        .limit(_MAX_SECTOR_CHILDREN + 1),
    )
    if len(rows) > _MAX_SECTOR_CHILDREN or len(rows) != len(snapshot.breadth_observations):
        raise ResearchIntegrityError("Breadth count differs from the complete snapshot")
    children: list[BreadthObservation] = []
    for row in rows:
        item = _parse_child(
            _as_bytes(row["canonical_observation"]),
            wrapper_field="observation",
            hash_field="observation_sha256",
            contract=BreadthObservation,
        )
        if not isinstance(item, BreadthObservation):
            raise ResearchIntegrityError("Breadth observation model is invalid")
        expected: dict[str, object] = {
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
        }
        if any(not _same(row[key], value) for key, value in expected.items()):
            raise ResearchIntegrityError("Breadth columns differ from canonical data")
        children.append(item)
    result = tuple(children)
    if result != snapshot.breadth_observations:
        raise ResearchIntegrityError("Breadth observations differ from the complete snapshot")
    return result


def _verify_sector_authority(
    session: Session,
    row: RowData,
) -> tuple[
    SectorDetail, SectorRegimeSnapshot, tuple[SectorAssignment, ...], tuple[SectorExposure, ...]
]:
    sector_sha = str(row["sector_sector_regime_snapshot_sha256"])
    ranking_sha = str(row["sector_ranking_snapshot_sha256"])
    _require_sha(sector_sha)
    _require_sha(ranking_sha)
    if row["sector_published_at"] is None or row["sector_dataset_publication_state"] != "PUBLISHED":
        raise ResearchNotFound
    if row["sector_manifest_sha256"] != row["sector_dataset_manifest_sha256"]:
        raise ResearchIntegrityError("Sector / Regime dataset manifest pin changed")
    try:
        manifest = _as_bytes(row["sector_dataset_canonical_manifest"])
        from core.market_data.canonical import decode_canonical_json_bytes

        if canonical_json_bytes(decode_canonical_json_bytes(manifest)) != manifest:
            raise ValueError("manifest is not canonical")
        if hashlib.sha256(manifest).hexdigest() != row["sector_manifest_sha256"]:
            raise ValueError("manifest digest changed")
    except (TypeError, ValueError, RecursionError) as exc:
        raise ResearchIntegrityError("Sector / Regime manifest failed integrity checks") from exc
    if not datasets_displayable(
        session,
        ((str(row["sector_dataset_id"]), str(row["sector_dataset_version"])),),
        at=_now(),
    ):
        raise ResearchNotFound

    ranking_rows = _ranking_rows(session, snapshot_sha256=ranking_sha, limit=1)
    if not ranking_rows:
        raise ResearchNotFound
    ranking_detail, _, _, ranking = _prepare_ranking_authority(session, ranking_rows[0])
    if (
        str(row["sector_dataset_id"]) != ranking_detail.dataset_id
        or str(row["sector_dataset_version"]) != ranking_detail.dataset_version
        or str(row["sector_manifest_sha256"]) != ranking_detail.manifest_sha256
        or row["sector_research_run_id"] != ranking.research_run_id
        or row["sector_input_pin_sha256"] != ranking.input_pin_sha256
        or str(row["sector_universe_id"]) != ranking.universe.universe_id
        or str(row["sector_universe_version"]) != ranking.universe.universe_version
        or row["sector_universe_sha256"] != ranking.universe.universe_sha256
        or row["sector_as_of_date"] != ranking.as_of_date
    ):
        raise ResearchIntegrityError("Sector / Regime does not match its exact Ranking lineage")

    definition = _canonical_model(
        _as_bytes(row["sector_canonical_definition"]), SectorRegimeDefinition
    )
    if (
        definition.definition_id != row["sector_definition_id"]
        or definition.definition_version != row["sector_definition_version"]
        or definition.definition_sha256 != row["sector_definition_sha256"]
    ):
        raise ResearchIntegrityError("Sector / Regime definition metadata changed")
    snapshot = _canonical_model(_as_bytes(row["sector_canonical_snapshot"]), SectorRegimeSnapshot)
    if (
        snapshot.sector_regime_snapshot_sha256 != sector_sha
        or snapshot.ranking_snapshot_sha256 != ranking_sha
        or snapshot.definition != definition
        or snapshot.definition_sha256 != definition.definition_sha256
        or snapshot.research_run_id != ranking.research_run_id
        or snapshot.input_pin_sha256 != ranking.input_pin_sha256
        or snapshot.dataset_id != ranking_detail.dataset_id
        or snapshot.dataset_version != ranking_detail.dataset_version
        or snapshot.manifest_sha256 != ranking_detail.manifest_sha256
        or snapshot.universe_id != ranking.universe.universe_id
        or snapshot.universe_version != ranking.universe.universe_version
        or snapshot.universe_sha256 != ranking.universe.universe_sha256
        or snapshot.as_of_date != ranking.as_of_date
        or row["sector_materialization_sha256"] != snapshot.materialization_sha256
        or row["sector_result_grade"] != snapshot.result_grade
    ):
        raise ResearchIntegrityError("Sector / Regime canonical snapshot differs from its parent")

    assignment_items = _verify_assignments(session, snapshot)
    exposure_items = _verify_exposures(session, snapshot)
    breadth_items = _verify_breadth(session, snapshot)
    if (
        _as_count(row["sector_assignment_count"]) != len(assignment_items)
        or _as_count(row["sector_exposure_count"]) != len(exposure_items)
        or len(breadth_items) != len(ranking.entries)
        or len(assignment_items) != len(ranking.entries)
    ):
        raise ResearchIntegrityError("Sector / Regime child counts do not cover Ranking membership")
    ranking_members = {(item.market.value, item.short_code): item for item in ranking.entries}
    assignment_by_key = {(item.market.value, item.short_code): item for item in assignment_items}
    breadth_by_key = {(item.market.value, item.short_code): item for item in breadth_items}
    if set(assignment_by_key) != set(ranking_members) or set(breadth_by_key) != set(
        ranking_members
    ):
        raise ResearchIntegrityError(
            "Sector / Regime child keys differ from exact Ranking membership"
        )
    for key, member in ranking_members.items():
        assignment = assignment_by_key[key]
        breadth = breadth_by_key[key]
        if (
            assignment.ranking_entry_sha256 != member.entry_sha256
            or breadth.ranking_entry_sha256 != member.entry_sha256
        ):
            raise ResearchIntegrityError("Sector / Regime child Ranking entry pin changed")

    expected_columns: dict[str, object] = {
        "sector_regime_snapshot_sha256": sector_sha,
        "ranking_snapshot_sha256": ranking_sha,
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
        "definition_sha256": definition.definition_sha256,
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
        "assignment_count": len(assignment_items),
        "exposure_count": len(exposure_items),
        "advancing_count": snapshot.breadth.advancing_count,
        "unchanged_count": snapshot.breadth.unchanged_count,
        "declining_count": snapshot.breadth.declining_count,
        "net_breadth_numerator": str(snapshot.breadth.net_breadth.numerator),
        "net_breadth_denominator": str(snapshot.breadth.net_breadth.denominator),
        "regime_classification": snapshot.breadth.classification.value,
        "result_grade": snapshot.result_grade,
        "canonical_snapshot": _as_bytes(row["sector_canonical_snapshot"]),
        "publication_state": "PUBLISHED",
    }
    if any(not _same(row[f"sector_{key}"], value) for key, value in expected_columns.items()):
        raise ResearchIntegrityError(
            "Sector / Regime header columns differ from canonical snapshot"
        )

    detail = SectorDetail(
        sector_regime_snapshot_sha256=sector_sha,
        ranking_snapshot_sha256=ranking_sha,
        definition_id=definition.definition_id,
        definition_version=definition.definition_version,
        definition_sha256=definition.definition_sha256,
        as_of_date=snapshot.as_of_date,
        published_at=row["sector_published_at"],
        result_grade=snapshot.result_grade,
        dataset_id=snapshot.dataset_id,
        dataset_version=snapshot.dataset_version,
        manifest_sha256=snapshot.manifest_sha256,
        breadth=SectorBreadthSummaryValue(
            advancing_count=str(snapshot.breadth.advancing_count),
            unchanged_count=str(snapshot.breadth.unchanged_count),
            declining_count=str(snapshot.breadth.declining_count),
            net_breadth=SignedExactRationalValue(
                numerator=str(snapshot.breadth.net_breadth.numerator),
                denominator=str(snapshot.breadth.net_breadth.denominator),
            ),
            positive_threshold=ExactRationalValue(
                numerator=str(snapshot.breadth.positive_threshold.numerator),
                denominator=str(snapshot.breadth.positive_threshold.denominator),
            ),
            negative_threshold=SignedExactRationalValue(
                numerator=str(snapshot.breadth.negative_threshold.numerator),
                denominator=str(snapshot.breadth.negative_threshold.denominator),
            ),
            regime_classification=snapshot.breadth.classification.value,
        ),
    )
    return detail, snapshot, assignment_items, exposure_items


def get_sector_regime_history(
    session: Session,
    *,
    limit: int = 25,
    definition_id: str | None = None,
    definition_version: str | None = None,
    ranking_snapshot_sha256: str | None = None,
    as_of_date: date | None = None,
) -> SectorHistory:
    if not 1 <= limit <= _MAX_HISTORY:
        raise ValueError("history limit is outside the supported bound")
    definition_id = _normalized_text(definition_id)
    definition_version = _normalized_text(definition_version)
    if ranking_snapshot_sha256 is not None and not _SHA256.fullmatch(ranking_snapshot_sha256):
        raise ValueError("Ranking SHA must be lowercase SHA-256 hex")
    rows = _sector_rows(
        session,
        limit=limit,
        definition_id=definition_id,
        definition_version=definition_version,
        ranking_snapshot_sha256=ranking_snapshot_sha256,
        as_of_date=as_of_date,
    )
    if not rows:
        return SectorHistory(items=())
    if sum(_as_count(row["sector_assignment_count"]) for row in rows) > _MAX_SECTOR_CHILDREN:
        raise ResearchIntegrityError("Sector / Regime history exceeds the read integrity bound")
    dataset_keys = tuple(
        (str(row["sector_dataset_id"]), str(row["sector_dataset_version"])) for row in rows
    )
    if not datasets_displayable(session, dataset_keys, at=_now()):
        return SectorHistory(items=())
    verified = [_verify_sector_authority(session, row)[0] for row in rows]
    return SectorHistory(
        items=tuple(
            SectorHistoryItem(
                snapshot_sha256=item.sector_regime_snapshot_sha256,
                ranking_snapshot_sha256=item.ranking_snapshot_sha256,
                definition_id=item.definition_id,
                definition_version=item.definition_version,
                as_of_date=item.as_of_date,
                published_at=item.published_at,
                result_grade=item.result_grade,
            )
            for item in verified
        )
    )


def get_sector_regime_detail(session: Session, snapshot_sha256: str) -> SectorDetail:
    if not _SHA256.fullmatch(snapshot_sha256):
        raise ValueError("snapshot SHA must be lowercase SHA-256 hex")
    rows = _sector_rows(session, snapshot_sha256=snapshot_sha256, limit=1)
    if not rows:
        raise ResearchNotFound
    return _verify_sector_authority(session, rows[0])[0]


def _require_exact_label(value: str | None) -> str | None:
    if value is not None and (not value.strip() or len(value) > 300):
        raise ValueError("source_sector_label must be a nonblank exact label")
    return value


def get_sector_regime_assignments(
    session: Session,
    snapshot_sha256: str,
    *,
    limit: int = 25,
    cursor: str | None = None,
    market: str | None = None,
    short_code: str | None = None,
    source_sector_label: str | None = None,
) -> SectorAssignmentPage:
    if not 1 <= limit <= 100:
        raise ValueError("page limit is outside the supported bound")
    if not _SHA256.fullmatch(snapshot_sha256):
        raise ValueError("snapshot SHA must be lowercase SHA-256 hex")
    market = _normalized_text(market, upper=True)
    short_code = _normalized_text(short_code)
    source_sector_label = _require_exact_label(source_sector_label)
    filters: dict[str, object] = {
        "market": market,
        "short_code": short_code,
        "source_sector_label": source_sector_label,
    }
    last = _cursor_decode(cursor, parent_sha=snapshot_sha256, filters=filters, last_length=2)
    rows = _sector_rows(session, snapshot_sha256=snapshot_sha256, limit=1)
    if not rows:
        raise ResearchNotFound
    _, _, assignments, _ = _verify_sector_authority(session, rows[0])
    selected = [
        item
        for item in assignments
        if (market is None or item.market.value == market)
        and (short_code is None or item.short_code == short_code)
        and (source_sector_label is None or item.source_sector_label == source_sector_label)
    ]
    selected.sort(key=lambda item: (item.market.value, item.short_code))
    if last is not None:
        keys = {(item.market.value, item.short_code) for item in selected}
        if tuple(last) not in keys:
            raise ValueError("cursor ordering key is not in this filtered collection")
        selected = [item for item in selected if (item.market.value, item.short_code) > tuple(last)]
    visible = selected[: limit + 1]
    has_more = len(visible) > limit
    page = visible[:limit]
    next_cursor = None
    if has_more and page:
        tail = page[-1]
        next_cursor = _cursor_encode(snapshot_sha256, filters, [tail.market.value, tail.short_code])
    return SectorAssignmentPage(
        items=tuple(
            SectorAssignmentValue(
                market=item.market.value,
                short_code=item.short_code,
                standard_code=item.standard_code,
                source_sector_label=item.source_sector_label,
                ranking_entry_sha256=item.ranking_entry_sha256,
            )
            for item in page
        ),
        next_cursor=next_cursor,
    )


def get_sector_regime_exposures(
    session: Session,
    snapshot_sha256: str,
    *,
    limit: int = 25,
    cursor: str | None = None,
    source_sector_label: str | None = None,
) -> SectorExposurePage:
    if not 1 <= limit <= 100:
        raise ValueError("page limit is outside the supported bound")
    if not _SHA256.fullmatch(snapshot_sha256):
        raise ValueError("snapshot SHA must be lowercase SHA-256 hex")
    source_sector_label = _require_exact_label(source_sector_label)
    filters: dict[str, object] = {"source_sector_label": source_sector_label}
    last = _cursor_decode(cursor, parent_sha=snapshot_sha256, filters=filters, last_length=1)
    rows = _sector_rows(session, snapshot_sha256=snapshot_sha256, limit=1)
    if not rows:
        raise ResearchNotFound
    _, _, _, exposures = _verify_sector_authority(session, rows[0])
    selected = [
        item
        for item in exposures
        if source_sector_label is None or item.source_sector_label == source_sector_label
    ]
    selected.sort(key=lambda item: item.source_sector_label)
    if last is not None:
        labels = {item.source_sector_label for item in selected}
        if last[0] not in labels:
            raise ValueError("cursor ordering key is not in this filtered collection")
        selected = [item for item in selected if item.source_sector_label > last[0]]
    visible = selected[: limit + 1]
    has_more = len(visible) > limit
    page = visible[:limit]
    next_cursor = None
    if has_more and page:
        next_cursor = _cursor_encode(snapshot_sha256, filters, [page[-1].source_sector_label])
    return SectorExposurePage(
        items=tuple(
            SectorExposureValue(
                source_sector_label=item.source_sector_label,
                member_count=str(item.member_count),
                member_share=ExactRationalValue(
                    numerator=str(item.member_share.numerator),
                    denominator=str(item.member_share.denominator),
                ),
                threshold=ExactRationalValue(
                    numerator=str(item.threshold.numerator),
                    denominator=str(item.threshold.denominator),
                ),
                threshold_status=item.threshold_status.value,
            )
            for item in page
        ),
        next_cursor=next_cursor,
    )


__all__ = [
    "SectorAssignmentPage",
    "SectorAssignmentValue",
    "SectorBreadthSummaryValue",
    "SectorDetail",
    "SectorExposurePage",
    "SectorExposureValue",
    "SectorHistory",
    "SectorHistoryItem",
    "get_sector_regime_assignments",
    "get_sector_regime_detail",
    "get_sector_regime_exposures",
    "get_sector_regime_history",
]
