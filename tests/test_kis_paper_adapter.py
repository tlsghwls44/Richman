from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from types import SimpleNamespace

import pytest
from pydantic import SecretStr, ValidationError
from sqlalchemy import ForeignKeyConstraint, UniqueConstraint

from core.brokers.kis_paper.auth import KISTokenCache, KISTokenContract
from core.brokers.kis_paper.contracts import (
    BrokerOrderReference,
    KISExecutionContext,
    KISPaperSubmissionAttempt,
    KISSubmissionDisposition,
)
from core.brokers.kis_paper.mapping import (
    KISPreflightBlockedError,
    KISProviderContractError,
    attempt_matches_row,
    build_order_request,
    check_buy_preflight,
    check_sell_preflight,
    make_submission_attempt,
    normalize_order_query_row,
    normalize_submission_response,
    reference_from_query_row,
)
from core.brokers.kis_paper.persistence import (
    kis_paper_broker_order_references,
    kis_paper_submission_attempts,
)
from core.brokers.kis_paper.reconciliation import (
    correlate_order_query,
    query_date_is_within_provider_window,
    read_all_order_query_rows,
)
from core.brokers.kis_paper.transport import (
    FakeKISPaperTransport,
    KISOrderQueryPage,
)
from core.config import Settings
from core.market_data.canonical import canonical_sha256
from core.market_data.krx_normalization import KrxMarket
from core.trading.contracts import OrderSide, TradingCoreDefinition
from core.trading.risk import build_batch

NOW = datetime(2026, 9, 27, 1, 0, tzinfo=UTC)
TRADE_DATE = date(2026, 9, 28)
ATTEMPT_CREATED_AT = datetime(2026, 9, 28, 0, 0, tzinfo=UTC)
SCOPE = "00000000-0000-4000-8000-000000000001"


def _order(side: OrderSide = OrderSide.BUY, quantity: int = 3, close: int = 100):
    current = 0 if side == OrderSide.BUY else quantity
    target = quantity if side == OrderSide.BUY else 0
    delta = target - current
    change = SimpleNamespace(
        market=KrxMarket.KOSPI,
        short_code="000001",
        current_quantity=current,
        target_quantity=target,
        quantity_delta=delta,
        delta_sha256=canonical_sha256(("test-delta", side.value, quantity)),
        reference_price=SimpleNamespace(close_krw=close),
        absolute_delta_notional_krw=abs(delta) * close,
    )
    snapshot = SimpleNamespace(
        portfolio_snapshot_sha256="a" * 64,
        result_grade="BOUNDED_RESEARCH_PORTFOLIO",
        rebalance_deltas=(change,),
    )
    definition = TradingCoreDefinition(
        trading_core_id="test-core",
        trading_core_version="v1",
        max_intent_count=2,
        max_order_quantity=10,
        max_order_reference_notional_krw=100_000,
        max_batch_reference_notional_krw=100_000,
        allowed_markets=(KrxMarket.KOSPI,),
    )
    return build_batch(snapshot=snapshot, definition=definition).oms_orders[0]


def _context() -> KISExecutionContext:
    return KISExecutionContext(paper_account_scope_id=SCOPE, trading_date_kst=TRADE_DATE)


def _request_attempt(
    side: OrderSide = OrderSide.BUY, *, limit_price: int = 100
) -> tuple[object, KISPaperSubmissionAttempt]:
    request = build_order_request(
        order=_order(side), limit_price_krw=limit_price, context=_context()
    )
    attempt = make_submission_attempt(request=request, created_at=ATTEMPT_CREATED_AT)
    return request, attempt


