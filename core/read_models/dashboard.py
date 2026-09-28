"""Bounded, read-only publication metadata for the Phase 11A dashboard."""

from __future__ import annotations

import re
from collections.abc import Sequence
from datetime import UTC, date, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import and_, or_, select
from sqlalchemy.engine.row import RowMapping
from sqlalchemy.orm import Session

from core.market_data.contracts import (
    LicenseStatus,
    RightsPolicy,
    SourcePolicyRef,
    evaluate_rights,
)
from core.market_data.krx import KRX_SOURCE_KEY
from core.market_data.opendart import (
    OPENDART_PROVENANCE_PURPOSE,
    OPENDART_PROVENANCE_STORAGE,
    OPENDART_SOURCE_KEY,
)
from core.market_data.persistence import (
    artifact_captures,
    backtest_runs,
    backtest_steps,
    data_source_policy_versions,
    dataset_version_captures,
    dataset_versions,
    factor_snapshots,
    ingestion_runs,
    portfolio_snapshots,
    ranking_snapshots,
    sector_regime_snapshots,
    trading_batches,
    universe_snapshots,
)
from core.market_data.validation import (
    SYNTHETIC_NORMALIZATION_PURPOSE,
    SYNTHETIC_NORMALIZATION_STORAGE,
    SYNTHETIC_VALIDATION_PURPOSE,
    SYNTHETIC_VALIDATION_STORAGE,
)

PublicationState = Literal["AVAILABLE", "NO_DATA", "RESTRICTED", "AMBIGUOUS"]
PublicationDomain = Literal[
    "UNIVERSE",
    "FACTORS",
    "RANKING",
    "SECTOR_REGIME",
    "BACKTEST",
    "PORTFOLIO",
    "TRADING_CORE",
]


class PublicationMetadata(BaseModel):
    """A display-safe pointer to one recent publication, never child rows."""

    model_config = ConfigDict(frozen=True)

    domain: PublicationDomain
    status: PublicationState
    as_of_date: date | None = None
    published_at: datetime | None = None
    recorded_at: datetime | None = None
    exact_sha256: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")
    result_grade: str | None = None
    logical_id: str | None = None
    logical_version: str | None = None


class DashboardSummary(BaseModel):
    model_config = ConfigDict(frozen=True)

    publications: tuple[PublicationMetadata, ...]


_DOMAIN_ORDER: tuple[PublicationDomain, ...] = (
    "UNIVERSE",
    "FACTORS",
    "RANKING",
    "SECTOR_REGIME",
    "BACKTEST",
    "PORTFOLIO",
    "TRADING_CORE",
)
_MAX_DISTINCT_SOURCE_POLICIES = 100
_MAX_PUBLISHED_PORTFOLIO_NODES = 512
_RIGHTS_REQUIREMENTS: dict[str, tuple[tuple[str, str], ...]] = {
    KRX_SOURCE_KEY: (
        (SYNTHETIC_VALIDATION_PURPOSE, SYNTHETIC_VALIDATION_STORAGE),
        (SYNTHETIC_NORMALIZATION_PURPOSE, SYNTHETIC_NORMALIZATION_STORAGE),
    ),
    OPENDART_SOURCE_KEY: (
        (SYNTHETIC_VALIDATION_PURPOSE, SYNTHETIC_VALIDATION_STORAGE),
        (OPENDART_PROVENANCE_PURPOSE, OPENDART_PROVENANCE_STORAGE),
    ),
}


def _empty(domain: PublicationDomain, status: PublicationState = "NO_DATA") -> PublicationMetadata:
    return PublicationMetadata(domain=domain, status=status)


