"""Shared Phase 11 current display-rights checks for published research."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime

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
    data_source_policy_versions,
    dataset_version_captures,
    ingestion_runs,
)
from core.market_data.validation import (
    SYNTHETIC_NORMALIZATION_PURPOSE,
    SYNTHETIC_NORMALIZATION_STORAGE,
    SYNTHETIC_VALIDATION_PURPOSE,
    SYNTHETIC_VALIDATION_STORAGE,
)

_MAX_DISTINCT_SOURCE_POLICIES = 100
_MAX_DISTINCT_DATASET_KEYS = 10_001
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


def _dataset_policy_rows(
    session: Session,
    dataset_keys: Sequence[tuple[str, str]],
) -> tuple[RowMapping, ...]:
    normalized_keys = tuple(sorted(set(dataset_keys)))
    if not normalized_keys or len(normalized_keys) > _MAX_DISTINCT_DATASET_KEYS:
        return ()

    predicates = tuple(
        and_(
            dataset_version_captures.c.dataset_id == dataset_id,
            dataset_version_captures.c.dataset_version == dataset_version,
        )
        for dataset_id, dataset_version in normalized_keys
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
            dataset_version_captures.outerjoin(
                artifact_captures,
                dataset_version_captures.c.capture_id == artifact_captures.c.capture_id,
            )
            .outerjoin(ingestion_runs, artifact_captures.c.run_id == ingestion_runs.c.run_id)
            .outerjoin(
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


def datasets_displayable(
    session: Session,
    dataset_keys: Sequence[tuple[str, str]],
    *,
    at: datetime,
) -> bool:
    """Use the accepted Phase 11A policy authority for every pinned dataset."""

    rows = _dataset_policy_rows(session, dataset_keys)
    if not rows or len(rows) > _MAX_DISTINCT_SOURCE_POLICIES:
        return False

    normalized_keys = tuple(sorted(set(dataset_keys)))
    if len(normalized_keys) > _MAX_DISTINCT_DATASET_KEYS:
        return False
    predicates = tuple(
        and_(
            dataset_version_captures.c.dataset_id == dataset_id,
            dataset_version_captures.c.dataset_version == dataset_version,
        )
        for dataset_id, dataset_version in normalized_keys
    )
    covered = (
        session.execute(
            select(
                dataset_version_captures.c.dataset_id,
                dataset_version_captures.c.dataset_version,
            )
            .where(or_(*predicates))
            .distinct()
            .limit(_MAX_DISTINCT_DATASET_KEYS + 1)
        )
        .mappings()
        .all()
    )
    if len(covered) > _MAX_DISTINCT_DATASET_KEYS or {
        (str(row["dataset_id"]), str(row["dataset_version"])) for row in covered
    } != set(normalized_keys):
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
        try:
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
        except (TypeError, ValueError):
            return False
        if any(
            evaluate_rights(policy, as_of=at, purpose=purpose, storage=storage).value != "ELIGIBLE"
            for purpose, storage in requirements
        ):
            return False
    return bool(checked)


__all__ = ["datasets_displayable"]