def _provider_row(
    *,
    filled: int = 0,
    fill_notional: int = 0,
    remaining: int | None = None,
    rejected: int = 0,
    cancelled: int = 0,
    cancel_indicator: str = "N",
    side: OrderSide = OrderSide.BUY,
    pdno: str = "000001",
    order_number: str = "987654321",
    branch: str = "00123",
    order_time: str = "090001",
    price: str = "100",
    quantity: str = "3",
) -> dict[str, str]:
    qty = int(quantity)
    rem = qty - filled - rejected - cancelled if remaining is None else remaining
    return {
        "ord_dt": TRADE_DATE.strftime("%Y%m%d"),
        "ord_gno_brno": branch,
        "odno": order_number,
        "orgn_odno": "",
        "ord_tmd": order_time,
        "pdno": pdno,
        "sll_buy_dvsn_cd": "02" if side == OrderSide.BUY else "01",
        "excg_id_dvsn_cd": "KRX",
        "ord_qty": quantity,
        "ord_unpr": price,
        "tot_ccld_qty": str(filled),
        "tot_ccld_amt": str(fill_notional),
        "rmn_qty": str(rem),
        "rjct_qty": str(rejected),
        "cncl_cfrm_qty": str(cancelled),
        "cncl_yn": cancel_indicator,
        "avg_prvs": "100" if filled else "0",
    }


def _accepted_reference(
    *, side: OrderSide = OrderSide.BUY
) -> tuple[object, KISPaperSubmissionAttempt, BrokerOrderReference]:
    request, attempt = _request_attempt(side)
    result = normalize_submission_response(
        {
            "rt_cd": "0",
            "output": {
                "KRX_FWDG_ORD_ORGNO": "00123",
                "ODNO": "987654321",
                "ORD_TMD": "090001",
            },
        },
        request=request,
        attempt=attempt,
        created_at=ATTEMPT_CREATED_AT,
    )
    assert result.broker_order_reference is not None
    return request, attempt, result.broker_order_reference


def test_settings_need_no_credentials_and_token_repr_is_secret_safe() -> None:
    settings = Settings()
    assert settings.kis_paper_app_key is None
    assert settings.kis_paper_app_secret is None
    assert settings.kis_paper_account_number is None
    assert settings.kis_paper_account_product_code is None
    assert settings.kis_paper_transport_enabled is False
    token = KISTokenContract(
        access_token=SecretStr("SYNTHETIC_SECRET_SHOULD_NOT_APPEAR"),
        token_type="Bearer",
        expires_in=3600,
        access_token_token_expired="2026-09-27 12:00:00",
    )
    assert "SYNTHETIC_SECRET_SHOULD_NOT_APPEAR" not in repr(token)
    assert "SYNTHETIC_SECRET_SHOULD_NOT_APPEAR" not in str(token)
    assert "access_token" not in kis_paper_submission_attempts.c
    assert "cano" not in {column.name.casefold() for column in kis_paper_submission_attempts.c}
    assert "appkey" not in {
        column.name.casefold() for column in kis_paper_broker_order_references.c
    }
    with pytest.raises(ValidationError):
        KISExecutionContext(paper_account_scope_id="1234567890", trading_date_kst=TRADE_DATE)


def test_token_cache_uses_earliest_expiry_and_bounds_lifetime() -> None:
    cache = KISTokenCache()
    calls = 0

    def acquire() -> KISTokenContract:
        nonlocal calls
        calls += 1
        return KISTokenContract(
            access_token=SecretStr("SYNTHETIC-CACHE-TOKEN"),
            token_type="Bearer",
            expires_in=120,
            access_token_token_expired="2026-09-28 12:00:00",
        )

    token = cache.get_or_acquire(acquire, now=NOW)
    assert token.get_secret_value() == "SYNTHETIC-CACHE-TOKEN"
    assert cache._entry is not None
    assert cache._entry.expires_at <= NOW + timedelta(seconds=90)
    assert cache.get_or_acquire(acquire, now=NOW + timedelta(seconds=80)) == token
    cache.get_or_acquire(acquire, now=NOW + timedelta(seconds=91))
    assert calls == 2

    capped = KISTokenCache(safety_margin=timedelta(0))
    capped.get_or_acquire(
        lambda: KISTokenContract(
            access_token=SecretStr("SYNTHETIC-LONG-TOKEN"),
            token_type="Bearer",
            expires_in=90_000,
            access_token_token_expired="2026-10-05 12:00:00",
        ),
        now=NOW,
    )
    assert capped._entry is not None
    assert capped._entry.expires_at == NOW + timedelta(hours=24)