def _dataset_policy_rows(
    session: Session,
    dataset_keys: tuple[tuple[str, str], ...],
) -> tuple[RowMapping, ...]:
    if not dataset_keys:
        return ()

    predicates = tuple(
        and_(
            dataset_version_captures.c.dataset_id == dataset_id,
            dataset_version_captures.c.dataset_version == dataset_version,
        )
        for dataset_id, dataset_version in sorted(set(dataset_keys))
    )
    statement = (
        select(
            data_source_policy_versions.c.source_key,
            data_source_policy_versions.c.policy_version,
            data_source_policy_versions.c.license_status,
            data_source_policy_versions.c.valid_from,
            data_source_policy_versions.c.valid_until,
            data_source_policy_versions.c.permitted_purposes,
            data_source_policy_versions.c.permitted_storage,
            data_source_policy_versions.c.retention_class,
            data_source_policy_versions.c.purge_dependency,
        )
        .select_from(
            dataset_version_captures.join(
                artifact_captures,
                dataset_version_captures.c.capture_id == artifact_captures.c.capture_id,
            )
            .join(ingestion_runs, artifact_captures.c.run_id == ingestion_runs.c.run_id)
            .join(
                data_source_policy_versions,
                and_(
                    ingestion_runs.c.source_key == data_source_policy_versions.c.source_key,
                    ingestion_runs.c.policy_version == data_source_policy_versions.c.policy_version,
                ),
            )
        )
        .where(or_(*predicates))
        .distinct()
        .order_by(
            data_source_policy_versions.c.source_key,
            data_source_policy_versions.c.policy_version,
        )
        .limit(_MAX_DISTINCT_SOURCE_POLICIES + 1)
    )
    return tuple(session.execute(statement).mappings().all())


def _dataset_displayable(
    session: Session,
    dataset_keys: tuple[tuple[str, str], ...],
    *,
    at: datetime,
) -> bool:
    rows = _dataset_policy_rows(session, dataset_keys)
    if not rows or len(rows) > _MAX_DISTINCT_SOURCE_POLICIES:
        return False

    checked: set[tuple[str, str]] = set()
    for row in rows:
        source_key = str(row["source_key"])
        policy_version = str(row["policy_version"])
        key = (source_key, policy_version)
        if key in checked:
            continue
        checked.add(key)
        requirements = _RIGHTS_REQUIREMENTS.get(source_key)
        if requirements is None:
            return False
        policy = RightsPolicy(
            policy=SourcePolicyRef(source_key=source_key, policy_version=policy_version),
            license_status=LicenseStatus(str(row["license_status"])),
            valid_from=row["valid_from"],
            valid_until=row["valid_until"],
            permitted_purposes=tuple(row["permitted_purposes"]),
            permitted_storage=tuple(row["permitted_storage"]),
            retention_class=str(row["retention_class"]),
            purge_dependency=str(row["purge_dependency"]),
        )
        if any(
            evaluate_rights(policy, as_of=at, purpose=purpose, storage=storage).value != "ELIGIBLE"
            for purpose, storage in requirements
        ):
            return False
    return bool(checked)


def _restricted(domain: PublicationDomain) -> PublicationMetadata:
    # Do not return hashes, grades, IDs, timestamps, or policy failure reasons after denial.
    return _empty(domain, "RESTRICTED")


def _single_dataset_card(
    session: Session,
    *,
    domain: PublicationDomain,
    row: RowMapping | None,
    dataset_id: str,
    dataset_version: str,
    exact_sha256: str,
    result_grade: str | None,
    logical_id: str | None = None,
    logical_version: str | None = None,
    as_of_date: date | None = None,
    published_at: datetime | None = None,
) -> PublicationMetadata:
    if row is None:
        return _empty(domain)
    if not _dataset_displayable(session, ((dataset_id, dataset_version),), at=datetime.now(UTC)):
        return _restricted(domain)
    return PublicationMetadata(
        domain=domain,
        status="AVAILABLE",
        as_of_date=as_of_date,
        published_at=published_at,
        exact_sha256=exact_sha256,
        result_grade=result_grade,
        logical_id=logical_id,
        logical_version=logical_version,
    )


def _universe(session: Session) -> PublicationMetadata:
    statement = (
        select(
            universe_snapshots.c.universe_id,
            universe_snapshots.c.universe_version,
            universe_snapshots.c.as_of_date,
            universe_snapshots.c.source_dataset_id,
            universe_snapshots.c.source_dataset_version,
            universe_snapshots.c.universe_sha256,
            universe_snapshots.c.published_at,
            dataset_versions.c.research_grade,
        )
        .select_from(
            universe_snapshots.join(
                dataset_versions,
                and_(
                    universe_snapshots.c.source_dataset_id == dataset_versions.c.dataset_id,
                    universe_snapshots.c.source_dataset_version
                    == dataset_versions.c.dataset_version,
                ),
            )
        )
        .where(universe_snapshots.c.publication_state == "PUBLISHED")
        .order_by(
            universe_snapshots.c.as_of_date.desc(),
            universe_snapshots.c.published_at.desc(),
            universe_snapshots.c.universe_sha256.asc(),
        )
        .limit(1)
    )
    row = session.execute(statement).mappings().first()
    if row is None:
        return _empty("UNIVERSE")
    return _single_dataset_card(
        session,
        domain="UNIVERSE",
        row=row,
        dataset_id=str(row["source_dataset_id"]),
        dataset_version=str(row["source_dataset_version"]),
        exact_sha256=str(row["universe_sha256"]),
        result_grade=str(row["research_grade"]),
        logical_id=str(row["universe_id"]),
        logical_version=str(row["universe_version"]),
        as_of_date=row["as_of_date"],
        published_at=row["published_at"],
    )


