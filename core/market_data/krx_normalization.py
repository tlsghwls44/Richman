"""Synthetic-only KRX normalization over authoritative P2-05 captures."""

from __future__ import annotations

import re
from collections.abc import Mapping
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from enum import StrEnum
from typing import Literal, Self
from uuid import UUID

from pydantic import ValidationError, field_validator, model_validator
from sqlalchemy.engine import Connection, Engine

from core.market_data.artifact_store import TemporaryLocalArtifactStore
from core.market_data.canonical import canonical_json_bytes, canonical_sha256
from core.market_data.contracts import ContractModel, ValidationDisposition
from core.market_data.krx import (
    KRX_SERVICE_SPECS,
    KrxResponseClassification,
    KrxValidationRule,
    krx_request_identity,
    krx_validation_rules,
    parse_krx_response,
)
from core.market_data.validation import (
    ValidationSubject,
    _require_krx_capture_request_binding,
    read_krx_normalization_capture,
    validate_capture,
    validation_rule_set_fingerprint,
)

NORMALIZATION_VERSION = "p2-06-v1"

_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
_DATE_RE = re.compile(r"^[0-9]{8}$")
_INTEGER_RE = re.compile(r"^[+-]?[0-9]+$")
_DECIMAL_RE = re.compile(r"^[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)$")
_DAILY_RESOURCES = frozenset({"kospi_daily_trading", "kosdaq_daily_trading"})
_MASTER_RESOURCES = frozenset({"kospi_security_master", "kosdaq_security_master"})


class KrxMarket(StrEnum):
    KOSPI = "KOSPI"
    KOSDAQ = "KOSDAQ"


class KrxTradeActivity(StrEnum):
    TRADED = "TRADED"
    NO_TRADE = "NO_TRADE"


class KrxTradability(StrEnum):
    UNKNOWN = "UNKNOWN"


class KrxNormalizationError(ValueError):
    """Base error for bounded KRX normalization."""


class KrxNormalizationLineageError(KrxNormalizationError):
    """Raised when capture authority or request binding cannot be verified."""


class KrxNormalizationValidationError(KrxNormalizationError):
    """Raised when a P2-05 validation evaluation is not VALID."""

    def __init__(self, disposition: ValidationDisposition) -> None:
        self.disposition = disposition
        super().__init__(f"KRX normalization requires VALID capture; got {disposition.value}")


class KrxPairingMismatchError(KrxNormalizationError):
    """Raised when Daily and Master short-code sets cannot form a complete pair."""

    reason_code = "PAIRING_MISMATCH"

    def __init__(self) -> None:
        super().__init__(self.reason_code)


class KrxDailyObservation(ContractModel):
    """One losslessly mapped P2-05 daily row."""

    session_date: date
    short_code: str
    source_name: str
    provider_market_label: str
    provider_sector_label: str
    close: int
    previous_day_difference: int
    fluctuation_rate: Decimal
    open: int
    high: int
    low: int
    volume: int
    trading_value: int
    market_cap: int
    listed_shares: int
    trade_activity: KrxTradeActivity
    status_annotation: Literal["NO_TRADE_OR_SUSPENSION_CANDIDATE"] | None
    tradability: KrxTradability

    @field_validator(
        "short_code",
        "source_name",
        "provider_market_label",
        "provider_sector_label",
    )
    @classmethod
    def validate_source_text(cls, value: str) -> str:
        if not value or not value.strip():
            raise ValueError("source text must not be blank")
        return value

    @field_validator(
        "close",
        "open",
        "high",
        "low",
        "volume",
        "trading_value",
        "market_cap",
        "listed_shares",
    )
    @classmethod
    def validate_unsigned_values(cls, value: int) -> int:
        if value < 0:
            raise ValueError("unsigned source value must be non-negative")
        return value

    @field_validator("fluctuation_rate")
    @classmethod
    def validate_finite_rate(cls, value: Decimal) -> Decimal:
        if not isinstance(value, Decimal) or not value.is_finite():
            raise ValueError("fluctuation_rate must be a finite Decimal")
        return value

    @model_validator(mode="after")
    def validate_trade_state(self) -> Self:
        no_trade = (
            self.volume == 0
            and self.trading_value == 0
            and self.open == 0
            and self.high == 0
            and self.low == 0
            and self.close > 0
        )
        if no_trade:
            if (
                self.trade_activity is not KrxTradeActivity.NO_TRADE
                or self.status_annotation != "NO_TRADE_OR_SUSPENSION_CANDIDATE"
                or self.tradability is not KrxTradability.UNKNOWN
            ):
                raise ValueError("no-trade rows require the conservative no-trade annotations")
            return self

        if (
            self.volume <= 0
            or self.trading_value <= 0
            or self.open <= 0
            or self.high <= 0
            or self.low <= 0
            or self.close <= 0
        ):
            raise ValueError("daily row has a mixed or inconsistent zero state")
        if not (self.low <= self.open <= self.high and self.low <= self.close <= self.high):
            raise ValueError("traded row violates bounded OHLC invariants")
        if (
            self.trade_activity is not KrxTradeActivity.TRADED
            or self.status_annotation is not None
            or self.tradability is not KrxTradability.UNKNOWN
        ):
            raise ValueError("traded rows require observed-trading annotations")
        return self