def test_buy_and_sell_request_contracts_are_explicit_krx_limit_only() -> None:
    buy = build_order_request(order=_order(), limit_price_krw=99, context=_context())
    sell = build_order_request(order=_order(OrderSide.SELL), limit_price_krw=99, context=_context())
    assert (buy.tr_id, sell.tr_id) == ("VTTC0012U", "VTTC0011U")
    assert buy.ord_dvsn == sell.ord_dvsn == "00"
    assert buy.excg_id_dvsn_cd == sell.excg_id_dvsn_cd == "KRX"
    assert buy.pdno == sell.pdno == "000001"
    assert buy.ord_qty == sell.ord_qty == "3"
    assert buy.ord_unpr == sell.ord_unpr == "99"
    assert buy.provider_body == {
        "PDNO": "000001",
        "ORD_DVSN": "00",
        "ORD_QTY": "3",
        "ORD_UNPR": "99",
        "EXCG_ID_DVSN_CD": "KRX",
    }
    assert "reference_close_krw" not in buy.provider_body
    assert "CANO" not in buy.provider_body
    with pytest.raises(ValueError, match="explicit positive"):
        build_order_request(order=_order(), limit_price_krw=0, context=_context())
    with pytest.raises(ValueError, match="explicit positive"):
        build_order_request(order=_order(), limit_price_krw=True, context=_context())  # type: ignore[arg-type]
    with pytest.raises(ValueError, match="exceeds"):
        build_order_request(order=_order(), limit_price_krw=101, context=_context())
    with pytest.raises(TypeError):
        build_order_request(order=_order(), context=_context())  # type: ignore[call-arg]


def test_buy_preflight_uses_only_nrcvb_buy_amt_and_fails_closed() -> None:
    request = build_order_request(order=_order(), limit_price_krw=100, context=_context())
    assert (
        check_buy_preflight({"rt_cd": "0", "output": {"nrcvb_buy_amt": "300"}}, request=request)
        == 300
    )
    with pytest.raises(KISPreflightBlockedError, match="cash authority"):
        check_buy_preflight({"rt_cd": "0", "output": {"nrcvb_buy_amt": "299"}}, request=request)
    for response in (
        {"rt_cd": "0", "output": {}},
        {"rt_cd": "0", "output": {"nrcvb_buy_amt": "-1"}},
        {"rt_cd": "0", "output": {"nrcvb_buy_amt": "300.0"}},
        {"rt_cd": "0", "output": [{"nrcvb_buy_amt": "300"}, {"nrcvb_buy_amt": "400"}]},
        {"rt_cd": "1", "output": {"nrcvb_buy_amt": "300"}},
    ):
        with pytest.raises(KISPreflightBlockedError):
            check_buy_preflight(response, request=request)


def test_sell_preflight_requires_one_exact_long_inventory_row() -> None:
    request = build_order_request(
        order=_order(OrderSide.SELL), limit_price_krw=100, context=_context()
    )
    valid = {
        "rt_cd": "0",
        "output1": [{"pdno": "000001", "ord_psbl_qty": "3", "hldg_qty": "3"}],
    }
    assert check_sell_preflight(valid, request=request) == (3, 3)
    for response in (
        {"rt_cd": "0", "output1": []},
        {
            "rt_cd": "0",
            "output1": [
                {"pdno": "000001", "ord_psbl_qty": "3", "hldg_qty": "3"},
                {"pdno": "000001", "ord_psbl_qty": "3", "hldg_qty": "3"},
            ],
        },
        {"rt_cd": "0", "output1": [{"pdno": "000001", "ord_psbl_qty": "2", "hldg_qty": "3"}]},
        {"rt_cd": "0", "output1": [{"pdno": "000001", "ord_psbl_qty": "4", "hldg_qty": "3"}]},
        {"rt_cd": "0", "output1": [{"pdno": "000001", "ord_psbl_qty": "3", "hldg_qty": "2"}]},
        {"rt_cd": "0", "output1": [{"pdno": "000001", "ord_psbl_qty": "x", "hldg_qty": "3"}]},
        {"rt_cd": "0", "output1": [{"pdno": "000002", "ord_psbl_qty": "3", "hldg_qty": "3"}]},
    ):
        with pytest.raises(KISPreflightBlockedError):
            check_sell_preflight(response, request=request)