def _factors(session: Session) -> PublicationMetadata:
    statement = (
        select(
            factor_snapshots.c.factor_snapshot_sha256,
            factor_snapshots.c.factor_set_id,
            factor_snapshots.c.factor_set_version,
            factor_snapshots.c.dataset_id,
            factor_snapshots.c.dataset_version,
            factor_snapshots.c.as_of_date,
            factor_snapshots.c.published_at,
            dataset_versions.c.research_grade,
        )
        .select_from(
            factor_snapshots.join(
                dataset_versions,
                and_(
                    factor_snapshots.c.dataset_id == dataset_versions.c.dataset_id,
                    factor_snapshots.c.dataset_version == dataset_versions.c.dataset_version,
                ),
            )
        )
        .where(factor_snapshots.c.publication_state == "PUBLISHED")
        .order_by(
            factor_snapshots.c.as_of_date.desc(),
            factor_snapshots.c.published_at.desc(),
            factor_snapshots.c.factor_snapshot_sha256.asc(),
        )
        .limit(1)
    )
    row = session.execute(statement).mappings().first()
    return _single_dataset_card(
        session,
        domain="FACTORS",
        row=row,
        dataset_id=str(row["dataset_id"]) if row else "",
        dataset_version=str(row["dataset_version"]) if row else "",
        exact_sha256=str(row["factor_snapshot_sha256"]) if row else "",
        result_grade=str(row["research_grade"]) if row else None,
        logical_id=str(row["factor_set_id"]) if row else None,
        logical_version=str(row["factor_set_version"]) if row else None,
        as_of_date=row["as_of_date"] if row else None,
        published_at=row["published_at"] if row else None,
    )


def _ranking(session: Session) -> PublicationMetadata:
    statement = (
        select(
            ranking_snapshots.c.ranking_snapshot_sha256,
            ranking_snapshots.c.ranking_id,
            ranking_snapshots.c.ranking_version,
            ranking_snapshots.c.dataset_id,
            ranking_snapshots.c.dataset_version,
            ranking_snapshots.c.as_of_date,
            ranking_snapshots.c.published_at,
            dataset_versions.c.research_grade,
        )
        .select_from(
            ranking_snapshots.join(
                dataset_versions,
                and_(
                    ranking_snapshots.c.dataset_id == dataset_versions.c.dataset_id,
                    ranking_snapshots.c.dataset_version == dataset_versions.c.dataset_version,
                ),
            )
        )
        .where(ranking_snapshots.c.publication_state == "PUBLISHED")
        .order_by(
            ranking_snapshots.c.as_of_date.desc(),
            ranking_snapshots.c.published_at.desc(),
            ranking_snapshots.c.ranking_snapshot_sha256.asc(),
        )
        .limit(1)
    )
    row = session.execute(statement).mappings().first()
    return _single_dataset_card(
        session,
        domain="RANKING",
        row=row,
        dataset_id=str(row["dataset_id"]) if row else "",
        dataset_version=str(row["dataset_version"]) if row else "",
        exact_sha256=str(row["ranking_snapshot_sha256"]) if row else "",
        result_grade=str(row["research_grade"]) if row else None,
        logical_id=str(row["ranking_id"]) if row else None,
        logical_version=str(row["ranking_version"]) if row else None,
        as_of_date=row["as_of_date"] if row else None,
        published_at=row["published_at"] if row else None,
    )


