"""Pure mappings between Phase 9 orders and the accepted KIS PAPER V1 fields."""

from __future__ import annotations

import re
from collections.abc import Mapping
from datetime import datetime, timedelta
from typing import cast
from zoneinfo import ZoneInfo

from pydantic import ValidationError

from core.brokers.kis_paper.contracts import (
    BUY_ORDER_TR_ID,
    BUY_PREFLIGHT_TR_ID,
    SELL_ORDER_TR_ID,
    BrokerOrderReference,
    KISCashOrderRequest,
    KISExecutionContext,
    KISPaperSubmissionAttempt,
    KISSubmissionDisposition,
    KISSubmissionResult,
    NormalizedKISOrderRow,
)
from core.market_data.canonical import canonical_sha256
from core.trading.contracts import OMSOrder, OrderSide

_PROVIDER_UINT_RE = re.compile(r"^[0-9]+$")
_PROVIDER_DATE_RE = re.compile(r"^[0-9]{8}$")
_ORDER_TIME_RE = re.compile(r"^[0-9]{6}$")
KST = ZoneInfo("Asia/Seoul")
UNKNOWN_MATCH_MAX_AGE = timedelta(minutes=5)


class KISProviderContractError(ValueError):
    """Provider-shaped data is malformed or contradicts the bounded contract."""


class KISPreflightBlockedError(RuntimeError):
    """KIS PAPER preflight did not prove exact no-margin cash or long inventory."""


def build_order_request(
    *,
    order: OMSOrder,
    limit_price_krw: int,
    context: KISExecutionContext,
) -> KISCashOrderRequest:
    """Build one immutable KRX LIMIT request; reference close is never read as price."""

    if not isinstance(order, OMSOrder):
        raise TypeError("order must be an exact Phase 9 OMSOrder")
    if type(limit_price_krw) is not int or limit_price_krw <= 0:
        raise ValueError("an explicit positive integer limit_price_krw is required")
    if not isinstance(context, KISExecutionContext):
        raise TypeError("context must be a KISExecutionContext")
    execution_notional = order.requested_quantity * limit_price_krw
    if execution_notional > order.reference_notional_krw:
        raise ValueError("execution notional exceeds the Phase 9 approved reference notional")
    return KISCashOrderRequest(
        paper_account_scope_id=context.paper_account_scope_id,
        trading_date_kst=context.trading_date_kst,
        oms_order_sha256=order.order_sha256,
        side=order.side,
        tr_id=BUY_ORDER_TR_ID if order.side == OrderSide.BUY else SELL_ORDER_TR_ID,
        pdno=order.short_code,
        ord_qty=str(order.requested_quantity),
        ord_unpr=str(limit_price_krw),
        excg_id_dvsn_cd=context.exchange,
        execution_notional_krw=execution_notional,
        reference_notional_krw=order.reference_notional_krw,
    )


def make_submission_attempt(
    *, request: KISCashOrderRequest, created_at: datetime
) -> KISPaperSubmissionAttempt:
    values = {
        "oms_order_sha256": request.oms_order_sha256,
        "paper_account_scope_id": request.paper_account_scope_id,
        "trading_date_kst": request.trading_date_kst,
        "side": request.side,
        "pdno": request.pdno,
        "requested_quantity": int(request.ord_qty),
        "limit_price_krw": int(request.ord_unpr),
        "execution_notional_krw": request.execution_notional_krw,
        "tr_id": request.tr_id,
        "ord_dvsn": request.ord_dvsn,
        "exchange": request.excg_id_dvsn_cd,
        "created_at": created_at,
    }
    return KISPaperSubmissionAttempt.model_validate(
        {**values, "attempt_sha256": canonical_sha256(values)}
    )


def _provider_text(value: object, field: str) -> str:
    if not isinstance(value, str) or not value.strip() or value != value.strip():
        raise KISProviderContractError(f"provider {field} is missing or malformed")
    return value


def _provider_uint(value: object, field: str, *, positive: bool = False) -> int:
    if not isinstance(value, str) or not _PROVIDER_UINT_RE.fullmatch(value):
        raise KISProviderContractError(f"provider {field} is not a decimal integer string")
    parsed = int(value)
    if positive and parsed <= 0:
        raise KISProviderContractError(f"provider {field} must be positive")
    return parsed


