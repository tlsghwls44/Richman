"""Read-only account query contracts, separate from OMS order semantics."""

from __future__ import annotations

import re
from typing import Literal
from uuid import UUID

from pydantic import Field, field_validator

from core.market_data.contracts import ContractModel


def _validate_scope_id(value: str) -> str:
    if re.fullmatch(r"[0-9]{8}(?:[- ]?[0-9]{2})?", value):
        raise ValueError("paper_account_scope_id must be a random UUIDv4")
    try:
        parsed = UUID(value)
    except ValueError:
        raise ValueError("paper_account_scope_id must be a random UUIDv4") from None
    if parsed.version != 4 or str(parsed) != value:
        raise ValueError("paper_account_scope_id must be a canonical lowercase UUIDv4")
    return value


class KISPaperBalanceQuery(ContractModel):
    """Opaque account scope for a balance inquiry; contains no order fields."""

    paper_account_scope_id: str

    @field_validator("paper_account_scope_id")
    @classmethod
    def valid_scope(cls, value: str) -> str:
        return _validate_scope_id(value)


class KISPaperBuyAvailabilityQuery(ContractModel):
    """Operator supplied read query; it cannot represent an order submission."""

    paper_account_scope_id: str
    pdno: str = Field(min_length=1)
    query_price_krw: int = Field(strict=True, gt=0)
    ord_dvsn: Literal["00"] = "00"

    @field_validator("paper_account_scope_id")
    @classmethod
    def valid_scope(cls, value: str) -> str:
        return _validate_scope_id(value)

    @field_validator("pdno")
    @classmethod
    def valid_security_code(cls, value: str) -> str:
        if value != value.strip():
            raise ValueError("PDNO must not include surrounding whitespace")
        return value

    @property
    def ord_unpr(self) -> str:
        """String form expected by the existing read transport query."""

        return str(self.query_price_krw)
