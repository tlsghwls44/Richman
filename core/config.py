"""Typed configuration. Phase 1 cannot enable trading in any environment."""

import re
from enum import StrEnum
from typing import Any, Literal, Self

from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy.engine import make_url
from sqlalchemy.exc import ArgumentError

from core import __version__


class AppEnvironment(StrEnum):
    LOCAL = "LOCAL"
    DEVELOPMENT = "DEVELOPMENT"
    PAPER = "PAPER"
    PRODUCTION = "PRODUCTION"


class TradingMode(StrEnum):
    BACKTEST = "BACKTEST"
    PAPER = "PAPER"
    LIVE = "LIVE"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
        frozen=True,
        hide_input_in_errors=True,
    )

    application_name: Literal["richman-api"] = "richman-api"
    application_version: str = __version__
    app_env: AppEnvironment = AppEnvironment.LOCAL
    trading_mode: TradingMode = TradingMode.PAPER
    trading_enabled: bool = False
    live_trading_enabled: bool = False
    kis_paper_app_key: SecretStr | None = Field(default=None, repr=False)
    kis_paper_app_secret: SecretStr | None = Field(default=None, repr=False)
    kis_paper_account_number: SecretStr | None = Field(default=None, repr=False)
    kis_paper_account_product_code: SecretStr | None = Field(default=None, repr=False)
    kis_paper_transport_enabled: bool = False
    git_sha: str = "unknown-local"
    database_url: SecretStr | None = Field(default=None, repr=False)
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"] = "INFO"

    @field_validator("app_env", "trading_mode", "log_level", mode="before")
    @classmethod
    def normalize_enum(cls, value: Any) -> Any:
        return value.strip().upper() if isinstance(value, str) else value

    @field_validator(
        "trading_enabled", "live_trading_enabled", "kis_paper_transport_enabled", mode="before"
    )
    @classmethod
    def explicit_boolean(cls, value: Any) -> bool:
        if type(value) is bool:
            return value
        if isinstance(value, str) and value.strip().lower() in {"true", "false"}:
            return value.strip().lower() == "true"
        raise ValueError("Use an explicit true or false value")

    @field_validator(
        "kis_paper_app_key",
        "kis_paper_app_secret",
        "kis_paper_account_number",
        "kis_paper_account_product_code",
        mode="before",
    )
    @classmethod
    def hide_and_validate_paper_secrets(cls, value: Any) -> SecretStr | None:
        if value is None or value == "":
            return None
        raw = value.get_secret_value() if isinstance(value, SecretStr) else value
        if not isinstance(raw, str) or not raw.strip():
            raise ValueError("KIS PAPER secret configuration is invalid")
        return SecretStr(raw)

    @field_validator("kis_paper_account_number")
    @classmethod
    def validate_paper_account_number(cls, value: SecretStr | None) -> SecretStr | None:
        if value is not None and re.fullmatch(r"[0-9]{8}", value.get_secret_value()) is None:
            raise ValueError("KIS PAPER account configuration is invalid")
        return value

    @field_validator("kis_paper_account_product_code")
    @classmethod
    def validate_paper_account_product_code(cls, value: SecretStr | None) -> SecretStr | None:
        if value is not None and re.fullmatch(r"[0-9]{2}", value.get_secret_value()) is None:
            raise ValueError("KIS PAPER account configuration is invalid")
        return value

    @field_validator("application_version")
    @classmethod
    def package_version_only(cls, value: str) -> str:
        if value != __version__:
            raise ValueError("Application version must match the installed package")
        return value

    @field_validator("database_url", mode="before")
    @classmethod
    def validate_database_url(cls, value: Any) -> Any:
        if value is None or value == "":
            return None
        raw = value.get_secret_value() if isinstance(value, SecretStr) else value
        if not isinstance(raw, str):
            raise ValueError("DATABASE_URL must be a PostgreSQL connection URL")
        try:
            parsed = make_url(raw)
        except ArgumentError:
            raise ValueError("DATABASE_URL must be a PostgreSQL connection URL") from None
        if parsed.drivername not in {"postgresql", "postgresql+psycopg"}:
            raise ValueError("Only PostgreSQL with psycopg is supported")
        if not parsed.host or not parsed.database:
            raise ValueError("PostgreSQL host and database are required")
        return SecretStr(raw)

    @model_validator(mode="after")
    def foundation_invariants(self) -> Self:
        if self.trading_mode == TradingMode.LIVE:
            raise ValueError("LIVE mode is unavailable in Phase 1")
        if self.trading_enabled or self.live_trading_enabled:
            raise ValueError("Trading enable is unavailable in Phase 1")
        if self.kis_paper_transport_enabled:
            if self.app_env != AppEnvironment.PAPER:
                raise ValueError("KIS PAPER read transport requires APP_ENV=PAPER")
            paper_credentials = (
                self.kis_paper_app_key,
                self.kis_paper_app_secret,
                self.kis_paper_account_number,
                self.kis_paper_account_product_code,
            )
            if any(value is None for value in paper_credentials):
                raise ValueError("KIS PAPER read transport requires explicit PAPER credentials")
        if self.git_sha != "unknown-local":
            if len(self.git_sha) != 40 or any(c not in "0123456789abcdef" for c in self.git_sha):
                raise ValueError("GIT_SHA must be a complete lowercase Git commit SHA")
        elif self.app_env in {AppEnvironment.PAPER, AppEnvironment.PRODUCTION}:
            raise ValueError("A real GIT_SHA is required outside local/development")
        return self


def load_settings() -> Settings:
    return Settings()
