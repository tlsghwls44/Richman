"""P2-09 publication and P2-10 fixture acceptance integration tests."""

from __future__ import annotations

import json
import os
from datetime import UTC, date, datetime, timedelta
from hashlib import sha256
from pathlib import Path
from uuid import UUID, uuid4

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import Engine, func, select
from sqlalchemy.engine import make_url
from sqlalchemy.exc import DBAPIError

from core.config import Settings
from core.database import create_database_engine
from core.market_data.artifact_store import TemporaryLocalArtifactStore
from core.market_data.capture import capture_raw_artifact, request_set_sha256
from core.market_data.contracts import (
    DatasetVersionRef,
    PinnedDatasetRef,
)
from core.market_data.dataset_publication import DatasetReplayRecipe, KrxDailyReplayInput
from core.market_data.dataset_publisher import (
    DatasetPublicationConflictError,
    DatasetPublicationIntegrityError,
    DatasetPublicationRightsError,
    DatasetPublicationSpec,
    accept_research_dataset,
    build_and_publish_dataset,
    publish_dataset,
    replay_published_dataset,
)
from core.market_data.krx import (
    KRX_CAPTURE_PURPOSE,
    KRX_CAPTURE_STORAGE,
    KRX_SOURCE_KEY,
    krx_request_identity,
)
from core.market_data.persistence import (
    artifact_captures,
    data_source_policy_versions,
    dataset_version_captures,
    dataset_version_findings,
    dataset_versions,
    ingestion_runs,
    validation_findings,
)
from core.market_data.validation import (
    SYNTHETIC_NORMALIZATION_PURPOSE,
    SYNTHETIC_NORMALIZATION_STORAGE,
    SYNTHETIC_VALIDATION_PURPOSE,
    SYNTHETIC_VALIDATION_STORAGE,
)

ROOT = Path(__file__).resolve().parents[1]
BUSINESS_DATE = date(2025, 3, 6)
BUSINESS_DATE_TEXT = "20250306"
RUN_STARTED_AT = datetime(2025, 3, 6, 0, 0, tzinfo=UTC)
FETCHED_AT = datetime(2025, 3, 6, 0, 1, tzinfo=UTC)
TRUSTED_NOW = datetime(2026, 9, 25, 0, 0, tzinfo=UTC)


def _database_engine(monkeypatch: pytest.MonkeyPatch) -> Engine:
    dsn = os.environ.get("TEST_DATABASE_URL")
    if not dsn:
        pytest.skip("Set TEST_DATABASE_URL to a disposable non-production PostgreSQL database")
    if "supabase" in (make_url(dsn).host or "").casefold():
        pytest.fail("Dataset publication tests must not target shared Supabase")
    monkeypatch.setenv("DATABASE_URL", dsn)
    monkeypatch.setenv("APP_ENV", "DEVELOPMENT")
    engine = create_database_engine(Settings())
    assert engine is not None
    command.upgrade(Config(str(ROOT / "alembic.ini")), "head")
    return engine


def _daily_payload() -> bytes:
    row = {
        "BAS_DD": BUSINESS_DATE_TEXT,
        "ISU_CD": "000001",
        "ISU_NM": "Synthetic Security",
        "MKT_NM": "KOSPI",
        "SECT_TP_NM": "Synthetic sector",
        "TDD_CLSPRC": "101",
        "CMPPREVDD_PRC": "-2",
        "FLUC_RT": "-1.92",
        "TDD_OPNPRC": "100",
        "TDD_HGPRC": "103",
        "TDD_LWPRC": "98",
        "ACC_TRDVOL": "1000",
        "ACC_TRDVAL": "101000",
        "MKTCAP": "5000000",
        "LIST_SHRS": "50000",
    }
    return json.dumps({"OutBlock_1": [row]}, separators=(",", ":")).encode()


