"""Exact, bounded Universe history and membership read models."""

from __future__ import annotations

import hashlib
from datetime import date
from typing import Any

from pydantic import ValidationError
from sqlalchemy import ColumnElement, and_, or_, select
from sqlalchemy.engine.row import RowMapping
from sqlalchemy.orm import Session
from sqlalchemy.sql.selectable import Select

from core.market_data.canonical import canonical_json_bytes, decode_canonical_json_bytes
from core.market_data.persistence import (
    dataset_versions,
    universe_membership_decisions,
    universe_snapshots,
)
from core.market_data.universe import (
    UniverseDecisionEvidence,
    UniverseDefinition,
    UniverseMembershipDecision,
    UniverseSnapshot,
    _definition_from_bytes,
)
from core.read_models.research_common import (
    _MAX_HISTORY,
    _MAX_HISTORY_DECISIONS,
    _MAX_UNIVERSE_DECISIONS,
    _SHA256,
    ResearchIntegrityError,
    ResearchNotFound,
    RowData,
    UniverseDetail,
    UniverseHistory,
    UniverseHistoryItem,
    UniverseMembership,
    UniverseMembershipPage,
    _as_bytes,
    _as_strings,
    _canonical_model,
    _cursor_decode,
    _cursor_encode,
    _normalized_text,
    _now,
    _require_sha,
    _rows,
    _source_dataset_key,
)
from core.read_models.rights import datasets_displayable


def _universe_projection(*, include_canonical_manifest: bool = False) -> list[ColumnElement[Any]]:
    columns: list[ColumnElement[Any]] = [
        *universe_snapshots.c,
        dataset_versions.c.manifest_sha256.label("dataset_manifest_sha256"),
        dataset_versions.c.publication_state.label("dataset_publication_state"),
        dataset_versions.c.research_grade.label("bounded_grade"),
    ]
    if include_canonical_manifest:
        columns.append(dataset_versions.c.canonical_manifest.label("dataset_canonical_manifest"))
    return columns


def _universe_base_query(*, include_canonical_manifest: bool = False) -> Select[Any]:
    return select(
        *_universe_projection(include_canonical_manifest=include_canonical_manifest)
    ).select_from(
        universe_snapshots.join(
            dataset_versions,
            and_(
                universe_snapshots.c.source_dataset_id == dataset_versions.c.dataset_id,
                universe_snapshots.c.source_dataset_version == dataset_versions.c.dataset_version,
            ),
        )
    )


def _universe_header(row: RowData) -> UniverseDefinition:
    if row["publication_state"] != "PUBLISHED" or row["dataset_publication_state"] != "PUBLISHED":
        raise ResearchNotFound
    if row["published_at"] is None:
        raise ResearchNotFound
    if row["source_manifest_sha256"] != row["dataset_manifest_sha256"]:
        raise ResearchIntegrityError("Universe dataset manifest pin changed")
    try:
        definition = _definition_from_bytes(_as_bytes(row["canonical_definition"]))
    except (TypeError, ValueError) as exc:
        raise ResearchIntegrityError(
            "persisted Universe definition failed integrity checks"
        ) from exc

    if (
        definition.universe_id != row["universe_id"]
        or definition.universe_version != row["universe_version"]
        or definition.as_of_date != row["as_of_date"]
        or definition.pinned_dataset.dataset.dataset_id != row["source_dataset_id"]
        or definition.pinned_dataset.dataset.dataset_version != row["source_dataset_version"]
        or definition.pinned_dataset.manifest_sha256 != row["source_manifest_sha256"]
        or [item.value for item in definition.selected_markets]
        != list(_as_strings(row["selected_markets"]))
        or definition.rule_version != row["rule_version"]
        or definition.rule_config_sha256 != row["rule_config_sha256"]
        or canonical_json_bytes(definition.rule_configuration) != _as_bytes(row["rule_config"])
    ):
        raise ResearchIntegrityError("persisted Universe metadata does not match its definition")
    _require_sha(row["universe_sha256"])
    _require_sha(row["source_manifest_sha256"])
    _require_sha(row["source_materialization_sha256"])
    return definition