class KrxMasterObservation(ContractModel):
    """One losslessly mapped P2-05 security-master row."""

    standard_code: str
    short_code: str
    source_name: str
    source_abbreviation: str
    source_english_name: str
    listing_date: date
    provider_market_label: str
    source_security_group_label: str
    source_sector_label: str
    source_security_type_label: str
    par_value_source_text: str
    listed_shares: int

    @field_validator(
        "source_abbreviation",
        "source_english_name",
        "standard_code",
        "short_code",
        "source_name",
        "provider_market_label",
        "source_security_group_label",
        "source_sector_label",
        "source_security_type_label",
        "par_value_source_text",
    )
    @classmethod
    def validate_source_text(cls, value: str) -> str:
        if not value or not value.strip():
            raise ValueError("source text must not be blank")
        return value

    @field_validator("listed_shares")
    @classmethod
    def validate_listed_shares(cls, value: int) -> int:
        if value < 0:
            raise ValueError("listed_shares must be non-negative")
        return value


class KrxNormalizationLineage(ContractModel):
    """Authoritative capture provenance and the exact validation evaluation."""

    capture_id: UUID
    content_sha256: str
    content_length: int
    resource: str
    requested_business_date: date
    normalization_version: str
    validation_evaluation_token: UUID
    validation_rule_set_fingerprint: str

    @field_validator("content_sha256", "validation_rule_set_fingerprint")
    @classmethod
    def validate_digest(cls, value: str) -> str:
        if not _SHA256_RE.fullmatch(value):
            raise ValueError("digest must be lowercase SHA-256 hex")
        return value

    @field_validator("content_length")
    @classmethod
    def validate_content_length(cls, value: int) -> int:
        if value < 0:
            raise ValueError("content_length must be non-negative")
        return value

    @field_validator("resource", "normalization_version")
    @classmethod
    def validate_nonempty_token(cls, value: str) -> str:
        if not value or not value.strip():
            raise ValueError("lineage token must not be blank")
        return value


def _semantic_content(
    *,
    normalization_kind: str,
    lineage: KrxNormalizationLineage,
    observations: tuple[KrxDailyObservation, ...] | tuple[KrxMasterObservation, ...],
) -> dict[str, object]:
    return {
        "normalization_kind": normalization_kind,
        "lineage": lineage.model_dump(exclude={"capture_id", "validation_evaluation_token"}),
        "observations": observations,
    }


class KrxDailyNormalizationResult(ContractModel):
    """Bounded daily result with provenance-ID-independent semantic canonical content."""

    market: KrxMarket
    lineage: KrxNormalizationLineage
    observations: tuple[KrxDailyObservation, ...]

    @model_validator(mode="after")
    def validate_daily_result(self) -> Self:
        if self.lineage.resource not in _DAILY_RESOURCES:
            raise ValueError("daily result requires a daily KRX resource")
        if _market_for_resource(self.lineage.resource) is not self.market:
            raise ValueError("daily result market does not match its resource")
        if not self.observations:
            raise ValueError("empty captures cannot produce normalized daily output")
        if any(
            observation.session_date != self.lineage.requested_business_date
            for observation in self.observations
        ):
            raise ValueError("daily row date does not match requested business date")
        if len({row.short_code for row in self.observations}) != len(self.observations):
            raise ValueError("daily short codes must be unique")
        return self

    @property
    def semantic_content(self) -> dict[str, object]:
        return _semantic_content(
            normalization_kind="daily",
            lineage=self.lineage,
            observations=self.observations,
        )

    @property
    def canonical_bytes(self) -> bytes:
        return canonical_json_bytes(self.semantic_content)

    @property
    def content_sha256(self) -> str:
        return canonical_sha256(self.semantic_content)