def _provider_cancel_indicator(value: object) -> str:
    if not isinstance(value, str) or value not in {"Y", "N", ""}:
        raise KISProviderContractError("provider cncl_yn is malformed")
    return value


def _successful_response(response: object, *, operation: str) -> Mapping[str, object]:
    if not isinstance(response, Mapping):
        raise KISProviderContractError(f"{operation} response must be an object")
    if response.get("rt_cd") != "0":
        raise KISPreflightBlockedError(f"{operation} provider response did not succeed")
    return response


def _single_output(
    response: Mapping[str, object], field: str, *, operation: str
) -> Mapping[str, object]:
    output = response.get(field)
    if isinstance(output, list):
        if len(output) != 1:
            raise KISPreflightBlockedError(f"{operation} requires exactly one result row")
        output = output[0]
    if not isinstance(output, Mapping):
        raise KISPreflightBlockedError(f"{operation} result is missing or malformed")
    return cast(Mapping[str, object], output)


def check_buy_preflight(response: object, *, request: KISCashOrderRequest) -> int:
    """Require nrcvb_buy_amt as the sole no-margin cash authority."""

    try:
        body = _successful_response(response, operation=BUY_PREFLIGHT_TR_ID)
        output = _single_output(body, "output", operation=BUY_PREFLIGHT_TR_ID)
        available_cash = _provider_uint(output.get("nrcvb_buy_amt"), "nrcvb_buy_amt")
    except KISProviderContractError as exc:
        raise KISPreflightBlockedError("BUY preflight result is malformed") from exc
    if request.execution_notional_krw > request.reference_notional_krw:
        raise KISPreflightBlockedError("BUY execution notional exceeds Phase 9 risk authority")
    if request.execution_notional_krw > available_cash:
        raise KISPreflightBlockedError("BUY exceeds exact no-margin cash authority")
    return available_cash


def check_sell_preflight(response: object, *, request: KISCashOrderRequest) -> tuple[int, int]:
    """Require one matching balance row and both orderable and held quantities."""

    body = _successful_response(response, operation="VTTC8434R")
    rows = body.get("output1")
    if not isinstance(rows, list):
        raise KISPreflightBlockedError("SELL balance output1 is missing or malformed")
    matching: list[Mapping[str, object]] = []
    for item in rows:
        if not isinstance(item, Mapping):
            raise KISPreflightBlockedError("SELL balance contains a malformed row")
        pdno = item.get("pdno")
        if not isinstance(pdno, str) or not pdno.strip():
            raise KISPreflightBlockedError("SELL balance row has a missing security code")
        if pdno == request.pdno:
            matching.append(cast(Mapping[str, object], item))
    if len(matching) != 1:
        raise KISPreflightBlockedError("SELL requires exactly one matching balance row")
    try:
        orderable = _provider_uint(matching[0].get("ord_psbl_qty"), "ord_psbl_qty")
        held = _provider_uint(matching[0].get("hldg_qty"), "hldg_qty")
    except KISProviderContractError as exc:
        raise KISPreflightBlockedError("SELL balance quantities are malformed") from exc
    quantity = int(request.ord_qty)
    if orderable > held:
        raise KISPreflightBlockedError("SELL orderable quantity exceeds held quantity")
    if quantity > orderable or quantity > held:
        raise KISPreflightBlockedError("SELL exceeds long-only held or orderable quantity")
    return orderable, held