def _universe_decision(row: RowData) -> UniverseMembershipDecision:
    evidence = _canonical_model(_as_bytes(row["canonical_evidence"]), UniverseDecisionEvidence)
    try:
        decision = UniverseMembershipDecision.model_validate(
            {
                "as_of_date": row["as_of_date"],
                "market": row["market"],
                "short_code": row["short_code"],
                "standard_code": row["standard_code"],
                "status": row["status"],
                "reason_codes": row["reason_codes"],
                "evidence": evidence,
            },
            strict=False,
        )
    except (ValidationError, TypeError, ValueError) as exc:
        raise ResearchIntegrityError(
            "persisted Universe membership failed integrity checks"
        ) from exc
    if (
        decision.evidence_sha256 != row["evidence_sha256"]
        or decision.decision_sha256 != row["decision_sha256"]
    ):
        raise ResearchIntegrityError("persisted Universe membership hash changed")
    return decision


def _universe_membership_rows(
    session: Session,
    definition: UniverseDefinition,
) -> list[RowMapping]:
    statement = (
        select(*universe_membership_decisions.c)
        .where(
            universe_membership_decisions.c.universe_id == definition.universe_id,
            universe_membership_decisions.c.universe_version == definition.universe_version,
            universe_membership_decisions.c.as_of_date == definition.as_of_date,
        )
        .order_by(
            universe_membership_decisions.c.market,
            universe_membership_decisions.c.short_code,
        )
        .limit(_MAX_UNIVERSE_DECISIONS + 1)
    )
    rows = _rows(session, statement)
    if len(rows) > _MAX_UNIVERSE_DECISIONS:
        raise ResearchIntegrityError("Universe decision collection exceeds the read bound")
    return rows


def _verify_universe_snapshot(
    session: Session,
    row: RowData,
    definition: UniverseDefinition,
    *,
    rows: list[RowMapping] | None = None,
) -> tuple[UniverseSnapshot, list[RowMapping]]:
    persisted: list[RowMapping] = (
        rows if rows is not None else _universe_membership_rows(session, definition)
    )
    decisions = tuple(_universe_decision(item) for item in persisted)
    if not decisions:
        raise ResearchIntegrityError("published Universe has no persisted decisions")
    try:
        snapshot = UniverseSnapshot(
            definition=definition,
            source_materialization_sha256=str(row["source_materialization_sha256"]),
            decisions=decisions,
        )
    except (ValidationError, TypeError, ValueError) as exc:
        raise ResearchIntegrityError("persisted Universe membership set is inconsistent") from exc
    pin = definition.pinned_dataset
    if any(
        decision.evidence.pinned_dataset != pin
        or decision.evidence.as_of_date != definition.as_of_date
        for decision in decisions
    ):
        raise ResearchIntegrityError("Universe membership evidence does not match its source pin")
    if (
        snapshot.universe_sha256 != row["universe_sha256"]
        or snapshot.included_count != row["included_count"]
        or snapshot.excluded_count != row["excluded_count"]
    ):
        raise ResearchIntegrityError("persisted Universe snapshot hash or counts changed")
    return snapshot, persisted


def _universe_dto(row: RowData) -> UniverseDetail:
    return UniverseDetail(
        snapshot_sha256=str(row["universe_sha256"]),
        universe_id=str(row["universe_id"]),
        universe_version=str(row["universe_version"]),
        as_of_date=row["as_of_date"],
        published_at=row["published_at"],
        market_scope=_as_strings(row["selected_markets"]),
        bounded_grade=str(row["bounded_grade"]),
        included_count=str(row["included_count"]),
        excluded_count=str(row["excluded_count"]),
        source_dataset_id=str(row["source_dataset_id"]),
        source_dataset_version=str(row["source_dataset_version"]),
        source_manifest_sha256=str(row["source_manifest_sha256"]),
    )


