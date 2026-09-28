"""Exact Ranking history, detail, and keyset-paginated entries."""

from __future__ import annotations

from datetime import date

from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session

from core.market_data.persistence import ranking_entries
from core.market_data.ranking import ExactRational, ExactRationalScore, RankingEntry
from core.read_models.research_common import (
    _MAX_HISTORY,
    _MAX_HISTORY_RANKING_ENTRIES,
    _POSITIVE_DECIMAL,
    _SHA256,
    ExactRationalValue,
    FactorContributionValue,
    RankingDetail,
    RankingEntryPage,
    RankingEntryValue,
    RankingHistory,
    RankingHistoryItem,
    ResearchIntegrityError,
    ResearchNotFound,
    RowData,
    _as_count,
    _cursor_decode,
    _cursor_encode,
    _normalized_text,
    _now,
    _rows,
)
from core.read_models.research_ranking_validation import (
    _prepare_ranking_authority,
    _ranking_dataset_keys,
    _ranking_rows,
)
from core.read_models.rights import datasets_displayable


def _ranking_detail(session: Session, row: RowData) -> RankingDetail:
    return _prepare_ranking_authority(session, row)[0]


def get_ranking_history(
    session: Session,
    *,
    limit: int = 25,
    ranking_id: str | None = None,
    ranking_version: str | None = None,
    as_of_date: date | None = None,
) -> RankingHistory:
    if not 1 <= limit <= _MAX_HISTORY:
        raise ValueError("history limit is outside the supported bound")
    ranking_id = _normalized_text(ranking_id)
    ranking_version = _normalized_text(ranking_version)
    rows = _ranking_rows(
        session,
        limit=limit,
        ranking_id=ranking_id,
        ranking_version=ranking_version,
        as_of_date=as_of_date,
    )
    if not rows:
        return RankingHistory(items=())
    if sum(_as_count(row["entry_count"]) for row in rows) > _MAX_HISTORY_RANKING_ENTRIES:
        raise ResearchIntegrityError("Ranking history exceeds the read integrity bound")
    dataset_keys = tuple(key for row in rows for key in _ranking_dataset_keys(row))
    if not datasets_displayable(session, dataset_keys, at=_now()):
        return RankingHistory(items=())
    items = tuple(_ranking_detail(session, row) for row in rows)
    return RankingHistory(
        items=tuple(
            RankingHistoryItem(
                snapshot_sha256=item.snapshot_sha256,
                ranking_id=item.ranking_id,
                ranking_version=item.ranking_version,
                as_of_date=item.as_of_date,
                published_at=item.published_at,
                universe_snapshot_sha256=item.universe_snapshot_sha256,
                factor_snapshot_sha256=item.factor_snapshot_sha256,
                bounded_grade=item.bounded_grade,
            )
            for item in items
        )
    )


def get_ranking_detail(session: Session, snapshot_sha256: str) -> RankingDetail:
    if not _SHA256.fullmatch(snapshot_sha256):
        raise ValueError("snapshot SHA must be lowercase SHA-256 hex")
    rows = _ranking_rows(session, snapshot_sha256=snapshot_sha256, limit=1)
    if not rows:
        raise ResearchNotFound
    return _ranking_detail(session, rows[0])


def _exact_rational(value: ExactRational | ExactRationalScore) -> ExactRationalValue:
    return ExactRationalValue(
        numerator=str(value.numerator),
        denominator=str(value.denominator),
    )


def _ranking_entry_dto(entry: RankingEntry) -> RankingEntryValue:
    return RankingEntryValue(
        rank=str(entry.rank),
        market=entry.market.value,
        short_code=entry.short_code,
        standard_code=entry.standard_code,
        composite_score=_exact_rational(entry.composite_score),
        factor_contributions=tuple(
            FactorContributionValue(
                factor_id=item.normalized.factor_id.value,
                factor_version=item.normalized.factor_version,
                factor_definition_sha256=item.normalized.factor_definition_sha256,
                raw_value_integer=str(item.normalized.raw_value),
                normalized_score=_exact_rational(item.normalized.normalized_score),
                direction=item.normalized.direction.value,
                weight_integer=str(item.weight),
                contribution=_exact_rational(item.weighted_contribution),
            )
            for item in entry.contributions
        ),
    )


