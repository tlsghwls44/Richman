"""Exact-ResearchRun, bounded raw market-observation factors."""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date
from enum import StrEnum
from typing import Literal, Self
from uuid import UUID

from pydantic import Field, ValidationInfo, field_validator, model_validator
from sqlalchemy import func, insert, select, text, update
from sqlalchemy.engine import Connection, Engine

from core.market_data.artifact_store import TemporaryLocalArtifactStore
from core.market_data.canonical import canonical_json_bytes, canonical_sha256
from core.market_data.contracts import ContractModel, DatasetVersionRef, PinnedDatasetRef
from core.market_data.dataset_publisher import replay_published_dataset
from core.market_data.krx_normalization import KrxMarket
from core.market_data.persistence import (
    factor_observations,
    factor_snapshots,
    research_run_input_pins,
    universe_snapshots,
)
from core.market_data.universe import (
    ResearchRunInputPin,
    UniverseDecisionStatus,
    UniverseIntegrityError,
    UniverseRef,
    UniverseSnapshot,
    _definition_from_bytes,
    _derive_snapshot,
    _verify_persisted_snapshot,
)

PHASE4_FACTOR_CONTRACT_VERSION = "p4-raw-factor-v1"
FACTOR_SET_CONTRACT_VERSION = "p4-factor-set-v1"
FACTOR_OBSERVATION_CONTRACT_VERSION = "p4-factor-observation-v1"
FACTOR_SNAPSHOT_CONTRACT_VERSION = "p4-factor-snapshot-v1"
FACTOR_CALCULATION_CONTRACT_VERSION = "p4-raw-integer-calculation-v1"

_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
_SYMBOL_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:/+-]*$")


class FactorId(StrEnum):
    SIZE_MARKET_CAP_RAW = "SIZE_MARKET_CAP_RAW"
    LIQUIDITY_TRADING_VALUE_RAW = "LIQUIDITY_TRADING_VALUE_RAW"
    ACTIVITY_VOLUME_RAW = "ACTIVITY_VOLUME_RAW"


class FactorSourceMetric(StrEnum):
    MARKET_CAP = "MARKET_CAP"
    TRADING_VALUE = "TRADING_VALUE"
    VOLUME = "VOLUME"


_FACTOR_SOURCE: dict[FactorId, tuple[FactorSourceMetric, str]] = {
    FactorId.SIZE_MARKET_CAP_RAW: (FactorSourceMetric.MARKET_CAP, "KRW"),
    FactorId.LIQUIDITY_TRADING_VALUE_RAW: (FactorSourceMetric.TRADING_VALUE, "KRW"),
    FactorId.ACTIVITY_VOLUME_RAW: (FactorSourceMetric.VOLUME, "SHARES"),
}
_EVIDENCE_ATTRIBUTE: dict[FactorSourceMetric, str] = {
    FactorSourceMetric.MARKET_CAP: "market_cap",
    FactorSourceMetric.TRADING_VALUE: "trading_value",
    FactorSourceMetric.VOLUME: "volume",
}


def _validate_symbol(value: str, *, field_name: str) -> str:
    if not value or not _SYMBOL_RE.fullmatch(value):
        raise ValueError(f"{field_name} must be a non-empty symbolic identifier")
    return value


def _validate_sha256(value: str, *, field_name: str) -> str:
    if not _SHA256_RE.fullmatch(value):
        raise ValueError(f"{field_name} must be lowercase SHA-256 hex")
    return value


class FactorConflictError(RuntimeError):
    """A ResearchRun/factor-set key already names different factor semantics."""


class FactorIntegrityError(RuntimeError):
    """Persisted pin, Universe, factor snapshot, or observations drifted."""


class FactorEvidenceError(RuntimeError):
    """An included Universe member lacks an exact raw factor value."""


