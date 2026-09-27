from __future__ import annotations

import inspect
import json
import logging
import socket
import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import httpx
import pytest
from pydantic import SecretStr, ValidationError
from sqlalchemy import create_engine

from core.brokers.kis_paper.adapter import KISPaperExecutionService
from core.brokers.kis_paper.contracts import KISCashOrderRequest
from core.brokers.kis_paper.real_read_transport import (
    BALANCE_PATH,
    BUY_AVAILABILITY_PATH,
    DAILY_ORDER_HISTORY_PATH,
    PAPER_REST_BASE_URL,
    TOKEN_ENDPOINT,
    KISPaperOutcome,
    KISPaperRateLimitProfile,
    KISPaperTransportError,
    RealKISPaperReadOnlyTransport,
)
from core.brokers.kis_paper.transport import (
    FakeKISPaperTransport,
    KISPaperReadTransport,
    KISPaperSubmissionTransport,
)
from core.config import AppEnvironment, Settings, TradingMode
from core.market_data.artifact_store import TemporaryLocalArtifactStore
from core.trading.contracts import OrderSide

SYNTHETIC_APP_KEY = "SYNTHETIC_PAPER_APP_KEY_001"
SYNTHETIC_APP_SECRET = "SYNTHETIC_PAPER_APP_SECRET_001"
SYNTHETIC_CANO = "98765432"
SYNTHETIC_PRODUCT_CODE = "98"
SYNTHETIC_TOKEN_1 = "SYNTHETIC_ACCESS_TOKEN_001"
SYNTHETIC_TOKEN_2 = "SYNTHETIC_ACCESS_TOKEN_002"
SYNTHETIC_SCOPE = "00000000-0000-4000-8000-000000000042"
SYNTHETIC_MSG = "SYNTHETIC_PROVIDER_MESSAGE_MUST_NOT_LEAK"
BASE_TIME = datetime(2026, 9, 27, 1, 0, tzinfo=UTC)


class ManualClock:
    def __init__(self, current: datetime = BASE_TIME) -> None:
        self.current = current
        self.sleeps: list[float] = []

    def now(self) -> datetime:
        return self.current

    def sleep(self, seconds: float) -> None:
        self.sleeps.append(seconds)
        self.current += timedelta(seconds=seconds)


def _settings(**overrides: object) -> Settings:
    values: dict[str, object] = {
        "app_env": AppEnvironment.PAPER,
        "git_sha": "a" * 40,
        "kis_paper_app_key": SYNTHETIC_APP_KEY,
        "kis_paper_app_secret": SYNTHETIC_APP_SECRET,
        "kis_paper_account_number": SYNTHETIC_CANO,
        "kis_paper_account_product_code": SYNTHETIC_PRODUCT_CODE,
        "kis_paper_transport_enabled": True,
    }
    values.update(overrides)
    return Settings(**values)


def _profile(
    *,
    rest: timedelta = timedelta(0),
    token: timedelta = timedelta(0),
    read_retry: timedelta = timedelta(0),
    rate_retry: timedelta | None = None,
    max_retry_after: timedelta = timedelta(seconds=10),
) -> KISPaperRateLimitProfile:
    return KISPaperRateLimitProfile(
        rest_min_interval=rest,
        token_min_interval=token,
        read_retry_delay=read_retry,
        rate_limit_retry_delay=rate_retry,
        max_retry_after=max_retry_after,
    )


def _token_payload(
    token: str = SYNTHETIC_TOKEN_1,
    *,
    expiry: str = "2026-09-27 13:00:00",
    expires_in: int = 3600,
) -> dict[str, object]:
    return {
        "access_token": token,
        "token_type": "Bearer",
        "expires_in": expires_in,
        "access_token_token_expired": expiry,
    }


def _success(**extra: object) -> dict[str, object]:
    return {"rt_cd": "0", "msg_cd": "MCA00000", **extra}


