"""Immutable, secret-free value contracts for the bounded fake KIS PAPER adapter."""

from __future__ import annotations

import re
from datetime import date, datetime
from enum import StrEnum
from typing import Literal, Self
from uuid import UUID

from pydantic import Field, ValidationInfo, field_validator, model_validator

from core.market_data.canonical import canonical_json_bytes, canonical_sha256
from core.market_data.contracts import ContractModel
from core.trading.contracts import OrderSide

BOUNDED_KIS_PAPER_ADAPTER_RESULT_GRADE: Literal["BOUNDED_KIS_PAPER_ADAPTER_SIMULATION"] = (
    "BOUNDED_KIS_PAPER_ADAPTER_SIMULATION"
)
EXPLICIT_LIMIT_PRICE_POLICY: Literal["EXPLICIT_LIMIT_PRICE_REQUIRED_V1"] = (
    "EXPLICIT_LIMIT_PRICE_REQUIRED_V1"
)
BUY_ORDER_TR_ID: Literal["VTTC0012U"] = "VTTC0012U"
SELL_ORDER_TR_ID: Literal["VTTC0011U"] = "VTTC0011U"
ORDER_QUERY_TR_ID: Literal["VTTC0081R"] = "VTTC0081R"
BALANCE_TR_ID: Literal["VTTC8434R"] = "VTTC8434R"
BUY_PREFLIGHT_TR_ID: Literal["VTTC8908R"] = "VTTC8908R"
CASH_ORDER_ENDPOINT: Literal["/uapi/domestic-stock/v1/trading/order-cash"] = (
    "/uapi/domestic-stock/v1/trading/order-cash"
)
PAPER_REST_BASE_URL: Literal["https://openapivts.koreainvestment.com:29443"] = (
    "https://openapivts.koreainvestment.com:29443"
)
TOKEN_ENDPOINT: Literal["/oauth2/tokenP"] = "/oauth2/tokenP"
ORDER_TYPE_LIMIT: Literal["00"] = "00"
KRX_EXCHANGE: Literal["KRX"] = "KRX"
_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
_CANONICAL_UINT_RE = re.compile(r"^(0|[1-9][0-9]*)$")
_TIME_RE = re.compile(r"^[0-9]{6}$")


def _hash(value: str, name: str) -> str:
    if not _SHA256_RE.fullmatch(value):
        raise ValueError(f"{name} must be lowercase SHA-256 hex")
    return value


def _nonblank(value: str, name: str) -> str:
    if not value or not value.strip():
        raise ValueError(f"{name} must not be blank")
    return value


def _opaque_scope(value: str) -> str:
    _nonblank(value, "paper_account_scope_id")
    try:
        parsed = UUID(value)
    except ValueError:
        raise ValueError("paper_account_scope_id must be an opaque random UUID") from None
    if parsed.version != 4 or str(parsed) != value:
        raise ValueError("paper_account_scope_id must be a canonical lowercase UUIDv4")
    return value


class KISExecutionContext(ContractModel):
    """Non-secret PAPER identity; account credentials are intentionally absent."""

    paper_account_scope_id: str
    trading_date_kst: date
    execution_mode: Literal["PAPER"] = "PAPER"
    exchange: Literal["KRX"] = KRX_EXCHANGE

    @field_validator("paper_account_scope_id")
    @classmethod
    def opaque_scope(cls, value: str) -> str:
        return _opaque_scope(value)