class KrxMasterNormalizationResult(ContractModel):
    """Bounded security-master result with its provider codes kept separate."""

    market: KrxMarket
    lineage: KrxNormalizationLineage
    observations: tuple[KrxMasterObservation, ...]

    @model_validator(mode="after")
    def validate_master_result(self) -> Self:
        if self.lineage.resource not in _MASTER_RESOURCES:
            raise ValueError("master result requires a security-master KRX resource")
        if _market_for_resource(self.lineage.resource) is not self.market:
            raise ValueError("master result market does not match its resource")
        if not self.observations:
            raise ValueError("empty captures cannot produce normalized master output")
        if any(
            observation.listing_date > self.lineage.requested_business_date
            for observation in self.observations
        ):
            raise ValueError("future listing date exceeds requested business date")
        if len({row.short_code for row in self.observations}) != len(self.observations):
            raise ValueError("master short codes must be unique")
        return self

    @property
    def semantic_content(self) -> dict[str, object]:
        return _semantic_content(
            normalization_kind="master",
            lineage=self.lineage,
            observations=self.observations,
        )

    @property
    def canonical_bytes(self) -> bytes:
        return canonical_json_bytes(self.semantic_content)

    @property
    def content_sha256(self) -> str:
        return canonical_sha256(self.semantic_content)


class KrxCombinedSnapshot(ContractModel):
    """A complete Daily/Master pair for one KRX market and business date."""

    daily: KrxDailyNormalizationResult
    master: KrxMasterNormalizationResult

    @model_validator(mode="after")
    def validate_pair(self) -> Self:
        if (
            self.daily.market is not self.master.market
            or self.daily.lineage.requested_business_date
            != self.master.lineage.requested_business_date
            or {row.short_code for row in self.daily.observations}
            != {row.short_code for row in self.master.observations}
        ):
            raise ValueError("PAIRING_MISMATCH")
        return self

    @property
    def semantic_content(self) -> dict[str, object]:
        return {
            "snapshot_kind": "daily_master",
            "market": self.daily.market,
            "requested_business_date": self.daily.lineage.requested_business_date,
            "daily": self.daily.semantic_content,
            "master": self.master.semantic_content,
        }

    @property
    def canonical_bytes(self) -> bytes:
        return canonical_json_bytes(self.semantic_content)

    @property
    def content_sha256(self) -> str:
        return canonical_sha256(self.semantic_content)


def pair_daily_master(
    daily: KrxDailyNormalizationResult,
    master: KrxMasterNormalizationResult,
) -> KrxCombinedSnapshot:
    """Emit a combined snapshot only when market, date, and code sets match."""

    if (
        daily.market is not master.market
        or daily.lineage.requested_business_date != master.lineage.requested_business_date
        or {row.short_code for row in daily.observations}
        != {row.short_code for row in master.observations}
    ):
        raise KrxPairingMismatchError
    return KrxCombinedSnapshot(daily=daily, master=master)


def _market_for_resource(resource_key: str) -> KrxMarket:
    if resource_key not in KRX_SERVICE_SPECS:
        raise ValueError("unsupported KRX resource")
    if resource_key.startswith("kospi_"):
        return KrxMarket.KOSPI
    if resource_key.startswith("kosdaq_"):
        return KrxMarket.KOSDAQ
    raise ValueError("unsupported KRX resource market")


