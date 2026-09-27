"""All-page REST query collection, conservative row correlation, and state normalization."""

from __future__ import annotations

import calendar
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, datetime
from zoneinfo import ZoneInfo

from pydantic import SecretStr

from core.brokers.kis_paper.contracts import (
    BrokerOrderReference,
    KISExecutionContext,
    KISPaperSubmissionAttempt,
    NormalizedKISOrderRow,
)
from core.brokers.kis_paper.mapping import (
    KISProviderContractError,
    attempt_matches_row,
    normalize_order_query_row,
    reference_from_query_row,
    reference_matches_row,
)
from core.brokers.kis_paper.transport import KISOrderQueryPage, KISPaperReadTransport
from core.market_data.canonical import canonical_sha256
from core.trading.contracts import NormalizedExternalOrderSnapshot, OMSState

MAX_QUERY_PAGES = 2_000
KST = ZoneInfo("Asia/Seoul")


@dataclass(frozen=True, slots=True)
class KISQueryCorrelation:
    """Single exact candidate evidence; unresolved outcomes carry no OMS snapshot."""

    reference: BrokerOrderReference | None
    snapshot: NormalizedExternalOrderSnapshot | None
    reason_code: str | None
    page_count: int
    row_count: int


def query_date_is_within_provider_window(*, order_date: date, now: datetime) -> bool:
    """Enforce the provider's most-recent-three-month query range in KST."""

    if now.tzinfo is None or now.utcoffset() is None:
        raise ValueError("query window clock must be timezone-aware")
    today = now.astimezone(KST).date()
    if order_date > today:
        return False
    month_index = today.year * 12 + today.month - 1 - 3
    year, zero_based_month = divmod(month_index, 12)
    month = zero_based_month + 1
    cutoff = date(year, month, min(today.day, calendar.monthrange(year, month)[1]))
    return order_date >= cutoff


def read_all_order_query_rows(
    *,
    transport: KISPaperReadTransport,
    access_token: SecretStr,
    context: KISExecutionContext,
) -> tuple[tuple[NormalizedKISOrderRow, ...], int]:
    """Follow every continuation before exposing any candidate decision to reconciliation."""

    page_token: str | None = None
    seen_tokens: set[str] = set()
    normalized: list[NormalizedKISOrderRow] = []
    pages = 0
    while True:
        if pages >= MAX_QUERY_PAGES:
            raise KISProviderContractError("order query exceeded the bounded page count")
        page: KISOrderQueryPage = transport.query_orders_page(
            paper_account_scope_id=context.paper_account_scope_id,
            trading_date_kst=context.trading_date_kst,
            access_token=access_token,
            page_token=page_token,
        )
        if not isinstance(page, KISOrderQueryPage):
            raise KISProviderContractError("order query page is malformed")
        pages += 1
        if len(page.output1) > 15:
            raise KISProviderContractError("order query page exceeds the 15-row provider maximum")
        normalized.extend(normalize_order_query_row(row) for row in page.output1)
        next_token = page.next_page_token
        if next_token is None:
            return tuple(normalized), pages
        if not isinstance(next_token, str) or not next_token.strip() or next_token in seen_tokens:
            raise KISProviderContractError("order query continuation is blank or repeated")
        seen_tokens.add(next_token)
        page_token = next_token


def _row_state(row: NormalizedKISOrderRow) -> OMSState | None:
    """Return a v1 representable state, or None for cancel/async-reject ambiguity."""

    if row.cancel_indicator == "Y" or row.cancel_confirmed_quantity > 0:
        return None
    if row.rejected_quantity == row.requested_quantity:
        if (
            row.cumulative_filled_quantity == 0
            and row.remaining_quantity == 0
            and row.cancel_confirmed_quantity == 0
        ):
            return OMSState.REJECTED
        return None
    if row.rejected_quantity > 0:
        return None
    if row.cumulative_filled_quantity == 0:
        return OMSState.ACKNOWLEDGED
    if row.cumulative_filled_quantity == row.requested_quantity:
        return OMSState.FILLED
    return OMSState.PARTIALLY_FILLED


def correlate_order_query(
    *,
    rows: Sequence[NormalizedKISOrderRow],
    attempt: KISPaperSubmissionAttempt,
    existing_reference: BrokerOrderReference | None,
    created_at: datetime,
    page_count: int,
) -> KISQueryCorrelation:
    """Require all available exact identity fields and one candidate across every page."""

    if existing_reference is None:
        candidates = [row for row in rows if attempt_matches_row(attempt, row)]
    else:
        candidates = [row for row in rows if reference_matches_row(existing_reference, row)]
    if not candidates:
        return KISQueryCorrelation(
            reference=None,
            snapshot=None,
            reason_code="UNKNOWN_ZERO_EXACT_MATCH",
            page_count=page_count,
            row_count=len(rows),
        )
    if len(candidates) != 1:
        return KISQueryCorrelation(
            reference=None,
            snapshot=None,
            reason_code="UNKNOWN_AMBIGUOUS_EXACT_MATCH",
            page_count=page_count,
            row_count=len(rows),
        )
    row = candidates[0]
    if row.trading_date_kst != attempt.trading_date_kst:
        return KISQueryCorrelation(
            reference=None,
            snapshot=None,
            reason_code="UNKNOWN_QUERY_IDENTITY_MISMATCH",
            page_count=page_count,
            row_count=len(rows),
        )
    reference = existing_reference or reference_from_query_row(
        attempt=attempt,
        row=row,
        created_at=created_at,
    )
    state = _row_state(row)
    if state is None:
        return KISQueryCorrelation(
            reference=reference,
            snapshot=None,
            reason_code="QUERY_STATE_OUTSIDE_V1_SCOPE",
            page_count=page_count,
            row_count=len(rows),
        )
    external_id = reference.broker_order_reference_sha256
    snapshot = NormalizedExternalOrderSnapshot(
        order_correlation_key=attempt.oms_order_sha256,
        external_order_id=external_id,
        state=state,
        requested_quantity=row.requested_quantity,
        cumulative_filled_quantity=row.cumulative_filled_quantity,
        cumulative_fill_notional_krw=row.cumulative_fill_notional_krw,
    )
    return KISQueryCorrelation(
        reference=reference,
        snapshot=snapshot,
        reason_code=None,
        page_count=page_count,
        row_count=len(rows),
    )


def query_input_sha256(
    *, attempt: KISPaperSubmissionAttempt, page_count: int, row_count: int
) -> str:
    return canonical_sha256((attempt.attempt_sha256, page_count, row_count))
