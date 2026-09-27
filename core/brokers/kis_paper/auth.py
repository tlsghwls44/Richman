"""In-memory only KIS token contract/cache used exclusively with fake transport."""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

from pydantic import SecretStr, field_validator

from core.market_data.contracts import ContractModel

KST = ZoneInfo("Asia/Seoul")
MAX_PERSONAL_PAPER_TOKEN_LIFETIME = timedelta(hours=24)
TOKEN_EXPIRY_SAFETY_MARGIN = timedelta(seconds=30)


class KISTokenContract(ContractModel):
    """Provider token response with secret-safe representation and validation."""

    access_token: SecretStr
    token_type: str
    expires_in: int
    access_token_token_expired: str

    @field_validator("access_token")
    @classmethod
    def nonempty_token(cls, value: SecretStr) -> SecretStr:
        if not value.get_secret_value().strip():
            raise ValueError("access_token must not be blank")
        return value

    @field_validator("token_type")
    @classmethod
    def bearer_only(cls, value: str) -> str:
        if value.casefold() != "bearer":
            raise ValueError("token_type must be Bearer")
        return value

    @field_validator("expires_in")
    @classmethod
    def positive_expiry(cls, value: int) -> int:
        if type(value) is not int or value <= 0:
            raise ValueError("expires_in must be a positive integer")
        return value

    @field_validator("access_token_token_expired")
    @classmethod
    def nonblank_expiry(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("access_token_token_expired must not be blank")
        return value


class CachedKISToken:
    """Private runtime cache entry; deliberately has no repr or persistence serializer."""

    __slots__ = ("_access_token", "_expires_at", "_token_type")

    def __init__(self, *, access_token: SecretStr, expires_at: datetime, token_type: str) -> None:
        self._access_token = access_token
        self._expires_at = expires_at
        self._token_type = token_type

    @property
    def expires_at(self) -> datetime:
        return self._expires_at

    def use_at(self, now: datetime) -> SecretStr | None:
        if now.tzinfo is None or now.utcoffset() is None:
            raise ValueError("token cache clock must be timezone-aware")
        return self._access_token if now < self._expires_at else None


def _parse_provider_expiry(value: str) -> datetime:
    if "T" not in value and " " not in value:
        raise ValueError("provider token expiry is malformed")
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError:
        try:
            parsed = datetime.strptime(value, "%Y-%m-%d %H:%M:%S")
        except ValueError:
            raise ValueError("provider token expiry is malformed") from None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=KST)
    return parsed.astimezone(UTC)


class KISTokenCache:
    """Cache a fake-provider token until the earliest documented expiry bound."""

    def __init__(self, *, safety_margin: timedelta = TOKEN_EXPIRY_SAFETY_MARGIN) -> None:
        if safety_margin < timedelta(0):
            raise ValueError("safety_margin cannot be negative")
        self._safety_margin = safety_margin
        self._entry: CachedKISToken | None = None

    def get_or_acquire(
        self,
        acquire: Callable[[], KISTokenContract],
        *,
        now: datetime,
    ) -> SecretStr:
        if now.tzinfo is None or now.utcoffset() is None:
            raise ValueError("token cache clock must be timezone-aware")
        current = self._entry.use_at(now) if self._entry is not None else None
        if current is not None:
            return current

        response = acquire()
        if not isinstance(response, KISTokenContract):
            raise TypeError("token acquisition must return a KISTokenContract")
        issued_at = now.astimezone(UTC)
        provider_expiry = _parse_provider_expiry(response.access_token_token_expired)
        expires_in_deadline = issued_at + timedelta(
            seconds=min(response.expires_in, int(MAX_PERSONAL_PAPER_TOKEN_LIFETIME.total_seconds()))
        )
        bounded_deadline = (
            min(
                provider_expiry,
                expires_in_deadline,
                issued_at + MAX_PERSONAL_PAPER_TOKEN_LIFETIME,
            )
            - self._safety_margin
        )
        if bounded_deadline <= issued_at:
            raise ValueError("provider token expires before the safe cache window")
        self._entry = CachedKISToken(
            access_token=response.access_token,
            expires_at=bounded_deadline,
            token_type=response.token_type,
        )
        return response.access_token

    def clear(self) -> None:
        self._entry = None