def _require_normalization_inputs(
    *,
    engine: Engine,
    store: TemporaryLocalArtifactStore,
    capture_id: UUID,
    resource_key: str,
    business_date: date,
    validation_evaluation_token: UUID,
    expected_resources: frozenset[str],
    connection: Connection | None = None,
) -> tuple[tuple[KrxValidationRule, ...], str]:
    if not isinstance(engine, Engine):
        raise TypeError("engine must be a SQLAlchemy Engine")
    if not isinstance(store, TemporaryLocalArtifactStore):
        raise TypeError("store must be a TemporaryLocalArtifactStore")
    if not isinstance(capture_id, UUID):
        raise TypeError("capture_id must be a UUID")
    if not isinstance(validation_evaluation_token, UUID):
        raise TypeError("validation_evaluation_token must be a UUID")
    if not isinstance(business_date, date):
        raise TypeError("business_date must be a date")
    if isinstance(business_date, datetime):
        raise TypeError("business_date must be a date, not a datetime")
    if not isinstance(resource_key, str):
        raise TypeError("resource_key must be a string")
    if resource_key not in expected_resources:
        raise ValueError("resource_key is not valid for this normalization operation")

    request = krx_request_identity(resource_key, business_date)
    _require_krx_capture_request_binding(
        engine=engine,
        capture_id=capture_id,
        resource_key=resource_key,
        business_date=business_date,
        connection=connection,
    )
    rules = krx_validation_rules(resource_key, business_date)
    return rules, canonical_sha256(request)


def _validate_then_read_capture(
    *,
    engine: Engine,
    store: TemporaryLocalArtifactStore,
    capture_id: UUID,
    resource_key: str,
    business_date: date,
    validation_evaluation_token: UUID,
    rules: tuple[KrxValidationRule, ...],
    expected_request_sha256: str,
    connection: Connection | None = None,
) -> tuple[ValidationSubject, str]:
    report = validate_capture(
        engine=engine,
        store=store,
        capture_id=capture_id,
        evaluation_token=validation_evaluation_token,
        rules=rules,
        connection=connection,
    )
    expected_rule_fingerprint = validation_rule_set_fingerprint(rules)
    if report.capture_id != capture_id or report.evaluation_token != validation_evaluation_token:
        raise KrxNormalizationLineageError("validation report does not match requested lineage")
    if report.rule_set_fingerprint != expected_rule_fingerprint:
        raise KrxNormalizationLineageError("validation rule-set fingerprint mismatch")
    if report.aggregate_disposition is not ValidationDisposition.VALID:
        raise KrxNormalizationValidationError(report.aggregate_disposition)

    subject = read_krx_normalization_capture(
        engine=engine,
        store=store,
        capture_id=capture_id,
        resource_key=resource_key,
        business_date=business_date,
        connection=connection,
    )
    if subject.capture.artifact != report.artifact:
        raise KrxNormalizationLineageError("capture artifact changed after validation")
    if subject.capture.request_sha256 != expected_request_sha256:
        raise KrxNormalizationLineageError("authoritative request hash changed after validation")
    return subject, expected_rule_fingerprint


def _lineage_from_subject(
    *,
    subject: ValidationSubject,
    business_date: date,
    validation_evaluation_token: UUID,
    rule_set_fingerprint: str,
) -> KrxNormalizationLineage:
    return KrxNormalizationLineage(
        capture_id=subject.capture.capture_id,
        content_sha256=subject.capture.artifact.content_sha256,
        content_length=subject.capture.artifact.content_length,
        resource=subject.capture.resource.resource_key,
        requested_business_date=business_date,
        normalization_version=NORMALIZATION_VERSION,
        validation_evaluation_token=validation_evaluation_token,
        validation_rule_set_fingerprint=rule_set_fingerprint,
    )


def _validated_rows(
    *,
    subject: ValidationSubject,
    resource_key: str,
    business_date: date,
) -> tuple[Mapping[str, str], ...]:
    parsed = parse_krx_response(
        subject.payload,
        resource_key=resource_key,
        business_date=business_date,
    )
    if parsed.classification is not KrxResponseClassification.VALID_SUCCESS_RESULT:
        raise KrxNormalizationError("VALID validation did not produce a non-empty KRX result")
    return parsed.rows


def _source_text(row: Mapping[str, str], field_name: str) -> str:
    value = row.get(field_name)
    if not isinstance(value, str) or not value or not value.strip():
        raise KrxNormalizationError(f"{field_name} must be a non-blank source string")
    return value


