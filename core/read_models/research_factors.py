"""Exact, read-only FactorSnapshot history, detail, and observation pages."""

from __future__ import annotations

import re
from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import and_, select
from sqlalchemy.engine.row import RowMapping
from sqlalchemy.orm import Session

from core.market_data.factors import FACTOR_SET_V1, FactorObservation, FactorSnapshot
from core.market_data.persistence import dataset_versions, factor_snapshots, universe_snapshots
from core.read_models.research_common import (
    _MAX_HISTORY,
    ResearchIntegrityError,
    ResearchNotFound,
    RowData,
    _as_count,
    _cursor_decode,
    _cursor_encode,
    _normalized_text,
    _now,
    _require_sha,
    _rows,
)
from core.read_models.research_ranking_validation import (
    _dataset_manifest_valid,
    _factor_snapshot_integrity,
)
from core.read_models.research_universes import (
    _get_universe_row,
    _universe_dto,
    _universe_header,
    _verify_universe_dataset_manifest,
    _verify_universe_snapshot,
)
from core.read_models.rights import datasets_displayable

_SHA256 = re.compile(r"^[0-9a-f]{64}$")
_FACTOR_IDS = {item.factor_id.value for item in FACTOR_SET_V1.factors}
_MAX_HISTORY_FACTOR_OBSERVATIONS = 150_000


class FactorHistoryItem(BaseModel):
    model_config = ConfigDict(frozen=True)

    snapshot_sha256: str = Field(pattern=_SHA256.pattern)
    factor_set_id: str
    factor_set_version: str
    as_of_date: date
    published_at: datetime
    universe_snapshot_sha256: str = Field(pattern=_SHA256.pattern)
    bounded_grade: str


class FactorHistory(BaseModel):
    model_config = ConfigDict(frozen=True)

    items: tuple[FactorHistoryItem, ...]


class FactorDetail(FactorHistoryItem):
    dataset_id: str
    dataset_version: str
    manifest_sha256: str = Field(pattern=_SHA256.pattern)


class FactorObservationValue(BaseModel):
    model_config = ConfigDict(frozen=True)

    market: Literal["KOSPI", "KOSDAQ"]
    short_code: str
    factor_id: Literal["SIZE_MARKET_CAP_RAW", "LIQUIDITY_TRADING_VALUE_RAW", "ACTIVITY_VOLUME_RAW"]
    factor_version: str
    source_metric: Literal["MARKET_CAP", "TRADING_VALUE", "VOLUME"]
    raw_value: str = Field(pattern=r"^(0|[1-9][0-9]*)$")
    unit: Literal["KRW", "SHARES"]
    factor_definition_sha256: str = Field(pattern=_SHA256.pattern)
    observation_sha256: str = Field(pattern=_SHA256.pattern)


class FactorObservationPage(BaseModel):
    model_config = ConfigDict(frozen=True)

    items: tuple[FactorObservationValue, ...]
    next_cursor: str | None


