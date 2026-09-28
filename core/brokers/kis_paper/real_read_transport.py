"""Default-disabled, fixed-host KIS PAPER read-only HTTP transport."""

from __future__ import annotations

import base64
import json
import logging
import math
import re
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from email.utils import parsedate_to_datetime
from enum import StrEnum
from threading import Lock, RLock
from typing import TypeVar
from uuid import UUID

import httpx
from pydantic import SecretStr, ValidationError

from core.brokers.kis_paper.auth import KISTokenCache, KISTokenContract
from core.brokers.kis_paper.contracts import (
    BALANCE_TR_ID,
    BUY_PREFLIGHT_TR_ID,
    ORDER_QUERY_TR_ID,
    TOKEN_ENDPOINT,
    KISCashOrderRequest,
)
from core.brokers.kis_paper.read_contracts import (
    KISPaperBalanceQuery,
    KISPaperBuyAvailabilityQuery,
)
from core.brokers.kis_paper.transport import KISOrderQueryPage, ProviderObject
from core.config import AppEnvironment, Settings

PAPER_REST_BASE_URL = "https://openapivts.koreainvestment.com:29443"
BALANCE_PATH = "/uapi/domestic-stock/v1/trading/inquire-balance"
BUY_AVAILABILITY_PATH = "/uapi/domestic-stock/v1/trading/inquire-psbl-order"
DAILY_ORDER_HISTORY_PATH = "/uapi/domestic-stock/v1/trading/inquire-daily-ccld"
USER_AGENT = "Richman-KIS-Paper-ReadOnly/1.0"
MAX_DAILY_ORDER_ROWS = 15
MAX_PAGE_TOKEN_LENGTH = 2048
_SAFE_PROVIDER_CODE = re.compile(r"^[A-Za-z0-9_-]{1,32}$")
_RETRYABLE_HTTP_STATUSES = frozenset({500, 502, 503, 504})
_PROVIDER_RATE_LIMIT_CODES = frozenset({"EGW00201"})
_PROVIDER_EXPIRED_TOKEN_CODES = frozenset({"EGW00123"})
_RETRYABLE_HTTPX_ERRORS = (
    httpx.ConnectError,
    httpx.ConnectTimeout,
    httpx.ReadTimeout,
    httpx.ReadError,
    httpx.WriteError,
    httpx.RemoteProtocolError,
)
_T = TypeVar("_T")
_LOGGER = logging.getLogger(__name__)


class KISPaperOutcome(StrEnum):
    """Sanitized provider and transport result categories."""

    SUCCESS = "SUCCESS"
    AUTH_ERROR = "AUTH_ERROR"
    RATE_LIMIT = "RATE_LIMIT"
    VALIDATION_REJECT = "VALIDATION_REJECT"
    BROKER_REJECT = "BROKER_REJECT"
    RETRYABLE_READ_TRANSPORT = "RETRYABLE_READ_TRANSPORT"
    SERVER_ERROR = "SERVER_ERROR"
    MALFORMED_RESPONSE = "MALFORMED_RESPONSE"


@dataclass(frozen=True, slots=True)
class KISPaperRateLimitProfile:
    """Explicit operator-confirmed rate policy; no provider-wide rate is assumed."""

    rest_min_interval: timedelta
    token_min_interval: timedelta
    read_retry_delay: timedelta
    rate_limit_retry_delay: timedelta | None = None
    max_retry_after: timedelta = timedelta(seconds=30)

    def __post_init__(self) -> None:
        intervals = (
            self.rest_min_interval,
            self.token_min_interval,
            self.read_retry_delay,
            self.max_retry_after,
        )
        if any(value < timedelta(0) for value in intervals):
            raise ValueError("KIS PAPER rate intervals cannot be negative")
        if self.rate_limit_retry_delay is not None and self.rate_limit_retry_delay < timedelta(0):
            raise ValueError("KIS PAPER retry delay cannot be negative")


@dataclass(frozen=True, slots=True)
class KISPaperReadEvidence:
    """Allowlisted, non-persistent evidence for one transport attempt."""

    timestamp: datetime
    operation: str
    http_status: int | None
    rt_cd: str | None
    msg_cd: str | None
    latency_ms: int
    outcome: KISPaperOutcome
    paper_account_scope_id: str | None