def get_ranking_entries(
    session: Session,
    snapshot_sha256: str,
    *,
    limit: int = 25,
    cursor: str | None = None,
    market: str | None = None,
    short_code: str | None = None,
    rank_min: str | None = None,
    rank_max: str | None = None,
) -> RankingEntryPage:
    if not 1 <= limit <= 100:
        raise ValueError("page limit is outside the supported bound")
    market = _normalized_text(market, upper=True)
    short_code = _normalized_text(short_code)
    lower = _rank_filter(rank_min)
    upper = _rank_filter(rank_max)
    if lower is not None and upper is not None and lower > upper:
        raise ValueError("rank range is inverted")

    rows = _ranking_rows(session, snapshot_sha256=snapshot_sha256, limit=1)
    if not rows:
        raise ResearchNotFound
    row = rows[0]
    _, _, _, snapshot = _prepare_ranking_authority(session, row)

    filters: dict[str, object] = {
        "market": market,
        "short_code": short_code,
        "rank_min": str(lower) if lower is not None else None,
        "rank_max": str(upper) if upper is not None else None,
    }
    last = _cursor_decode(cursor, parent_sha=snapshot_sha256, filters=filters, last_length=3)
    after_rank: int | None = None
    if last is not None:
        if not _POSITIVE_DECIMAL.fullmatch(last[0]):
            raise ValueError("cursor rank is malformed")
        after_rank = int(last[0])
        if after_rank > 9_223_372_036_854_775_807:
            raise ValueError("cursor rank is outside the persisted range")

    entries_by_key = {(entry.market.value, entry.short_code): entry for entry in snapshot.entries}
    if last is not None:
        previous = entries_by_key.get((last[1], last[2]))
        if (
            previous is None
            or previous.rank != after_rank
            or (market is not None and previous.market.value != market)
            or (short_code is not None and previous.short_code != short_code)
            or (lower is not None and previous.rank < lower)
            or (upper is not None and previous.rank > upper)
        ):
            raise ValueError("cursor ordering key is not in this filtered collection")

    entry_query = select(
        ranking_entries.c.rank,
        ranking_entries.c.market,
        ranking_entries.c.short_code,
    ).where(ranking_entries.c.ranking_snapshot_sha256 == snapshot_sha256)
    if market is not None:
        entry_query = entry_query.where(ranking_entries.c.market == market)
    if short_code is not None:
        entry_query = entry_query.where(ranking_entries.c.short_code == short_code)
    if lower is not None:
        entry_query = entry_query.where(ranking_entries.c.rank >= lower)
    if upper is not None:
        entry_query = entry_query.where(ranking_entries.c.rank <= upper)
    if last is not None and after_rank is not None:
        entry_query = entry_query.where(
            or_(
                ranking_entries.c.rank > after_rank,
                and_(
                    ranking_entries.c.rank == after_rank,
                    ranking_entries.c.market > last[1],
                ),
                and_(
                    ranking_entries.c.rank == after_rank,
                    ranking_entries.c.market == last[1],
                    ranking_entries.c.short_code > last[2],
                ),
            )
        )
    page_rows = _rows(
        session,
        entry_query.order_by(
            ranking_entries.c.rank,
            ranking_entries.c.market,
            ranking_entries.c.short_code,
        ).limit(limit + 1),
    )
    selected: list[RankingEntry] = []
    for page_row in page_rows:
        entry = entries_by_key.get((str(page_row["market"]), str(page_row["short_code"])))
        if entry is None or entry.rank != page_row["rank"]:
            raise ResearchIntegrityError("Ranking page differs from its verified snapshot")
        selected.append(entry)
    page = selected
    has_more = len(page) > limit
    visible = page[:limit]
    next_cursor = None
    if has_more and visible:
        tail = visible[-1]
        next_cursor = _cursor_encode(
            snapshot_sha256,
            filters,
            [str(tail.rank), tail.market.value, tail.short_code],
        )
    return RankingEntryPage(
        items=tuple(_ranking_entry_dto(entry) for entry in visible),
        next_cursor=next_cursor,
    )


def _rank_filter(value: str | None) -> int | None:
    if value is None:
        return None
    if len(value) > 19 or not _POSITIVE_DECIMAL.fullmatch(value):
        raise ValueError("rank filters must be positive canonical decimal integers")
    result = int(value)
    if result > 9_223_372_036_854_775_807:
        raise ValueError("rank filter is outside the persisted range")
    return result
