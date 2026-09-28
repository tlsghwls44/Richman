"""Narrow transport protocol and fake-only provider simulator; no network client exists."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from typing import Protocol, runtime_checkable

from pydantic import SecretStr

from core.brokers.kis_paper.auth import KISTokenContract
from core.brokers.kis_paper.contracts import KISCashOrderRequest
from core.brokers.kis_paper.read_contracts import (
    KISPaperBalanceQuery,
    KISPaperBuyAvailabilityQuery,
)

ProviderObject = Mapping[str, object]


@dataclass(frozen=True, slots=True)
class KISOrderQueryPage:
    """One provider output1 page. The provider limit is at most 15 rows."""

    output1: tuple[ProviderObject, ...]
    next_page_token: str | None = None


@runtime_checkable
class KISPaperReadTransport(Protocol):
    """Authenticated PAPER read capability, including token acquisition."""

    def acquire_token(self) -> KISTokenContract: ...

    def buy_preflight(
        self,
        request: KISCashOrderRequest | KISPaperBuyAvailabilityQuery,
        access_token: SecretStr,
    ) -> ProviderObject: ...

    def balance(
        self,
        request: KISCashOrderRequest | KISPaperBalanceQuery,
        access_token: SecretStr,
    ) -> ProviderObject: ...

    def query_orders_page(
        self,
        *,
        paper_account_scope_id: str,
        trading_date_kst: date,
        access_token: SecretStr,
        page_token: str | None,
    ) -> KISOrderQueryPage: ...


@runtime_checkable
class KISPaperSubmissionTransport(KISPaperReadTransport, Protocol):
    """Fake-simulation submission capability; never implemented by the real transport."""

    def submit_order(
        self, request: KISCashOrderRequest, access_token: SecretStr
    ) -> ProviderObject: ...


# Kept for source compatibility with the Phase 10 fake adapter's original protocol name.
KISPaperTransport = KISPaperSubmissionTransport


class FakeKISPaperTransport:
    """Configurable deterministic simulator. It never opens a socket or reads credentials."""

    def __init__(
        self,
        *,
        token_response: KISTokenContract | None = None,
        buy_preflight_response: ProviderObject | None = None,
        balance_response: ProviderObject | None = None,
        submission_response: ProviderObject | None = None,
        submission_error: BaseException | None = None,
        query_pages: Sequence[KISOrderQueryPage] = (),
    ) -> None:
        self._token_response = token_response or KISTokenContract(
            access_token=SecretStr("FAKE-KIS-PAPER-TOKEN-NOT-A-CREDENTIAL"),
            token_type="Bearer",
            expires_in=3600,
            access_token_token_expired="2099-01-01 00:00:00",
        )
        self._buy_preflight_response = buy_preflight_response or {}
        self._balance_response = balance_response or {}
        self._submission_response = submission_response or {}
        self._submission_error = submission_error
        self._query_pages = tuple(query_pages) or (KISOrderQueryPage(output1=()),)
        if any(len(page.output1) > 15 for page in self._query_pages):
            raise ValueError("fake query pages cannot exceed the provider's 15-row maximum")
        self.token_calls = 0
        self.buy_preflight_calls = 0
        self.balance_calls = 0
        self.submit_calls = 0
        self.query_calls = 0

    def acquire_token(self) -> KISTokenContract:
        self.token_calls += 1
        return self._token_response

    def buy_preflight(
        self,
        request: KISCashOrderRequest | KISPaperBuyAvailabilityQuery,
        access_token: SecretStr,
    ) -> ProviderObject:
        del request, access_token
        self.buy_preflight_calls += 1
        return self._buy_preflight_response

    def balance(
        self,
        request: KISCashOrderRequest | KISPaperBalanceQuery,
        access_token: SecretStr,
    ) -> ProviderObject:
        del request, access_token
        self.balance_calls += 1
        return self._balance_response

    def submit_order(self, request: KISCashOrderRequest, access_token: SecretStr) -> ProviderObject:
        del request, access_token
        self.submit_calls += 1
        if self._submission_error is not None:
            raise self._submission_error
        return self._submission_response

    def query_orders_page(
        self,
        *,
        paper_account_scope_id: str,
        trading_date_kst: date,
        access_token: SecretStr,
        page_token: str | None,
    ) -> KISOrderQueryPage:
        del paper_account_scope_id, trading_date_kst, access_token
        self.query_calls += 1
        if page_token is None:
            page_index = 0
        else:
            try:
                page_index = int(page_token)
            except ValueError:
                raise ValueError("fake query continuation token is malformed") from None
        if not 0 <= page_index < len(self._query_pages):
            raise ValueError("fake query continuation token is outside configured pages")
        page = self._query_pages[page_index]
        next_token = str(page_index + 1) if page_index + 1 < len(self._query_pages) else None
        return KISOrderQueryPage(output1=page.output1, next_page_token=next_token)