def _source_integer(row: Mapping[str, str], field_name: str, *, unsigned: bool) -> int:
    value = _source_text(row, field_name)
    if not _INTEGER_RE.fullmatch(value):
        raise KrxNormalizationError(f"{field_name} is not a plain integer source value")
    try:
        parsed = int(value, 10)
    except ValueError:
        raise KrxNormalizationError(f"{field_name} is not a supported integer value") from None
    if unsigned and parsed < 0:
        raise KrxNormalizationError(f"{field_name} must be non-negative")
    return parsed


def _source_decimal(row: Mapping[str, str], field_name: str) -> Decimal:
    value = _source_text(row, field_name)
    if not _DECIMAL_RE.fullmatch(value):
        raise KrxNormalizationError(f"{field_name} is not a plain decimal source value")
    try:
        parsed = Decimal(value)
    except InvalidOperation:
        raise KrxNormalizationError(f"{field_name} is not a supported decimal value") from None
    if not parsed.is_finite():
        raise KrxNormalizationError(f"{field_name} must be finite")
    return parsed


def _source_date(row: Mapping[str, str], field_name: str) -> date:
    value = _source_text(row, field_name)
    if not _DATE_RE.fullmatch(value):
        raise KrxNormalizationError(f"{field_name} must use YYYYMMDD")
    try:
        return date(int(value[0:4]), int(value[4:6]), int(value[6:8]))
    except ValueError:
        raise KrxNormalizationError(f"{field_name} is not a valid calendar date") from None


def _normalize_daily_row(row: Mapping[str, str], *, business_date: date) -> KrxDailyObservation:
    row_date = _source_date(row, "BAS_DD")
    if row_date != business_date:
        raise KrxNormalizationError("BAS_DD does not match requested business date")

    close = _source_integer(row, "TDD_CLSPRC", unsigned=True)
    previous_day_difference = _source_integer(row, "CMPPREVDD_PRC", unsigned=False)
    fluctuation_rate = _source_decimal(row, "FLUC_RT")
    open_value = _source_integer(row, "TDD_OPNPRC", unsigned=True)
    high = _source_integer(row, "TDD_HGPRC", unsigned=True)
    low = _source_integer(row, "TDD_LWPRC", unsigned=True)
    volume = _source_integer(row, "ACC_TRDVOL", unsigned=True)
    trading_value = _source_integer(row, "ACC_TRDVAL", unsigned=True)
    no_trade = (
        volume == 0
        and trading_value == 0
        and open_value == 0
        and high == 0
        and low == 0
        and close > 0
    )
    try:
        return KrxDailyObservation(
            session_date=row_date,
            short_code=_source_text(row, "ISU_CD"),
            source_name=_source_text(row, "ISU_NM"),
            provider_market_label=_source_text(row, "MKT_NM"),
            provider_sector_label=_source_text(row, "SECT_TP_NM"),
            close=close,
            previous_day_difference=previous_day_difference,
            fluctuation_rate=fluctuation_rate,
            open=open_value,
            high=high,
            low=low,
            volume=volume,
            trading_value=trading_value,
            market_cap=_source_integer(row, "MKTCAP", unsigned=True),
            listed_shares=_source_integer(row, "LIST_SHRS", unsigned=True),
            trade_activity=(KrxTradeActivity.NO_TRADE if no_trade else KrxTradeActivity.TRADED),
            status_annotation=("NO_TRADE_OR_SUSPENSION_CANDIDATE" if no_trade else None),
            tradability=KrxTradability.UNKNOWN,
        )
    except ValidationError as exc:
        raise KrxNormalizationError("daily source row violates normalized invariants") from exc


def _normalize_master_row(row: Mapping[str, str], *, business_date: date) -> KrxMasterObservation:
    listing_date = _source_date(row, "LIST_DD")
    if listing_date > business_date:
        raise KrxNormalizationError("future listing date exceeds requested business date")
    try:
        return KrxMasterObservation(
            standard_code=_source_text(row, "ISU_CD"),
            short_code=_source_text(row, "ISU_SRT_CD"),
            source_name=_source_text(row, "ISU_NM"),
            source_abbreviation=_source_text(row, "ISU_ABBRV"),
            source_english_name=_source_text(row, "ISU_ENG_NM"),
            listing_date=listing_date,
            provider_market_label=_source_text(row, "MKT_TP_NM"),
            source_security_group_label=_source_text(row, "SECUGRP_NM"),
            source_sector_label=_source_text(row, "SECT_TP_NM"),
            source_security_type_label=_source_text(row, "KIND_STKCERT_TP_NM"),
            par_value_source_text=_source_text(row, "PARVAL"),
            listed_shares=_source_integer(row, "LIST_SHRS", unsigned=True),
        )
    except ValidationError as exc:
        raise KrxNormalizationError("master source row violates normalized invariants") from exc