class FactorDefinition(ContractModel):
    """Versioned definition for one exact integer metric from Universe evidence."""

    factor_id: FactorId
    factor_version: str
    source_metric: FactorSourceMetric
    calculation_version: Literal["identity-integer-v1"] = "identity-integer-v1"
    unit: Literal["KRW", "SHARES"]
    value_semantics: Literal["NON_NEGATIVE_INTEGER"] = "NON_NEGATIVE_INTEGER"

    @field_validator("factor_version")
    @classmethod
    def validate_symbolic_versions(cls, value: str, info: ValidationInfo) -> str:
        if info.field_name is None:
            raise ValueError("field context is required")
        return _validate_symbol(value, field_name=info.field_name)

    @model_validator(mode="after")
    def validate_source_contract(self) -> Self:
        expected_metric, expected_unit = _FACTOR_SOURCE[self.factor_id]
        if self.source_metric is not expected_metric or self.unit != expected_unit:
            raise ValueError("factor source metric and unit must match the raw factor contract")
        return self

    @property
    def factor_definition_sha256(self) -> str:
        return canonical_sha256(self)


class FactorSetDefinition(ContractModel):
    """Complete bounded v1 raw-factor set and its calculation contract."""

    contract_version: Literal["p4-factor-set-v1"] = "p4-factor-set-v1"
    factor_set_id: str
    factor_set_version: str
    calculation_contract_version: Literal["p4-raw-integer-calculation-v1"] = (
        "p4-raw-integer-calculation-v1"
    )
    factors: tuple[FactorDefinition, ...]

    @field_validator("factor_set_id", "factor_set_version")
    @classmethod
    def validate_symbolic_fields(cls, value: str, info: ValidationInfo) -> str:
        if info.field_name is None:
            raise ValueError("field context is required")
        return _validate_symbol(value, field_name=info.field_name)

    @field_validator("factors")
    @classmethod
    def sort_factors(cls, values: tuple[FactorDefinition, ...]) -> tuple[FactorDefinition, ...]:
        return tuple(sorted(values, key=lambda item: item.factor_id.value))

    @model_validator(mode="after")
    def validate_complete_v1_set(self) -> Self:
        ids = tuple(item.factor_id for item in self.factors)
        if len(ids) != len(set(ids)):
            raise ValueError("duplicate factor definitions are forbidden")
        if set(ids) != set(FactorId):
            raise ValueError("the raw market-observation set requires exactly all three v1 factors")
        return self

    @property
    def factor_set_sha256(self) -> str:
        return canonical_sha256(self)


FACTOR_SET_V1 = FactorSetDefinition(
    factor_set_id="raw-market-observations",
    factor_set_version="v1",
    factors=(
        FactorDefinition(
            factor_id=FactorId.SIZE_MARKET_CAP_RAW,
            factor_version="v1",
            source_metric=FactorSourceMetric.MARKET_CAP,
            calculation_version="identity-integer-v1",
            unit="KRW",
        ),
        FactorDefinition(
            factor_id=FactorId.LIQUIDITY_TRADING_VALUE_RAW,
            factor_version="v1",
            source_metric=FactorSourceMetric.TRADING_VALUE,
            calculation_version="identity-integer-v1",
            unit="KRW",
        ),
        FactorDefinition(
            factor_id=FactorId.ACTIVITY_VOLUME_RAW,
            factor_version="v1",
            source_metric=FactorSourceMetric.VOLUME,
            calculation_version="identity-integer-v1",
            unit="SHARES",
        ),
    ),
)