class KISPaperTransportError(RuntimeError):
    """Sanitized transport error; provider messages, payloads, headers, and secrets are omitted."""

    def __init__(
        self,
        *,
        operation: str,
        category: KISPaperOutcome,
        http_status: int | None = None,
        rt_cd: str | None = None,
        msg_cd: str | None = None,
    ) -> None:
        self.operation = operation
        self.category = category
        self.http_status = http_status
        self.rt_cd = rt_cd
        self.msg_cd = msg_cd
        details = [f"KIS PAPER {operation} failed: {category.value}"]
        if http_status is not None:
            details.append(f"HTTP {http_status}")
        if rt_cd is not None:
            details.append(f"rt_cd={rt_cd}")
        if msg_cd is not None:
            details.append(f"msg_cd={msg_cd}")
        super().__init__("; ".join(details))


class _SerialRateLimiter:
    """Serializes operations while enforcing a caller-supplied minimum interval."""

    def __init__(
        self,
        *,
        minimum_interval: timedelta,
        clock: Callable[[], datetime],
        sleeper: Callable[[float], None],
    ) -> None:
        self._minimum_interval = minimum_interval
        self._clock = clock
        self._sleeper = sleeper
        self._last_started: datetime | None = None
        self._lock = Lock()

    def run(self, operation: Callable[[], _T]) -> _T:
        with self._lock:
            now = self._aware_now()
            if self._last_started is not None:
                elapsed = now - self._last_started
                wait = self._minimum_interval - elapsed
                if wait > timedelta(0):
                    self._sleeper(wait.total_seconds())
                    now = self._aware_now()
            self._last_started = now
            return operation()

    def _aware_now(self) -> datetime:
        value = self._clock()
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("KIS PAPER transport clock must be timezone-aware")
        return value


