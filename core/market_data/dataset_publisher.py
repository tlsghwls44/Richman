"""Authoritative P2-09 dataset replay, publication, and P2-10 fixture acceptance."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, date, datetime
from typing import Literal
from uuid import UUID

from pydantic import model_validator
from sqlalchemy import select, text
from sqlalchemy.engine import Connection, Engine, RowMapping

from core.market_data.artifact_store import TemporaryLocalArtifactStore
from core.market_data.canonical import (
    canonical_json_bytes,
    decode_p2_09_manifest,
    manifest_sha256,
    sha256_bytes,
)
from core.market_data.contracts import (
    ArtifactCaptureRef,
    ContractModel,
    DatasetGrade,
    DatasetVersionRef,
    PinnedDatasetRef,
    RightsDecisionCode,
    ValidationDisposition,
    ValidationFinding,
    evaluate_rights,
)
from core.market_data.dataset_publication import (
    DatasetKnownGapCode,
    DatasetMaterialization,
    DatasetPublicationManifest,
    DatasetReplayRecipe,
    DatasetRestrictionCode,
    dataset_materialization_sha256,
)
from core.market_data.financial_pit import (
    FinancialPITSelection,
    FinancialReconstructionResult,
    PITEligibility,
    ReconstructionPeriod,
    reconstruct_financial_observations_as_of,
    select_financial_facts_as_of,
)
from core.market_data.krx import KRX_SOURCE_KEY, krx_validation_rules
from core.market_data.krx_normalization import (
    KrxDailyNormalizationResult,
    KrxMarket,
    KrxMasterNormalizationResult,
    KrxTradeActivity,
    normalize_daily_capture,
    normalize_master_capture,
)
from core.market_data.opendart import (
    OPENDART_PROVENANCE_PURPOSE,
    OPENDART_PROVENANCE_STORAGE,
    OPENDART_SOURCE_KEY,
    OpenDartFinancialAuthority,
    read_opendart_financial_authority,
)
from core.market_data.opendart_financial import normalize_opendart_financial_capture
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
    ValidationLineageError,
    ValidationReport,
    _load_capture_and_policy,
    validate_capture,
)

P2_09_PUBLISHER_IDENTITY = "richman-p2-09-runtime-v1"
_REQUIRED_RESTRICTIONS = tuple(DatasetRestrictionCode)
_REQUIRED_KNOWN_GAPS = tuple(DatasetKnownGapCode)


class DatasetPublicationError(RuntimeError):
    """Base error for fail-closed publication and exact replay operations."""


class DatasetPublicationConflictError(DatasetPublicationError):
    """A dataset/version already names a different semantic publication."""


class DatasetPublicationIntegrityError(DatasetPublicationError):
    """Persisted or replayed publication metadata does not match its authority."""


class DatasetPublicationRightsError(DatasetPublicationError):
    """Current source rights do not permit replay or idempotent reuse."""


class DatasetPublicationSpec(ContractModel):
    """Caller-authored publication metadata excluding all replay-derived values."""

    dataset: DatasetVersionRef
    git_sha: str
    dependency_lock_sha256: str
    replay_recipe: DatasetReplayRecipe
    coverage_start: date
    coverage_end: date
    restrictions: tuple[DatasetRestrictionCode, ...] = _REQUIRED_RESTRICTIONS
    known_gaps: tuple[DatasetKnownGapCode, ...] = _REQUIRED_KNOWN_GAPS

    @model_validator(mode="after")
    def validate_spec(self) -> DatasetPublicationSpec:
        if self.coverage_start > self.coverage_end:
            raise ValueError("coverage_start must not be later than coverage_end")
        if len(set(self.restrictions)) != len(self.restrictions):
            raise ValueError("restriction codes must be unique")
        if len(set(self.known_gaps)) != len(self.known_gaps):
            raise ValueError("known-gap codes must be unique")
        return self


class ResearchDatasetAcceptance(ContractModel):
    """P2-10 evidence that an exact synthetic fixture pin replayed successfully."""

    pinned_dataset: PinnedDatasetRef
    research_grade: Literal[DatasetGrade.BOUNDED_RESEARCH] = DatasetGrade.BOUNDED_RESEARCH
    materialization_sha256: str
    observation_count: int
    excluded_observation_count: int
    quarantine_count: int
    restrictions: tuple[DatasetRestrictionCode, ...]
    known_gaps: tuple[DatasetKnownGapCode, ...]


@dataclass(frozen=True, slots=True)
class DatasetPublicationResult:
    manifest: DatasetPublicationManifest
    manifest_sha256: str
    materialization: DatasetMaterialization | None
    reused: bool


@dataclass(frozen=True, slots=True)
class _ReplayResult:
    materialization: DatasetMaterialization
    captures: tuple[ArtifactCaptureRef, ...]
    finding_ids: tuple[UUID, ...]
    observation_count: int
    excluded_observation_count: int
    quarantine_count: int
    markets: tuple[KrxMarket, ...]


def _utc_now() -> datetime:
    return datetime.now(UTC)


def _recipe_capture_ids(recipe: DatasetReplayRecipe) -> tuple[UUID, ...]:
    ids = [item.capture_id for item in recipe.krx_daily_inputs]
    ids.extend(item.capture_id for item in recipe.krx_master_inputs)
    for financial_input in recipe.financial_pit_inputs:
        for query in financial_input.captures:
            ids.extend((query.discovery_capture_id, query.content_capture_id))
    if len(set(ids)) != len(ids):
        raise DatasetPublicationIntegrityError("replay recipe has duplicate capture references")
    return tuple(sorted(ids, key=str))


def _financial_capture_ids(recipe: DatasetReplayRecipe) -> frozenset[UUID]:
    return frozenset(
        capture_id
        for item in recipe.financial_pit_inputs
        for query in item.captures
        for capture_id in (query.discovery_capture_id, query.content_capture_id)
    )


def _require_current_rights(
    connection: Connection,
    recipe: DatasetReplayRecipe,
    *,
    at: datetime,
) -> tuple[ArtifactCaptureRef, ...]:
    financial_ids = _financial_capture_ids(recipe)
    capture_ids = _recipe_capture_ids(recipe)
    locked_capture_ids = tuple(
        connection.execute(
            select(artifact_captures.c.capture_id)
            .where(artifact_captures.c.capture_id.in_(capture_ids))
            .order_by(artifact_captures.c.capture_id)
            .with_for_update()
        ).scalars()
    )
    if set(locked_capture_ids) != set(capture_ids):
        raise DatasetPublicationIntegrityError("replay capture identity is not authoritative")

    first_pass = tuple(
        _load_capture_and_policy(connection, capture_id)[0] for capture_id in capture_ids
    )
    run_ids = tuple(sorted({capture.run.run_id for capture in first_pass}, key=str))
    locked_run_ids = tuple(
        connection.execute(
            select(ingestion_runs.c.run_id)
            .where(ingestion_runs.c.run_id.in_(run_ids))
            .order_by(ingestion_runs.c.run_id)
            .with_for_update()
        ).scalars()
    )
    if set(locked_run_ids) != set(run_ids):
        raise DatasetPublicationIntegrityError("replay ingestion run identity is not authoritative")
    policy_keys = tuple(
        sorted(
            {
                (capture.run.policy.source_key, capture.run.policy.policy_version)
                for capture in first_pass
            }
        )
    )
    for source_key, policy_version in policy_keys:
        locked_policy = connection.execute(
            select(data_source_policy_versions.c.source_key)
            .where(
                data_source_policy_versions.c.source_key == source_key,
                data_source_policy_versions.c.policy_version == policy_version,
            )
            .with_for_update()
        ).scalar_one_or_none()
        if locked_policy is None:
            raise DatasetPublicationIntegrityError("replay source policy is not authoritative")

    captures: list[ArtifactCaptureRef] = []
    for capture_id in capture_ids:
        try:
            capture, policy = _load_capture_and_policy(connection, capture_id)
        except ValidationLineageError as exc:
            raise DatasetPublicationIntegrityError(
                "replay capture identity is not authoritative"
            ) from exc
        if at < capture.fetched_at:
            raise DatasetPublicationIntegrityError("replay time precedes authoritative capture")
        if not capture.run.policy.policy_version.casefold().startswith("synthetic."):
            raise DatasetPublicationIntegrityError(
                "P2-09 replay is restricted to synthetic/evidence fixture policies"
            )
        if capture_id in financial_ids:
            if capture.resource.source_key != OPENDART_SOURCE_KEY:
                raise DatasetPublicationIntegrityError(
                    "financial recipe resolved a non-OpenDART capture"
                )
            rights = (
                (SYNTHETIC_VALIDATION_PURPOSE, SYNTHETIC_VALIDATION_STORAGE),
                (OPENDART_PROVENANCE_PURPOSE, OPENDART_PROVENANCE_STORAGE),
            )
        else:
            if capture.resource.source_key != KRX_SOURCE_KEY:
                raise DatasetPublicationIntegrityError("KRX recipe resolved a non-KRX capture")
            rights = (
                (SYNTHETIC_VALIDATION_PURPOSE, SYNTHETIC_VALIDATION_STORAGE),
                (SYNTHETIC_NORMALIZATION_PURPOSE, SYNTHETIC_NORMALIZATION_STORAGE),
            )
        for purpose, storage in rights:
            decision = evaluate_rights(policy, as_of=at, purpose=purpose, storage=storage)
            if decision is not RightsDecisionCode.ELIGIBLE:
                raise DatasetPublicationRightsError(
                    f"current rights deny replay for capture {capture_id}: {decision.value}"
                )
        captures.append(capture)
    return tuple(captures)


def _require_valid_report(report: ValidationReport, capture_id: UUID) -> None:
    if (
        report.capture_id != capture_id
        or report.aggregate_disposition is not ValidationDisposition.VALID
    ):
        raise DatasetPublicationIntegrityError("authoritative validation is not usable")
    if not report.findings or any(
        finding.disposition is not ValidationDisposition.VALID for finding in report.findings
    ):
        raise DatasetPublicationIntegrityError("replay findings are not all VALID")


def _record_report_findings(
    findings: dict[UUID, ValidationFinding], report: ValidationReport
) -> None:
    for finding in report.findings:
        if finding.finding_id in findings:
            raise DatasetPublicationIntegrityError(
                "replay produced duplicate validation finding references"
            )
        findings[finding.finding_id] = finding


def _lock_and_verify_findings(
    connection: Connection,
    findings: tuple[ValidationFinding, ...],
) -> None:
    if not findings:
        return
    finding_ids = tuple(sorted((item.finding_id for item in findings), key=str))
    rows = (
        connection.execute(
            select(validation_findings)
            .where(validation_findings.c.finding_id.in_(finding_ids))
            .order_by(validation_findings.c.finding_id)
            .with_for_update()
        )
        .mappings()
        .all()
    )
    expected = {item.finding_id: item for item in findings}
    if {row["finding_id"] for row in rows} != set(expected):
        raise DatasetPublicationIntegrityError("replay finding identity is not authoritative")
    for row in rows:
        finding = expected[row["finding_id"]]
        if (
            row["capture_id"] != finding.capture_id
            or row["content_sha256"] != finding.artifact.content_sha256
            or row["content_length"] != finding.artifact.content_length
            or row["rule_id"] != finding.rule_id
            or row["rule_version"] != finding.rule_version
            or row["severity"] != finding.severity.value
            or row["disposition"] != finding.disposition.value
            or row["reason_code"] != finding.reason_code
            or row["evaluated_at"] != finding.evaluated_at
        ):
            raise DatasetPublicationIntegrityError("persisted replay finding changed lineage")


def _replay_recipe(
    connection: Connection,
    *,
    engine: Engine,
    store: TemporaryLocalArtifactStore,
    recipe: DatasetReplayRecipe,
) -> _ReplayResult:
    captures = _require_current_rights(connection, recipe, at=_utc_now())
    findings: dict[UUID, ValidationFinding] = {}
    daily_results: list[KrxDailyNormalizationResult] = []
    master_results: list[KrxMasterNormalizationResult] = []
    financial_results: list[FinancialPITSelection] = []
    reconstruction_results: list[FinancialReconstructionResult] = []
    excluded_normalized_financial_facts = 0

    for daily_input in recipe.krx_daily_inputs:
        daily_result = normalize_daily_capture(
            engine=engine,
            store=store,
            capture_id=daily_input.capture_id,
            resource_key=daily_input.resource_key,
            business_date=daily_input.business_date,
            validation_evaluation_token=daily_input.validation_evaluation_token,
            connection=connection,
        )
        report = validate_capture(
            engine=engine,
            store=store,
            capture_id=daily_input.capture_id,
            evaluation_token=daily_input.validation_evaluation_token,
            rules=krx_validation_rules(daily_input.resource_key, daily_input.business_date),
            connection=connection,
        )
        _require_valid_report(report, daily_input.capture_id)
        _record_report_findings(findings, report)
        daily_results.append(daily_result)

    for master_input in recipe.krx_master_inputs:
        master_result = normalize_master_capture(
            engine=engine,
            store=store,
            capture_id=master_input.capture_id,
            resource_key=master_input.resource_key,
            business_date=master_input.business_date,
            validation_evaluation_token=master_input.validation_evaluation_token,
            connection=connection,
        )
        report = validate_capture(
            engine=engine,
            store=store,
            capture_id=master_input.capture_id,
            evaluation_token=master_input.validation_evaluation_token,
            rules=krx_validation_rules(master_input.resource_key, master_input.business_date),
            connection=connection,
        )
        _require_valid_report(report, master_input.capture_id)
        _record_report_findings(findings, report)
        master_results.append(master_result)

    for financial_input in recipe.financial_pit_inputs:
        for query in financial_input.captures:
            authority: OpenDartFinancialAuthority = read_opendart_financial_authority(
                engine=engine,
                store=store,
                discovery_capture_id=query.discovery_capture_id,
                discovery_corp_code=query.discovery_corp_code,
                discovery_bgn_de=query.discovery_bgn_de,
                discovery_end_de=query.discovery_end_de,
                discovery_pblntf_detail_ty=query.discovery_pblntf_detail_ty,
                discovery_evaluation_token=query.discovery_evaluation_token,
                rcept_no=query.rcept_no,
                reprt_code=query.reprt_code,
                content_capture_id=query.content_capture_id,
                content_evaluation_token=query.content_evaluation_token,
                connection=connection,
            )
            _require_valid_report(authority.discovery_validation, query.discovery_capture_id)
            _require_valid_report(authority.content_validation, query.content_capture_id)
            for report in (authority.discovery_validation, authority.content_validation):
                _record_report_findings(findings, report)
            normalized = normalize_opendart_financial_capture(
                engine=engine,
                store=store,
                discovery_capture_id=query.discovery_capture_id,
                discovery_corp_code=query.discovery_corp_code,
                discovery_bgn_de=query.discovery_bgn_de,
                discovery_end_de=query.discovery_end_de,
                discovery_pblntf_detail_ty=query.discovery_pblntf_detail_ty,
                discovery_evaluation_token=query.discovery_evaluation_token,
                rcept_no=query.rcept_no,
                reprt_code=query.reprt_code,
                content_capture_id=query.content_capture_id,
                content_evaluation_token=query.content_evaluation_token,
                connection=connection,
            )
            excluded_normalized_financial_facts += len(normalized.excluded_facts)

        selections = select_financial_facts_as_of(
            engine=engine,
            store=store,
            captures=financial_input.captures,
            cutoff=financial_input.cutoff,
            version_evidence=financial_input.version_evidence,
            withdrawal_evidence=financial_input.withdrawal_evidence,
            connection=connection,
        )
        financial_results.extend(selections)
        for period in financial_input.reconstruction_periods:
            reconstruction_results.extend(
                reconstruct_financial_observations_as_of(
                    engine=engine,
                    store=store,
                    captures=financial_input.captures,
                    cutoff=financial_input.cutoff,
                    period=ReconstructionPeriod(period),
                    concepts=financial_input.reconstruction_concepts,
                    version_evidence=financial_input.version_evidence,
                    withdrawal_evidence=financial_input.withdrawal_evidence,
                    connection=connection,
                )
            )

    materialization = DatasetMaterialization(
        krx_daily=tuple(daily_results),
        krx_master=tuple(master_results),
        financial_pit=tuple(financial_results),
        financial_reconstructions=tuple(reconstruction_results),
    )
    finding_values = tuple(findings.values())
    _lock_and_verify_findings(connection, finding_values)
    if any(finding.disposition is not ValidationDisposition.VALID for finding in finding_values):
        raise DatasetPublicationIntegrityError("replay produced non-VALID findings")

    observation_count = sum(
        row.trade_activity is KrxTradeActivity.TRADED
        for result in daily_results
        for row in result.observations
    )
    observation_count += sum(len(result.observations) for result in master_results)
    observation_count += sum(
        selection.eligibility is PITEligibility.ELIGIBLE for selection in financial_results
    )
    observation_count += sum(
        result.eligibility is PITEligibility.ELIGIBLE for result in reconstruction_results
    )
    excluded_observation_count = sum(
        row.trade_activity is KrxTradeActivity.NO_TRADE
        for result in daily_results
        for row in result.observations
    )
    excluded_observation_count += sum(
        selection.eligibility is PITEligibility.INELIGIBLE for selection in financial_results
    )
    excluded_observation_count += sum(
        result.eligibility is PITEligibility.INELIGIBLE for result in reconstruction_results
    )
    excluded_observation_count += excluded_normalized_financial_facts
    quarantine_count = sum(
        finding.disposition is ValidationDisposition.QUARANTINED for finding in finding_values
    )

    markets = {result.market for result in daily_results}
    markets.update(result.market for result in master_results)
    for selection in financial_results:
        for candidate in selection.candidates:
            markets.add(KrxMarket(candidate.fact.market.value))
    if not markets:
        raise DatasetPublicationIntegrityError("replay did not resolve a dataset market")

    return _ReplayResult(
        materialization=materialization,
        captures=captures,
        finding_ids=tuple(sorted(findings, key=str)),
        observation_count=observation_count,
        excluded_observation_count=excluded_observation_count,
        quarantine_count=quarantine_count,
        markets=tuple(sorted(markets, key=lambda market: market.value)),
    )


def _verify_coverage(
    replay: _ReplayResult,
    *,
    coverage_start: date,
    coverage_end: date,
) -> None:
    dates = [result.lineage.requested_business_date for result in replay.materialization.krx_daily]
    dates.extend(
        result.lineage.requested_business_date for result in replay.materialization.krx_master
    )
    dates.extend(
        candidate.source_filing_date
        for selection in replay.materialization.financial_pit
        for candidate in selection.candidates
    )
    dates.extend(
        result.derived_fact.context.end_date
        for result in replay.materialization.financial_reconstructions
        if result.derived_fact is not None and result.derived_fact.context.end_date is not None
    )
    if any(value < coverage_start or value > coverage_end for value in dates):
        raise DatasetPublicationIntegrityError("manifest coverage does not contain replay output")


def _manifest_for_spec(
    spec: DatasetPublicationSpec,
    replay: _ReplayResult,
) -> DatasetPublicationManifest:
    _verify_coverage(
        replay,
        coverage_start=spec.coverage_start,
        coverage_end=spec.coverage_end,
    )
    return DatasetPublicationManifest(
        dataset=spec.dataset,
        created_at=_utc_now(),
        git_sha=spec.git_sha,
        dependency_lock_sha256=spec.dependency_lock_sha256,
        replay_recipe=spec.replay_recipe,
        authoritative_captures=replay.captures,
        validation_finding_ids=replay.finding_ids,
        materialization_sha256=dataset_materialization_sha256(replay.materialization),
        coverage_start=spec.coverage_start,
        coverage_end=spec.coverage_end,
        markets=replay.markets,
        restrictions=spec.restrictions,
        known_gaps=spec.known_gaps,
        observation_count=replay.observation_count,
        excluded_observation_count=replay.excluded_observation_count,
        quarantine_count=replay.quarantine_count,
    )


def _verify_manifest_against_replay(
    manifest: DatasetPublicationManifest,
    replay: _ReplayResult,
) -> None:
    _verify_coverage(
        replay,
        coverage_start=manifest.coverage_start,
        coverage_end=manifest.coverage_end,
    )
    expected = {
        "authoritative_captures": replay.captures,
        "validation_finding_ids": replay.finding_ids,
        "materialization_sha256": dataset_materialization_sha256(replay.materialization),
        "observation_count": replay.observation_count,
        "excluded_observation_count": replay.excluded_observation_count,
        "quarantine_count": replay.quarantine_count,
        "markets": replay.markets,
    }
    for field, value in expected.items():
        if getattr(manifest, field) != value:
            raise DatasetPublicationIntegrityError(f"manifest {field} does not match replay")


def _lock_dataset_version(connection: Connection, dataset: DatasetVersionRef) -> None:
    connection.execute(
        text("SELECT pg_advisory_xact_lock(hashtext(:dataset_id), hashtext(:dataset_version))"),
        {"dataset_id": dataset.dataset_id, "dataset_version": dataset.dataset_version},
    )


def _load_registry_row(
    connection: Connection,
    dataset: DatasetVersionRef,
    *,
    for_update: bool = False,
) -> RowMapping | None:
    statement = select(dataset_versions).where(
        dataset_versions.c.dataset_id == dataset.dataset_id,
        dataset_versions.c.dataset_version == dataset.dataset_version,
    )
    if for_update:
        statement = statement.with_for_update()
    return connection.execute(statement).mappings().one_or_none()


def _manifest_from_registry_row(
    connection: Connection,
    row: RowMapping,
) -> DatasetPublicationManifest:
    if row["manifest_schema_version"] != "p2-09-v1" or row["publication_state"] != "PUBLISHED":
        raise DatasetPublicationConflictError("dataset version is not a published P2-09 version")
    canonical_manifest = row["canonical_manifest"]
    if sha256_bytes(canonical_manifest) != row["manifest_sha256"]:
        raise DatasetPublicationIntegrityError("registry canonical manifest hash mismatch")
    try:
        manifest = decode_p2_09_manifest(canonical_manifest)
    except Exception as exc:
        raise DatasetPublicationIntegrityError("registry canonical manifest is invalid") from exc
    if (
        manifest_sha256(manifest) != row["manifest_sha256"]
        or manifest.dataset.dataset_id != row["dataset_id"]
        or manifest.dataset.dataset_version != row["dataset_version"]
        or manifest.materialization_sha256 != row["materialization_sha256"]
        or row["replay_recipe_sha256"] != sha256_bytes(row["replay_recipe"])
        or row["replay_recipe"] != canonical_json_bytes(manifest.replay_recipe)
        or row["observation_count"] != manifest.observation_count
        or row["excluded_observation_count"] != manifest.excluded_observation_count
        or row["quarantine_count"] != manifest.quarantine_count
        or row["git_sha"] != manifest.git_sha
        or row["dependency_lock_sha256"] != manifest.dependency_lock_sha256
        or row["created_at"] != manifest.created_at
        or row["coverage_start"] != manifest.coverage_start
        or row["coverage_end"] != manifest.coverage_end
        or list(row["markets"]) != [item.value for item in manifest.markets]
        or list(row["restrictions"]) != [item.value for item in manifest.restrictions]
        or list(row["known_gaps"]) != [item.value for item in manifest.known_gaps]
        or row["research_grade"] != manifest.research_grade.value
        or row["published_at"] is None
        or row["published_by"] != P2_09_PUBLISHER_IDENTITY
    ):
        raise DatasetPublicationIntegrityError("registry metadata does not match its manifest")

    capture_ids = tuple(
        connection.execute(
            select(dataset_version_captures.c.capture_id).where(
                dataset_version_captures.c.dataset_id == row["dataset_id"],
                dataset_version_captures.c.dataset_version == row["dataset_version"],
            )
        ).scalars()
    )
    finding_ids = tuple(
        connection.execute(
            select(dataset_version_findings.c.finding_id).where(
                dataset_version_findings.c.dataset_id == row["dataset_id"],
                dataset_version_findings.c.dataset_version == row["dataset_version"],
            )
        ).scalars()
    )
    if set(capture_ids) != {item.capture_id for item in manifest.authoritative_captures}:
        raise DatasetPublicationIntegrityError("registry capture lineage does not match manifest")
    if set(finding_ids) != set(manifest.validation_finding_ids):
        raise DatasetPublicationIntegrityError("registry finding lineage does not match manifest")
    return manifest


def _check_registry_rights(connection: Connection, manifest: DatasetPublicationManifest) -> None:
    _require_current_rights(connection, manifest.replay_recipe, at=_utc_now())


def _same_semantic_manifest(
    left: DatasetPublicationManifest,
    right: DatasetPublicationManifest,
) -> bool:
    left_value = left.model_dump(mode="python", exclude={"created_at"})
    right_value = right.model_dump(mode="python", exclude={"created_at"})
    return canonical_json_bytes(left_value) == canonical_json_bytes(right_value)


def _spec_matches_manifest(
    spec: DatasetPublicationSpec,
    manifest: DatasetPublicationManifest,
) -> bool:
    return (
        spec.dataset == manifest.dataset
        and spec.git_sha == manifest.git_sha
        and spec.dependency_lock_sha256 == manifest.dependency_lock_sha256
        and spec.replay_recipe == manifest.replay_recipe
        and spec.coverage_start == manifest.coverage_start
        and spec.coverage_end == manifest.coverage_end
        and tuple(sorted(spec.restrictions, key=lambda item: item.value)) == manifest.restrictions
        and tuple(sorted(spec.known_gaps, key=lambda item: item.value)) == manifest.known_gaps
    )


def _publication_values(
    manifest: DatasetPublicationManifest,
) -> dict[str, object]:
    has_krx = bool(
        manifest.replay_recipe.krx_daily_inputs or manifest.replay_recipe.krx_master_inputs
    )
    has_financial = bool(manifest.replay_recipe.financial_pit_inputs)
    normalization_versions = [
        version
        for version, active in (("p2-06-v1", has_krx), ("p2-08-v1", has_financial))
        if active
    ]
    validation_versions = [
        version
        for version, active in (("p2-06-v1", has_krx), ("p2-07-v1", has_financial))
        if active
    ]
    return {
        "dataset_id": manifest.dataset.dataset_id,
        "dataset_version": manifest.dataset.dataset_version,
        "manifest_sha256": manifest_sha256(manifest),
        "canonical_manifest": canonical_json_bytes(manifest),
        "manifest_schema_version": manifest.manifest_schema_version,
        "created_at": manifest.created_at,
        "git_sha": manifest.git_sha,
        "dependency_lock_sha256": manifest.dependency_lock_sha256,
        "normalization_version": "+".join(normalization_versions),
        "validation_rule_version": "+".join(validation_versions),
        "calendar_version": "p2-06-session-fixtures-v1" if has_financial else "not_applicable",
        "pit_rule_version": (
            "p2-08-availability-v1+p2-08-reconstruction-v1" if has_financial else "not_applicable"
        ),
        "coverage_start": manifest.coverage_start,
        "coverage_end": manifest.coverage_end,
        "markets": [item.value for item in manifest.markets],
        "restrictions": [item.value for item in manifest.restrictions],
        "observation_count": manifest.observation_count,
        "excluded_observation_count": manifest.excluded_observation_count,
        "quarantine_count": manifest.quarantine_count,
        "known_gaps": [item.value for item in manifest.known_gaps],
        "research_grade": manifest.research_grade.value,
        "publication_state": "DRAFT",
        "materialization_sha256": manifest.materialization_sha256,
        "replay_recipe": canonical_json_bytes(manifest.replay_recipe),
        "replay_recipe_sha256": sha256_bytes(canonical_json_bytes(manifest.replay_recipe)),
        "published_at": None,
        "published_by": None,
    }


def _write_publication(
    connection: Connection,
    manifest: DatasetPublicationManifest,
    replay: _ReplayResult,
) -> None:
    values = _publication_values(manifest)
    connection.execute(dataset_versions.insert().values(**values))
    connection.execute(
        dataset_version_captures.insert(),
        [
            {
                "dataset_id": manifest.dataset.dataset_id,
                "dataset_version": manifest.dataset.dataset_version,
                "capture_id": capture.capture_id,
            }
            for capture in manifest.authoritative_captures
        ],
    )
    connection.execute(
        dataset_version_findings.insert(),
        [
            {
                "dataset_id": manifest.dataset.dataset_id,
                "dataset_version": manifest.dataset.dataset_version,
                "finding_id": finding_id,
            }
            for finding_id in manifest.validation_finding_ids
        ],
    )
    published_at = _utc_now()
    connection.execute(
        dataset_versions.update()
        .where(
            dataset_versions.c.dataset_id == manifest.dataset.dataset_id,
            dataset_versions.c.dataset_version == manifest.dataset.dataset_version,
        )
        .values(
            publication_state="PUBLISHED",
            published_at=published_at,
            published_by=P2_09_PUBLISHER_IDENTITY,
        )
    )


def _reuse_published(
    connection: Connection,
    row: RowMapping,
    *,
    spec: DatasetPublicationSpec | None = None,
    expected_manifest: DatasetPublicationManifest | None = None,
) -> DatasetPublicationResult:
    saved = _manifest_from_registry_row(connection, row)
    if spec is not None and not _spec_matches_manifest(spec, saved):
        raise DatasetPublicationConflictError("dataset/version conflicts with publication request")
    if expected_manifest is not None and not _same_semantic_manifest(expected_manifest, saved):
        raise DatasetPublicationConflictError("dataset/version conflicts with manifest semantics")
    _check_registry_rights(connection, saved)
    return DatasetPublicationResult(
        manifest=saved,
        manifest_sha256=row["manifest_sha256"],
        materialization=None,
        reused=True,
    )


def build_and_publish_dataset(
    *,
    engine: Engine,
    store: TemporaryLocalArtifactStore,
    spec: DatasetPublicationSpec,
) -> DatasetPublicationResult:
    """Replay trusted inputs, calculate the manifest, and atomically publish it."""

    if not isinstance(engine, Engine):
        raise TypeError("engine must be a SQLAlchemy Engine")
    if not isinstance(store, TemporaryLocalArtifactStore):
        raise TypeError("store must be a TemporaryLocalArtifactStore")
    if not isinstance(spec, DatasetPublicationSpec):
        raise TypeError("spec must be a DatasetPublicationSpec")
    with engine.begin() as connection:
        _lock_dataset_version(connection, spec.dataset)
        existing = _load_registry_row(connection, spec.dataset, for_update=True)
        if existing is not None:
            return _reuse_published(connection, existing, spec=spec)
        replay = _replay_recipe(connection, engine=engine, store=store, recipe=spec.replay_recipe)
        manifest = _manifest_for_spec(spec, replay)
        _write_publication(connection, manifest, replay)
        row = _load_registry_row(connection, spec.dataset)
        assert row is not None
        return DatasetPublicationResult(
            manifest=manifest,
            manifest_sha256=row["manifest_sha256"],
            materialization=replay.materialization,
            reused=False,
        )


def publish_dataset(
    *,
    engine: Engine,
    store: TemporaryLocalArtifactStore,
    manifest: DatasetPublicationManifest,
) -> DatasetPublicationResult:
    """Verify caller-supplied P2-09 claims against actual replay before publishing."""

    if not isinstance(engine, Engine):
        raise TypeError("engine must be a SQLAlchemy Engine")
    if not isinstance(store, TemporaryLocalArtifactStore):
        raise TypeError("store must be a TemporaryLocalArtifactStore")
    if not isinstance(manifest, DatasetPublicationManifest):
        raise TypeError("manifest must be a DatasetPublicationManifest")
    with engine.begin() as connection:
        _lock_dataset_version(connection, manifest.dataset)
        existing = _load_registry_row(connection, manifest.dataset, for_update=True)
        if existing is not None:
            return _reuse_published(connection, existing, expected_manifest=manifest)
        replay = _replay_recipe(
            connection, engine=engine, store=store, recipe=manifest.replay_recipe
        )
        _verify_manifest_against_replay(manifest, replay)
        authoritative_manifest = manifest.model_copy(update={"created_at": _utc_now()})
        _write_publication(connection, authoritative_manifest, replay)
        row = _load_registry_row(connection, authoritative_manifest.dataset)
        assert row is not None
        return DatasetPublicationResult(
            manifest=authoritative_manifest,
            manifest_sha256=row["manifest_sha256"],
            materialization=replay.materialization,
            reused=False,
        )


def replay_published_dataset(
    *,
    engine: Engine,
    store: TemporaryLocalArtifactStore,
    pinned_dataset: PinnedDatasetRef,
    connection: Connection | None = None,
) -> tuple[DatasetPublicationManifest, DatasetMaterialization]:
    """Replay one exact published dataset/version/manifest digest.

    ``connection`` lets a downstream immutable publication compose replay and
    persistence in one transaction. It must belong to ``engine``; callers
    cannot provide materialization or publication authority through it.
    """

    if not isinstance(pinned_dataset, PinnedDatasetRef):
        raise TypeError("pinned_dataset must be an exact PinnedDatasetRef")

    def replay(connection: Connection) -> tuple[DatasetPublicationManifest, DatasetMaterialization]:
        row = _load_registry_row(connection, pinned_dataset.dataset, for_update=True)
        if row is None or row["publication_state"] != "PUBLISHED":
            raise DatasetPublicationIntegrityError("exact published dataset version was not found")
        manifest = _manifest_from_registry_row(connection, row)
        if row["manifest_sha256"] != pinned_dataset.manifest_sha256:
            raise DatasetPublicationIntegrityError("pinned manifest digest does not match registry")
        replayed = _replay_recipe(
            connection,
            engine=engine,
            store=store,
            recipe=manifest.replay_recipe,
        )
        _verify_manifest_against_replay(manifest, replayed)
        if replayed.quarantine_count != 0:
            raise DatasetPublicationIntegrityError("published dataset replay contains quarantine")
        return manifest, replayed.materialization

    if connection is not None:
        if not isinstance(connection, Connection) or connection.engine is not engine:
            raise TypeError("connection must be an active connection from engine")
        return replay(connection)

    with engine.begin() as owned_connection:
        return replay(owned_connection)


def accept_research_dataset(
    *,
    engine: Engine,
    store: TemporaryLocalArtifactStore,
    pinned_dataset: PinnedDatasetRef,
) -> ResearchDatasetAcceptance:
    """Accept only an exact, replayed synthetic/evidence fixture as bounded research."""

    manifest, materialization = replay_published_dataset(
        engine=engine,
        store=store,
        pinned_dataset=pinned_dataset,
    )
    if not materialization:
        raise DatasetPublicationIntegrityError("published research fixture has no materialization")
    return ResearchDatasetAcceptance(
        pinned_dataset=pinned_dataset,
        materialization_sha256=dataset_materialization_sha256(materialization),
        observation_count=manifest.observation_count,
        excluded_observation_count=manifest.excluded_observation_count,
        quarantine_count=manifest.quarantine_count,
        restrictions=manifest.restrictions,
        known_gaps=manifest.known_gaps,
    )


__all__ = [
    "P2_09_PUBLISHER_IDENTITY",
    "DatasetPublicationConflictError",
    "DatasetPublicationError",
    "DatasetPublicationIntegrityError",
    "DatasetPublicationRightsError",
    "DatasetPublicationResult",
    "DatasetPublicationSpec",
    "ResearchDatasetAcceptance",
    "accept_research_dataset",
    "build_and_publish_dataset",
    "publish_dataset",
    "replay_published_dataset",
]