def normalize_submission_response(
    response: object,
    *,
    request: KISCashOrderRequest,
    attempt: KISPaperSubmissionAttempt,
    created_at: datetime,
) -> KISSubmissionResult:
    """Normalize only explicit provider acknowledgement, clear rejection, or UNKNOWN."""

    def unknown(reason: str) -> KISSubmissionResult:
        return KISSubmissionResult(
            disposition=KISSubmissionDisposition.UNKNOWN,
            oms_order_sha256=request.oms_order_sha256,
            attempt_sha256=attempt.attempt_sha256,
            reason_code=reason,
        )

    if not isinstance(response, Mapping):
        return unknown("MALFORMED_PROVIDER_RESPONSE")
    rt_cd = response.get("rt_cd")
    if not isinstance(rt_cd, str) or not rt_cd.strip():
        return unknown("MALFORMED_PROVIDER_RESPONSE")
    if rt_cd != "0":
        if not re.fullmatch(r"[1-9][0-9]*", rt_cd):
            return unknown("AMBIGUOUS_PROVIDER_FAILURE")
        msg_cd = response.get("msg_cd")
        msg1 = response.get("msg1")
        if (
            isinstance(msg_cd, str)
            and bool(msg_cd.strip())
            and isinstance(msg1, str)
            and bool(msg1.strip())
        ):
            return KISSubmissionResult(
                disposition=KISSubmissionDisposition.REJECTED,
                oms_order_sha256=request.oms_order_sha256,
                attempt_sha256=attempt.attempt_sha256,
                reason_code="PROVIDER_REJECTED",
            )
        return unknown("AMBIGUOUS_PROVIDER_FAILURE")

    output = response.get("output")
    if not isinstance(output, Mapping):
        return unknown("SUCCESS_RESPONSE_MISSING_ORDER_IDENTIFIERS")
    try:
        organization_number = _provider_text(output.get("KRX_FWDG_ORD_ORGNO"), "KRX_FWDG_ORD_ORGNO")
        order_number = _provider_text(output.get("ODNO"), "ODNO")
        order_time = _provider_text(output.get("ORD_TMD"), "ORD_TMD")
        if not _ORDER_TIME_RE.fullmatch(order_time):
            raise KISProviderContractError("provider ORD_TMD is malformed")
    except KISProviderContractError:
        return unknown("SUCCESS_RESPONSE_MISSING_ORDER_IDENTIFIERS")
    reference_values = {
        "attempt_sha256": attempt.attempt_sha256,
        "oms_order_sha256": request.oms_order_sha256,
        "paper_account_scope_id": request.paper_account_scope_id,
        "trading_date_kst": request.trading_date_kst,
        "krx_fwdg_ord_orgno": organization_number,
        "odno": order_number,
        "ord_tmd": order_time,
        "pdno": request.pdno,
        "side": request.side,
        "exchange": request.excg_id_dvsn_cd,
        "requested_quantity": int(request.ord_qty),
        "limit_price_krw": int(request.ord_unpr),
        "created_at": created_at,
    }
    reference_identity = {
        key: value for key, value in reference_values.items() if key != "created_at"
    }
    reference = BrokerOrderReference.model_validate(
        {
            **reference_values,
            "broker_order_reference_sha256": canonical_sha256(reference_identity),
        }
    )
    return KISSubmissionResult(
        disposition=KISSubmissionDisposition.ACCEPTED,
        oms_order_sha256=request.oms_order_sha256,
        attempt_sha256=attempt.attempt_sha256,
        broker_order_reference=reference,
    )