class RealKISPaperReadOnlyTransport:
    """Real PAPER transport exposing token acquisition and read operations only."""

    def __init__(
        self,
        *,
        settings: Settings,
        rate_profile: KISPaperRateLimitProfile,
        http_transport: httpx.BaseTransport | None = None,
        token_cache: KISTokenCache | None = None,
        clock: Callable[[], datetime] | None = None,
        sleeper: Callable[[float], None] | None = None,
    ) -> None:
        if not isinstance(settings, Settings):
            raise TypeError("settings must be a validated Settings instance")
        try:
            settings = Settings.model_validate(settings.model_dump())
        except ValidationError:
            raise ValueError("real KIS PAPER read transport requires valid settings") from None
        if settings.app_env is not AppEnvironment.PAPER:
            raise ValueError("real KIS read transport requires APP_ENV=PAPER")
        if not settings.kis_paper_transport_enabled:
            raise ValueError("real KIS PAPER read transport is disabled")
        credential_values = (
            settings.kis_paper_app_key,
            settings.kis_paper_app_secret,
            settings.kis_paper_account_number,
            settings.kis_paper_account_product_code,
        )
        if any(value is None for value in credential_values):
            raise ValueError("real KIS PAPER read transport requires explicit PAPER credentials")
        if not isinstance(rate_profile, KISPaperRateLimitProfile):
            raise TypeError("an explicit KIS PAPER rate profile is required")
        if http_transport is not None and type(http_transport) is not httpx.MockTransport:
            raise TypeError("injected HTTP transports must be httpx.MockTransport instances")

        app_key, app_secret, account_number, product_code = credential_values
        assert app_key is not None
        assert app_secret is not None
        assert account_number is not None
        assert product_code is not None
        self._app_key = app_key
        self._app_secret = app_secret
        self._account_number = account_number
        self._product_code = product_code

        self._clock = clock or (lambda: datetime.now(UTC))
        self._sleeper = sleeper or time.sleep
        self._token_cache = token_cache or KISTokenCache()
        self._token_limiter = _SerialRateLimiter(
            minimum_interval=rate_profile.token_min_interval,
            clock=self._clock,
            sleeper=self._sleeper,
        )
        self._read_limiter = _SerialRateLimiter(
            minimum_interval=rate_profile.rest_min_interval,
            clock=self._clock,
            sleeper=self._sleeper,
        )
        self._rate_profile = rate_profile
        self._account_read_lock = RLock()
        self._evidence_lock = Lock()
        self._last_evidence: KISPaperReadEvidence | None = None
        # HTTPX INFO includes the URL query and httpcore DEBUG can include headers.
        for logger_name in ("httpx", "httpcore"):
            http_logger = logging.getLogger(logger_name)
            http_logger.setLevel(max(logging.WARNING, http_logger.getEffectiveLevel()))
        self._client = httpx.Client(
            base_url=PAPER_REST_BASE_URL,
            transport=http_transport,
            timeout=httpx.Timeout(connect=3.0, write=5.0, read=10.0, pool=1.0),
            limits=httpx.Limits(max_connections=1, max_keepalive_connections=1),
            verify=True,
            follow_redirects=False,
            trust_env=False,
            headers={"User-Agent": USER_AGENT},
        )

    @property
    def last_evidence(self) -> KISPaperReadEvidence | None:
        """Return only the latest sanitized result evidence."""

        with self._evidence_lock:
            return self._last_evidence

    def close(self) -> None:
        self._client.close()

    def __enter__(self) -> RealKISPaperReadOnlyTransport:
        return self

    def __exit__(self, *exc_info: object) -> None:
        self.close()

    def acquire_token(self) -> KISTokenContract:
        """Acquire or reuse the in-memory token; failed issuance is never retried here."""

        try:
            return self._token_cache.get_or_acquire_contract(self._issue_token, now=self._clock)
        except KISPaperTransportError:
            raise
        except (TypeError, ValueError, ValidationError):
            self._record_evidence(
                operation="token",
                http_status=None,
                rt_cd=None,
                msg_cd=None,
                started_at=self._now(),
                outcome=KISPaperOutcome.MALFORMED_RESPONSE,
                scope_id=None,
            )
            raise KISPaperTransportError(
                operation="token", category=KISPaperOutcome.MALFORMED_RESPONSE
            ) from None

    def _issue_token(self) -> KISTokenContract:
        started_at = self._now()
        response: httpx.Response | None = None
        try:
            response = self._token_limiter.run(
                lambda: self._client.post(
                    TOKEN_ENDPOINT,
                    headers={"Content-Type": "application/json"},
                    json={
                        "grant_type": "client_credentials",
                        "appkey": self._app_key.get_secret_value(),
                        "appsecret": self._app_secret.get_secret_value(),
                    },
                )
            )
        except httpx.RequestError:
            pass
        if response is None:
            self._record_evidence(
                operation="token",
                http_status=None,
                rt_cd=None,
                msg_cd=None,
                started_at=started_at,
                outcome=KISPaperOutcome.SERVER_ERROR,
                scope_id=None,
            )
            raise KISPaperTransportError(
                operation="token", category=KISPaperOutcome.SERVER_ERROR
            ) from None

        codes = self._provider_codes(response)
        if not 200 <= response.status_code < 300:
            category = self._http_error_category(response.status_code)
            self._record_evidence(
                operation="token",
                http_status=response.status_code,
                rt_cd=codes[0],
                msg_cd=codes[1],
                started_at=started_at,
                outcome=category,
                scope_id=None,
            )
            raise KISPaperTransportError(
                operation="token",
                category=category,
                http_status=response.status_code,
                rt_cd=codes[0],
                msg_cd=codes[1],
            ) from None

        payload: object | None = None
        malformed_json = False
        try:
            payload = response.json()
        except ValueError:
            malformed_json = True
        if malformed_json or not isinstance(payload, Mapping):
            self._record_evidence(
                operation="token",
                http_status=response.status_code,
                rt_cd=None,
                msg_cd=None,
                started_at=started_at,
                outcome=KISPaperOutcome.MALFORMED_RESPONSE,
                scope_id=None,
            )
            raise KISPaperTransportError(
                operation="token",
                category=KISPaperOutcome.MALFORMED_RESPONSE,
                http_status=response.status_code,
            ) from None
        result: KISTokenContract | None = None
        malformed_token = False
        try:
            result = KISTokenContract.model_validate(payload)
        except (ValidationError, TypeError, ValueError):
            malformed_token = True
        if malformed_token or result is None:
            safe_codes = self._codes_from_payload(payload)
            self._record_evidence(
                operation="token",
                http_status=response.status_code,
                rt_cd=safe_codes[0],
                msg_cd=safe_codes[1],
                started_at=started_at,
                outcome=KISPaperOutcome.MALFORMED_RESPONSE,
                scope_id=None,
            )
            raise KISPaperTransportError(
                operation="token",
                category=KISPaperOutcome.MALFORMED_RESPONSE,
                http_status=response.status_code,
                rt_cd=safe_codes[0],
                msg_cd=safe_codes[1],
            ) from None
        self._record_evidence(
            operation="token",
            http_status=response.status_code,
            rt_cd=None,
            msg_cd=None,
            started_at=started_at,
            outcome=KISPaperOutcome.SUCCESS,
            scope_id=None,
        )
        return result

    def buy_preflight(
        self,
        request: KISCashOrderRequest | KISPaperBuyAvailabilityQuery,
        access_token: SecretStr,
    ) -> ProviderObject:
        """Return raw PAPER buy-availability output without interpreting buying power."""

        if isinstance(request, KISCashOrderRequest):
            request = self._validated_read_request(request, operation="buy_availability")
        else:
            request = self._validated_buy_query(request)
        scope_id = self._validated_scope_id(
            request.paper_account_scope_id, operation="buy_availability"
        )
        params = {
            "CANO": self._account_number.get_secret_value(),
            "ACNT_PRDT_CD": self._product_code.get_secret_value(),
            "PDNO": request.pdno,
            "ORD_UNPR": request.ord_unpr,
            "ORD_DVSN": request.ord_dvsn,
            "CMA_EVLU_AMT_ICLD_YN": "N",
            "OVRS_ICLD_YN": "N",
        }
        return self._read_object(
            operation="buy_availability",
            path=BUY_AVAILABILITY_PATH,
            tr_id=BUY_PREFLIGHT_TR_ID,
            params=params,
            access_token=access_token,
            scope_id=scope_id,
        )

    def balance(
        self,
        request: KISCashOrderRequest | KISPaperBalanceQuery,
        access_token: SecretStr,
    ) -> ProviderObject:
        """Return raw KRX PAPER balance output; AFHR_FLPR_YN=N excludes extended routing."""

        if isinstance(request, KISCashOrderRequest):
            request = self._validated_read_request(request, operation="balance")
        else:
            request = self._validated_balance_query(request)
        scope_id = self._validated_scope_id(request.paper_account_scope_id, operation="balance")
        params = {
            "CANO": self._account_number.get_secret_value(),
            "ACNT_PRDT_CD": self._product_code.get_secret_value(),
            "AFHR_FLPR_YN": "N",
            "OFL_YN": "",
            "INQR_DVSN": "01",
            "UNPR_DVSN": "01",
            "FUND_STTL_ICLD_YN": "N",
            "FNCG_AMT_AUTO_RDPT_YN": "N",
            "PRCS_DVSN": "00",
            "CTX_AREA_FK100": "",
            "CTX_AREA_NK100": "",
        }
        return self._read_object(
            operation="balance",
            path=BALANCE_PATH,
            tr_id=BALANCE_TR_ID,
            params=params,
            access_token=access_token,
            scope_id=scope_id,
        )

    def query_orders_page(
        self,
        *,
        paper_account_scope_id: str,
        trading_date_kst: date,
        access_token: SecretStr,
        page_token: str | None,
    ) -> KISOrderQueryPage:
        """Read one daily order-history page and return opaque continuation state."""

        scope_id = self._validated_scope_id(paper_account_scope_id, operation="order_history")
        cursor = self._decode_page_token(page_token) if page_token is not None else None
        params = {
            "CANO": self._account_number.get_secret_value(),
            "ACNT_PRDT_CD": self._product_code.get_secret_value(),
            "INQR_STRT_DT": trading_date_kst.strftime("%Y%m%d"),
            "INQR_END_DT": trading_date_kst.strftime("%Y%m%d"),
            "SLL_BUY_DVSN_CD": "00",
            "PDNO": "",
            "CCLD_DVSN": "00",
            "INQR_DVSN": "00",
            "INQR_DVSN_3": "00",
            "ORD_GNO_BRNO": "",
            "ODNO": "",
            "INQR_DVSN_1": "",
            "EXCG_ID_DVSN_CD": "KRX",
            "CTX_AREA_FK100": cursor["ctx_area_fk100"] if cursor else "",
            "CTX_AREA_NK100": cursor["ctx_area_nk100"] if cursor else "",
        }
        page_headers = self._private_read_headers(
            access_token=access_token,
            tr_id=ORDER_QUERY_TR_ID,
            continuation="N",
        )
        response = self._request_read(
            operation="order_history",
            path=DAILY_ORDER_HISTORY_PATH,
            params=params,
            headers=page_headers,
            access_token=access_token,
            scope_id=scope_id,
        )
        payload = self._read_payload(response, operation="order_history", scope_id=scope_id)
        output = payload.get("output1")
        if not isinstance(output, list) or any(not isinstance(row, Mapping) for row in output):
            raise self._malformed_payload(
                response=response,
                operation="order_history",
                scope_id=scope_id,
            )
        if len(output) > MAX_DAILY_ORDER_ROWS:
            raise self._malformed_payload(
                response=response,
                operation="order_history",
                scope_id=scope_id,
            )
        rows = tuple(dict(row) for row in output)
        provider_continuation = response.headers.get("tr_cont", "").upper()
        next_token = None
        if provider_continuation in {"M", "F"}:
            next_fk = payload.get("ctx_area_fk100")
            next_nk = payload.get("ctx_area_nk100")
            if not isinstance(next_fk, str) or not isinstance(next_nk, str):
                raise self._malformed_payload(
                    response=response,
                    operation="order_history",
                    scope_id=scope_id,
                )
            next_token = self._encode_page_token(
                {
                    "tr_cont": provider_continuation,
                    "ctx_area_fk100": next_fk,
                    "ctx_area_nk100": next_nk,
                }
            )
        return KISOrderQueryPage(output1=rows, next_page_token=next_token)

    @staticmethod
    def _validated_balance_query(request: object) -> KISPaperBalanceQuery:
        if not isinstance(request, KISPaperBalanceQuery):
            raise KISPaperTransportError(
                operation="balance",
                category=KISPaperOutcome.VALIDATION_REJECT,
            )
        try:
            return KISPaperBalanceQuery.model_validate(request.model_dump())
        except ValidationError:
            raise KISPaperTransportError(
                operation="balance",
                category=KISPaperOutcome.VALIDATION_REJECT,
            ) from None

    @staticmethod
    def _validated_buy_query(request: object) -> KISPaperBuyAvailabilityQuery:
        if not isinstance(request, KISPaperBuyAvailabilityQuery):
            raise KISPaperTransportError(
                operation="buy_availability",
                category=KISPaperOutcome.VALIDATION_REJECT,
            )
        try:
            return KISPaperBuyAvailabilityQuery.model_validate(request.model_dump())
        except ValidationError:
            raise KISPaperTransportError(
                operation="buy_availability",
                category=KISPaperOutcome.VALIDATION_REJECT,
            ) from None

    @staticmethod
    def _validated_read_request(
        request: KISCashOrderRequest,
        *,
        operation: str,
    ) -> KISCashOrderRequest:
        if not isinstance(request, KISCashOrderRequest):
            raise TypeError("KIS PAPER read operations require a validated request")
        try:
            return KISCashOrderRequest.model_validate(request.model_dump())
        except ValidationError:
            raise KISPaperTransportError(
                operation=operation,
                category=KISPaperOutcome.VALIDATION_REJECT,
            ) from None

    @staticmethod
    def _validated_scope_id(value: str, *, operation: str) -> str:
        if not isinstance(value, str):
            raise KISPaperTransportError(
                operation=operation,
                category=KISPaperOutcome.VALIDATION_REJECT,
            )
        try:
            parsed = UUID(value)
        except (TypeError, ValueError):
            raise KISPaperTransportError(
                operation=operation,
                category=KISPaperOutcome.VALIDATION_REJECT,
            ) from None
        if parsed.version != 4 or str(parsed) != value:
            raise KISPaperTransportError(
                operation=operation,
                category=KISPaperOutcome.VALIDATION_REJECT,
            )
        return value

    def _read_object(
        self,
        *,
        operation: str,
        path: str,
        tr_id: str,
        params: dict[str, str],
        access_token: SecretStr,
        scope_id: str,
    ) -> ProviderObject:
        headers = self._private_read_headers(
            access_token=access_token,
            tr_id=tr_id,
            continuation="N",
        )
        response = self._request_read(
            operation=operation,
            path=path,
            params=params,
            headers=headers,
            access_token=access_token,
            scope_id=scope_id,
        )
        return self._read_payload(response, operation=operation, scope_id=scope_id)

    def _request_read(
        self,
        *,
        operation: str,
        path: str,
        params: dict[str, str],
        headers: dict[str, str],
        access_token: SecretStr,
        scope_id: str,
    ) -> httpx.Response:
        with self._account_read_lock:
            retry_used = False
            reauth_used = False
            current_token = access_token
            current_headers = headers
            while True:
                started_at = self._now()
                response: httpx.Response | None = None
                retryable = False

                def send_read(
                    request_headers: dict[str, str] = current_headers,
                ) -> httpx.Response:
                    return self._client.get(path, params=params, headers=request_headers)

                try:
                    response = self._read_limiter.run(send_read)
                except httpx.RequestError as exc:
                    retryable = isinstance(exc, _RETRYABLE_HTTPX_ERRORS)
                if response is None:
                    category = (
                        KISPaperOutcome.RETRYABLE_READ_TRANSPORT
                        if retryable
                        else KISPaperOutcome.SERVER_ERROR
                    )
                    self._record_evidence(
                        operation=operation,
                        http_status=None,
                        rt_cd=None,
                        msg_cd=None,
                        started_at=started_at,
                        outcome=category,
                        scope_id=scope_id,
                    )
                    if retryable and not retry_used:
                        retry_used = True
                        self._wait_read_retry()
                        continue
                    raise KISPaperTransportError(operation=operation, category=category) from None

                codes = self._provider_codes(response)
                status = response.status_code
                if status == 401 and not reauth_used and not retry_used:
                    self._record_evidence(
                        operation=operation,
                        http_status=status,
                        rt_cd=codes[0],
                        msg_cd=codes[1],
                        started_at=started_at,
                        outcome=KISPaperOutcome.AUTH_ERROR,
                        scope_id=scope_id,
                    )
                    reauth_used = True
                    retry_used = True
                    self._token_cache.clear()
                    refreshed = self.acquire_token()
                    current_token = refreshed.access_token
                    current_headers = self._private_read_headers(
                        access_token=current_token,
                        tr_id=headers["tr_id"],
                        continuation=headers["tr_cont"],
                    )
                    continue

                if status == 429:
                    self._record_evidence(
                        operation=operation,
                        http_status=status,
                        rt_cd=codes[0],
                        msg_cd=codes[1],
                        started_at=started_at,
                        outcome=KISPaperOutcome.RATE_LIMIT,
                        scope_id=scope_id,
                    )
                    retry_delay = self._rate_limit_delay(response)
                    if retry_delay is not None and not retry_used:
                        retry_used = True
                        if retry_delay > timedelta(0):
                            self._sleeper(retry_delay.total_seconds())
                        continue
                    raise KISPaperTransportError(
                        operation=operation,
                        category=KISPaperOutcome.RATE_LIMIT,
                        http_status=status,
                        rt_cd=codes[0],
                        msg_cd=codes[1],
                    ) from None

                if status in _RETRYABLE_HTTP_STATUSES:
                    self._record_evidence(
                        operation=operation,
                        http_status=status,
                        rt_cd=codes[0],
                        msg_cd=codes[1],
                        started_at=started_at,
                        outcome=KISPaperOutcome.SERVER_ERROR,
                        scope_id=scope_id,
                    )
                    if not retry_used:
                        retry_used = True
                        self._wait_read_retry()
                        continue
                    raise KISPaperTransportError(
                        operation=operation,
                        category=KISPaperOutcome.SERVER_ERROR,
                        http_status=status,
                        rt_cd=codes[0],
                        msg_cd=codes[1],
                    ) from None

                if not 200 <= status < 300:
                    category = self._http_error_category(status)
                    self._record_evidence(
                        operation=operation,
                        http_status=status,
                        rt_cd=codes[0],
                        msg_cd=codes[1],
                        started_at=started_at,
                        outcome=category,
                        scope_id=scope_id,
                    )
                    raise KISPaperTransportError(
                        operation=operation,
                        category=category,
                        http_status=status,
                        rt_cd=codes[0],
                        msg_cd=codes[1],
                    ) from None

                payload: object | None = None
                malformed_json = False
                try:
                    payload = response.json()
                except ValueError:
                    malformed_json = True
                if malformed_json or not isinstance(payload, Mapping):
                    self._record_evidence(
                        operation=operation,
                        http_status=status,
                        rt_cd=None,
                        msg_cd=None,
                        started_at=started_at,
                        outcome=KISPaperOutcome.MALFORMED_RESPONSE,
                        scope_id=scope_id,
                    )
                    if not retry_used:
                        retry_used = True
                        self._wait_read_retry()
                        continue
                    raise KISPaperTransportError(
                        operation=operation,
                        category=KISPaperOutcome.MALFORMED_RESPONSE,
                        http_status=status,
                    ) from None
                rt_cd, msg_cd = self._codes_from_payload(payload)
                if rt_cd is None:
                    self._record_evidence(
                        operation=operation,
                        http_status=status,
                        rt_cd=None,
                        msg_cd=msg_cd,
                        started_at=started_at,
                        outcome=KISPaperOutcome.MALFORMED_RESPONSE,
                        scope_id=scope_id,
                    )
                    if not retry_used:
                        retry_used = True
                        self._wait_read_retry()
                        continue
                    raise KISPaperTransportError(
                        operation=operation,
                        category=KISPaperOutcome.MALFORMED_RESPONSE,
                        http_status=status,
                        msg_cd=msg_cd,
                    ) from None
                if rt_cd != "0":
                    category = self._provider_error_category(msg_cd)
                    self._record_evidence(
                        operation=operation,
                        http_status=status,
                        rt_cd=rt_cd,
                        msg_cd=msg_cd,
                        started_at=started_at,
                        outcome=category,
                        scope_id=scope_id,
                    )
                    if (
                        category is KISPaperOutcome.AUTH_ERROR
                        and not reauth_used
                        and not retry_used
                    ):
                        reauth_used = True
                        retry_used = True
                        self._token_cache.clear()
                        refreshed = self.acquire_token()
                        current_token = refreshed.access_token
                        current_headers = self._private_read_headers(
                            access_token=current_token,
                            tr_id=headers["tr_id"],
                            continuation=headers["tr_cont"],
                        )
                        continue
                    if category is KISPaperOutcome.RATE_LIMIT and not retry_used:
                        retry_delay = self._profile_rate_limit_delay()
                        if retry_delay is not None:
                            retry_used = True
                            if retry_delay > timedelta(0):
                                self._sleeper(retry_delay.total_seconds())
                            continue
                    raise KISPaperTransportError(
                        operation=operation,
                        category=category,
                        http_status=status,
                        rt_cd=rt_cd,
                        msg_cd=msg_cd,
                    ) from None
                self._record_evidence(
                    operation=operation,
                    http_status=status,
                    rt_cd=rt_cd,
                    msg_cd=msg_cd,
                    started_at=started_at,
                    outcome=KISPaperOutcome.SUCCESS,
                    scope_id=scope_id,
                )
                return response

    def _read_payload(
        self,
        response: httpx.Response,
        *,
        operation: str,
        scope_id: str,
    ) -> ProviderObject:
        payload: object | None = None
        malformed_json = False
        try:
            payload = response.json()
        except ValueError:
            malformed_json = True
        if malformed_json or not isinstance(payload, Mapping):
            raise self._malformed_payload(
                response=response,
                operation=operation,
                scope_id=scope_id,
            ) from None
        return payload

    def _malformed_payload(
        self,
        *,
        response: httpx.Response,
        operation: str,
        scope_id: str,
    ) -> KISPaperTransportError:
        self._record_evidence(
            operation=operation,
            http_status=response.status_code,
            rt_cd=None,
            msg_cd=None,
            started_at=self._now(),
            outcome=KISPaperOutcome.MALFORMED_RESPONSE,
            scope_id=scope_id,
        )
        return KISPaperTransportError(
            operation=operation,
            category=KISPaperOutcome.MALFORMED_RESPONSE,
            http_status=response.status_code,
        )

    def _private_read_headers(
        self,
        *,
        access_token: SecretStr,
        tr_id: str,
        continuation: str,
    ) -> dict[str, str]:
        return {
            "Authorization": f"Bearer {access_token.get_secret_value()}",
            "appkey": self._app_key.get_secret_value(),
            "appsecret": self._app_secret.get_secret_value(),
            "tr_id": tr_id,
            "tr_cont": continuation,
            "custtype": "P",
            "Content-Type": "application/json; charset=utf-8",
        }

    def _record_evidence(
        self,
        *,
        operation: str,
        http_status: int | None,
        rt_cd: str | None,
        msg_cd: str | None,
        started_at: datetime,
        outcome: KISPaperOutcome,
        scope_id: str | None,
    ) -> None:
        ended_at = self._now()
        evidence = KISPaperReadEvidence(
            timestamp=ended_at,
            operation=operation,
            http_status=http_status,
            rt_cd=rt_cd,
            msg_cd=msg_cd,
            latency_ms=max(0, int((ended_at - started_at).total_seconds() * 1000)),
            outcome=outcome,
            paper_account_scope_id=scope_id,
        )
        with self._evidence_lock:
            self._last_evidence = evidence
        _LOGGER.info(
            "KIS PAPER transport attempt",
            extra={
                "operation": evidence.operation,
                "http_status": evidence.http_status,
                "rt_cd": evidence.rt_cd,
                "msg_cd": evidence.msg_cd,
                "latency_ms": evidence.latency_ms,
                "outcome": evidence.outcome.value,
                "paper_account_scope_id": evidence.paper_account_scope_id,
            },
        )

    def _provider_codes(self, response: httpx.Response) -> tuple[str | None, str | None]:
        try:
            payload = response.json()
        except ValueError:
            return None, None
        return self._codes_from_payload(payload) if isinstance(payload, Mapping) else (None, None)

    @staticmethod
    def _codes_from_payload(payload: Mapping[str, object]) -> tuple[str | None, str | None]:
        return (
            RealKISPaperReadOnlyTransport._safe_code(payload.get("rt_cd")),
            RealKISPaperReadOnlyTransport._safe_code(payload.get("msg_cd")),
        )

    @staticmethod
    def _safe_code(value: object) -> str | None:
        if not isinstance(value, (str, int)) or isinstance(value, bool):
            return None
        normalized = str(value)
        return normalized if _SAFE_PROVIDER_CODE.fullmatch(normalized) else None

    @staticmethod
    def _http_error_category(status: int) -> KISPaperOutcome:
        if status in {401, 403}:
            return KISPaperOutcome.AUTH_ERROR
        if status == 429:
            return KISPaperOutcome.RATE_LIMIT
        if 400 <= status < 500:
            return KISPaperOutcome.VALIDATION_REJECT
        if 500 <= status < 600:
            return KISPaperOutcome.SERVER_ERROR
        return KISPaperOutcome.VALIDATION_REJECT

    def _rate_limit_delay(self, response: httpx.Response) -> timedelta | None:
        retry_after = response.headers.get("Retry-After")
        if retry_after:
            try:
                seconds = float(retry_after)
                if not math.isfinite(seconds):
                    return None
                delay = timedelta(seconds=seconds)
            except (OverflowError, ValueError):
                try:
                    retry_at = parsedate_to_datetime(retry_after)
                    if retry_at.tzinfo is None:
                        retry_at = retry_at.replace(tzinfo=UTC)
                    delay = retry_at.astimezone(UTC) - self._now().astimezone(UTC)
                except (TypeError, ValueError, OverflowError):
                    return None
            if delay < timedelta(0) or delay > self._rate_profile.max_retry_after:
                return None
            return delay
        return self._profile_rate_limit_delay()

    def _profile_rate_limit_delay(self) -> timedelta | None:
        profile_delay = self._rate_profile.rate_limit_retry_delay
        if profile_delay is not None and profile_delay <= self._rate_profile.max_retry_after:
            return profile_delay
        return None

    @staticmethod
    def _provider_error_category(msg_cd: str | None) -> KISPaperOutcome:
        if msg_cd in _PROVIDER_RATE_LIMIT_CODES:
            return KISPaperOutcome.RATE_LIMIT
        if msg_cd in _PROVIDER_EXPIRED_TOKEN_CODES:
            return KISPaperOutcome.AUTH_ERROR
        return KISPaperOutcome.BROKER_REJECT

    def _wait_read_retry(self) -> None:
        if self._rate_profile.read_retry_delay > timedelta(0):
            self._sleeper(self._rate_profile.read_retry_delay.total_seconds())

    @staticmethod
    def _encode_page_token(cursor: Mapping[str, str]) -> str:
        raw = json.dumps(cursor, separators=(",", ":"), sort_keys=True).encode("utf-8")
        return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")

    @staticmethod
    def _decode_page_token(token: str) -> dict[str, str]:
        if not token or len(token) > MAX_PAGE_TOKEN_LENGTH:
            raise KISPaperTransportError(
                operation="order_history", category=KISPaperOutcome.MALFORMED_RESPONSE
            )
        try:
            padded = token + "=" * (-len(token) % 4)
            decoded = base64.b64decode(padded.encode("ascii"), altchars=b"-_", validate=True)
            value = json.loads(decoded)
        except (ValueError, UnicodeError):
            raise KISPaperTransportError(
                operation="order_history", category=KISPaperOutcome.MALFORMED_RESPONSE
            ) from None
        if (
            not isinstance(value, dict)
            or set(value) != {"tr_cont", "ctx_area_fk100", "ctx_area_nk100"}
            or value.get("tr_cont") not in {"M", "F"}
            or not isinstance(value.get("ctx_area_fk100"), str)
            or not isinstance(value.get("ctx_area_nk100"), str)
        ):
            raise KISPaperTransportError(
                operation="order_history", category=KISPaperOutcome.MALFORMED_RESPONSE
            )
        return value

    def _now(self) -> datetime:
        value = self._clock()
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("KIS PAPER transport clock must be timezone-aware")
        return value


__all__ = [
    "PAPER_REST_BASE_URL",
    "KISPaperOutcome",
    "KISPaperRateLimitProfile",
    "KISPaperReadEvidence",
    "KISPaperTransportError",
    "RealKISPaperReadOnlyTransport",
]