def normalize_daily_capture(
    *,
    engine: Engine,
    store: TemporaryLocalArtifactStore,
    capture_id: UUID,
    resource_key: str,
    business_date: date,
    validation_evaluation_token: UUID,
    connection: Connection | None = None,
) -> KrxDailyNormalizationResult:
    """Validate and normalize one authoritative Daily capture, with no byte inputs."""

    rules, expected_request_sha256 = _require_normalization_inputs(
        engine=engine,
        store=store,
        capture_id=capture_id,
        resource_key=resource_key,
        business_date=business_date,
        validation_evaluation_token=validation_evaluation_token,
        expected_resources=_DAILY_RESOURCES,
        connection=connection,
    )
    subject, fingerprint = _validate_then_read_capture(
        engine=engine,
        store=store,
        capture_id=capture_id,
        resource_key=resource_key,
        business_date=business_date,
        validation_evaluation_token=validation_evaluation_token,
        rules=rules,
        expected_request_sha256=expected_request_sha256,
        connection=connection,
    )
    rows = _validated_rows(
        subject=subject,
        resource_key=resource_key,
        business_date=business_date,
    )
    lineage = _lineage_from_subject(
        subject=subject,
        business_date=business_date,
        validation_evaluation_token=validation_evaluation_token,
        rule_set_fingerprint=fingerprint,
    )
    try:
        return KrxDailyNormalizationResult(
            market=_market_for_resource(resource_key),
            lineage=lineage,
            observations=tuple(
                _normalize_daily_row(row, business_date=business_date) for row in rows
            ),
        )
    except ValidationError as exc:
        raise KrxNormalizationError("daily capture violates normalized result invariants") from exc


def normalize_master_capture(
    *,
    engine: Engine,
    store: TemporaryLocalArtifactStore,
    capture_id: UUID,
    resource_key: str,
    business_date: date,
    validation_evaluation_token: UUID,
    connection: Connection | None = None,
) -> KrxMasterNormalizationResult:
    """Validate and normalize one authoritative Master capture, with no byte inputs."""

    rules, expected_request_sha256 = _require_normalization_inputs(
        engine=engine,
        store=store,
        capture_id=capture_id,
        resource_key=resource_key,
        business_date=business_date,
        validation_evaluation_token=validation_evaluation_token,
        expected_resources=_MASTER_RESOURCES,
        connection=connection,
    )
    subject, fingerprint = _validate_then_read_capture(
        engine=engine,
        store=store,
        capture_id=capture_id,
        resource_key=resource_key,
        business_date=business_date,
        validation_evaluation_token=validation_evaluation_token,
        rules=rules,
        expected_request_sha256=expected_request_sha256,
        connection=connection,
    )
    rows = _validated_rows(
        subject=subject,
        resource_key=resource_key,
        business_date=business_date,
    )
    lineage = _lineage_from_subject(
        subject=subject,
        business_date=business_date,
        validation_evaluation_token=validation_evaluation_token,
        rule_set_fingerprint=fingerprint,
    )
    try:
        return KrxMasterNormalizationResult(
            market=_market_for_resource(resource_key),
            lineage=lineage,
            observations=tuple(
                _normalize_master_row(row, business_date=business_date) for row in rows
            ),
        )
    except ValidationError as exc:
        raise KrxNormalizationError("master capture violates normalized result invariants") from exc


__all__ = [
    "NORMALIZATION_VERSION",
    "KrxCombinedSnapshot",
    "KrxDailyNormalizationResult",
    "KrxDailyObservation",
    "KrxMarket",
    "KrxMasterNormalizationResult",
    "KrxMasterObservation",
    "KrxNormalizationError",
    "KrxNormalizationLineage",
    "KrxNormalizationLineageError",
    "KrxNormalizationValidationError",
    "KrxPairingMismatchError",
    "KrxTradeActivity",
    "KrxTradability",
    "normalize_daily_capture",
    "normalize_master_capture",
    "pair_daily_master",
]
