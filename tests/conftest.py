"""Tests never consume the operator's local environment or .env file."""

import pytest


@pytest.fixture(autouse=True)
def isolated_configuration(monkeypatch: pytest.MonkeyPatch, tmp_path: object) -> None:
    from pathlib import Path

    monkeypatch.chdir(Path(str(tmp_path)))
    for name in (
        "APP_ENV",
        "TRADING_MODE",
        "TRADING_ENABLED",
        "LIVE_TRADING_ENABLED",
        "DATABASE_URL",
        "APPLICATION_VERSION",
        "APPLICATION_NAME",
        "GIT_SHA",
        "LOG_LEVEL",
    ):
        monkeypatch.delenv(name, raising=False)
