import pytest
from pydantic import ValidationError

from core.config import AppEnvironment, Settings, TradingMode, load_settings


def test_safe_defaults() -> None:
    config = Settings()
    assert config.app_env == AppEnvironment.LOCAL
    assert config.trading_mode == TradingMode.PAPER
    assert config.trading_enabled is False
    assert config.live_trading_enabled is False
    assert config.database_url is None
    assert config.git_sha == "unknown-local"


@pytest.mark.parametrize("environment", list(AppEnvironment))
def test_live_rejected_in_every_environment(environment: AppEnvironment) -> None:
    with pytest.raises(ValidationError, match="LIVE mode is unavailable"):
        Settings(app_env=environment, trading_mode=TradingMode.LIVE)


@pytest.mark.parametrize("field", ["trading_enabled", "live_trading_enabled"])
def test_trading_enable_fields_are_directly_rejected(field: str) -> None:
    with pytest.raises(ValidationError, match="Trading enable is unavailable"):
        Settings(**{field: True})


@pytest.mark.parametrize("key", ["TRADING_ENABLED", "LIVE_TRADING_ENABLED"])
@pytest.mark.parametrize("value", ["true", "TRUE", "1", "yes", "on", "invalid"])
def test_enable_and_ambiguous_flags_rejected(
    monkeypatch: pytest.MonkeyPatch, key: str, value: str
) -> None:
    monkeypatch.setenv(key, value)
    with pytest.raises(ValidationError):
        load_settings()


def test_environment_is_normalized_and_backtest_has_no_enable(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("APP_ENV", "development")
    monkeypatch.setenv("TRADING_MODE", "backtest")
    config = load_settings()
    assert config.app_env == AppEnvironment.DEVELOPMENT
    assert config.trading_mode == TradingMode.BACKTEST
    assert config.trading_enabled is False


@pytest.mark.parametrize("value", ["", "deadbeef", "made-up-sha", "X" * 40])
def test_false_git_identity_rejected(value: str) -> None:
    with pytest.raises(ValidationError):
        Settings(git_sha=value)


def test_deployed_identity_requires_full_sha() -> None:
    with pytest.raises(ValidationError):
        Settings(app_env=AppEnvironment.PAPER)
    assert Settings(app_env=AppEnvironment.PAPER, git_sha="a" * 40).git_sha == "a" * 40


def test_non_postgres_and_secret_error_are_rejected(monkeypatch: pytest.MonkeyPatch) -> None:
    marker = "TEST_ONLY_SENSITIVE_VALUE"
    monkeypatch.setenv("DATABASE_URL", "sqlite:///" + marker)
    with pytest.raises(ValidationError) as exc:
        load_settings()
    assert marker not in str(exc.value)


def test_dsn_hidden_from_repr(monkeypatch: pytest.MonkeyPatch) -> None:
    marker = "TEST_ONLY_SENSITIVE_VALUE"
    monkeypatch.setenv("DATABASE_URL", "postgresql://test:" + marker + "@localhost/test")
    config = load_settings()
    assert marker not in repr(config)
    assert marker not in config.model_dump_json()


def test_configuration_is_immutable() -> None:
    config = Settings()
    with pytest.raises(ValidationError):
        config.live_trading_enabled = True