class FactorObservation(ContractModel):
    """One exact raw metric with its complete immutable authority chain."""

    contract_version: Literal["p4-factor-observation-v1"] = "p4-factor-observation-v1"
    as_of_date: date
    market: KrxMarket
    short_code: str
    standard_code: str | None = None
    factor_id: FactorId
    factor_version: str
    factor_definition_sha256: str
    source_metric: FactorSourceMetric
    raw_value: int = Field(strict=True, ge=0)
    research_run_id: UUID
    input_pin_sha256: str
    universe_id: str
    universe_version: str
    universe_sha256: str
    universe_decision_sha256: str
    source_evidence_sha256: str

    @field_validator("market", "short_code")
    @classmethod
    def validate_security_identity(cls, value: str, info: ValidationInfo) -> str:
        if not value or not value.strip():
            raise ValueError(f"{info.field_name or 'security identity'} must not be blank")
        return value

    @field_validator("standard_code")
    @classmethod
    def validate_standard_code(cls, value: str | None) -> str | None:
        if value is not None and (not value or not value.strip()):
            raise ValueError("standard_code must not be blank")
        return value

    @field_validator("factor_version", "universe_id", "universe_version")
    @classmethod
    def validate_symbols(cls, value: str, info: ValidationInfo) -> str:
        if info.field_name is None:
            raise ValueError("field context is required")
        return _validate_symbol(value, field_name=info.field_name)

    @field_validator(
        "factor_definition_sha256",
        "input_pin_sha256",
        "universe_sha256",
        "universe_decision_sha256",
        "source_evidence_sha256",
    )
    @classmethod
    def validate_hashes(cls, value: str, info: ValidationInfo) -> str:
        if info.field_name is None:
            raise ValueError("field context is required")
        return _validate_sha256(value, field_name=info.field_name)

    @property
    def observation_sha256(self) -> str:
        return canonical_sha256(self)


class FactorSnapshot(ContractModel):
    """A deterministic raw-factor result pinned to one persisted ResearchRun."""

    contract_version: Literal["p4-factor-snapshot-v1"] = "p4-factor-snapshot-v1"
    research_run_id: UUID
    input_pin_sha256: str
    pinned_dataset: PinnedDatasetRef
    universe: UniverseRef
    factor_set: FactorSetDefinition
    observations: tuple[FactorObservation, ...]

    @field_validator("input_pin_sha256")
    @classmethod
    def validate_input_pin_hash(cls, value: str) -> str:
        return _validate_sha256(value, field_name="input_pin_sha256")

    @field_validator("observations")
    @classmethod
    def sort_observations(
        cls, values: tuple[FactorObservation, ...]
    ) -> tuple[FactorObservation, ...]:
        return tuple(
            sorted(
                values,
                key=lambda item: (
                    item.market,
                    item.short_code,
                    item.factor_id.value,
                    item.factor_version,
                ),
            )
        )

    @model_validator(mode="after")
    def validate_observation_set(self) -> Self:
        keys = [
            (item.market, item.short_code, item.factor_id, item.factor_version)
            for item in self.observations
        ]
        if len(keys) != len(set(keys)):
            raise ValueError("duplicate security/factor observation is forbidden")
        factor_ids = {item.factor_id for item in self.factor_set.factors}
        seen_by_security: dict[tuple[str, str], set[FactorId]] = {}
        for item in self.observations:
            if (
                item.research_run_id != self.research_run_id
                or item.input_pin_sha256 != self.input_pin_sha256
                or item.universe_id != self.universe.universe_id
                or item.universe_version != self.universe.universe_version
                or item.universe_sha256 != self.universe.universe_sha256
                or item.as_of_date != self.universe.as_of_date
            ):
                raise ValueError("observation provenance must match the exact factor snapshot pin")
            definition = next(
                factor for factor in self.factor_set.factors if factor.factor_id is item.factor_id
            )
            if (
                item.factor_version != definition.factor_version
                or item.factor_definition_sha256 != definition.factor_definition_sha256
                or item.source_metric is not definition.source_metric
            ):
                raise ValueError("observation factor identity must match its factor definition")
            key = (item.market, item.short_code)
            seen_by_security.setdefault(key, set()).add(item.factor_id)
        if any(factors != factor_ids for factors in seen_by_security.values()):
            raise ValueError("each observed security must have the complete factor set")
        return self

    @property
    def as_of_date(self) -> date:
        return self.universe.as_of_date

    @property
    def factor_set_sha256(self) -> str:
        return self.factor_set.factor_set_sha256

    @property
    def observation_count(self) -> int:
        return len(self.observations)

    @property
    def factor_snapshot_sha256(self) -> str:
        return canonical_sha256(
            {
                "contract_version": PHASE4_FACTOR_CONTRACT_VERSION,
                "snapshot_contract_version": self.contract_version,
                "research_run_id": self.research_run_id,
                "input_pin_sha256": self.input_pin_sha256,
                "pinned_dataset": self.pinned_dataset,
                "universe": self.universe,
                "as_of_date": self.as_of_date,
                "factor_set_sha256": self.factor_set_sha256,
                "observations": tuple(item.observation_sha256 for item in self.observations),
            }
        )


