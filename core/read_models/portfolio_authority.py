"""Verify published Phase 8 authority without constructing or replaying a Portfolio."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from pydantic import ValidationError
from sqlalchemy import LargeBinary, Table, and_, case, func, select
from sqlalchemy.orm import Session

from core.market_data import persistence as db
from core.market_data.canonical import canonical_json_bytes, decode_canonical_json_bytes
from core.market_data.portfolio import (
    PortfolioSnapshot,
    _delta_values,
    _holding_values,
    _snapshot_values,
)
from core.read_models.portfolio_contracts import (
    MAX_CANONICAL_DECODED_NODES,
    MAX_PORTFOLIO_AUTHORITY_BYTES_PER_REQUEST,
    MAX_PORTFOLIO_CANONICAL_BYTES,
    MAX_PORTFOLIO_CHILD_CANONICAL_BYTES,
    MAX_PORTFOLIO_DELTAS,
    MAX_PORTFOLIO_HOLDINGS,
    MAX_PORTFOLIO_LINEAGE_NODES,
    MAX_PORTFOLIO_SECTOR_WEIGHTS,
    PortfolioReadLimitError,
)
from core.read_models.research_common import (
    _MAX_FACTOR_OBSERVATIONS,
    _MAX_RANKING_ENTRIES,
    _MAX_UNIVERSE_DECISIONS,
    ResearchIntegrityError,
    ResearchNotFound,
    _as_bytes,
    _now,
    _require_sha,
    _same,
)
from core.read_models.research_ranking_validation import _prepare_ranking_authority, _ranking_rows
from core.read_models.research_sector_regime import _sector_rows, _verify_sector_authority
from core.read_models.rights import datasets_displayable


@dataclass
class ReadBudget:
    bytes_reserved: int = 0
    verified: dict[str, VerifiedPortfolio] = field(default_factory=dict)

    def reserve(self, size: int) -> None:
        if type(size) is not int or size < 0:
            raise ResearchIntegrityError("Invalid authority byte count")
        self.bytes_reserved += size
        if self.bytes_reserved > MAX_PORTFOLIO_AUTHORITY_BYTES_PER_REQUEST:
            raise PortfolioReadLimitError("Portfolio request authority budget exceeded")


@dataclass(frozen=True)
class VerifiedPortfolio:
    snapshot: PortfolioSnapshot
    published_at: datetime


def decode_snapshot(payload: bytes) -> PortfolioSnapshot:
    try:
        decoded = decode_canonical_json_bytes(
            payload,
            max_bytes=MAX_PORTFOLIO_CANONICAL_BYTES,
            max_nodes=MAX_CANONICAL_DECODED_NODES,
        )
        if not isinstance(decoded, dict):
            raise ValueError("Snapshot must be an object")
        for name, maximum in (
            ("holdings", MAX_PORTFOLIO_HOLDINGS),
            ("sector_weights", MAX_PORTFOLIO_SECTOR_WEIGHTS),
            ("rebalance_deltas", MAX_PORTFOLIO_DELTAS),
        ):
            values = decoded.get(name)
            if not isinstance(values, list):
                raise ValueError("Snapshot children must be collections")
            if len(values) > maximum:
                raise PortfolioReadLimitError("Portfolio canonical child count exceeded")
        snapshot = PortfolioSnapshot.model_validate(decoded, strict=False)
        if canonical_json_bytes(snapshot) != payload:
            raise ValueError("Snapshot canonical roundtrip changed")
    except (ValidationError, TypeError, ValueError, RecursionError) as exc:
        if isinstance(exc, ValueError) and any(
            phrase in str(exc) for phrase in ("node limit", "nesting limit", "byte limit")
        ):
            raise PortfolioReadLimitError("Portfolio canonical decode budget exceeded") from exc
        raise ResearchIntegrityError("Invalid Portfolio canonical authority") from exc
    return snapshot


def _preflight_table(
    session: Session,
    table: Table,
    predicate: Any,
    budget: ReadBudget,
    *,
    max_count: int,
    copies: int = 1,
    max_total: int | None = None,
) -> tuple[int, int]:
    blobs = [column for column in table.c if isinstance(column.type, LargeBinary)]
    columns: list[Any] = [func.count().label("count")]
    for column in blobs:
        columns.extend(
            (
                func.coalesce(func.sum(func.length(column)), 0).label(f"sum_{column.name}"),
                func.coalesce(func.max(func.length(column)), 0).label(f"max_{column.name}"),
            )
        )
    row = session.execute(select(*columns).select_from(table).where(predicate)).mappings().one()
    count = row["count"]
    if type(count) is not int or count < 0:
        raise ResearchIntegrityError("Invalid persisted child count")
    total = sum(row[f"sum_{column.name}"] for column in blobs)
    if (
        count > max_count
        or any(row[f"max_{column.name}"] > MAX_PORTFOLIO_CANONICAL_BYTES for column in blobs)
        or (max_total is not None and total > max_total)
    ):
        raise PortfolioReadLimitError("Portfolio source or child budget exceeded")
    budget.reserve(total * copies)
    return count, total


def _lineage_preflight(session: Session, sha: str, budget: ReadBudget) -> list[dict[str, Any]]:
    """Bound the entire parent chain before loading any large authority content."""
    chain: list[dict[str, Any]] = []
    visited: set[str] = set()
    while sha not in budget.verified:
        if sha in visited:
            raise ResearchIntegrityError("Portfolio ancestry cycle")
        if len(chain) + len(budget.verified) >= MAX_PORTFOLIO_LINEAGE_NODES:
            raise PortfolioReadLimitError("Portfolio lineage budget exceeded")
        visited.add(sha)
        _require_sha(sha)
        table = db.portfolio_snapshots
        row = (
            session.execute(
                select(
                    *[column for column in table.c if not isinstance(column.type, LargeBinary)],
                    func.length(table.c.canonical_snapshot).label("canonical_size"),
                    func.length(table.c.canonical_definition).label("definition_size"),
                ).where(
                    table.c.portfolio_snapshot_sha256 == sha,
                    table.c.publication_state == "PUBLISHED",
                )
            )
            .mappings()
            .one_or_none()
        )
        if row is None:
            if chain:
                raise ResearchIntegrityError("Dangling Portfolio ancestry")
            raise ResearchNotFound
        header = dict(row)
        stamp = header["published_at"]
        if stamp is None:
            raise ResearchNotFound
        if not isinstance(stamp, datetime) or stamp.tzinfo is None:
            raise ResearchIntegrityError("Invalid Portfolio publication timestamp")
        if not datasets_displayable(
            session, ((header["dataset_id"], header["dataset_version"]),), at=_now()
        ):
            raise ResearchNotFound
        size = header["canonical_size"]
        if type(size) is not int or size < 1:
            raise ResearchIntegrityError("Invalid Portfolio canonical size")
        if size > MAX_PORTFOLIO_CANONICAL_BYTES:
            raise PortfolioReadLimitError("Portfolio canonical bytes exceeded")
        budget.reserve(size)
        if header["definition_size"] > MAX_PORTFOLIO_CANONICAL_BYTES:
            raise PortfolioReadLimitError("Portfolio definition bytes exceeded")
        budget.reserve(header["definition_size"])
        counts: list[int] = []
        child_total = 0
        for child, maximum in (
            (db.portfolio_holdings, MAX_PORTFOLIO_HOLDINGS),
            (db.portfolio_rebalance_deltas, MAX_PORTFOLIO_DELTAS),
        ):
            count, child_bytes = _preflight_table(
                session,
                child,
                child.c.portfolio_snapshot_sha256 == sha,
                budget,
                max_count=maximum,
                max_total=MAX_PORTFOLIO_CHILD_CANONICAL_BYTES,
            )
            counts.append(count)
            child_total += child_bytes
        if child_total > MAX_PORTFOLIO_CHILD_CANONICAL_BYTES:
            raise PortfolioReadLimitError("Portfolio child bytes exceeded")
        if counts != [header["holding_count"], header["delta_count"]]:
            raise ResearchIntegrityError("Portfolio persisted child count changed")
        chain.append(header)
        parent = header["previous_portfolio_snapshot_sha256"]
        if parent is None:
            break
        sha = _require_sha(parent)
    return chain


def _research_preflight(session: Session, snapshot: PortfolioSnapshot, budget: ReadBudget) -> None:
    """Reserve every binary read by the existing shared Ranking/Sector verifiers.

    Those helpers load Ranking lineage twice and repeat manifest projections. Ten
    copies is a conservative upper bound on their SQL binary transfer, not a new
    Phase 8 business constraint. No artifact store or provider is consulted.
    """
    ranking = (
        session.execute(
            select(
                db.ranking_snapshots.c.factor_snapshot_sha256,
                db.ranking_snapshots.c.universe_id,
                db.ranking_snapshots.c.universe_version,
                db.ranking_snapshots.c.as_of_date,
                db.ranking_snapshots.c.dataset_id,
                db.ranking_snapshots.c.dataset_version,
                db.ranking_snapshots.c.manifest_sha256,
            ).where(
                db.ranking_snapshots.c.ranking_snapshot_sha256 == snapshot.ranking_snapshot_sha256,
                db.ranking_snapshots.c.publication_state == "PUBLISHED",
            )
        )
        .mappings()
        .one_or_none()
    )
    if ranking is None:
        raise ResearchIntegrityError("Portfolio Ranking lineage is missing")
    sector_pin = (
        session.execute(
            select(
                db.sector_regime_snapshots.c.ranking_snapshot_sha256,
                db.sector_regime_snapshots.c.as_of_date,
            ).where(
                db.sector_regime_snapshots.c.sector_regime_snapshot_sha256
                == snapshot.sector_regime_snapshot_sha256
            )
        )
        .mappings()
        .one_or_none()
    )
    if sector_pin is None or (
        sector_pin["ranking_snapshot_sha256"] != snapshot.ranking_snapshot_sha256
        or sector_pin["as_of_date"] != snapshot.as_of_date
    ):
        raise ResearchIntegrityError("Portfolio Sector exact Ranking/date pin changed")
    # The shared Ranking authority requires identical dataset pins throughout.
    # Check that contract before its joined projection can load any binary data.
    pin = (snapshot.dataset_id, snapshot.dataset_version, snapshot.manifest_sha256)
    if tuple(ranking[key] for key in ("dataset_id", "dataset_version", "manifest_sha256")) != pin:
        raise ResearchIntegrityError("Portfolio Ranking dataset pin changed")
    for source, predicate, names in (
        (
            db.factor_snapshots,
            db.factor_snapshots.c.factor_snapshot_sha256 == ranking["factor_snapshot_sha256"],
            ("dataset_id", "dataset_version", "manifest_sha256"),
        ),
        (
            db.universe_snapshots,
            and_(
                db.universe_snapshots.c.universe_id == ranking["universe_id"],
                db.universe_snapshots.c.universe_version == ranking["universe_version"],
                db.universe_snapshots.c.as_of_date == ranking["as_of_date"],
            ),
            ("source_dataset_id", "source_dataset_version", "source_manifest_sha256"),
        ),
        (
            db.sector_regime_snapshots,
            db.sector_regime_snapshots.c.sector_regime_snapshot_sha256
            == snapshot.sector_regime_snapshot_sha256,
            ("dataset_id", "dataset_version", "manifest_sha256"),
        ),
    ):
        source_pin = (
            session.execute(select(*[source.c[name] for name in names]).where(predicate))
            .mappings()
            .one_or_none()
        )
        if source_pin is None or tuple(source_pin[name] for name in names) != pin:
            raise ResearchIntegrityError("Portfolio source dataset pin changed")
    universe_key = and_(
        db.universe_snapshots.c.universe_id == ranking["universe_id"],
        db.universe_snapshots.c.universe_version == ranking["universe_version"],
        db.universe_snapshots.c.as_of_date == ranking["as_of_date"],
    )
    decision_key = and_(
        db.universe_membership_decisions.c.universe_id == ranking["universe_id"],
        db.universe_membership_decisions.c.universe_version == ranking["universe_version"],
        db.universe_membership_decisions.c.as_of_date == ranking["as_of_date"],
    )
    for table, predicate, maximum in (
        (
            db.ranking_snapshots,
            db.ranking_snapshots.c.ranking_snapshot_sha256 == snapshot.ranking_snapshot_sha256,
            1,
        ),
        (
            db.ranking_entries,
            db.ranking_entries.c.ranking_snapshot_sha256 == snapshot.ranking_snapshot_sha256,
            _MAX_RANKING_ENTRIES,
        ),
        (
            db.ranking_factor_contributions,
            db.ranking_factor_contributions.c.ranking_snapshot_sha256
            == snapshot.ranking_snapshot_sha256,
            _MAX_FACTOR_OBSERVATIONS,
        ),
        (
            db.factor_snapshots,
            db.factor_snapshots.c.factor_snapshot_sha256 == ranking["factor_snapshot_sha256"],
            1,
        ),
        (
            db.factor_observations,
            db.factor_observations.c.factor_snapshot_sha256 == ranking["factor_snapshot_sha256"],
            _MAX_FACTOR_OBSERVATIONS,
        ),
        (db.universe_snapshots, universe_key, 1),
        (db.universe_membership_decisions, decision_key, _MAX_UNIVERSE_DECISIONS),
        (
            db.sector_regime_snapshots,
            db.sector_regime_snapshots.c.sector_regime_snapshot_sha256
            == snapshot.sector_regime_snapshot_sha256,
            1,
        ),
        (
            db.sector_assignments,
            db.sector_assignments.c.sector_regime_snapshot_sha256
            == snapshot.sector_regime_snapshot_sha256,
            _MAX_RANKING_ENTRIES,
        ),
        (
            db.sector_exposures,
            db.sector_exposures.c.sector_regime_snapshot_sha256
            == snapshot.sector_regime_snapshot_sha256,
            _MAX_RANKING_ENTRIES,
        ),
        (
            db.sector_breadth_observations,
            db.sector_breadth_observations.c.sector_regime_snapshot_sha256
            == snapshot.sector_regime_snapshot_sha256,
            _MAX_RANKING_ENTRIES,
        ),
        (
            db.dataset_versions,
            and_(
                db.dataset_versions.c.dataset_id == snapshot.dataset_id,
                db.dataset_versions.c.dataset_version == snapshot.dataset_version,
            ),
            1,
        ),
    ):
        _preflight_table(session, table, predicate, budget, max_count=maximum, copies=10)


def verify_relations(snapshot: PortfolioSnapshot, previous: PortfolioSnapshot | None) -> None:
    holdings = {(item.market, item.short_code): item for item in snapshot.holdings}
    labels = [item.source_sector_label for item in snapshot.sector_weights]
    if len(labels) != len(set(labels)) or set(labels) != {
        item.source_sector_label for item in snapshot.holdings
    }:
        raise ResearchIntegrityError("Portfolio sector coverage changed")
    previous_holdings = (
        {}
        if previous is None
        else {(item.market, item.short_code): item for item in previous.holdings}
    )
    deltas = {(item.market, item.short_code): item for item in snapshot.rebalance_deltas}
    if set(deltas) != set(holdings) | set(previous_holdings):
        raise ResearchIntegrityError("Portfolio transition keys changed")
    if previous is not None:
        if (
            snapshot.previous_portfolio_snapshot_sha256 != previous.portfolio_snapshot_sha256
            or snapshot.previous_cash_krw != previous.ending_cash_krw
            or previous.portfolio_id != snapshot.portfolio_id
            or previous.as_of_date >= snapshot.as_of_date
            or previous.dataset_id != snapshot.dataset_id
            or previous.universe_id != snapshot.universe_id
        ):
            raise ResearchIntegrityError("Portfolio previous lineage changed")
    elif snapshot.previous_portfolio_snapshot_sha256 is not None:
        raise ResearchIntegrityError("Portfolio previous authority missing")
    for key, delta in deltas.items():
        old = previous_holdings.get(key)
        new = holdings.get(key)
        if (
            delta.current_quantity != (0 if old is None else old.target_quantity)
            or delta.target_quantity != (0 if new is None else new.target_quantity)
            or delta.quantity_delta != delta.target_quantity - delta.current_quantity
            or (new is not None and delta.reference_price != new.reference_price)
        ):
            raise ResearchIntegrityError("Portfolio target transition changed")
        price = delta.reference_price
        if (
            price.dataset_id,
            price.dataset_version,
            price.manifest_sha256,
            price.materialization_sha256,
            price.requested_date,
            price.session_date,
        ) != (
            snapshot.dataset_id,
            snapshot.dataset_version,
            snapshot.manifest_sha256,
            snapshot.materialization_sha256,
            snapshot.as_of_date,
            snapshot.as_of_date,
        ):
            raise ResearchIntegrityError("Portfolio reference-price source pin changed")


def _verify_sources(session: Session, snapshot: PortfolioSnapshot, budget: ReadBudget) -> None:
    _research_preflight(session, snapshot, budget)
    rows = _ranking_rows(session, snapshot_sha256=snapshot.ranking_snapshot_sha256, limit=1)
    sector_rows = _sector_rows(
        session, snapshot_sha256=snapshot.sector_regime_snapshot_sha256, limit=1
    )
    if not rows or not sector_rows:
        raise ResearchIntegrityError("Exact Portfolio source lineage missing")
    detail, _, _, ranking = _prepare_ranking_authority(session, rows[0])
    _, sector, assignments, _ = _verify_sector_authority(session, sector_rows[0])
    if (
        ranking.as_of_date != snapshot.as_of_date
        or ranking.universe.universe_id != snapshot.universe_id
        or ranking.universe.universe_version != snapshot.universe_version
        or (detail.dataset_id, detail.dataset_version, detail.manifest_sha256)
        != (snapshot.dataset_id, snapshot.dataset_version, snapshot.manifest_sha256)
        or sector.ranking_snapshot_sha256 != snapshot.ranking_snapshot_sha256
        or sector.materialization_sha256 != snapshot.materialization_sha256
    ):
        raise ResearchIntegrityError("Portfolio exact Ranking/Sector pin changed")
    selected = {
        (item.market, item.short_code): item
        for item in ranking.entries
        if item.rank <= snapshot.definition.top_k
    }
    holding_keys = {(item.market, item.short_code) for item in snapshot.holdings}
    if holding_keys != set(selected):
        raise ResearchIntegrityError("Portfolio Ranking selection including ties changed")
    sectors = {(item.market, item.short_code): item for item in assignments}
    for holding in snapshot.holdings:
        key = (holding.market, holding.short_code)
        entry, assignment = selected[key], sectors[key]
        if (
            holding.signal_rank != entry.rank
            or holding.source_ranking_entry_sha256 != entry.entry_sha256
            or holding.standard_code != assignment.standard_code
            or holding.source_sector_label != assignment.source_sector_label
            or holding.sector_assignment_sha256 != assignment.assignment_sha256
        ):
            raise ResearchIntegrityError("Portfolio holding exact source authority changed")
    dataset = (
        session.execute(
            select(
                db.dataset_versions.c.manifest_sha256,
                db.dataset_versions.c.materialization_sha256,
            ).where(
                db.dataset_versions.c.dataset_id == snapshot.dataset_id,
                db.dataset_versions.c.dataset_version == snapshot.dataset_version,
                db.dataset_versions.c.publication_state == "PUBLISHED",
            )
        )
        .mappings()
        .one_or_none()
    )
    if dataset is None or (dataset["manifest_sha256"], dataset["materialization_sha256"]) != (
        snapshot.manifest_sha256,
        snapshot.materialization_sha256,
    ):
        raise ResearchIntegrityError("Portfolio pinned dataset changed")
    # Includes removed securities: every delta capture must belong to this pinned
    # dataset, whose accepted shared policy authority evaluates current rights.
    captures = (
        session.execute(
            select(
                db.artifact_captures.c.capture_id,
                db.artifact_captures.c.content_sha256,
            )
            .select_from(db.dataset_version_captures.join(db.artifact_captures))
            .where(
                db.dataset_version_captures.c.dataset_id == snapshot.dataset_id,
                db.dataset_version_captures.c.dataset_version == snapshot.dataset_version,
                db.artifact_captures.c.capture_id.in_(
                    {item.reference_price.daily_capture_id for item in snapshot.rebalance_deltas}
                ),
            )
            .limit(MAX_PORTFOLIO_DELTAS + 1)
        )
        .mappings()
        .all()
    )
    capture_map = {row["capture_id"]: row["content_sha256"] for row in captures}
    for delta in snapshot.rebalance_deltas:
        price = delta.reference_price
        if capture_map.get(price.daily_capture_id) != price.daily_content_sha256:
            raise ResearchIntegrityError("Portfolio reference capture authority missing")
    if not datasets_displayable(
        session, ((snapshot.dataset_id, snapshot.dataset_version),), at=_now()
    ):
        raise ResearchNotFound


def verify_portfolio(
    session: Session, sha: str, budget: ReadBudget | None = None
) -> VerifiedPortfolio:
    from core.read_models.research_common import _SHA256

    if not _SHA256.fullmatch(sha):
        raise ValueError("Portfolio SHA must be exact lowercase hex")
    budget = budget or ReadBudget()
    if sha in budget.verified:
        return budget.verified[sha]
    chain = _lineage_preflight(session, sha, budget)
    for header in reversed(chain):
        node_sha = header["portfolio_snapshot_sha256"]
        size = func.length(db.portfolio_snapshots.c.canonical_snapshot)
        payload_row = (
            session.execute(
                select(
                    case(
                        (
                            size <= MAX_PORTFOLIO_CANONICAL_BYTES,
                            db.portfolio_snapshots.c.canonical_snapshot,
                        ),
                        else_=None,
                    ).label("snapshot"),
                    case(
                        (
                            func.length(db.portfolio_snapshots.c.canonical_definition)
                            <= MAX_PORTFOLIO_CANONICAL_BYTES,
                            db.portfolio_snapshots.c.canonical_definition,
                        ),
                        else_=None,
                    ).label("definition"),
                ).where(
                    db.portfolio_snapshots.c.portfolio_snapshot_sha256 == node_sha,
                    db.portfolio_snapshots.c.publication_state == "PUBLISHED",
                )
            )
            .mappings()
            .one_or_none()
        )
        payload = None if payload_row is None else payload_row["snapshot"]
        if payload is None:
            raise PortfolioReadLimitError("Portfolio authority changed during read")
        raw = _as_bytes(payload)
        if len(raw) != header["canonical_size"]:
            raise ResearchIntegrityError("Portfolio canonical size changed")
        snapshot = decode_snapshot(raw)
        expected = _snapshot_values(snapshot)
        expected.pop("canonical_snapshot")
        if payload_row is None or not _same(
            payload_row["definition"], expected.pop("canonical_definition")
        ):
            raise ResearchIntegrityError("Portfolio definition bytes changed")
        if any(not _same(header[key], value) for key, value in expected.items()):
            raise ResearchIntegrityError("Portfolio parent columns changed")
        child_groups: tuple[tuple[Table, Any, Any, int], ...] = (
            (db.portfolio_holdings, snapshot.holdings, _holding_values, MAX_PORTFOLIO_HOLDINGS),
            (
                db.portfolio_rebalance_deltas,
                snapshot.rebalance_deltas,
                _delta_values,
                MAX_PORTFOLIO_DELTAS,
            ),
        )
        for table, items, values, maximum in child_groups:
            rows = (
                session.execute(
                    select(table)
                    .where(table.c.portfolio_snapshot_sha256 == node_sha)
                    .order_by(table.c.market, table.c.short_code)
                    .limit(maximum + 1)
                )
                .mappings()
                .all()
            )
            if len(rows) != len(items):
                raise ResearchIntegrityError("Portfolio child coverage changed")
            for row, item in zip(rows, items, strict=True):
                if any(not _same(row[key], value) for key, value in values(snapshot, item).items()):
                    raise ResearchIntegrityError("Portfolio persisted child changed")
        parent = snapshot.previous_portfolio_snapshot_sha256
        previous = None if parent is None else budget.verified[parent].snapshot
        verify_relations(snapshot, previous)
        _verify_sources(session, snapshot, budget)
        budget.verified[node_sha] = VerifiedPortfolio(snapshot, header["published_at"])
    return budget.verified[sha]