def _request() -> KISCashOrderRequest:
    return KISCashOrderRequest(
        paper_account_scope_id=SYNTHETIC_SCOPE,
        trading_date_kst=date(2026, 9, 27),
        oms_order_sha256="b" * 64,
        side=OrderSide.BUY,
        tr_id="VTTC0012U",
        pdno="000001",
        ord_qty="3",
        ord_unpr="100",
        execution_notional_krw=300,
        reference_notional_krw=300,
    )


def _transport(
    handler: Any,
    *,
    settings: Settings | None = None,
    profile: KISPaperRateLimitProfile | None = None,
    clock: ManualClock | None = None,
) -> RealKISPaperReadOnlyTransport:
    manual_clock = clock or ManualClock()
    return RealKISPaperReadOnlyTransport(
        settings=settings or _settings(),
        rate_profile=profile or _profile(),
        http_transport=httpx.MockTransport(handler),
        clock=manual_clock.now,
        sleeper=manual_clock.sleep,
    )


def test_config_defaults_and_local_startup_do_not_enable_broker() -> None:
    config = Settings()
    assert config.app_env is AppEnvironment.LOCAL
    assert config.kis_paper_transport_enabled is False
    assert config.kis_paper_app_key is None
    assert config.kis_paper_app_secret is None
    assert config.kis_paper_account_number is None
    assert config.kis_paper_account_product_code is None
    assert config.trading_enabled is False
    assert config.live_trading_enabled is False