def _sector_regime(session: Session) -> PublicationMetadata:
    row = (
        session.execute(
            select(
                sector_regime_snapshots.c.sector_regime_snapshot_sha256,
                sector_regime_snapshots.c.dataset_id,
                sector_regime_snapshots.c.dataset_version,
                sector_regime_snapshots.c.as_of_date,
                sector_regime_snapshots.c.published_at,
                sector_regime_snapshots.c.result_grade,
                sector_regime_snapshots.c.definition_id,
                sector_regime_snapshots.c.definition_version,
            )
            .where(sector_regime_snapshots.c.publication_state == "PUBLISHED")
            .order_by(
                sector_regime_snapshots.c.as_of_date.desc(),
                sector_regime_snapshots.c.published_at.desc(),
                sector_regime_snapshots.c.sector_regime_snapshot_sha256.asc(),
            )
            .limit(1)
        )
        .mappings()
        .first()
    )
    return _single_dataset_card(
        session,
        domain="SECTOR_REGIME",
        row=row,
        dataset_id=str(row["dataset_id"]) if row else "",
        dataset_version=str(row["dataset_version"]) if row else "",
        exact_sha256=str(row["sector_regime_snapshot_sha256"]) if row else "",
        result_grade=str(row["result_grade"]) if row else None,
        logical_id=str(row["definition_id"]) if row else None,
        logical_version=str(row["definition_version"]) if row else None,
        as_of_date=row["as_of_date"] if row else None,
        published_at=row["published_at"] if row else None,
    )


def _backtest(session: Session) -> PublicationMetadata:
    row = (
        session.execute(
            select(
                backtest_runs.c.backtest_result_sha256,
                backtest_runs.c.backtest_id,
                backtest_runs.c.backtest_version,
                backtest_runs.c.result_grade,
                backtest_runs.c.published_at,
            )
            .where(backtest_runs.c.publication_state == "PUBLISHED")
            .order_by(
                backtest_runs.c.published_at.desc(),
                backtest_runs.c.backtest_result_sha256.asc(),
            )
            .limit(1)
        )
        .mappings()
        .first()
    )
    if row is None:
        return _empty("BACKTEST")

    dataset_statement = (
        select(
            ranking_snapshots.c.dataset_id,
            ranking_snapshots.c.dataset_version,
            backtest_steps.c.execution_dataset_id,
            backtest_steps.c.execution_dataset_version,
        )
        .select_from(
            backtest_steps.join(
                ranking_snapshots,
                or_(
                    ranking_snapshots.c.ranking_snapshot_sha256
                    == backtest_steps.c.signal_ranking_snapshot_sha256,
                    ranking_snapshots.c.ranking_snapshot_sha256
                    == backtest_steps.c.execution_ranking_snapshot_sha256,
                ),
            )
        )
        .where(backtest_steps.c.backtest_result_sha256 == row["backtest_result_sha256"])
        .distinct()
        .order_by(
            ranking_snapshots.c.dataset_id,
            ranking_snapshots.c.dataset_version,
            backtest_steps.c.execution_dataset_id,
            backtest_steps.c.execution_dataset_version,
        )
        .limit(_MAX_DISTINCT_SOURCE_POLICIES + 1)
    )
    dataset_rows = session.execute(dataset_statement).mappings().all()
    dataset_keys = tuple(
        sorted(
            {(str(source["dataset_id"]), str(source["dataset_version"])) for source in dataset_rows}
            | {
                (str(source["execution_dataset_id"]), str(source["execution_dataset_version"]))
                for source in dataset_rows
            }
        )
    )
    if not dataset_keys or len(dataset_rows) > _MAX_DISTINCT_SOURCE_POLICIES:
        return _restricted("BACKTEST")
    if not _dataset_displayable(session, dataset_keys, at=datetime.now(UTC)):
        return _restricted("BACKTEST")
    return PublicationMetadata(
        domain="BACKTEST",
        status="AVAILABLE",
        published_at=row["published_at"],
        exact_sha256=str(row["backtest_result_sha256"]),
        result_grade=str(row["result_grade"]),
        logical_id=str(row["backtest_id"]),
        logical_version=str(row["backtest_version"]),
    )