@dataclass(frozen=True)
class FactorPublicationResult:
    snapshot: FactorSnapshot
    reused: bool


def _derive_factor_snapshot(
    *,
    input_pin: ResearchRunInputPin,
    universe: UniverseSnapshot,
    factor_set: FactorSetDefinition,
) -> FactorSnapshot:
    definition = universe.definition
    universe_ref = UniverseRef(
        universe_id=definition.universe_id,
        universe_version=definition.universe_version,
        as_of_date=definition.as_of_date,
        universe_sha256=universe.universe_sha256,
    )
    if (
        input_pin.pinned_dataset != definition.pinned_dataset
        or input_pin.universe != universe_ref
        or input_pin.universe.as_of_date != definition.as_of_date
    ):
        raise FactorIntegrityError("ResearchRun pin does not bind the exact replayed Universe")

    included = tuple(
        decision
        for decision in universe.decisions
        if decision.status is UniverseDecisionStatus.INCLUDED
    )
    observations: list[FactorObservation] = []
    for decision in included:
        if decision.evidence.as_of_date != input_pin.universe.as_of_date:
            raise FactorEvidenceError("included Universe evidence has a mismatched as-of date")
        for factor in factor_set.factors:
            evidence_field = _EVIDENCE_ATTRIBUTE[factor.source_metric]
            value = getattr(decision.evidence, evidence_field)
            if type(value) is not int or value < 0:
                raise FactorEvidenceError(
                    f"included security {decision.market.value}/{decision.short_code} "
                    f"lacks exact non-negative {factor.source_metric.value} evidence"
                )
            observations.append(
                FactorObservation(
                    as_of_date=decision.as_of_date,
                    market=decision.market,
                    short_code=decision.short_code,
                    standard_code=decision.standard_code,
                    factor_id=factor.factor_id,
                    factor_version=factor.factor_version,
                    factor_definition_sha256=factor.factor_definition_sha256,
                    source_metric=factor.source_metric,
                    raw_value=value,
                    research_run_id=input_pin.research_run_id,
                    input_pin_sha256=input_pin.input_pin_sha256,
                    universe_id=input_pin.universe.universe_id,
                    universe_version=input_pin.universe.universe_version,
                    universe_sha256=input_pin.universe.universe_sha256,
                    universe_decision_sha256=decision.decision_sha256,
                    source_evidence_sha256=decision.evidence_sha256,
                )
            )

    expected_security_keys = {(item.market, item.short_code) for item in included}
    actual_security_keys = {(item.market, item.short_code) for item in observations}
    if actual_security_keys != expected_security_keys:
        raise FactorIntegrityError("factor observation security set differs from included Universe")
    if len(observations) != len(expected_security_keys) * len(factor_set.factors):
        raise FactorIntegrityError("factor build produced an incomplete observation set")

    return FactorSnapshot(
        research_run_id=input_pin.research_run_id,
        input_pin_sha256=input_pin.input_pin_sha256,
        pinned_dataset=input_pin.pinned_dataset,
        universe=input_pin.universe,
        factor_set=factor_set,
        observations=tuple(observations),
    )