def _capture_fixture(
    engine: Engine,
    store: TemporaryLocalArtifactStore,
) -> UUID:
    request = krx_request_identity("kospi_daily_trading", BUSINESS_DATE)
    run_id = uuid4()
    capture_id = uuid4()
    policy_version = f"synthetic.p2-09.{uuid4().hex}"
    with engine.begin() as connection:
        connection.execute(
            data_source_policy_versions.insert(),
            {
                "source_key": KRX_SOURCE_KEY,
                "policy_version": policy_version,
                "license_status": "ACTIVE",
                "valid_from": RUN_STARTED_AT - timedelta(days=1),
                "valid_until": TRUSTED_NOW + timedelta(days=365),
                "permitted_purposes": [
                    KRX_CAPTURE_PURPOSE,
                    SYNTHETIC_VALIDATION_PURPOSE,
                    SYNTHETIC_NORMALIZATION_PURPOSE,
                ],
                "permitted_storage": [
                    KRX_CAPTURE_STORAGE,
                    SYNTHETIC_VALIDATION_STORAGE,
                    SYNTHETIC_NORMALIZATION_STORAGE,
                ],
                "retention_class": "synthetic.temporary",
                "purge_dependency": "synthetic.test_end",
                "created_at": RUN_STARTED_AT,
            },
        )
        connection.execute(
            ingestion_runs.insert(),
            {
                "run_id": run_id,
                "source_key": KRX_SOURCE_KEY,
                "policy_version": policy_version,
                "started_at": RUN_STARTED_AT,
                "request_set_sha256": request_set_sha256((request,)),
            },
        )
    capture_raw_artifact(
        engine=engine,
        store=store,
        run_id=run_id,
        capture_id=capture_id,
        request=request,
        request_set=(request,),
        payload=_daily_payload(),
        fetched_at=FETCHED_AT,
        purpose=KRX_CAPTURE_PURPOSE,
        storage=KRX_CAPTURE_STORAGE,
        source_revision=None,
        artifact_format="json",
    )
    return capture_id