def _validated_portfolio_terminal(rows: Sequence[RowMapping]) -> RowMapping | None:
    """Return the sole terminal only after validating every bounded published edge."""

    if not rows or len(rows) > _MAX_PUBLISHED_PORTFOLIO_NODES:
        return None

    nodes: dict[str, RowMapping] = {}
    parents: dict[str, str | None] = {}
    for row in rows:
        sha = row["portfolio_snapshot_sha256"]
        previous_sha = row["previous_portfolio_snapshot_sha256"]
        if (
            not isinstance(sha, str)
            or re.fullmatch(r"[0-9a-f]{64}", sha) is None
            or sha in nodes
            or row["publication_state"] != "PUBLISHED"
            or not isinstance(row["as_of_date"], date)
            or isinstance(row["as_of_date"], datetime)
            or not isinstance(row["published_at"], datetime)
            or row["published_at"].tzinfo is None
            or row["published_at"].utcoffset() is None
        ):
            return None
        for key in (
            "portfolio_id",
            "portfolio_version",
            "dataset_id",
            "dataset_version",
            "universe_id",
            "universe_version",
        ):
            if not isinstance(row[key], str) or not row[key].strip():
                return None
        if previous_sha is not None and (
            not isinstance(previous_sha, str) or re.fullmatch(r"[0-9a-f]{64}", previous_sha) is None
        ):
            return None
        nodes[sha] = row
        parents[sha] = previous_sha

    if any(parent_sha is not None and parent_sha not in nodes for parent_sha in parents.values()):
        return None

    # Walk every component iteratively. A cycle may coexist with a separate
    # apparently valid terminal, so terminal counting alone is insufficient.
    finished: set[str] = set()
    for start in nodes:
        if start in finished:
            continue
        active: set[str] = set()
        trail: list[str] = []
        current: str | None = start
        while current is not None and current not in finished and current not in active:
            active.add(current)
            trail.append(current)
            current = parents[current]
        if current is not None and current in active:
            return None

        finished.update(trail)

    for child_sha, parent_sha in parents.items():
        if parent_sha is None:
            continue
        parent = nodes[parent_sha]
        child = nodes[child_sha]
        if (
            parent["portfolio_id"] != child["portfolio_id"]
            or parent["as_of_date"] >= child["as_of_date"]
            or parent["dataset_id"] != child["dataset_id"]
            or parent["universe_id"] != child["universe_id"]
        ):
            return None

    parent_nodes = {parent for parent in parents.values() if parent is not None}
    terminals = [sha for sha in nodes if sha not in parent_nodes]
    if len(terminals) != 1:
        return None
    return nodes[terminals[0]]


def _portfolio(session: Session) -> PublicationMetadata:
    snapshot = portfolio_snapshots.alias("published_portfolio_lineage")
    statement = (
        select(
            snapshot.c.portfolio_snapshot_sha256,
            snapshot.c.portfolio_id,
            snapshot.c.portfolio_version,
            snapshot.c.as_of_date,
            snapshot.c.published_at,
            snapshot.c.publication_state,
            snapshot.c.previous_portfolio_snapshot_sha256,
            snapshot.c.dataset_id,
            snapshot.c.dataset_version,
            snapshot.c.universe_id,
            snapshot.c.universe_version,
            snapshot.c.ranking_snapshot_sha256,
            snapshot.c.sector_regime_snapshot_sha256,
            snapshot.c.result_grade,
        )
        .where(snapshot.c.publication_state == "PUBLISHED")
        .order_by(snapshot.c.portfolio_snapshot_sha256.asc())
        .limit(_MAX_PUBLISHED_PORTFOLIO_NODES + 1)
    )
    rows = session.execute(statement).mappings().all()
    if not rows:
        return _empty("PORTFOLIO")
    row = _validated_portfolio_terminal(rows)
    if row is None:
        return _empty("PORTFOLIO", "AMBIGUOUS")
    authority_ranking = ranking_snapshots.alias("portfolio_authority_ranking")
    authority_sector = sector_regime_snapshots.alias("portfolio_authority_sector")
    authority_statement = (
        select(
            authority_ranking.c.dataset_id.label("ranking_dataset_id"),
            authority_ranking.c.dataset_version.label("ranking_dataset_version"),
            authority_sector.c.dataset_id.label("sector_dataset_id"),
            authority_sector.c.dataset_version.label("sector_dataset_version"),
        )
        .select_from(
            authority_ranking.join(
                authority_sector,
                and_(
                    authority_sector.c.sector_regime_snapshot_sha256
                    == row["sector_regime_snapshot_sha256"],
                    authority_sector.c.ranking_snapshot_sha256
                    == authority_ranking.c.ranking_snapshot_sha256,
                    authority_sector.c.as_of_date == row["as_of_date"],
                ),
            )
        )
        .where(authority_ranking.c.ranking_snapshot_sha256 == row["ranking_snapshot_sha256"])
        .limit(1)
    )
    authority_row = session.execute(authority_statement).mappings().first()
    if authority_row is None:
        return _restricted("PORTFOLIO")
    dataset_keys = (
        (str(row["dataset_id"]), str(row["dataset_version"])),
        (str(authority_row["ranking_dataset_id"]), str(authority_row["ranking_dataset_version"])),
        (str(authority_row["sector_dataset_id"]), str(authority_row["sector_dataset_version"])),
    )
    if not _dataset_displayable(
        session,
        dataset_keys,
        at=datetime.now(UTC),
    ):
        return _restricted("PORTFOLIO")
    return PublicationMetadata(
        domain="PORTFOLIO",
        status="AVAILABLE",
        as_of_date=row["as_of_date"],
        published_at=row["published_at"],
        exact_sha256=str(row["portfolio_snapshot_sha256"]),
        result_grade=str(row["result_grade"]),
        logical_id=str(row["portfolio_id"]),
        logical_version=str(row["portfolio_version"]),
    )