def _read_research_run_pin(
    connection: Connection,
    *,
    research_run_id: UUID,
) -> ResearchRunInputPin:
    row = (
        connection.execute(
            select(research_run_input_pins)
            .where(research_run_input_pins.c.research_run_id == research_run_id)
            .with_for_update()
        )
        .mappings()
        .one_or_none()
    )
    if row is None:
        raise FactorIntegrityError("persisted ResearchRun input pin was not found")
    if row["research_run_id"] != research_run_id:
        raise FactorIntegrityError("persisted ResearchRun ID changed")
    try:
        pin = ResearchRunInputPin(
            research_run_id=row["research_run_id"],
            pinned_dataset=PinnedDatasetRef(
                dataset=DatasetVersionRef(
                    dataset_id=row["dataset_id"],
                    dataset_version=row["dataset_version"],
                ),
                manifest_sha256=row["manifest_sha256"],
            ),
            universe=UniverseRef(
                universe_id=row["universe_id"],
                universe_version=row["universe_version"],
                as_of_date=row["as_of_date"],
                universe_sha256=row["universe_sha256"],
            ),
            code_git_sha=row["code_git_sha"],
            research_config_version=row["research_config_version"],
            research_config_sha256=row["research_config_sha256"],
        )
    except (TypeError, ValueError) as exc:
        raise FactorIntegrityError("persisted ResearchRun input pin failed validation") from exc
    expected = {
        "input_pin_sha256": pin.input_pin_sha256,
    }
    if any(row[field] != value for field, value in expected.items()):
        raise FactorIntegrityError("persisted ResearchRun input pin digest changed")
    return pin


def _replay_pinned_universe(
    connection: Connection,
    *,
    engine: Engine,
    store: TemporaryLocalArtifactStore,
    input_pin: ResearchRunInputPin,
) -> UniverseSnapshot:
    stored = (
        connection.execute(
            select(universe_snapshots).where(
                universe_snapshots.c.universe_id == input_pin.universe.universe_id,
                universe_snapshots.c.universe_version == input_pin.universe.universe_version,
                universe_snapshots.c.as_of_date == input_pin.universe.as_of_date,
                universe_snapshots.c.universe_sha256 == input_pin.universe.universe_sha256,
                universe_snapshots.c.publication_state == "PUBLISHED",
            )
        )
        .mappings()
        .one_or_none()
    )
    if stored is None:
        raise FactorIntegrityError("exact published Universe pinned by ResearchRun was not found")
    if (
        stored["source_dataset_id"] != input_pin.pinned_dataset.dataset.dataset_id
        or stored["source_dataset_version"] != input_pin.pinned_dataset.dataset.dataset_version
        or stored["source_manifest_sha256"] != input_pin.pinned_dataset.manifest_sha256
    ):
        raise FactorIntegrityError("ResearchRun dataset/manifest pin differs from Universe source")

    manifest, materialization = replay_published_dataset(
        engine=engine,
        store=store,
        pinned_dataset=input_pin.pinned_dataset,
        connection=connection,
    )
    try:
        definition = _definition_from_bytes(stored["canonical_definition"])
        universe = _derive_snapshot(
            definition=definition,
            manifest=manifest,
            materialization=materialization,
        )
        if universe.universe_sha256 != input_pin.universe.universe_sha256:
            raise FactorIntegrityError(
                "exact dataset replay does not reproduce the pinned Universe"
            )
        _verify_persisted_snapshot(connection, snapshot=universe)
    except UniverseIntegrityError as exc:
        raise FactorIntegrityError("persisted Universe decision evidence failed replay") from exc
    return universe


def _observation_values(
    snapshot: FactorSnapshot,
    observation: FactorObservation,
) -> dict[str, object]:
    return {
        "factor_snapshot_sha256": snapshot.factor_snapshot_sha256,
        "research_run_id": snapshot.research_run_id,
        "input_pin_sha256": snapshot.input_pin_sha256,
        "universe_id": snapshot.universe.universe_id,
        "universe_version": snapshot.universe.universe_version,
        "as_of_date": observation.as_of_date,
        "universe_sha256": snapshot.universe.universe_sha256,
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
        "canonical_observation": canonical_json_bytes(
            {
                "contract_version": FACTOR_OBSERVATION_CONTRACT_VERSION,
                "observation": observation,
                "observation_sha256": observation.observation_sha256,
            }
        ),
    }