@pytest.mark.parametrize(
    ("response", "expected"),
    [
        (
            {
                "rt_cd": "0",
                "output": {
                    "KRX_FWDG_ORD_ORGNO": "00123",
                    "ODNO": "987654321",
                    "ORD_TMD": "090001",
                },
            },
            KISSubmissionDisposition.ACCEPTED,
        ),
        (
            {"rt_cd": "1", "msg_cd": "APBK0013", "msg1": "synthetic rejection"},
            KISSubmissionDisposition.REJECTED,
        ),
        ({"rt_cd": "0", "output": {}}, KISSubmissionDisposition.UNKNOWN),
        (
            {"rt_cd": "0", "output": {"ODNO": "987654321", "ORD_TMD": "090001"}},
            KISSubmissionDisposition.UNKNOWN,
        ),
        (None, KISSubmissionDisposition.UNKNOWN),
    ],
)
def test_submission_response_maps_accept_reject_and_unknown(response, expected) -> None:
    request, attempt = _request_attempt()
    result = normalize_submission_response(
        response, request=request, attempt=attempt, created_at=NOW
    )
    assert result.disposition == expected
    if expected == KISSubmissionDisposition.ACCEPTED:
        reference = result.broker_order_reference
        assert reference is not None
        assert reference.paper_account_scope_id == SCOPE
        assert reference.odno == "987654321"
        assert reference.side == OrderSide.BUY
        assert reference.requested_quantity == 3
        assert reference.limit_price_krw == 100
        assert "CANO" not in repr(reference)
    else:
        assert result.broker_order_reference is None


def test_sell_acknowledgement_uses_sell_tr_id_and_preserves_exact_reference() -> None:
    request, attempt = _request_attempt(OrderSide.SELL)
    assert request.tr_id == "VTTC0011U"
    result = normalize_submission_response(
        {
            "rt_cd": "0",
            "output": {
                "KRX_FWDG_ORD_ORGNO": "00124",
                "ODNO": "987654322",
                "ORD_TMD": "090002",
            },
        },
        request=request,
        attempt=attempt,
        created_at=NOW,
    )
    assert result.disposition == KISSubmissionDisposition.ACCEPTED
    assert result.broker_order_reference is not None
    assert result.broker_order_reference.side == OrderSide.SELL
    assert result.broker_order_reference.limit_price_krw == 100


def test_query_row_maps_ack_partial_full_and_terminal_reject() -> None:
    _, attempt, reference = _accepted_reference()
    cases = (
        (_provider_row(), "ACKNOWLEDGED", 0),
        (_provider_row(filled=1, fill_notional=100), "PARTIALLY_FILLED", 1),
        (_provider_row(filled=3, fill_notional=300), "FILLED", 3),
        (_provider_row(filled=0, rejected=3, remaining=0), "REJECTED", 0),
    )
    for raw, expected_state, quantity in cases:
        row = normalize_order_query_row(raw)
        correlation = correlate_order_query(
            rows=(row,),
            attempt=attempt,
            existing_reference=reference,
            created_at=NOW,
            page_count=1,
        )
        assert correlation.snapshot is not None
        assert correlation.snapshot.state.value == expected_state
        assert correlation.snapshot.cumulative_filled_quantity == quantity
        assert correlation.snapshot.external_order_id == reference.broker_order_reference_sha256


def test_official_blank_cancel_indicator_is_accepted_for_rejected_order() -> None:
    _, attempt, reference = _accepted_reference()
    row = normalize_order_query_row(_provider_row(rejected=3, remaining=0, cancel_indicator=""))
    assert row.cancel_indicator == ""
    result = correlate_order_query(
        rows=(row,),
        attempt=attempt,
        existing_reference=reference,
        created_at=ATTEMPT_CREATED_AT,
        page_count=1,
    )
    assert result.snapshot is not None
    assert result.snapshot.state.value == "REJECTED"