def _factor_rows(
    session: Session,
    *,
    snapshot_sha256: str | None = None,
    limit: int | None = None,
    factor_set_id: str | None = None,
    factor_set_version: str | None = None,
    universe_sha256: str | None = None,
    as_of_date: date | None = None,
) -> list[RowMapping]:
    factor_dataset = dataset_versions.alias("factor_dataset")
    universe_dataset = dataset_versions.alias("universe_dataset")
    joined = (
        factor_snapshots.join(
            universe_snapshots,
            and_(
                factor_snapshots.c.universe_id == universe_snapshots.c.universe_id,
                factor_snapshots.c.universe_version == universe_snapshots.c.universe_version,
                factor_snapshots.c.as_of_date == universe_snapshots.c.as_of_date,
                factor_snapshots.c.universe_sha256 == universe_snapshots.c.universe_sha256,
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
    columns = [
        *[column.label(f"factor_{column.name}") for column in factor_snapshots.c],
        *[column.label(f"universe_{column.name}") for column in universe_snapshots.c],
        factor_dataset.c.manifest_sha256.label("factor_dataset_manifest_sha256"),
        factor_dataset.c.publication_state.label("factor_dataset_publication_state"),
        factor_dataset.c.research_grade.label("factor_bounded_grade"),
        factor_dataset.c.canonical_manifest.label("factor_dataset_canonical_manifest"),
        universe_dataset.c.manifest_sha256.label("universe_dataset_manifest_sha256"),
        universe_dataset.c.publication_state.label("universe_dataset_publication_state"),
        universe_dataset.c.canonical_manifest.label("universe_dataset_canonical_manifest"),
    ]
    statement = (
        select(*columns)
        .select_from(joined)
        .where(
            factor_snapshots.c.publication_state == "PUBLISHED",
            universe_snapshots.c.publication_state == "PUBLISHED",
            factor_dataset.c.publication_state == "PUBLISHED",
            universe_dataset.c.publication_state == "PUBLISHED",
        )
    )
    if snapshot_sha256 is not None:
        statement = statement.where(factor_snapshots.c.factor_snapshot_sha256 == snapshot_sha256)
    if factor_set_id is not None:
        statement = statement.where(factor_snapshots.c.factor_set_id == factor_set_id)
    if factor_set_version is not None:
        statement = statement.where(factor_snapshots.c.factor_set_version == factor_set_version)
    if universe_sha256 is not None:
        statement = statement.where(factor_snapshots.c.universe_sha256 == universe_sha256)
    if as_of_date is not None:
        statement = statement.where(factor_snapshots.c.as_of_date == as_of_date)
    statement = statement.order_by(
        factor_snapshots.c.as_of_date.desc(),
        factor_snapshots.c.published_at.desc(),
        factor_snapshots.c.factor_snapshot_sha256.asc(),
    )
    if limit is not None:
        statement = statement.limit(limit)
    return _rows(session, statement)


def _verify_factor_authority(
    session: Session,
    row: RowData,
) -> tuple[FactorDetail, FactorSnapshot]:
    factor_sha = str(row["factor_factor_snapshot_sha256"])
    universe_sha = str(row["factor_universe_sha256"])
    _require_sha(factor_sha)
    _require_sha(universe_sha)
    if row["factor_publication_state"] != "PUBLISHED" or row["factor_published_at"] is None:
        raise ResearchNotFound
    if (
        row["factor_dataset_publication_state"] != "PUBLISHED"
        or row["universe_dataset_publication_state"] != "PUBLISHED"
    ):
        raise ResearchNotFound
    if not datasets_displayable(
        session,
        (
            (str(row["factor_dataset_id"]), str(row["factor_dataset_version"])),
            (str(row["universe_source_dataset_id"]), str(row["universe_source_dataset_version"])),
        ),
        at=_now(),
    ):
        raise ResearchNotFound
    if (
        row["factor_manifest_sha256"] != row["factor_dataset_manifest_sha256"]
        or row["universe_source_manifest_sha256"] != row["universe_dataset_manifest_sha256"]
    ):
        raise ResearchIntegrityError("FactorSnapshot dataset manifest pin changed")
    if not _dataset_manifest_valid(
        row,
        bytes_key="factor_dataset_canonical_manifest",
        sha_key="factor_manifest_sha256",
    ) or not _dataset_manifest_valid(
        row,
        bytes_key="universe_dataset_canonical_manifest",
        sha_key="universe_source_manifest_sha256",
    ):
        raise ResearchIntegrityError("FactorSnapshot lineage manifest failed integrity checks")

    universe_row = _get_universe_row(session, universe_sha, include_canonical_manifest=True)
    _verify_universe_dataset_manifest(universe_row)
    universe_definition = _universe_header(universe_row)
    universe_snapshot, universe_decisions = _verify_universe_snapshot(
        session, universe_row, universe_definition
    )
    universe = _universe_dto(universe_row)
    factor_snapshot = _factor_snapshot_integrity(session, row, universe)

    included_by_key = {
        (item.market.value, item.short_code): item
        for item in universe_snapshot.decisions
        if item.status.value == "INCLUDED"
    }
    observations_by_key: dict[tuple[str, str], list[FactorObservation]] = {}
    for observation in factor_snapshot.observations:
        key = (observation.market.value, observation.short_code)
        observations_by_key.setdefault(key, []).append(observation)
    if set(observations_by_key) != set(included_by_key):
        raise ResearchIntegrityError(
            "Factor observations do not exactly cover included Universe members"
        )
    if len(universe_decisions) != len(universe_snapshot.decisions):
        raise ResearchIntegrityError("Universe child verification was incomplete")
    for key, items in observations_by_key.items():
        decision = included_by_key[key]
        if len(items) != len(FACTOR_SET_V1.factors) or any(
            item.standard_code != decision.standard_code
            or item.universe_decision_sha256 != decision.decision_sha256
            or item.source_evidence_sha256 != decision.evidence_sha256
            for item in items
        ):
            raise ResearchIntegrityError(
                "Factor observation differs from its exact Universe decision"
            )

    detail = FactorDetail(
        snapshot_sha256=factor_sha,
        factor_set_id=str(row["factor_factor_set_id"]),
        factor_set_version=str(row["factor_factor_set_version"]),
        as_of_date=row["factor_as_of_date"],
        published_at=row["factor_published_at"],
        universe_snapshot_sha256=universe_sha,
        bounded_grade=str(row["factor_bounded_grade"]),
        dataset_id=str(row["factor_dataset_id"]),
        dataset_version=str(row["factor_dataset_version"]),
        manifest_sha256=str(row["factor_manifest_sha256"]),
    )
    return detail, factor_snapshot


def get_factor_history(
    session: Session,
    *,
    limit: int = 25,
    factor_set_id: str | None = None,
    factor_set_version: str | None = None,
    universe_sha256: str | None = None,
    as_of_date: date | None = None,
) -> FactorHistory:
    if not 1 <= limit <= _MAX_HISTORY:
        raise ValueError("history limit is outside the supported bound")
    factor_set_id = _normalized_text(factor_set_id)
    factor_set_version = _normalized_text(factor_set_version)
    if universe_sha256 is not None and not _SHA256.fullmatch(universe_sha256):
        raise ValueError("universe SHA must be lowercase SHA-256 hex")
    rows = _factor_rows(
        session,
        limit=limit,
        factor_set_id=factor_set_id,
        factor_set_version=factor_set_version,
        universe_sha256=universe_sha256,
        as_of_date=as_of_date,
    )
    if not rows:
        return FactorHistory(items=())
    if sum(_as_count(row["factor_observation_count"]) for row in rows) > (
        _MAX_HISTORY_FACTOR_OBSERVATIONS
    ):
        raise ResearchIntegrityError("Factor history exceeds the read integrity bound")
    dataset_keys = tuple(
        key
        for row in rows
        for key in (
            (str(row["factor_dataset_id"]), str(row["factor_dataset_version"])),
            (str(row["universe_source_dataset_id"]), str(row["universe_source_dataset_version"])),
        )
    )
    if not datasets_displayable(session, dataset_keys, at=_now()):
        return FactorHistory(items=())
    items = tuple(_verify_factor_authority(session, row)[0] for row in rows)
    return FactorHistory(
        items=tuple(
            FactorHistoryItem(
                snapshot_sha256=item.snapshot_sha256,
                factor_set_id=item.factor_set_id,
                factor_set_version=item.factor_set_version,
                as_of_date=item.as_of_date,
                published_at=item.published_at,
                universe_snapshot_sha256=item.universe_snapshot_sha256,
                bounded_grade=item.bounded_grade,
            )
            for item in items
        )
    )


def get_factor_detail(session: Session, snapshot_sha256: str) -> FactorDetail:
    if not _SHA256.fullmatch(snapshot_sha256):
        raise ValueError("snapshot SHA must be lowercase SHA-256 hex")
    rows = _factor_rows(session, snapshot_sha256=snapshot_sha256, limit=1)
    if not rows:
        raise ResearchNotFound
    return _verify_factor_authority(session, rows[0])[0]


def _factor_observation_value(item: FactorObservation) -> FactorObservationValue:
    definition = next(
        factor for factor in FACTOR_SET_V1.factors if factor.factor_id is item.factor_id
    )
    return FactorObservationValue(
        market=item.market.value,
        short_code=item.short_code,
        factor_id=item.factor_id.value,
        factor_version=item.factor_version,
        source_metric=item.source_metric.value,
        raw_value=str(item.raw_value),
        unit=definition.unit,
        factor_definition_sha256=item.factor_definition_sha256,
        observation_sha256=item.observation_sha256,
    )


def get_factor_observations(
    session: Session,
    snapshot_sha256: str,
    *,
    limit: int = 25,
    cursor: str | None = None,
    market: str | None = None,
    short_code: str | None = None,
    factor_id: str | None = None,
) -> FactorObservationPage:
    if not 1 <= limit <= 100:
        raise ValueError("page limit is outside the supported bound")
    if not _SHA256.fullmatch(snapshot_sha256):
        raise ValueError("snapshot SHA must be lowercase SHA-256 hex")
    market = _normalized_text(market, upper=True)
    short_code = _normalized_text(short_code)
    factor_id = _normalized_text(factor_id, upper=True)
    if factor_id is not None and factor_id not in _FACTOR_IDS:
        raise ValueError("factor_id is not supported")
    filters: dict[str, object] = {
        "market": market,
        "short_code": short_code,
        "factor_id": factor_id,
    }
    last = _cursor_decode(cursor, parent_sha=snapshot_sha256, filters=filters, last_length=4)
    rows = _factor_rows(session, snapshot_sha256=snapshot_sha256, limit=1)
    if not rows:
        raise ResearchNotFound
    _, snapshot = _verify_factor_authority(session, rows[0])
    selected = [
        item
        for item in snapshot.observations
        if (market is None or item.market.value == market)
        and (short_code is None or item.short_code == short_code)
        and (factor_id is None or item.factor_id.value == factor_id)
    ]
    selected.sort(
        key=lambda item: (
            item.market.value,
            item.short_code,
            item.factor_id.value,
            item.factor_version,
        )
    )
    if last is not None:
        key_map = {
            (item.market.value, item.short_code, item.factor_id.value, item.factor_version): item
            for item in selected
        }
        if tuple(last) not in key_map:
            raise ValueError("cursor ordering key is not in this filtered collection")
        selected = [
            item
            for item in selected
            if (
                item.market.value,
                item.short_code,
                item.factor_id.value,
                item.factor_version,
            )
            > tuple(last)
        ]
    visible = selected[: limit + 1]
    has_more = len(visible) > limit
    page = visible[:limit]
    next_cursor = None
    if has_more and page:
        tail = page[-1]
        next_cursor = _cursor_encode(
            snapshot_sha256,
            filters,
            [tail.market.value, tail.short_code, tail.factor_id.value, tail.factor_version],
        )
    return FactorObservationPage(
        items=tuple(_factor_observation_value(item) for item in page),
        next_cursor=next_cursor,
    )


__all__ = [
    "FactorDetail",
    "FactorHistory",
    "FactorHistoryItem",
    "FactorObservationPage",
    "FactorObservationValue",
    "get_factor_detail",
    "get_factor_history",
    "get_factor_observations",
]