class KISCashOrderRequest(ContractModel):
    """Provider semantic contract plus local identity; no account or credential fields."""

    paper_account_scope_id: str
    trading_date_kst: date
    oms_order_sha256: str
    side: OrderSide
    tr_id: Literal["VTTC0012U", "VTTC0011U"]
    pdno: str
    ord_dvsn: Literal["00"] = ORDER_TYPE_LIMIT
    ord_qty: str
    ord_unpr: str
    excg_id_dvsn_cd: Literal["KRX"] = KRX_EXCHANGE
    execution_notional_krw: int = Field(strict=True, gt=0)
    reference_notional_krw: int = Field(strict=True, gt=0)
    limit_price_policy: Literal["EXPLICIT_LIMIT_PRICE_REQUIRED_V1"] = EXPLICIT_LIMIT_PRICE_POLICY

    @field_validator("paper_account_scope_id", "pdno")
    @classmethod
    def nonempty_text(cls, value: str, info: ValidationInfo) -> str:
        if info.field_name == "paper_account_scope_id":
            return _opaque_scope(value)
        return _nonblank(value, info.field_name or "value")

    @field_validator("oms_order_sha256")
    @classmethod
    def valid_order_sha(cls, value: str) -> str:
        return _hash(value, "oms_order_sha256")

    @field_validator("ord_qty", "ord_unpr")
    @classmethod
    def canonical_positive_integer_strings(cls, value: str, info: ValidationInfo) -> str:
        if not _CANONICAL_UINT_RE.fullmatch(value) or value == "0":
            raise ValueError(f"{info.field_name} must be a positive decimal integer string")
        return value

    @model_validator(mode="after")
    def consistent_mapping(self) -> Self:
        expected_tr_id = BUY_ORDER_TR_ID if self.side == OrderSide.BUY else SELL_ORDER_TR_ID
        if self.tr_id != expected_tr_id:
            raise ValueError("TR_ID does not match the OMS side")
        if int(self.ord_qty) * int(self.ord_unpr) != self.execution_notional_krw:
            raise ValueError("execution notional differs from exact quantity and limit price")
        if self.execution_notional_krw > self.reference_notional_krw:
            raise ValueError("execution notional exceeds the Phase 9 reference notional")
        return self

    @property
    def provider_body(self) -> dict[str, str]:
        """Return only the accepted cash-order body fields; never adds account values."""

        return {
            "PDNO": self.pdno,
            "ORD_DVSN": self.ord_dvsn,
            "ORD_QTY": self.ord_qty,
            "ORD_UNPR": self.ord_unpr,
            "EXCG_ID_DVSN_CD": self.excg_id_dvsn_cd,
        }


class KISPaperSubmissionAttempt(ContractModel):
    """Immutable persisted contract that consumes the one v1 attempt for an OMS order."""

    attempt_sha256: str
    oms_order_sha256: str
    paper_account_scope_id: str
    trading_date_kst: date
    side: OrderSide
    pdno: str
    requested_quantity: int = Field(strict=True, gt=0)
    limit_price_krw: int = Field(strict=True, gt=0)
    execution_notional_krw: int = Field(strict=True, gt=0)
    tr_id: Literal["VTTC0012U", "VTTC0011U"]
    ord_dvsn: Literal["00"] = ORDER_TYPE_LIMIT
    exchange: Literal["KRX"] = KRX_EXCHANGE
    created_at: datetime

    @field_validator("attempt_sha256", "oms_order_sha256")
    @classmethod
    def valid_hashes(cls, value: str, info: ValidationInfo) -> str:
        return _hash(value, info.field_name or "identity")

    @field_validator("paper_account_scope_id", "pdno")
    @classmethod
    def nonempty_values(cls, value: str, info: ValidationInfo) -> str:
        if info.field_name == "paper_account_scope_id":
            return _opaque_scope(value)
        return _nonblank(value, info.field_name or "value")

    @model_validator(mode="after")
    def exact_attempt_identity(self) -> Self:
        expected_tr_id = BUY_ORDER_TR_ID if self.side == OrderSide.BUY else SELL_ORDER_TR_ID
        if self.tr_id != expected_tr_id:
            raise ValueError("attempt TR_ID does not match side")
        if self.execution_notional_krw != self.requested_quantity * self.limit_price_krw:
            raise ValueError("attempt notional differs from quantity and limit price")
        if self.created_at.tzinfo is None or self.created_at.utcoffset() is None:
            raise ValueError("created_at must be timezone-aware")
        identity = self.model_dump(mode="python", exclude={"attempt_sha256"})
        if self.attempt_sha256 != canonical_sha256(identity):
            raise ValueError("attempt SHA differs from canonical semantics")
        return self

    @property
    def canonical_attempt(self) -> bytes:
        return canonical_json_bytes(self)