def test_query_strict_integer_and_quantity_coherence_rejects_malformed_rows() -> None:
    for patch in (
        {"ord_qty": "3.0"},
        {"ord_qty": "-3"},
        {"tot_ccld_qty": "4", "rmn_qty": "0"},
        {"tot_ccld_qty": "-1"},
        {"avg_prvs": "100.5", "tot_ccld_qty": "1", "tot_ccld_amt": "100", "rmn_qty": "2"},
        {"excg_id_dvsn_cd": "NXT"},
        {"sll_buy_dvsn_cd": "03"},
        {"cncl_yn": "?"},
    ):
        with pytest.raises(KISProviderContractError):
            normalize_order_query_row({**_provider_row(), **patch})


def test_unknown_query_requires_one_exact_candidate_across_all_pages() -> None:
    _, attempt = _request_attempt()
    exact = normalize_order_query_row(_provider_row())
    unrelated = normalize_order_query_row(
        _provider_row(pdno="000002", order_number="987654322", branch="00124")
    )
    zero = correlate_order_query(
        rows=(unrelated,), attempt=attempt, existing_reference=None, created_at=NOW, page_count=1
    )
    assert zero.snapshot is None
    assert zero.reason_code == "UNKNOWN_ZERO_EXACT_MATCH"
    duplicate = correlate_order_query(
        rows=(exact, exact),
        attempt=attempt,
        existing_reference=None,
        created_at=NOW,
        page_count=2,
    )
    assert duplicate.snapshot is None
    assert duplicate.reason_code == "UNKNOWN_AMBIGUOUS_EXACT_MATCH"
    preexisting = normalize_order_query_row(
        _provider_row(order_number="987654320", order_time="085959")
    )
    assert not attempt_matches_row(attempt, preexisting)
    exact_match = correlate_order_query(
        rows=(unrelated, preexisting, exact),
        attempt=attempt,
        existing_reference=None,
        created_at=NOW,
        page_count=3,
    )
    assert exact_match.snapshot is not None
    assert exact_match.reference is not None
    assert exact_match.snapshot.state.value == "ACKNOWLEDGED"


def test_unknown_query_does_not_resolve_preexisting_same_tuple() -> None:
    _, attempt = _request_attempt()
    preexisting = normalize_order_query_row(
        _provider_row(order_number="987654320", order_time="085959")
    )
    result = correlate_order_query(
        rows=(preexisting,),
        attempt=attempt,
        existing_reference=None,
        created_at=NOW,
        page_count=1,
    )
    assert result.snapshot is None
    assert result.reason_code == "UNKNOWN_ZERO_EXACT_MATCH"


def test_known_reference_does_not_match_on_odno_alone() -> None:
    _, attempt, reference = _accepted_reference()
    wrong_branch = normalize_order_query_row(_provider_row(branch="00999"))
    mismatch = correlate_order_query(
        rows=(wrong_branch,),
        attempt=attempt,
        existing_reference=reference,
        created_at=NOW,
        page_count=1,
    )
    assert mismatch.snapshot is None
    assert mismatch.reason_code == "UNKNOWN_ZERO_EXACT_MATCH"


def test_fake_query_follows_continuation_after_first_fifteen_rows() -> None:
    raw_rows = tuple(_provider_row(order_number=str(index + 1)) for index in range(15))
    final = _provider_row()
    transport = FakeKISPaperTransport(
        query_pages=(KISOrderQueryPage(output1=raw_rows), KISOrderQueryPage(output1=(final,)))
    )
    rows, page_count = read_all_order_query_rows(
        transport=transport,
        access_token=SecretStr("FAKE-QUERY-TOKEN"),
        context=_context(),
    )
    assert page_count == 2
    assert len(rows) == 16
    assert transport.query_calls == 2
    assert rows[-1].odno == "987654321"