def normalize_order_query_row(row: object) -> NormalizedKISOrderRow:
    """Strictly map exact KIS output1 fields; output2 aggregate rows are never accepted."""

    if not isinstance(row, Mapping):
        raise KISProviderContractError("output1 order row must be an object")
    try:
        ord_dt = _provider_text(row.get("ord_dt"), "ord_dt")
        if not _PROVIDER_DATE_RE.fullmatch(ord_dt):
            raise KISProviderContractError("provider ord_dt is malformed")
        ord_tmd = _provider_text(row.get("ord_tmd"), "ord_tmd")
        if not _ORDER_TIME_RE.fullmatch(ord_tmd):
            raise KISProviderContractError("provider ord_tmd is malformed")
        branch = _provider_text(row.get("ord_gno_brno"), "ord_gno_brno")
        order_number = _provider_text(row.get("odno"), "odno")
        pdno = _provider_text(row.get("pdno"), "pdno")
        side_code = _provider_text(row.get("sll_buy_dvsn_cd"), "sll_buy_dvsn_cd")
        if side_code not in {"01", "02"}:
            raise KISProviderContractError("provider side code is outside the KRX cash scope")
        exchange = _provider_text(row.get("excg_id_dvsn_cd"), "excg_id_dvsn_cd")
        if exchange != "KRX":
            raise KISProviderContractError("provider order row is not KRX")
        original = row.get("orgn_odno")
        if original is not None and not isinstance(original, str):
            raise KISProviderContractError("provider orgn_odno is malformed")
        if original == "":
            original = None
        values = {
            "trading_date_kst": datetime.strptime(ord_dt, "%Y%m%d").date(),
            "krx_fwdg_ord_orgno": branch,
            "odno": order_number,
            "original_order_number": original,
            "ord_tmd": ord_tmd,
            "pdno": pdno,
            "side": OrderSide.BUY if side_code == "02" else OrderSide.SELL,
            "exchange": "KRX",
            "requested_quantity": _provider_uint(row.get("ord_qty"), "ord_qty", positive=True),
            "limit_price_krw": _provider_uint(row.get("ord_unpr"), "ord_unpr", positive=True),
            "cumulative_filled_quantity": _provider_uint(row.get("tot_ccld_qty"), "tot_ccld_qty"),
            "cumulative_fill_notional_krw": _provider_uint(row.get("tot_ccld_amt"), "tot_ccld_amt"),
            "remaining_quantity": _provider_uint(row.get("rmn_qty"), "rmn_qty"),
            "rejected_quantity": _provider_uint(row.get("rjct_qty"), "rjct_qty"),
            "cancel_confirmed_quantity": _provider_uint(row.get("cncl_cfrm_qty"), "cncl_cfrm_qty"),
            "cancel_indicator": _provider_cancel_indicator(row.get("cncl_yn")),
            "average_price_krw": _provider_uint(row.get("avg_prvs"), "avg_prvs"),
        }
        return NormalizedKISOrderRow.model_validate(values)
    except (KISProviderContractError, ValidationError, ValueError) as exc:
        raise KISProviderContractError(
            "provider output1 order row is malformed or contradictory"
        ) from exc


def reference_from_query_row(
    *,
    attempt: KISPaperSubmissionAttempt,
    row: NormalizedKISOrderRow,
    created_at: datetime,
) -> BrokerOrderReference:
    values = {
        "attempt_sha256": attempt.attempt_sha256,
        "oms_order_sha256": attempt.oms_order_sha256,
        "paper_account_scope_id": attempt.paper_account_scope_id,
        "trading_date_kst": row.trading_date_kst,
        "krx_fwdg_ord_orgno": row.krx_fwdg_ord_orgno,
        "odno": row.odno,
        "ord_tmd": row.ord_tmd,
        "pdno": row.pdno,
        "side": row.side,
        "exchange": row.exchange,
        "requested_quantity": row.requested_quantity,
        "limit_price_krw": row.limit_price_krw,
        "created_at": created_at,
    }
    reference_identity = {key: value for key, value in values.items() if key != "created_at"}
    return BrokerOrderReference.model_validate(
        {
            **values,
            "broker_order_reference_sha256": canonical_sha256(reference_identity),
        }
    )


def attempt_matches_row(attempt: KISPaperSubmissionAttempt, row: NormalizedKISOrderRow) -> bool:
    """Match the request fingerprint only within the persisted attempt's KST time window."""

    if not (
        row.trading_date_kst == attempt.trading_date_kst
        and row.pdno == attempt.pdno
        and row.side == attempt.side
        and row.requested_quantity == attempt.requested_quantity
        and row.limit_price_krw == attempt.limit_price_krw
        and row.exchange == attempt.exchange
    ):
        return False
    attempt_time = attempt.created_at.astimezone(KST)
    if attempt_time.date() != attempt.trading_date_kst:
        return False
    row_time = datetime.strptime(
        f"{row.trading_date_kst:%Y%m%d}{row.ord_tmd}", "%Y%m%d%H%M%S"
    ).replace(tzinfo=KST)
    age = row_time - attempt_time
    return timedelta(0) < age <= UNKNOWN_MATCH_MAX_AGE


def reference_matches_row(reference: BrokerOrderReference, row: NormalizedKISOrderRow) -> bool:
    return (
        row.trading_date_kst == reference.trading_date_kst
        and row.krx_fwdg_ord_orgno == reference.krx_fwdg_ord_orgno
        and row.odno == reference.odno
        and row.pdno == reference.pdno
        and row.side == reference.side
        and row.requested_quantity == reference.requested_quantity
        and row.limit_price_krw == reference.limit_price_krw
        and row.ord_tmd == reference.ord_tmd
        and row.exchange == reference.exchange
    )