@pytest.mark.integration
def test_publication_is_authoritative_atomic_immutable_and_pinnable(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    engine = _database_engine(monkeypatch)
    monkeypatch.setattr("core.market_data.capture._utc_now", lambda: TRUSTED_NOW)
    monkeypatch.setattr("core.market_data.validation._utc_now", lambda: TRUSTED_NOW)
    monkeypatch.setattr("core.market_data.dataset_publisher._utc_now", lambda: TRUSTED_NOW)
    store = TemporaryLocalArtifactStore(tmp_path / "artifacts")
    try:
        capture_id = _capture_fixture(engine, store)
        token = uuid4()
        recipe = DatasetReplayRecipe(
            krx_daily_inputs=(
                KrxDailyReplayInput(
                    capture_id=capture_id,
                    resource_key="kospi_daily_trading",
                    business_date=BUSINESS_DATE,
                    validation_evaluation_token=token,
                ),
            )
        )
        spec = DatasetPublicationSpec(
            dataset=DatasetVersionRef(
                dataset_id=f"synthetic.daily.{uuid4().hex}", dataset_version="v1"
            ),
            git_sha="a" * 40,
            dependency_lock_sha256="b" * 64,
            replay_recipe=recipe,
            coverage_start=BUSINESS_DATE,
            coverage_end=BUSINESS_DATE,
        )

        publication = build_and_publish_dataset(engine=engine, store=store, spec=spec)
        manifest = publication.manifest
        assert publication.materialization is not None
        assert publication.reused is False
        assert manifest.observation_count == 1
        assert manifest.excluded_observation_count == 0
        assert manifest.quarantine_count == 0
        assert tuple(item.capture_id for item in manifest.authoritative_captures) == (capture_id,)
        assert len(manifest.validation_finding_ids) > 0
        with engine.connect() as connection:
            row = (
                connection.execute(
                    select(dataset_versions).where(
                        dataset_versions.c.dataset_id == manifest.dataset.dataset_id,
                        dataset_versions.c.dataset_version == manifest.dataset.dataset_version,
                    )
                )
                .mappings()
                .one()
            )
            assert row["publication_state"] == "PUBLISHED"
            assert row["materialization_sha256"] == manifest.materialization_sha256
            assert row["replay_recipe_sha256"]
            assert row["published_at"] is not None
            assert row["published_by"] == "richman-p2-09-runtime-v1"

        pin = PinnedDatasetRef(
            dataset=manifest.dataset,
            manifest_sha256=publication.manifest_sha256,
        )
        replayed_manifest, replayed = replay_published_dataset(
            engine=engine,
            store=store,
            pinned_dataset=pin,
        )
        accepted = accept_research_dataset(
            engine=engine,
            store=store,
            pinned_dataset=pin,
        )
        assert replayed_manifest == manifest
        assert replayed == publication.materialization
        assert accepted.pinned_dataset == pin
        assert accepted.research_grade.value == "BOUNDED_RESEARCH"
        assert accepted.materialization_sha256 == manifest.materialization_sha256
        assert accepted.restrictions == manifest.restrictions
        assert accepted.known_gaps == manifest.known_gaps
        assert accepted.quarantine_count == 0

        retried = build_and_publish_dataset(engine=engine, store=store, spec=spec)
        assert retried.reused is True
        assert retried.manifest == manifest
        assert retried.manifest_sha256 == publication.manifest_sha256

        conflict = spec.model_copy(update={"git_sha": "c" * 40})
        with pytest.raises(DatasetPublicationConflictError):
            build_and_publish_dataset(engine=engine, store=store, spec=conflict)

        wrong_pin = PinnedDatasetRef(
            dataset=manifest.dataset,
            manifest_sha256="0" * 64,
        )
        with pytest.raises(DatasetPublicationIntegrityError, match="pinned manifest digest"):
            accept_research_dataset(engine=engine, store=store, pinned_dataset=wrong_pin)

        wrong_hash_manifest = manifest.model_copy(
            update={
                "dataset": DatasetVersionRef(
                    dataset_id=manifest.dataset.dataset_id,
                    dataset_version="bad-hash-v1",
                ),
                "materialization_sha256": "0" * 64,
            }
        )
        with pytest.raises(DatasetPublicationIntegrityError, match="materialization_sha256"):
            publish_dataset(engine=engine, store=store, manifest=wrong_hash_manifest)

        forged_capture = manifest.authoritative_captures[0].model_copy(
            update={"request_sha256": "f" * 64}
        )
        forged_capture_manifest = manifest.model_copy(
            update={
                "dataset": DatasetVersionRef(
                    dataset_id=manifest.dataset.dataset_id,
                    dataset_version="bad-capture-v1",
                ),
                "authoritative_captures": (forged_capture,),
            }
        )
        with pytest.raises(DatasetPublicationIntegrityError, match="authoritative_captures"):
            publish_dataset(engine=engine, store=store, manifest=forged_capture_manifest)

        new_recipe = DatasetReplayRecipe(
            krx_daily_inputs=(
                recipe.krx_daily_inputs[0].model_copy(
                    update={"validation_evaluation_token": uuid4()}
                ),
            )
        )
        invalid_manifest = manifest.model_copy(
            update={
                "dataset": DatasetVersionRef(
                    dataset_id=manifest.dataset.dataset_id,
                    dataset_version="bad-v1",
                ),
                "replay_recipe": new_recipe,
                "observation_count": 99,
            }
        )
        with engine.connect() as connection:
            before_findings = connection.execute(
                select(func.count())
                .select_from(validation_findings)
                .where(validation_findings.c.capture_id == capture_id)
            ).scalar_one()
        with pytest.raises(DatasetPublicationIntegrityError):
            publish_dataset(engine=engine, store=store, manifest=invalid_manifest)
        with engine.connect() as connection:
            after_findings = connection.execute(
                select(func.count())
                .select_from(validation_findings)
                .where(validation_findings.c.capture_id == capture_id)
            ).scalar_one()
            assert after_findings == before_findings
            assert (
                connection.execute(
                    select(func.count())
                    .select_from(dataset_versions)
                    .where(
                        dataset_versions.c.dataset_id == manifest.dataset.dataset_id,
                        dataset_versions.c.dataset_version == "bad-v1",
                    )
                ).scalar_one()
                == 0
            )

        with engine.begin() as connection:
            destination_values = dict(row)
            destination_values.update(
                {
                    "dataset_id": f"legacy.destination.{uuid4().hex}",
                    "dataset_version": "v1",
                    "manifest_sha256": sha256(b"legacy manifest").hexdigest(),
                    "canonical_manifest": b"{}",
                    "manifest_schema_version": "p2-01-v1",
                    "publication_state": "DRAFT",
                    "materialization_sha256": None,
                    "replay_recipe": None,
                    "replay_recipe_sha256": None,
                    "published_at": None,
                    "published_by": None,
                }
            )
            connection.execute(dataset_versions.insert().values(**destination_values))
            forged_published_values = dict(row)
            forged_published_values.update(
                {
                    "dataset_id": f"forged.published.{uuid4().hex}",
                    "dataset_version": "v1",
                    "manifest_sha256": sha256(b"forged manifest").hexdigest(),
                    "canonical_manifest": b"forged canonical manifest",
                }
            )
            with pytest.raises(DBAPIError):
                with connection.begin_nested():
                    connection.execute(dataset_versions.insert().values(**forged_published_values))
            with pytest.raises(DBAPIError):
                with connection.begin_nested():
                    connection.execute(
                        dataset_versions.update()
                        .where(
                            dataset_versions.c.dataset_id == manifest.dataset.dataset_id,
                            dataset_versions.c.dataset_version == manifest.dataset.dataset_version,
                        )
                        .values(observation_count=77)
                    )
            with pytest.raises(DBAPIError):
                with connection.begin_nested():
                    connection.execute(
                        dataset_version_captures.delete().where(
                            dataset_version_captures.c.dataset_id == manifest.dataset.dataset_id,
                            dataset_version_captures.c.dataset_version
                            == manifest.dataset.dataset_version,
                        )
                    )
            with pytest.raises(DBAPIError):
                with connection.begin_nested():
                    connection.execute(
                        dataset_version_captures.update()
                        .where(
                            dataset_version_captures.c.dataset_id == manifest.dataset.dataset_id,
                            dataset_version_captures.c.dataset_version
                            == manifest.dataset.dataset_version,
                        )
                        .values(
                            dataset_id=destination_values["dataset_id"],
                            dataset_version=destination_values["dataset_version"],
                        )
                    )
            with pytest.raises(DBAPIError):
                with connection.begin_nested():
                    connection.execute(
                        dataset_version_findings.update()
                        .where(
                            dataset_version_findings.c.dataset_id == manifest.dataset.dataset_id,
                            dataset_version_findings.c.dataset_version
                            == manifest.dataset.dataset_version,
                        )
                        .values(
                            dataset_id=destination_values["dataset_id"],
                            dataset_version=destination_values["dataset_version"],
                        )
                    )
            with pytest.raises(DBAPIError):
                with connection.begin_nested():
                    connection.execute(
                        artifact_captures.update()
                        .where(artifact_captures.c.capture_id == capture_id)
                        .values(request_sha256="f" * 64)
                    )
            with pytest.raises(DBAPIError):
                with connection.begin_nested():
                    connection.execute(
                        validation_findings.update()
                        .where(
                            validation_findings.c.finding_id == manifest.validation_finding_ids[0]
                        )
                        .values(disposition="REJECTED")
                    )
            with pytest.raises(DBAPIError):
                with connection.begin_nested():
                    connection.execute(
                        ingestion_runs.update()
                        .where(
                            ingestion_runs.c.run_id == manifest.authoritative_captures[0].run.run_id
                        )
                        .values(request_set_sha256="e" * 64)
                    )
            assert connection.execute(
                select(func.count())
                .select_from(dataset_version_findings)
                .where(
                    dataset_version_findings.c.dataset_id == manifest.dataset.dataset_id,
                    dataset_version_findings.c.dataset_version == manifest.dataset.dataset_version,
                )
            ).scalar_one() == len(manifest.validation_finding_ids)

        with engine.begin() as connection:
            policy_key = connection.execute(
                select(ingestion_runs.c.source_key, ingestion_runs.c.policy_version).where(
                    ingestion_runs.c.run_id == manifest.authoritative_captures[0].run.run_id
                )
            ).one()
            connection.execute(
                data_source_policy_versions.update()
                .where(
                    data_source_policy_versions.c.source_key == policy_key.source_key,
                    data_source_policy_versions.c.policy_version == policy_key.policy_version,
                )
                .values(license_status="REVOKED")
            )
        with pytest.raises(DatasetPublicationRightsError):
            accept_research_dataset(engine=engine, store=store, pinned_dataset=pin)
    finally:
        engine.dispose()


def test_research_pin_rejects_mutable_version_aliases() -> None:
    for alias in ("latest", "current", "head", "default"):
        with pytest.raises(ValueError):
            PinnedDatasetRef(
                dataset={"dataset_id": "synthetic.daily", "dataset_version": alias},
                manifest_sha256="a" * 64,
            )