def _verify_persisted_factor_snapshot(
    connection: Connection,
    *,
    snapshot: FactorSnapshot,
) -> None:
    row = (
        connection.execute(
            select(factor_snapshots).where(
                factor_snapshots.c.factor_snapshot_sha256 == snapshot.factor_snapshot_sha256
            )
        )
        .mappings()
        .one_or_none()
    )
    if row is None:
        raise FactorIntegrityError("published factor snapshot is missing")
    expected = {
        "factor_set_id": snapshot.factor_set.factor_set_id,
        "factor_set_version": snapshot.factor_set.factor_set_version,
        "factor_contract_version": PHASE4_FACTOR_CONTRACT_VERSION,
        "research_run_id": snapshot.research_run_id,
        "input_pin_sha256": snapshot.input_pin_sha256,
        "dataset_id": snapshot.pinned_dataset.dataset.dataset_id,
        "dataset_version": snapshot.pinned_dataset.dataset.dataset_version,
        "manifest_sha256": snapshot.pinned_dataset.manifest_sha256,
        "universe_id": snapshot.universe.universe_id,
        "universe_version": snapshot.universe.universe_version,
        "as_of_date": snapshot.as_of_date,
        "universe_sha256": snapshot.universe.universe_sha256,
        "factor_set_sha256": snapshot.factor_set_sha256,
        "canonical_factor_set": canonical_json_bytes(snapshot.factor_set),
        "observation_count": snapshot.observation_count,
        "publication_state": "PUBLISHED",
    }
    if row["published_at"] is None or any(row[field] != value for field, value in expected.items()):
        raise FactorIntegrityError("persisted factor snapshot metadata changed")
    rows = (
        connection.execute(
            select(factor_observations)
            .where(factor_observations.c.factor_snapshot_sha256 == snapshot.factor_snapshot_sha256)
            .order_by(
                factor_observations.c.market,
                factor_observations.c.short_code,
                factor_observations.c.factor_id,
                factor_observations.c.factor_version,
            )
        )
        .mappings()
        .all()
    )
    expected_rows = [_observation_values(snapshot, item) for item in snapshot.observations]
    if len(rows) != len(expected_rows):
        raise FactorIntegrityError("persisted factor observation count changed")
    for row_value, wanted in zip(rows, expected_rows, strict=True):
        if any(row_value[field] != value for field, value in wanted.items()):
            raise FactorIntegrityError("persisted factor observation provenance changed")