def test_query_order_date_is_limited_to_the_recent_three_month_window() -> None:
    assert query_date_is_within_provider_window(order_date=date(2026, 6, 27), now=NOW)
    assert not query_date_is_within_provider_window(order_date=date(2026, 6, 26), now=NOW)
    assert not query_date_is_within_provider_window(order_date=date(2026, 9, 28), now=NOW)


def test_fake_transport_models_token_preflight_timeout_and_malformed_response() -> None:
    transport = FakeKISPaperTransport(
        submission_response={"rt_cd": "0", "output": {}},
        submission_error=None,
        buy_preflight_response={"rt_cd": "0", "output": {"nrcvb_buy_amt": "300"}},
    )
    request, attempt = _request_attempt()
    token = transport.acquire_token()
    assert token.token_type == "Bearer"
    assert check_buy_preflight(
        transport.buy_preflight(request, token.access_token), request=request
    )
    result = normalize_submission_response(
        transport.submit_order(request, token.access_token),
        request=request,
        attempt=attempt,
        created_at=NOW,
    )
    assert result.disposition == KISSubmissionDisposition.UNKNOWN
    timeout = FakeKISPaperTransport(submission_error=TimeoutError("synthetic timeout"))
    with pytest.raises(TimeoutError):
        timeout.submit_order(request, token.access_token)
    assert timeout.submit_calls == 1


def test_reference_and_attempt_canonical_identities_are_stable() -> None:
    _, attempt, reference = _accepted_reference()
    row = normalize_order_query_row(_provider_row())
    rebuilt = reference_from_query_row(attempt=attempt, row=row, created_at=ATTEMPT_CREATED_AT)
    assert rebuilt == reference
    assert attempt_matches_row(attempt, row)
    assert attempt.canonical_attempt
    assert reference.canonical_reference
    assert "access_token" not in KISPaperSubmissionAttempt.model_fields
    again = normalize_submission_response(
        {
            "rt_cd": "0",
            "output": {
                "KRX_FWDG_ORD_ORGNO": "00123",
                "ODNO": "987654321",
                "ORD_TMD": "090001",
            },
        },
        request=_request_attempt()[0],
        attempt=attempt,
        created_at=NOW + timedelta(minutes=5),
    )
    assert again.broker_order_reference is not None
    assert (
        again.broker_order_reference.broker_order_reference_sha256
        == reference.broker_order_reference_sha256
    )


def test_attempt_and_reference_metadata_bind_exact_nonsecret_identities() -> None:
    attempt_uniques = {
        tuple(constraint.columns.keys())
        for constraint in kis_paper_submission_attempts.constraints
        if isinstance(constraint, UniqueConstraint)
    }
    assert attempt_uniques == {
        ("oms_order_sha256",),
        ("attempt_sha256", "oms_order_sha256"),
    }
    attempt_foreign_key = next(
        constraint
        for constraint in kis_paper_submission_attempts.constraints
        if isinstance(constraint, ForeignKeyConstraint)
    )
    assert tuple(attempt_foreign_key.column_keys) == ("oms_order_sha256",)
    assert tuple(element.target_fullname for element in attempt_foreign_key.elements) == (
        "market_data.oms_orders.order_sha256",
    )
    reference_foreign_keys = {
        (
            tuple(constraint.column_keys),
            tuple(element.target_fullname for element in constraint.elements),
        )
        for constraint in kis_paper_broker_order_references.constraints
        if isinstance(constraint, ForeignKeyConstraint)
    }
    assert reference_foreign_keys == {
        (
            ("attempt_sha256", "oms_order_sha256"),
            (
                "market_data.kis_paper_submission_attempts.attempt_sha256",
                "market_data.kis_paper_submission_attempts.oms_order_sha256",
            ),
        ),
        (
            ("oms_order_sha256",),
            ("market_data.oms_orders.order_sha256",),
        ),
    }


def test_token_contract_hides_validation_inputs() -> None:
    with pytest.raises(ValidationError) as error:
        KISTokenContract(
            access_token=SecretStr("SYNTHETIC_TOKEN"),
            token_type="Basic",
            expires_in=100,
            access_token_token_expired="2026-09-27 12:00:00",
        )
    assert "SYNTHETIC_TOKEN" not in str(error.value)
