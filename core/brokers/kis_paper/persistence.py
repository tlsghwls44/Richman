"""Immutable PostgreSQL bindings for Phase 10 submission attempts and broker references."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any, cast

from pydantic import ValidationError
from sqlalchemy import (
    CheckConstraint,
    Column,
    Date,
    DateTime,
    ForeignKeyConstraint,
    LargeBinary,
    PrimaryKeyConstraint,
    Table,
    Text,
    UniqueConstraint,
    insert,
    select,
)
from sqlalchemy.engine import Engine
from sqlalchemy.exc import IntegrityError

from core.brokers.kis_paper.contracts import BrokerOrderReference, KISPaperSubmissionAttempt
from core.market_data.canonical import canonical_json_bytes, decode_canonical_json_bytes
from core.market_data.persistence import MARKET_DATA_SCHEMA, market_data_metadata

kis_paper_submission_attempts = Table(
    "kis_paper_submission_attempts",
    market_data_metadata,
    Column("attempt_sha256", Text, nullable=False),
    Column("oms_order_sha256", Text, nullable=False),
    Column("paper_account_scope_id", Text, nullable=False),
    Column("trading_date_kst", Date, nullable=False),
    Column("side", Text, nullable=False),
    Column("pdno", Text, nullable=False),
    Column("requested_quantity", Text, nullable=False),
    Column("limit_price_krw", Text, nullable=False),
    Column("execution_notional_krw", Text, nullable=False),
    Column("tr_id", Text, nullable=False),
    Column("ord_dvsn", Text, nullable=False),
    Column("exchange", Text, nullable=False),
    Column("canonical_attempt", LargeBinary, nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False),
    PrimaryKeyConstraint("attempt_sha256", name="pk_kis_paper_submission_attempts"),
    UniqueConstraint("oms_order_sha256", name="uq_kis_paper_attempts_oms_order"),
    UniqueConstraint(
        "attempt_sha256",
        "oms_order_sha256",
        name="uq_kis_paper_attempts_exact_order",
    ),
    ForeignKeyConstraint(
        ["oms_order_sha256"],
        [f"{MARKET_DATA_SCHEMA}.oms_orders.order_sha256"],
        name="fk_kis_paper_attempts_exact_oms_order",
        ondelete="RESTRICT",
    ),
    CheckConstraint(
        "attempt_sha256 ~ '^[0-9a-f]{64}$' AND oms_order_sha256 ~ '^[0-9a-f]{64}$'",
        name="ck_kis_paper_attempts_hashes",
    ),
    CheckConstraint(
        "paper_account_scope_id ~ "
        "'^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$' "
        "AND btrim(pdno) <> '' "
        "AND side IN ('BUY', 'SELL') AND exchange = 'KRX' AND ord_dvsn = '00' "
        "AND ((side = 'BUY' AND tr_id = 'VTTC0012U') OR "
        "(side = 'SELL' AND tr_id = 'VTTC0011U'))",
        name="ck_kis_paper_attempts_scope_order_type",
    ),
    CheckConstraint(
        "requested_quantity ~ '^[1-9][0-9]*$' "
        "AND limit_price_krw ~ '^[1-9][0-9]*$' "
        "AND execution_notional_krw ~ '^[1-9][0-9]*$' "
        "AND execution_notional_krw::numeric = requested_quantity::numeric "
        "* limit_price_krw::numeric",
        name="ck_kis_paper_attempts_exact_notional",
    ),
    CheckConstraint("octet_length(canonical_attempt) > 0", name="ck_kis_paper_attempts_canonical"),
    schema=MARKET_DATA_SCHEMA,
)

kis_paper_broker_order_references = Table(
    "kis_paper_broker_order_references",
    market_data_metadata,
    Column("broker_order_reference_sha256", Text, nullable=False),
    Column("attempt_sha256", Text, nullable=False),
    Column("oms_order_sha256", Text, nullable=False),
    Column("paper_account_scope_id", Text, nullable=False),
    Column("trading_date_kst", Date, nullable=False),
    Column("krx_fwdg_ord_orgno", Text, nullable=False),
    Column("odno", Text, nullable=False),
    Column("ord_tmd", Text, nullable=False),
    Column("pdno", Text, nullable=False),
    Column("side", Text, nullable=False),
    Column("exchange", Text, nullable=False),
    Column("requested_quantity", Text, nullable=False),
    Column("limit_price_krw", Text, nullable=False),
    Column("canonical_reference", LargeBinary, nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False),
    PrimaryKeyConstraint(
        "broker_order_reference_sha256", name="pk_kis_paper_broker_order_references"
    ),
    UniqueConstraint("attempt_sha256", name="uq_kis_paper_broker_refs_attempt"),
    UniqueConstraint(
        "paper_account_scope_id",
        "trading_date_kst",
        "krx_fwdg_ord_orgno",
        "odno",
        "ord_tmd",
        name="uq_kis_paper_broker_refs_scoped_provider_identity",
    ),
    ForeignKeyConstraint(
        ["attempt_sha256", "oms_order_sha256"],
        [
            f"{MARKET_DATA_SCHEMA}.kis_paper_submission_attempts.attempt_sha256",
            f"{MARKET_DATA_SCHEMA}.kis_paper_submission_attempts.oms_order_sha256",
        ],
        name="fk_kis_paper_broker_refs_exact_attempt_order",
        ondelete="RESTRICT",
    ),
    ForeignKeyConstraint(
        ["oms_order_sha256"],
        [f"{MARKET_DATA_SCHEMA}.oms_orders.order_sha256"],
        name="fk_kis_paper_broker_refs_exact_oms_order",
        ondelete="RESTRICT",
    ),
    CheckConstraint(
        "broker_order_reference_sha256 ~ '^[0-9a-f]{64}$' "
        "AND attempt_sha256 ~ '^[0-9a-f]{64}$' AND oms_order_sha256 ~ '^[0-9a-f]{64}$'",
        name="ck_kis_paper_broker_refs_hashes",
    ),
    CheckConstraint(
        "paper_account_scope_id ~ "
        "'^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$' "
        "AND btrim(krx_fwdg_ord_orgno) <> '' "
        "AND btrim(odno) <> '' AND ord_tmd ~ '^[0-9]{6}$' AND btrim(pdno) <> '' "
        "AND side IN ('BUY', 'SELL') AND exchange = 'KRX'",
        name="ck_kis_paper_broker_refs_provider_identity",
    ),
    CheckConstraint(
        "requested_quantity ~ '^[1-9][0-9]*$' AND limit_price_krw ~ '^[1-9][0-9]*$'",
        name="ck_kis_paper_broker_refs_order_values",
    ),
    CheckConstraint(
        "octet_length(canonical_reference) > 0", name="ck_kis_paper_broker_refs_canonical"
    ),
    schema=MARKET_DATA_SCHEMA,
)


class KISPaperPersistenceIntegrityError(RuntimeError):
    """Persisted Phase 10 records differ from their immutable canonical contracts."""


class KISPaperAttemptExistsError(RuntimeError):
    """This OMS order already consumed its single bounded submission attempt."""


def _attempt_values(attempt: KISPaperSubmissionAttempt) -> dict[str, object]:
    return {
        "attempt_sha256": attempt.attempt_sha256,
        "oms_order_sha256": attempt.oms_order_sha256,
        "paper_account_scope_id": attempt.paper_account_scope_id,
        "trading_date_kst": attempt.trading_date_kst,
        "side": attempt.side.value,
        "pdno": attempt.pdno,
        "requested_quantity": str(attempt.requested_quantity),
        "limit_price_krw": str(attempt.limit_price_krw),
        "execution_notional_krw": str(attempt.execution_notional_krw),
        "tr_id": attempt.tr_id,
        "ord_dvsn": attempt.ord_dvsn,
        "exchange": attempt.exchange,
        "canonical_attempt": attempt.canonical_attempt,
        "created_at": attempt.created_at,
    }


def _reference_values(reference: BrokerOrderReference) -> dict[str, object]:
    return {
        "broker_order_reference_sha256": reference.broker_order_reference_sha256,
        "attempt_sha256": reference.attempt_sha256,
        "oms_order_sha256": reference.oms_order_sha256,
        "paper_account_scope_id": reference.paper_account_scope_id,
        "trading_date_kst": reference.trading_date_kst,
        "krx_fwdg_ord_orgno": reference.krx_fwdg_ord_orgno,
        "odno": reference.odno,
        "ord_tmd": reference.ord_tmd,
        "pdno": reference.pdno,
        "side": reference.side.value,
        "exchange": reference.exchange,
        "requested_quantity": str(reference.requested_quantity),
        "limit_price_krw": str(reference.limit_price_krw),
        "canonical_reference": reference.canonical_reference,
        "created_at": reference.created_at,
    }


def _decode_row[PersistedModel: KISPaperSubmissionAttempt | BrokerOrderReference](
    row: Mapping[Any, Any], model: type[PersistedModel], label: str
) -> PersistedModel:
    try:
        value = decode_canonical_json_bytes(bytes(row[f"canonical_{label}"]))
        if not isinstance(value, dict):
            raise ValueError("canonical record must decode to an object")
        parsed = cast(PersistedModel, model.model_validate(value, strict=False))
        if canonical_json_bytes(parsed) != bytes(row[f"canonical_{label}"]):
            raise ValueError("canonical record does not round trip")
        return parsed
    except (KeyError, TypeError, ValueError, ValidationError) as exc:
        raise KISPaperPersistenceIntegrityError(f"persisted {label} is malformed") from exc


def _verify_row(row: Mapping[Any, Any], expected: dict[str, object], label: str) -> None:
    if any(row[name] != value for name, value in expected.items()):
        raise KISPaperPersistenceIntegrityError(
            f"persisted {label} differs from canonical contract"
        )


def load_submission_attempt(
    *, engine: Engine, oms_order_sha256: str
) -> KISPaperSubmissionAttempt | None:
    with engine.connect() as connection:
        row = (
            connection.execute(
                select(kis_paper_submission_attempts).where(
                    kis_paper_submission_attempts.c.oms_order_sha256 == oms_order_sha256
                )
            )
            .mappings()
            .one_or_none()
        )
    if row is None:
        return None
    attempt = _decode_row(row, KISPaperSubmissionAttempt, "attempt")
    _verify_row(row, _attempt_values(attempt), "submission attempt")
    return attempt


def persist_submission_attempt(*, engine: Engine, attempt: KISPaperSubmissionAttempt) -> None:
    """Atomically insert one attempt; the unique OMS FK is the restart-safe no-resubmit gate."""

    try:
        with engine.begin() as connection:
            connection.execute(
                insert(kis_paper_submission_attempts).values(**_attempt_values(attempt))
            )
            row = (
                connection.execute(
                    select(kis_paper_submission_attempts).where(
                        kis_paper_submission_attempts.c.attempt_sha256 == attempt.attempt_sha256
                    )
                )
                .mappings()
                .one()
            )
            _verify_row(row, _attempt_values(attempt), "submission attempt")
    except IntegrityError as exc:
        existing = load_submission_attempt(engine=engine, oms_order_sha256=attempt.oms_order_sha256)
        if existing is not None:
            raise KISPaperAttemptExistsError(
                "OMS order already has its single Phase 10 submission attempt"
            ) from exc
        raise


def load_broker_reference(*, engine: Engine, attempt_sha256: str) -> BrokerOrderReference | None:
    with engine.connect() as connection:
        row = (
            connection.execute(
                select(kis_paper_broker_order_references).where(
                    kis_paper_broker_order_references.c.attempt_sha256 == attempt_sha256
                )
            )
            .mappings()
            .one_or_none()
        )
    if row is None:
        return None
    reference = _decode_row(row, BrokerOrderReference, "reference")
    _verify_row(row, _reference_values(reference), "broker order reference")
    return reference


def persist_broker_reference(*, engine: Engine, reference: BrokerOrderReference) -> None:
    """Persist one exact non-secret reference; repeated exact readback is idempotent."""

    existing = load_broker_reference(engine=engine, attempt_sha256=reference.attempt_sha256)
    if existing is not None:
        if existing != reference:
            raise KISPaperPersistenceIntegrityError(
                "submission attempt already has a conflicting broker reference"
            )
        return
    try:
        with engine.begin() as connection:
            attempt_row = (
                connection.execute(
                    select(kis_paper_submission_attempts).where(
                        kis_paper_submission_attempts.c.attempt_sha256 == reference.attempt_sha256
                    )
                )
                .mappings()
                .one_or_none()
            )
            if attempt_row is None or attempt_row["oms_order_sha256"] != reference.oms_order_sha256:
                raise KISPaperPersistenceIntegrityError(
                    "broker reference lacks its exact persisted submission attempt"
                )
            connection.execute(
                insert(kis_paper_broker_order_references).values(**_reference_values(reference))
            )
    except IntegrityError as exc:
        existing = load_broker_reference(engine=engine, attempt_sha256=reference.attempt_sha256)
        if existing == reference:
            return
        raise KISPaperPersistenceIntegrityError(
            "provider reference identity conflicts with another persisted order"
        ) from exc


__all__ = [
    "KISPaperAttemptExistsError",
    "KISPaperPersistenceIntegrityError",
    "kis_paper_broker_order_references",
    "kis_paper_submission_attempts",
    "load_broker_reference",
    "load_submission_attempt",
    "persist_broker_reference",
    "persist_submission_attempt",
]