def test_legacy_generic_kis_environment_names_are_not_fallbacks(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("KIS_APP_KEY", SYNTHETIC_APP_KEY)
    monkeypatch.setenv("KIS_APP_SECRET", SYNTHETIC_APP_SECRET)
    monkeypatch.setenv("KIS_ACCOUNT_NUMBER", SYNTHETIC_CANO)
    config = Settings(_env_file=None)
    assert config.kis_paper_app_key is None
    assert config.kis_paper_app_secret is None
    assert config.kis_paper_account_number is None
    assert config.kis_paper_transport_enabled is False


def test_transport_requires_explicit_enable_credentials_and_rate_profile() -> None:
    with pytest.raises(ValueError, match="disabled"):
        RealKISPaperReadOnlyTransport(
            settings=Settings(app_env=AppEnvironment.PAPER, git_sha="a" * 40),
            rate_profile=_profile(),
            http_transport=httpx.MockTransport(lambda request: httpx.Response(200)),
        )

    with pytest.raises(ValidationError, match="explicit PAPER credentials"):
        _settings(kis_paper_app_secret=None)

    with pytest.raises(ValidationError, match="APP_ENV=PAPER"):
        Settings(kis_paper_transport_enabled=True)

    copied_invalid_settings = Settings().model_copy(
        update={
            "app_env": AppEnvironment.PAPER,
            "git_sha": "a" * 40,
            "kis_paper_app_key": SecretStr(SYNTHETIC_APP_KEY),
            "kis_paper_app_secret": SecretStr(SYNTHETIC_APP_SECRET),
            "kis_paper_account_number": SecretStr("123"),
            "kis_paper_account_product_code": SecretStr(SYNTHETIC_PRODUCT_CODE),
            "kis_paper_transport_enabled": True,
        }
    )
    with pytest.raises(ValueError, match="valid settings"):
        RealKISPaperReadOnlyTransport(
            settings=copied_invalid_settings,
            rate_profile=_profile(),
            http_transport=httpx.MockTransport(lambda request: httpx.Response(200)),
        )

    with pytest.raises(TypeError, match="rate profile"):
        RealKISPaperReadOnlyTransport(  # type: ignore[arg-type]
            settings=_settings(),
            rate_profile=None,
            http_transport=httpx.MockTransport(lambda request: httpx.Response(200)),
        )


def test_paper_credentials_are_secret_safe_and_validated() -> None:
    config = _settings()
    serialized = f"{config!r} {config!s} {config.model_dump_json()}"
    for marker in (SYNTHETIC_APP_KEY, SYNTHETIC_APP_SECRET, SYNTHETIC_CANO):
        assert marker not in serialized
    with pytest.raises(ValidationError) as invalid_account:
        _settings(kis_paper_account_number=SYNTHETIC_APP_SECRET)
    assert SYNTHETIC_APP_SECRET not in str(invalid_account.value)


@pytest.mark.parametrize(
    "values",
    [
        {"trading_enabled": True},
        {"live_trading_enabled": True},
        {"trading_mode": TradingMode.LIVE},
    ],
)
def test_existing_live_and_trading_gates_remain_closed(values: dict[str, object]) -> None:
    with pytest.raises(ValidationError):
        _settings(**values)


def test_fixed_paper_host_tls_redirect_policy_and_live_host_rejection() -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(
            302,
            headers={"Location": "https://openapi.koreainvestment.com:9443/live"},
        )

    transport = _transport(handler)
    assert PAPER_REST_BASE_URL == "https://openapivts.koreainvestment.com:29443"
    with pytest.raises(KISPaperTransportError) as error:
        transport.balance(_request(), SecretStr(SYNTHETIC_TOKEN_1))
    assert error.value.category is KISPaperOutcome.VALIDATION_REJECT
    assert len(seen) == 1
    assert seen[0].url.scheme == "https"
    assert seen[0].url.host == "openapivts.koreainvestment.com"
    assert seen[0].url.port == 29443
    assert seen[0].url.path == BALANCE_PATH
    assert "verify=True" in inspect.getsource(RealKISPaperReadOnlyTransport)

    with pytest.raises(TypeError):
        RealKISPaperReadOnlyTransport(
            settings=_settings(),
            rate_profile=_profile(),
            http_transport=httpx.MockTransport(handler),
            base_url="https://openapi.koreainvestment.com:9443",  # type: ignore[call-arg]
        )


def test_token_request_shape_parse_cache_and_no_socket(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        return httpx.Response(200, json=_token_payload())

    def no_socket(*args: object, **kwargs: object) -> None:
        raise AssertionError("unexpected socket access in MockTransport test")

    monkeypatch.setattr(socket, "socket", no_socket)
    transport = _transport(handler)
    first = transport.acquire_token()
    second = transport.acquire_token()
    assert first == second
    assert first.access_token.get_secret_value() == SYNTHETIC_TOKEN_1
    assert len(calls) == 1
    request = calls[0]
    assert request.method == "POST"
    assert request.url == f"{PAPER_REST_BASE_URL}{TOKEN_ENDPOINT}"
    assert json.loads(request.read()) == {
        "grant_type": "client_credentials",
        "appkey": SYNTHETIC_APP_KEY,
        "appsecret": SYNTHETIC_APP_SECRET,
    }
    assert request.headers["content-type"].startswith("application/json")
    assert SYNTHETIC_TOKEN_1 not in repr(first)
    assert SYNTHETIC_TOKEN_1 not in first.model_dump_json()


def test_token_cache_refreshes_at_earliest_safe_expiry() -> None:
    clock = ManualClock()
    issued: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path != TOKEN_ENDPOINT:
            return httpx.Response(500)
        token = SYNTHETIC_TOKEN_1 if not issued else SYNTHETIC_TOKEN_2
        issued.append(token)
        expiry = (
            (clock.now() + timedelta(seconds=60))
            .astimezone(ZoneInfo("Asia/Seoul"))
            .strftime("%Y-%m-%d %H:%M:%S")
        )
        return httpx.Response(200, json=_token_payload(token, expiry=expiry, expires_in=120))

    transport = _transport(handler, clock=clock)
    assert transport.acquire_token().access_token.get_secret_value() == SYNTHETIC_TOKEN_1
    assert transport.acquire_token().access_token.get_secret_value() == SYNTHETIC_TOKEN_1
    clock.current += timedelta(seconds=31)
    assert transport.acquire_token().access_token.get_secret_value() == SYNTHETIC_TOKEN_2
    assert len(issued) == 2


def test_token_single_flight_under_concurrent_acquisition() -> None:
    count = 0
    guard = threading.Lock()

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal count
        with guard:
            count += 1
        return httpx.Response(200, json=_token_payload())

    transport = _transport(handler)
    with ThreadPoolExecutor(max_workers=8) as pool:
        responses = list(pool.map(lambda _: transport.acquire_token(), range(16)))
    assert count == 1
    assert all(
        response.access_token.get_secret_value() == SYNTHETIC_TOKEN_1 for response in responses
    )


def test_token_rate_limiter_uses_injected_clock_and_sleeper() -> None:
    clock = ManualClock()
    count = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal count
        count += 1
        return httpx.Response(200, json=_token_payload())

    transport = _transport(
        handler,
        profile=_profile(token=timedelta(seconds=4)),
        clock=clock,
    )
    transport.acquire_token()
    transport._token_cache.clear()
    transport.acquire_token()
    assert count == 2
    assert clock.sleeps == [4.0]


def test_balance_and_buy_availability_requests_are_paper_reads() -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json=_success(output1=[], output2={}))

    transport = _transport(handler)
    balance = transport.balance(_request(), SecretStr(SYNTHETIC_TOKEN_1))
    availability = transport.buy_preflight(_request(), SecretStr(SYNTHETIC_TOKEN_1))
    assert balance["rt_cd"] == "0"
    assert availability["rt_cd"] == "0"
    assert [request.url.path for request in seen] == [BALANCE_PATH, BUY_AVAILABILITY_PATH]
    assert [request.headers["tr_id"] for request in seen] == ["VTTC8434R", "VTTC8908R"]
    assert all(
        request.headers["authorization"] == f"Bearer {SYNTHETIC_TOKEN_1}" for request in seen
    )
    assert all(request.headers["custtype"] == "P" for request in seen)
    assert seen[0].url.params["CANO"] == SYNTHETIC_CANO
    assert seen[0].url.params["ACNT_PRDT_CD"] == SYNTHETIC_PRODUCT_CODE
    assert seen[0].url.params["AFHR_FLPR_YN"] == "N"
    assert seen[1].url.params["CMA_EVLU_AMT_ICLD_YN"] == "N"
    assert seen[1].url.params["OVRS_ICLD_YN"] == "N"


def test_order_history_continuation_fetches_every_provider_page() -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        if len(seen) == 1:
            return httpx.Response(
                200,
                headers={"tr_cont": "F"},
                json=_success(
                    output1=[{"odno": "SYNTHETIC-ORDER-1"}],
                    ctx_area_fk100="FK-NEXT",
                    ctx_area_nk100="NK-NEXT",
                ),
            )
        return httpx.Response(
            200,
            headers={"tr_cont": "N"},
            json=_success(output1=[{"odno": "SYNTHETIC-ORDER-2"}]),
        )

    transport = _transport(handler)
    token = SecretStr(SYNTHETIC_TOKEN_1)
    first = transport.query_orders_page(
        paper_account_scope_id=SYNTHETIC_SCOPE,
        trading_date_kst=date(2026, 9, 27),
        access_token=token,
        page_token=None,
    )
    assert first.next_page_token is not None
    second = transport.query_orders_page(
        paper_account_scope_id=SYNTHETIC_SCOPE,
        trading_date_kst=date(2026, 9, 27),
        access_token=token,
        page_token=first.next_page_token,
    )
    assert first.output1[0]["odno"] == "SYNTHETIC-ORDER-1"
    assert second.output1[0]["odno"] == "SYNTHETIC-ORDER-2"
    assert second.next_page_token is None
    assert len(seen) == 2
    assert all(request.url.path == DAILY_ORDER_HISTORY_PATH for request in seen)
    assert all(request.headers["tr_id"] == "VTTC0081R" for request in seen)
    assert seen[0].url.params["EXCG_ID_DVSN_CD"] == "KRX"
    assert seen[0].url.params["SLL_BUY_DVSN_CD"] == "00"
    assert seen[1].url.params["CTX_AREA_FK100"] == "FK-NEXT"
    assert seen[1].url.params["CTX_AREA_NK100"] == "NK-NEXT"
    assert seen[1].headers["tr_cont"] == "N"


def test_full_account_value_cannot_become_scope_evidence() -> None:
    calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return httpx.Response(200, json=_success(output1=[], output2={}))

    transport = _transport(handler)
    with pytest.raises(KISPaperTransportError) as error:
        transport.query_orders_page(
            paper_account_scope_id=SYNTHETIC_CANO,
            trading_date_kst=date(2026, 9, 27),
            access_token=SecretStr(SYNTHETIC_TOKEN_1),
            page_token=None,
        )
    assert error.value.category is KISPaperOutcome.VALIDATION_REJECT
    assert SYNTHETIC_CANO not in str(error.value)

    copied_request = _request().model_copy(update={"paper_account_scope_id": SYNTHETIC_CANO})
    with pytest.raises(KISPaperTransportError) as copied_error:
        transport.balance(copied_request, SecretStr(SYNTHETIC_TOKEN_1))
    assert copied_error.value.category is KISPaperOutcome.VALIDATION_REJECT
    assert SYNTHETIC_CANO not in str(copied_error.value)
    assert calls == 0


def test_read_throttler_serializes_and_uses_injected_clock() -> None:
    clock = ManualClock()
    calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return httpx.Response(200, json=_success(output1=[], output2={}))

    transport = _transport(handler, profile=_profile(rest=timedelta(seconds=3)), clock=clock)
    transport.balance(_request(), SecretStr(SYNTHETIC_TOKEN_1))
    transport.balance(_request(), SecretStr(SYNTHETIC_TOKEN_1))
    assert calls == 2
    assert clock.sleeps == [3.0]


@pytest.mark.parametrize("failure", ["connect", "read_timeout", "connection_reset", "503"])
def test_transient_read_retries_once(failure: str) -> None:
    calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        if calls == 1 and failure == "connect":
            raise httpx.ConnectError("synthetic connection failure", request=request)
        if calls == 1 and failure == "read_timeout":
            raise httpx.ReadTimeout("synthetic read timeout", request=request)
        if calls == 1 and failure == "connection_reset":
            raise httpx.RemoteProtocolError("synthetic reset", request=request)
        if calls == 1:
            return httpx.Response(503, json={"rt_cd": "1", "msg1": SYNTHETIC_MSG})
        return httpx.Response(200, json=_success(output1=[], output2={}))

    transport = _transport(handler)
    assert transport.balance(_request(), SecretStr(SYNTHETIC_TOKEN_1))["rt_cd"] == "0"
    assert calls == 2


def test_429_respects_retry_after_and_never_loops() -> None:
    calls = 0
    clock = ManualClock()

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        if calls == 1:
            return httpx.Response(429, headers={"Retry-After": "2"}, json={"msg1": SYNTHETIC_MSG})
        return httpx.Response(200, json=_success(output1=[], output2={}))

    transport = _transport(
        handler,
        profile=_profile(rate_retry=timedelta(seconds=1)),
        clock=clock,
    )
    transport.balance(_request(), SecretStr(SYNTHETIC_TOKEN_1))
    assert calls == 2
    assert clock.sleeps == [2.0]

    calls = 0

    def always_limited(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return httpx.Response(429)

    transport = _transport(always_limited, profile=_profile())
    with pytest.raises(KISPaperTransportError) as error:
        transport.balance(_request(), SecretStr(SYNTHETIC_TOKEN_1))
    assert error.value.category is KISPaperOutcome.RATE_LIMIT
    assert calls == 1


def test_401_refreshes_once_and_403_fails_closed() -> None:
    calls: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request.method + request.url.path)
        if request.url.path == TOKEN_ENDPOINT:
            token = (
                SYNTHETIC_TOKEN_1
                if calls.count("POST" + TOKEN_ENDPOINT) == 1
                else SYNTHETIC_TOKEN_2
            )
            return httpx.Response(200, json=_token_payload(token))
        if request.headers.get("authorization") == f"Bearer {SYNTHETIC_TOKEN_1}":
            return httpx.Response(401, json={"rt_cd": "1", "msg1": SYNTHETIC_MSG})
        return httpx.Response(200, json=_success(output1=[], output2={}))

    transport = _transport(handler)
    old_token = transport.acquire_token().access_token
    assert transport.balance(_request(), old_token)["rt_cd"] == "0"
    assert calls.count("POST" + TOKEN_ENDPOINT) == 2
    assert calls.count("GET" + BALANCE_PATH) == 2

    forbidden = _transport(lambda request: httpx.Response(403, json={"msg1": SYNTHETIC_MSG}))
    with pytest.raises(KISPaperTransportError) as error:
        forbidden.balance(_request(), SecretStr(SYNTHETIC_TOKEN_1))
    assert error.value.category is KISPaperOutcome.AUTH_ERROR
    assert error.value.http_status == 403


def test_401_after_one_controlled_refresh_does_not_loop() -> None:
    token_calls = 0
    read_calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal token_calls, read_calls
        if request.url.path == TOKEN_ENDPOINT:
            token_calls += 1
            token = SYNTHETIC_TOKEN_1 if token_calls == 1 else SYNTHETIC_TOKEN_2
            return httpx.Response(200, json=_token_payload(token))
        read_calls += 1
        return httpx.Response(401, json={"rt_cd": "1", "msg1": SYNTHETIC_MSG})

    transport = _transport(handler)
    original = transport.acquire_token()
    with pytest.raises(KISPaperTransportError) as error:
        transport.balance(_request(), original.access_token)
    assert error.value.category is KISPaperOutcome.AUTH_ERROR
    assert token_calls == 2
    assert read_calls == 2


def test_malformed_json_retries_once_then_fails_closed() -> None:
    calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return httpx.Response(200, content=b"not-json")

    transport = _transport(handler)
    with pytest.raises(KISPaperTransportError) as error:
        transport.balance(_request(), SecretStr(SYNTHETIC_TOKEN_1))
    assert calls == 2
    assert error.value.category is KISPaperOutcome.MALFORMED_RESPONSE
    assert "not-json" not in str(error.value)
    assert error.value.__context__ is None


def test_exhausted_transport_retry_does_not_chain_raw_http_exception() -> None:
    calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        raise httpx.ReadTimeout("synthetic failure", request=request)

    transport = _transport(handler)
    with pytest.raises(KISPaperTransportError) as error:
        transport.balance(_request(), SecretStr(SYNTHETIC_TOKEN_1))
    assert calls == 2
    assert error.value.category is KISPaperOutcome.RETRYABLE_READ_TRANSPORT
    assert error.value.__context__ is None


def test_provider_rt_cd_error_is_normalized_without_msg1() -> None:
    transport = _transport(
        lambda request: httpx.Response(
            200,
            json={"rt_cd": "1", "msg_cd": "EGW00001", "msg1": SYNTHETIC_MSG},
        )
    )
    with pytest.raises(KISPaperTransportError) as error:
        transport.balance(_request(), SecretStr(SYNTHETIC_TOKEN_1))
    assert error.value.category is KISPaperOutcome.BROKER_REJECT
    assert error.value.rt_cd == "1"
    assert error.value.msg_cd == "EGW00001"
    assert SYNTHETIC_MSG not in str(error.value)


def test_provider_rate_code_uses_profile_delay_and_provider_auth_code_refreshes() -> None:
    clock = ManualClock()
    read_calls = 0

    def throttled(request: httpx.Request) -> httpx.Response:
        nonlocal read_calls
        read_calls += 1
        if read_calls == 1:
            return httpx.Response(
                200,
                json={"rt_cd": "1", "msg_cd": "EGW00201", "msg1": SYNTHETIC_MSG},
            )
        return httpx.Response(200, json=_success(output1=[], output2={}))

    transport = _transport(
        throttled,
        profile=_profile(rate_retry=timedelta(seconds=2)),
        clock=clock,
    )
    transport.balance(_request(), SecretStr(SYNTHETIC_TOKEN_1))
    assert read_calls == 2
    assert clock.sleeps == [2.0]

    token_calls = 0
    read_calls = 0

    def expired_token(request: httpx.Request) -> httpx.Response:
        nonlocal token_calls, read_calls
        if request.url.path == TOKEN_ENDPOINT:
            token_calls += 1
            token = SYNTHETIC_TOKEN_1 if token_calls == 1 else SYNTHETIC_TOKEN_2
            return httpx.Response(200, json=_token_payload(token))
        read_calls += 1
        if read_calls == 1:
            return httpx.Response(
                200,
                json={"rt_cd": "1", "msg_cd": "EGW00123", "msg1": SYNTHETIC_MSG},
            )
        return httpx.Response(200, json=_success(output1=[], output2={}))

    transport = _transport(expired_token)
    original = transport.acquire_token()
    transport.balance(_request(), original.access_token)
    assert token_calls == 2
    assert read_calls == 2


def test_token_failure_does_not_retry_and_logs_are_allowlisted(
    caplog: pytest.LogCaptureFixture,
) -> None:
    token_calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal token_calls
        token_calls += 1
        return httpx.Response(400, json={"msg1": SYNTHETIC_MSG})

    transport = _transport(handler)
    with caplog.at_level(logging.INFO):
        with pytest.raises(KISPaperTransportError) as error:
            transport.acquire_token()
    assert token_calls == 1
    assert error.value.category is KISPaperOutcome.VALIDATION_REJECT
    assert SYNTHETIC_MSG not in str(error.value)
    assert SYNTHETIC_APP_SECRET not in caplog.text
    assert SYNTHETIC_APP_KEY not in caplog.text
    assert SYNTHETIC_CANO not in caplog.text
    evidence = transport.last_evidence
    assert evidence is not None
    evidence_text = repr(evidence)
    for forbidden in (
        SYNTHETIC_APP_KEY,
        SYNTHETIC_APP_SECRET,
        SYNTHETIC_CANO,
        SYNTHETIC_TOKEN_1,
        "Authorization",
        SYNTHETIC_MSG,
    ):
        assert forbidden not in evidence_text
        assert forbidden not in caplog.text


def test_http_library_logs_do_not_expose_query_or_auth_secrets(
    caplog: pytest.LogCaptureFixture,
) -> None:
    transport = _transport(
        lambda request: httpx.Response(200, json=_success(output1=[], output2={}))
    )
    with caplog.at_level(logging.DEBUG):
        transport.balance(_request(), SecretStr(SYNTHETIC_TOKEN_1))
    for forbidden in (
        SYNTHETIC_CANO,
        SYNTHETIC_APP_KEY,
        SYNTHETIC_APP_SECRET,
        SYNTHETIC_TOKEN_1,
        "Authorization",
    ):
        assert forbidden not in caplog.text


def test_transport_has_no_submission_or_order_endpoint_and_execution_rejects_it(
    tmp_path: Path,
) -> None:
    calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return httpx.Response(200, json=_success())

    transport = _transport(handler)
    assert calls == 0
    assert isinstance(FakeKISPaperTransport(), KISPaperReadTransport)
    assert isinstance(FakeKISPaperTransport(), KISPaperSubmissionTransport)
    assert not hasattr(transport, "submit_order")
    assert not hasattr(transport, "modify_order")
    assert not hasattr(transport, "cancel_order")
    source_path = Path(inspect.getsourcefile(RealKISPaperReadOnlyTransport) or "")
    source = source_path.read_text(encoding="utf-8")
    assert "/uapi/domestic-stock/v1/trading/order-cash" not in source
    assert "def submit_order" not in source

    engine = create_engine("sqlite:///:memory:")
    store = TemporaryLocalArtifactStore(tmp_path)
    with pytest.raises(TypeError, match="FakeKISPaperTransport only"):
        KISPaperExecutionService(engine=engine, store=store, transport=transport)  # type: ignore[arg-type]
    assert calls == 0
    engine.dispose()