def _verify_universe_dataset_manifest(row: RowData) -> None:
    try:
        manifest_bytes = _as_bytes(row["dataset_canonical_manifest"])
        if canonical_json_bytes(decode_canonical_json_bytes(manifest_bytes)) != manifest_bytes:
            raise ValueError("manifest is not canonical")
        manifest_hash = hashlib.sha256(manifest_bytes).hexdigest()
    except (TypeError, ValueError, RecursionError) as exc:
        raise ResearchIntegrityError(
            "persisted Universe dataset manifest failed integrity checks"
        ) from exc
    if manifest_hash != row["source_manifest_sha256"]:
        raise ResearchIntegrityError("persisted Universe dataset manifest hash changed")


def get_universe_history(
    session: Session,
    *,
    limit: int = 25,
    universe_id: str | None = None,
    universe_version: str | None = None,
    market: str | None = None,
    as_of_date: date | None = None,
) -> UniverseHistory:
    if not 1 <= limit <= _MAX_HISTORY:
        raise ValueError("history limit is outside the supported bound")
    universe_id = _normalized_text(universe_id)
    universe_version = _normalized_text(universe_version)
    market = _normalized_text(market, upper=True)
    statement = _universe_base_query(include_canonical_manifest=True).where(
        universe_snapshots.c.publication_state == "PUBLISHED",
        dataset_versions.c.publication_state == "PUBLISHED",
    )
    if universe_id is not None:
        statement = statement.where(universe_snapshots.c.universe_id == universe_id)
    if universe_version is not None:
        statement = statement.where(universe_snapshots.c.universe_version == universe_version)
    if market is not None:
        statement = statement.where(universe_snapshots.c.selected_markets.any(market))
    if as_of_date is not None:
        statement = statement.where(universe_snapshots.c.as_of_date == as_of_date)
    statement = statement.order_by(
        universe_snapshots.c.as_of_date.desc(),
        universe_snapshots.c.published_at.desc(),
        universe_snapshots.c.universe_sha256.asc(),
    ).limit(limit)
    source_rows = _rows(session, statement)
    if not source_rows:
        return UniverseHistory(items=())
    if not datasets_displayable(
        session,
        tuple(_source_dataset_key(row) for row in source_rows),
        at=_now(),
    ):
        return UniverseHistory(items=())

    items: list[UniverseHistoryItem] = []
    total_decisions = 0
    for row in source_rows:
        _verify_universe_dataset_manifest(row)
        definition = _universe_header(row)
        child_rows = _universe_membership_rows(session, definition)
        total_decisions += len(child_rows)
        if total_decisions > _MAX_HISTORY_DECISIONS:
            raise ResearchIntegrityError("Universe history exceeds the read integrity bound")
        _verify_universe_snapshot(session, row, definition, rows=child_rows)
        items.append(_universe_dto(row))
    return UniverseHistory(items=tuple(items))


def _get_universe_row(
    session: Session,
    snapshot_sha256: str,
    *,
    include_canonical_manifest: bool = False,
) -> RowMapping:
    statement = _universe_base_query(include_canonical_manifest=include_canonical_manifest).where(
        universe_snapshots.c.universe_sha256 == snapshot_sha256,
        universe_snapshots.c.publication_state == "PUBLISHED",
        dataset_versions.c.publication_state == "PUBLISHED",
    )
    row = session.execute(statement.limit(1)).mappings().first()
    if row is None:
        raise ResearchNotFound
    return row


def get_universe_detail(session: Session, snapshot_sha256: str) -> UniverseDetail:
    if not _SHA256.fullmatch(snapshot_sha256):
        raise ValueError("snapshot SHA must be lowercase SHA-256 hex")
    row = _get_universe_row(session, snapshot_sha256, include_canonical_manifest=True)
    if not datasets_displayable(session, (_source_dataset_key(row),), at=_now()):
        raise ResearchNotFound
    _verify_universe_dataset_manifest(row)
    definition = _universe_header(row)
    _verify_universe_snapshot(session, row, definition)
    return _universe_dto(row)


