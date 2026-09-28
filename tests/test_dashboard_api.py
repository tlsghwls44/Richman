from __future__ import annotations

from typing import Any
from unittest.mock import MagicMock

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.engine import Engine
from sqlalchemy.exc import OperationalError

from core.config import AppEnvironment, Settings
from core.read_models.dashboard import DashboardSummary, PublicationMetadata
from services.api.main import create_app, get_database, get_read_session


def _local_client(app: Any) -> TestClient:
    return TestClient(app, client=("127.0.0.1", 43120))


def test_system_status_exposes_safe_runtime_metadata_and_fixed_gates() -> None:
    settings = Settings(
        git_sha="a" * 40,
        kis_paper_app_key="TEST_ONLY_KIS_KEY",
        kis_paper_app_secret="TEST_ONLY_KIS_SECRET",
    )
    app = create_app(settings)
    engine = create_engine("sqlite://")
    app.dependency_overrides[get_database] = lambda: engine

    try:
        with _local_client(app) as client:
            response = client.get("/api/v1/system/status")
        assert response.status_code == 200
        assert response.headers["cache-control"] == "no-store"
        assert response.headers["x-request-id"]
        assert response.json() == {
            "application_name": "richman-api",
            "application_version": "0.1.0",
            "git_sha": "a" * 40,
            "environment": "LOCAL",
            "trading_mode": "PAPER",
            "database_status": "connected",
            "readiness": {
                "pit_dataset_ready": "NO",
                "backtest_grade_ready": "NO",
                "paper_ready": "NO",
                "live_ready": "NO",
                "real_kis_connectivity_verified": "NO",
            },
        }
        assert "TEST_ONLY_KIS_KEY" not in response.text
        assert "TEST_ONLY_KIS_SECRET" not in response.text
    finally:
        engine.dispose()


def test_system_status_reports_database_failure_as_503_without_exception_text(
    monkeypatch: Any,
) -> None:
    app = create_app(Settings())
    engine = MagicMock(spec=Engine)
    app.dependency_overrides[get_database] = lambda: engine
    monkeypatch.setattr(
        "services.api.main.database_is_ready",
        MagicMock(side_effect=OperationalError("SELECT 1", {}, Exception("TEST_ONLY_DSN"))),
    )

    with _local_client(app) as client:
        response = client.get("/api/v1/system/status")

    assert response.status_code == 503
    assert response.json()["database_status"] == "unavailable"
    assert response.json()["readiness"]["real_kis_connectivity_verified"] == "NO"
    assert "TEST_ONLY_DSN" not in response.text


def test_dashboard_summary_returns_bounded_metadata(monkeypatch: Any) -> None:
    app = create_app(Settings())
    summary = DashboardSummary(
        publications=(
            PublicationMetadata(
                domain="UNIVERSE",
                status="AVAILABLE",
                as_of_date="2026-09-25",
                published_at="2026-09-25T08:00:00Z",
                exact_sha256="b" * 64,
                result_grade="BOUNDED_RESEARCH",
            ),
        )
    )
    app.dependency_overrides[get_read_session] = lambda: object()
    monkeypatch.setattr("services.api.main.get_dashboard_summary", lambda _session: summary)

    with _local_client(app) as client:
        response = client.get("/api/v1/dashboard/summary")

    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    assert response.json()["publications"][0]["exact_sha256"] == "b" * 64


def test_summary_database_not_configured_is_sanitized_503() -> None:
    with _local_client(create_app(Settings())) as client:
        response = client.get("/api/v1/dashboard/summary")

    assert response.status_code == 503
    assert response.json()["error"]["code"] == "DATABASE_NOT_CONFIGURED"
    assert response.json()["error"]["request_id"] == response.headers["x-request-id"]
    assert "DATABASE_URL" not in response.text


def test_private_product_routes_fail_closed_outside_local_development() -> None:
    app = create_app(Settings(app_env=AppEnvironment.PAPER, git_sha="c" * 40))

    with _local_client(app) as client:
        status = client.get("/api/v1/system/status")
        summary = client.get("/api/v1/dashboard/summary")

    assert status.status_code == summary.status_code == 404
    assert status.json()["error"]["code"] == "NOT_FOUND"
    assert "database_status" not in status.json()


def test_private_product_routes_reject_remote_peer_even_in_development() -> None:
    app = create_app(Settings(app_env=AppEnvironment.DEVELOPMENT))
    client = TestClient(app, client=("203.0.113.20", 50000))

    status = client.get("/api/v1/system/status")
    summary = client.get("/api/v1/dashboard/summary")

    assert status.status_code == summary.status_code == 404
    assert status.json()["error"]["code"] == "NOT_FOUND"


def test_summary_database_errors_are_sanitized_with_request_id(monkeypatch: Any) -> None:
    app = create_app(Settings())
    app.dependency_overrides[get_read_session] = lambda: object()
    monkeypatch.setattr(
        "services.api.main.get_dashboard_summary",
        MagicMock(side_effect=OperationalError("SELECT secret", {}, Exception("TEST_ONLY_HOST"))),
    )

    with _local_client(app) as client:
        response = client.get("/api/v1/dashboard/summary")

    assert response.status_code == 503
    assert response.json()["error"]["code"] == "DATABASE_UNAVAILABLE"
    assert response.json()["error"]["request_id"] == response.headers["x-request-id"]
    assert "TEST_ONLY_HOST" not in response.text
    assert "SELECT secret" not in response.text