class BrokerOrderReference(ContractModel):
    """Non-secret KIS order identifiers scoped to one PAPER account and OMS attempt."""

    broker_order_reference_sha256: str
    attempt_sha256: str
    oms_order_sha256: str
    paper_account_scope_id: str
    trading_date_kst: date
    krx_fwdg_ord_orgno: str
    odno: str
    ord_tmd: str
    pdno: str
    side: OrderSide
    exchange: Literal["KRX"] = KRX_EXCHANGE
    requested_quantity: int = Field(strict=True, gt=0)
    limit_price_krw: int = Field(strict=True, gt=0)
    created_at: datetime

    @field_validator("broker_order_reference_sha256", "attempt_sha256", "oms_order_sha256")
    @classmethod
    def valid_hashes(cls, value: str, info: ValidationInfo) -> str:
        return _hash(value, info.field_name or "identity")

    @field_validator(
        "paper_account_scope_id",
        "krx_fwdg_ord_orgno",
        "odno",
        "pdno",
    )
    @classmethod
    def nonempty_identity_text(cls, value: str, info: ValidationInfo) -> str:
        if info.field_name == "paper_account_scope_id":
            return _opaque_scope(value)
        return _nonblank(value, info.field_name or "identity")

    @field_validator("ord_tmd")
    @classmethod
    def valid_order_time(cls, value: str) -> str:
        if not _TIME_RE.fullmatch(value):
            raise ValueError("ord_tmd must be six decimal digits")
        return value

    @model_validator(mode="after")
    def exact_reference_identity(self) -> Self:
        if self.created_at.tzinfo is None or self.created_at.utcoffset() is None:
            raise ValueError("created_at must be timezone-aware")
        identity = self.model_dump(
            mode="python",
            exclude={"broker_order_reference_sha256", "created_at"},
        )
        if self.broker_order_reference_sha256 != canonical_sha256(identity):
            raise ValueError("BrokerOrderReference SHA differs from canonical semantics")
        return self

    @property
    def canonical_reference(self) -> bytes:
        return canonical_json_bytes(self)


class KISSubmissionDisposition(StrEnum):
    ACCEPTED = "ACCEPTED"
    REJECTED = "REJECTED"
    UNKNOWN = "UNKNOWN"


class KISSubmissionResult(ContractModel):
    disposition: KISSubmissionDisposition
    oms_order_sha256: str
    attempt_sha256: str
    broker_order_reference: BrokerOrderReference | None = None
    reason_code: str | None = None
    result_grade: Literal["BOUNDED_KIS_PAPER_ADAPTER_SIMULATION"] = (
        BOUNDED_KIS_PAPER_ADAPTER_RESULT_GRADE
    )

    @model_validator(mode="after")
    def consistent_outcome(self) -> Self:
        _hash(self.oms_order_sha256, "oms_order_sha256")
        _hash(self.attempt_sha256, "attempt_sha256")
        if self.disposition == KISSubmissionDisposition.ACCEPTED:
            if self.broker_order_reference is None or self.reason_code is not None:
                raise ValueError("ACCEPTED requires one complete broker reference")
            if self.broker_order_reference.attempt_sha256 != self.attempt_sha256:
                raise ValueError("accepted broker reference belongs to another attempt")
        elif self.broker_order_reference is not None:
            raise ValueError("REJECTED and UNKNOWN cannot claim an accepted broker reference")
        if self.disposition != KISSubmissionDisposition.ACCEPTED and (
            self.reason_code is None or not self.reason_code.strip()
        ):
            raise ValueError("REJECTED and UNKNOWN require a non-secret reason code")
        return self


class NormalizedKISOrderRow(ContractModel):
    """Strictly parsed output1 evidence from the PAPER daily order/fill query."""

    trading_date_kst: date
    krx_fwdg_ord_orgno: str
    odno: str
    original_order_number: str | None
    ord_tmd: str
    pdno: str
    side: OrderSide
    exchange: Literal["KRX"]
    requested_quantity: int = Field(strict=True, gt=0)
    limit_price_krw: int = Field(strict=True, gt=0)
    cumulative_filled_quantity: int = Field(strict=True, ge=0)
    cumulative_fill_notional_krw: int = Field(strict=True, ge=0)
    remaining_quantity: int = Field(strict=True, ge=0)
    rejected_quantity: int = Field(strict=True, ge=0)
    cancel_confirmed_quantity: int = Field(strict=True, ge=0)
    cancel_indicator: Literal["Y", "N", ""]
    average_price_krw: int = Field(strict=True, ge=0)

    @model_validator(mode="after")
    def coherent_quantities(self) -> Self:
        if (
            self.cumulative_filled_quantity
            + self.remaining_quantity
            + self.rejected_quantity
            + self.cancel_confirmed_quantity
            != self.requested_quantity
        ):
            raise ValueError("query quantities do not sum to the exact requested quantity")
        if self.cumulative_filled_quantity > 0:
            if self.cumulative_fill_notional_krw < self.cumulative_filled_quantity:
                raise ValueError("fill notional is implausible for filled quantity")
            if self.average_price_krw <= 0:
                raise ValueError("positive fill requires a positive average price")
        elif self.cumulative_fill_notional_krw != 0 or self.average_price_krw != 0:
            raise ValueError("zero fill requires zero fill notional and average price")
        return self
