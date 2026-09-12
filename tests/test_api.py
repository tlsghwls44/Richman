import importlib
import json
import logging
from typing import Any, cast
from unittest.mock import MagicMock

from fastapi.testclient import TestClient
from sqlalchemy import Engine
from sqlalchemy.exc import OperationalError

from core.config import Settings
from core.logging import JsonFormatter
from services.api.main import create_app, get_database


def test_application_import() -> None:
    module = importlib.import_module("services.api.main")
    assert callable(module.create_app)


def test_liveness_and_missing_database_readiness() -> None:
    with TestClient(create_app(Settings())) as client:
        assert client.get("/health/live").json() == {"status": "alive"}
        ready = client.get("/health/ready")
        assert ready.status_code == 503
        assert ready.json() == {"status": "not_ready", "database": "not_configured"}
        assert ready.headers["cache-control"] == "no-store"


def test_version_identity_and_no_trading_routes() -> None:
    sha = "b" * 40
    with TestClient(create_app(Settings(git_sha=sha))) as client:
        response = client.get("/version")
        assert response.status_code == 200
        assert response.json() == {
            "application_name": "richman-api",
            "application_version": "0.1.0",
            "git_sha": sha,
            "environment": "LOCAL",
            "trading_mode": "PAPER",
            "trading_enabled": False,
            "live_trading_enabled": False,
        }
        assert client.post("/orders", json={}).status_code == 404
        assert client.post("/trading/enable").status_code == 404


def test_database_error_is_sanitized() -> None:
    application = create_app(Settings())
    engine = MagicMock(spec=Engine)
    engine.connect.side_effect = OperationalError(
        "SELECT 1", {}, Exception("TEST_ONLY_PRIVATE_DSN")
    )
    application.dependency_overrides[get_database] = lambda: cast(Engine, engine)
    with TestClient(application) as client:
        response = client.get("/health/ready")
        assert response.status_code == 503
        assert response.json()["database"] == "unavailable"
        assert "TEST_ONLY_PRIVATE_DSN" not in response.text


def test_structured_logging_never_serializes_credentials_or_exception_text() -> None:
    config = Settings()
    formatter = JsonFormatter(config)
    record = logging.LogRecord("richman", logging.INFO, "", 0, "application_start", (), None)
    parsed: dict[str, Any] = json.loads(formatter.format(record))
    assert parsed["message"] == "application_start"
    assert parsed["service"] == "richman-api"
    assert parsed["environment"] == "LOCAL"
    assert parsed["git_sha"] == "unknown-local"
    assert parsed["timestamp"].endswith("+00:00")

    marker = "TEST_ONLY_PRIVATE_TOKEN"
    record.msg = "Bearer " + marker
    record.private_key = marker
    rendered = formatter.format(record)
    assert marker not in rendered
    assert json.loads(rendered)["message"] == "unstructured_message_redacted"