def _trading_core(session: Session) -> PublicationMetadata:
    row = (
        session.execute(
            select(
                trading_batches.c.batch_sha256,
                trading_batches.c.result_grade,
                trading_batches.c.created_at,
                portfolio_snapshots.c.dataset_id,
                portfolio_snapshots.c.dataset_version,
                portfolio_snapshots.c.as_of_date,
                ranking_snapshots.c.dataset_id.label("ranking_dataset_id"),
                ranking_snapshots.c.dataset_version.label("ranking_dataset_version"),
                sector_regime_snapshots.c.dataset_id.label("sector_dataset_id"),
                sector_regime_snapshots.c.dataset_version.label("sector_dataset_version"),
            )
            .select_from(
                trading_batches.join(
                    portfolio_snapshots,
                    trading_batches.c.portfolio_snapshot_sha256
                    == portfolio_snapshots.c.portfolio_snapshot_sha256,
                )
                .join(
                    ranking_snapshots,
                    portfolio_snapshots.c.ranking_snapshot_sha256
                    == ranking_snapshots.c.ranking_snapshot_sha256,
                )
                .join(
                    sector_regime_snapshots,
                    and_(
                        portfolio_snapshots.c.sector_regime_snapshot_sha256
                        == sector_regime_snapshots.c.sector_regime_snapshot_sha256,
                        portfolio_snapshots.c.as_of_date == sector_regime_snapshots.c.as_of_date,
                    ),
                )
            )
            .order_by(
                trading_batches.c.created_at.desc(),
                trading_batches.c.batch_sha256.asc(),
            )
            .limit(1)
        )
        .mappings()
        .first()
    )
    if row is None:
        return _empty("TRADING_CORE")
    if not _dataset_displayable(
        session,
        (
            (str(row["dataset_id"]), str(row["dataset_version"])),
            (str(row["ranking_dataset_id"]), str(row["ranking_dataset_version"])),
            (str(row["sector_dataset_id"]), str(row["sector_dataset_version"])),
        ),
        at=datetime.now(UTC),
    ):
        return _restricted("TRADING_CORE")
    return PublicationMetadata(
        domain="TRADING_CORE",
        status="AVAILABLE",
        as_of_date=row["as_of_date"],
        recorded_at=row["created_at"],
        exact_sha256=str(row["batch_sha256"]),
        result_grade=str(row["result_grade"]),
    )


def get_dashboard_summary(session: Session) -> DashboardSummary:
    """Return one safe metadata card per domain in an explicit stable order."""

    cards = (
        _universe(session),
        _factors(session),
        _ranking(session),
        _sector_regime(session),
        _backtest(session),
        _portfolio(session),
        _trading_core(session),
    )
    if tuple(card.domain for card in cards) != _DOMAIN_ORDER:
        raise RuntimeError("dashboard domain order invariant failed")
    return DashboardSummary(publications=cards)


__all__ = ["DashboardSummary", "PublicationMetadata", "PublicationState", "get_dashboard_summary"]