def get_universe_memberships(
    session: Session,
    snapshot_sha256: str,
    *,
    limit: int = 25,
    cursor: str | None = None,
    market: str | None = None,
    short_code: str | None = None,
    status: str | None = None,
) -> UniverseMembershipPage:
    if not 1 <= limit <= 100:
        raise ValueError("page limit is outside the supported bound")
    market = _normalized_text(market, upper=True)
    short_code = _normalized_text(short_code)
    status = _normalized_text(status, upper=True)
    if status is not None and status not in {"INCLUDED", "EXCLUDED"}:
        raise ValueError("membership status is not supported")

    header = _get_universe_row(session, snapshot_sha256)
    if not datasets_displayable(session, (_source_dataset_key(header),), at=_now()):
        raise ResearchNotFound
    definition = _universe_header(header)
    _, all_rows = _verify_universe_snapshot(session, header, definition)

    filters: dict[str, object] = {"market": market, "short_code": short_code, "status": status}
    last = _cursor_decode(cursor, parent_sha=snapshot_sha256, filters=filters, last_length=2)
    if last is not None:
        previous = next(
            (
                item
                for item in all_rows
                if item["market"] == last[0] and item["short_code"] == last[1]
            ),
            None,
        )
        if (
            previous is None
            or (market is not None and previous["market"] != market)
            or (short_code is not None and previous["short_code"] != short_code)
            or (status is not None and previous["status"] != status)
        ):
            raise ValueError("cursor ordering key is not in this filtered collection")
    predicates: list[ColumnElement[bool]] = [
        universe_membership_decisions.c.universe_id == definition.universe_id,
        universe_membership_decisions.c.universe_version == definition.universe_version,
        universe_membership_decisions.c.as_of_date == definition.as_of_date,
    ]
    if market is not None:
        predicates.append(universe_membership_decisions.c.market == market)
    if short_code is not None:
        predicates.append(universe_membership_decisions.c.short_code == short_code)
    if status is not None:
        predicates.append(universe_membership_decisions.c.status == status)
    if last is not None:
        predicates.append(
            or_(
                universe_membership_decisions.c.market > last[0],
                and_(
                    universe_membership_decisions.c.market == last[0],
                    universe_membership_decisions.c.short_code > last[1],
                ),
            )
        )
    page_query = (
        select(
            universe_membership_decisions.c.market,
            universe_membership_decisions.c.short_code,
            universe_membership_decisions.c.standard_code,
            universe_membership_decisions.c.status,
            universe_membership_decisions.c.reason_codes,
            universe_membership_decisions.c.decision_sha256,
            universe_membership_decisions.c.evidence_sha256,
            universe_membership_decisions.c.canonical_evidence,
        )
        .where(*predicates)
        .order_by(
            universe_membership_decisions.c.market,
            universe_membership_decisions.c.short_code,
        )
        .limit(limit + 1)
    )
    page_rows = _rows(session, page_query)
    decision_by_key = {(str(row["market"]), str(row["short_code"])): row for row in all_rows}
    for row in page_rows:
        full = decision_by_key.get((str(row["market"]), str(row["short_code"])))
        if full is None or any(
            row[field] != full[field]
            for field in (
                "market",
                "short_code",
                "standard_code",
                "status",
                "decision_sha256",
                "evidence_sha256",
                "canonical_evidence",
                "reason_codes",
            )
        ):
            raise ResearchIntegrityError("membership page differs from its verified snapshot")
    has_more = len(page_rows) > limit
    visible_rows = page_rows[:limit]
    items = tuple(
        UniverseMembership(
            market=str(row["market"]),
            short_code=str(row["short_code"]),
            standard_code=str(row["standard_code"]) if row["standard_code"] is not None else None,
            status=row["status"],
            reason_codes=_as_strings(row["reason_codes"]),
        )
        for row in visible_rows
    )
    next_cursor = None
    if has_more and visible_rows:
        tail = visible_rows[-1]
        next_cursor = _cursor_encode(
            snapshot_sha256,
            filters,
            [str(tail["market"]), str(tail["short_code"])],
        )
    return UniverseMembershipPage(items=items, next_cursor=next_cursor)