def _publish_factor_snapshot(
    connection: Connection,
    *,
    snapshot: FactorSnapshot,
) -> FactorPublicationResult:
    logical = (
        factor_snapshots.c.research_run_id == snapshot.research_run_id,
        factor_snapshots.c.factor_set_id == snapshot.factor_set.factor_set_id,
        factor_snapshots.c.factor_set_version == snapshot.factor_set.factor_set_version,
    )
    existing = (
        connection.execute(select(factor_snapshots).where(*logical).with_for_update())
        .mappings()
        .one_or_none()
    )
    if existing is not None:
        if existing["factor_snapshot_sha256"] != snapshot.factor_snapshot_sha256:
            raise FactorConflictError(
                "ResearchRun/factor-set ID/version already names conflicting semantics"
            )
        if existing["publication_state"] != "PUBLISHED":
            raise FactorIntegrityError("existing factor snapshot is not published")
        _verify_persisted_factor_snapshot(connection, snapshot=snapshot)
        return FactorPublicationResult(snapshot=snapshot, reused=True)

    connection.execute(
        insert(factor_snapshots).values(
            factor_snapshot_sha256=snapshot.factor_snapshot_sha256,
            factor_set_id=snapshot.factor_set.factor_set_id,
            factor_set_version=snapshot.factor_set.factor_set_version,
            factor_contract_version=PHASE4_FACTOR_CONTRACT_VERSION,
            research_run_id=snapshot.research_run_id,
            input_pin_sha256=snapshot.input_pin_sha256,
            dataset_id=snapshot.pinned_dataset.dataset.dataset_id,
            dataset_version=snapshot.pinned_dataset.dataset.dataset_version,
            manifest_sha256=snapshot.pinned_dataset.manifest_sha256,
            universe_id=snapshot.universe.universe_id,
            universe_version=snapshot.universe.universe_version,
            as_of_date=snapshot.as_of_date,
            universe_sha256=snapshot.universe.universe_sha256,
            factor_set_sha256=snapshot.factor_set_sha256,
            canonical_factor_set=canonical_json_bytes(snapshot.factor_set),
            observation_count=snapshot.observation_count,
            publication_state="DRAFT",
            created_at=func.now(),
            published_at=None,
        )
    )
    if snapshot.observations:
        connection.execute(
            insert(factor_observations),
            [_observation_values(snapshot, item) for item in snapshot.observations],
        )
    connection.execute(
        update(factor_snapshots)
        .where(
            factor_snapshots.c.factor_snapshot_sha256 == snapshot.factor_snapshot_sha256,
            factor_snapshots.c.publication_state == "DRAFT",
        )
        .values(publication_state="PUBLISHED", published_at=func.now())
    )
    return FactorPublicationResult(snapshot=snapshot, reused=False)


def build_factor_snapshot(
    *,
    engine: Engine,
    store: TemporaryLocalArtifactStore,
    research_run_id: UUID,
    factor_set: FactorSetDefinition = FACTOR_SET_V1,
) -> FactorPublicationResult:
    """Replay the persisted ResearchRun authority and atomically publish raw factors."""

    if not isinstance(engine, Engine):
        raise TypeError("engine must be a SQLAlchemy Engine")
    if not isinstance(store, TemporaryLocalArtifactStore):
        raise TypeError("store must be a TemporaryLocalArtifactStore")
    if not isinstance(research_run_id, UUID):
        raise TypeError("research_run_id must be a persisted ResearchRun UUID")
    if not isinstance(factor_set, FactorSetDefinition):
        raise TypeError("factor_set must be a versioned FactorSetDefinition")
    factor_set = FactorSetDefinition.model_validate(factor_set.model_dump(mode="python"))

    with engine.begin() as connection:
        input_pin = _read_research_run_pin(connection, research_run_id=research_run_id)
        connection.execute(
            text(
                "SELECT pg_advisory_xact_lock(hashtext('factor-snapshot'), hashtext(:logical_key))"
            ),
            {
                "logical_key": (
                    f"{research_run_id}:{factor_set.factor_set_id}:{factor_set.factor_set_version}"
                )
            },
        )
        universe = _replay_pinned_universe(
            connection,
            engine=engine,
            store=store,
            input_pin=input_pin,
        )
        snapshot = _derive_factor_snapshot(
            input_pin=input_pin,
            universe=universe,
            factor_set=factor_set,
        )
        return _publish_factor_snapshot(connection, snapshot=snapshot)


__all__ = [
    "FACTOR_CALCULATION_CONTRACT_VERSION",
    "FACTOR_OBSERVATION_CONTRACT_VERSION",
    "FACTOR_SET_CONTRACT_VERSION",
    "FACTOR_SET_V1",
    "FACTOR_SNAPSHOT_CONTRACT_VERSION",
    "PHASE4_FACTOR_CONTRACT_VERSION",
    "FactorConflictError",
    "FactorDefinition",
    "FactorEvidenceError",
    "FactorId",
    "FactorIntegrityError",
    "FactorObservation",
    "FactorPublicationResult",
    "FactorSetDefinition",
    "FactorSnapshot",
    "FactorSourceMetric",
    "build_factor_snapshot",
]
