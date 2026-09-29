from __future__ import annotations

import os
from ipaddress import ip_address
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.engine import make_url

from core.config import Settings
from core.read_models.research import (
    FactorHistory,
    RankingDetail,
    RankingEntryPage,
    RankingHistory,
    ResearchNotFound,
    SectorHistory,
    UniverseHistory,
    UniverseMembershipPage,
)
from services.api.main import create_app, get_read_session


def _client(app: Any, peer: str = "127.0.0.1") -> TestClient:
    return TestClient(app, client=(peer, 43121))


def test_research_read_routes_use_local_scope_and_shared_read_session(monkeypatch: Any) -> None:
    app = create_app(Settings())
    calls: list[str] = []
    app.dependency_overrides[get_read_session] = lambda: calls.append("session") or object()
    monkeypatch.setattr(
        "services.api.main.get_universe_history",
        lambda _session, **_kwargs: UniverseHistory(items=()),
    )
    monkeypatch.setattr(
        "services.api.main.get_universe_detail",
        lambda _session, _sha: (_ for _ in ()).throw(ResearchNotFound()),
    )
    monkeypatch.setattr(
        "services.api.main.get_universe_memberships",
        lambda _session, _sha, **_kwargs: UniverseMembershipPage(items=(), next_cursor=None),
    )
    monkeypatch.setattr(
        "services.api.main.get_ranking_history",
        lambda _session, **_kwargs: RankingHistory(items=()),
    )
    monkeypatch.setattr(
        "services.api.main.get_ranking_detail",
        lambda _session, _sha: RankingDetail(
            snapshot_sha256="a" * 64,
            ranking_id="ranking.v1",
            ranking_version="v1",
            as_of_date="2026-09-25",
            published_at="2026-09-25T08:00:00Z",
            universe_snapshot_sha256="b" * 64,
            factor_snapshot_sha256="c" * 64,
            bounded_grade="BOUNDED_RESEARCH",
            ranking_definition_sha256="d" * 64,
            factor_set_id="raw-factors",
            factor_set_version="v1",
            dataset_id="dataset.test",
            dataset_version="v1",
            manifest_sha256="e" * 64,
            factor_dataset_id="dataset.test",
            factor_dataset_version="v1",
            factor_manifest_sha256="e" * 64,
            universe_dataset_id="dataset.test",
            universe_dataset_version="v1",
            universe_manifest_sha256="e" * 64,
        ),
    )
    monkeypatch.setattr(
        "services.api.main.get_ranking_entries",
        lambda _session, _sha, **_kwargs: RankingEntryPage(items=(), next_cursor=None),
    )

    with _client(app) as client:
        responses = [
            client.get("/api/v1/research/universes?limit=1"),
            client.get("/api/v1/research/universes/" + "a" * 64),
            client.get("/api/v1/research/universes/" + "a" * 64 + "/memberships?limit=1"),
            client.get("/api/v1/research/ranking-snapshots?limit=1"),
            client.get("/api/v1/research/ranking-snapshots/" + "a" * 64),
            client.get("/api/v1/research/ranking-snapshots/" + "a" * 64 + "/entries?limit=1"),
        ]
    assert [response.status_code for response in responses] == [200, 404, 200, 200, 200, 200]
    assert all(response.headers["cache-control"] == "no-store" for response in responses)
    assert all(response.headers["x-request-id"] for response in responses)
    assert len(calls) == 6

    with _client(app, "192.0.2.44") as remote_client:
        remote = remote_client.get("/api/v1/research/universes?limit=1")
    assert remote.status_code == 404
    assert remote.json()["error"]["code"] == "NOT_FOUND"
    assert len(calls) == 6


def test_research_sha_validation_and_safe_error_states(monkeypatch: Any) -> None:
    app = create_app(Settings())
    app.dependency_overrides[get_read_session] = lambda: object()
    with _client(app) as client:
        malformed = client.get("/api/v1/research/universes/" + "A" * 64)
    assert malformed.status_code == 422
    assert malformed.json()["error"]["code"] == "INVALID_REQUEST"
    assert "pattern" not in malformed.text.lower()

    monkeypatch.setattr(
        "services.api.main.get_universe_history",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(ResearchNotFound()),
    )
    with _client(app) as client:
        restricted = client.get("/api/v1/research/universes?limit=1")
    assert restricted.status_code == 404
    assert restricted.json()["error"]["code"] == "NOT_FOUND"
    assert "rights" not in restricted.text.lower()
    assert "policy" not in restricted.text.lower()


@pytest.mark.integration
def test_research_api_uses_real_postgres_read_only_transaction_without_mutation(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    database_url = os.environ.get("TEST_DATABASE_URL")
    if not database_url:
        pytest.skip("Set TEST_DATABASE_URL to a disposable non-production PostgreSQL database")
    parsed = make_url(database_url)
    host = parsed.host or ""
    database_name = (parsed.database or "").casefold()
    try:
        loopback = host.casefold() == "localhost" or ip_address(host).is_loopback
    except ValueError:
        loopback = False
    if (
        "supabase" in host.casefold()
        or not loopback
        or not any(marker in database_name for marker in ("test", "ci"))
    ):
        pytest.fail("Research integration requires a loopback test/CI PostgreSQL database")

    monkeypatch.setenv("DATABASE_URL", database_url)
    monkeypatch.setenv("APP_ENV", "DEVELOPMENT")
    from core.read_models.research_factors import get_factor_history
    from core.read_models.research_rankings import get_ranking_history
    from core.read_models.research_sector_regime import get_sector_regime_history
    from core.read_models.research_universes import get_universe_history

    observed: list[tuple[str, object]] = []

    def universe_read_only_probe(session: Any, **_kwargs: object) -> UniverseHistory:
        result = get_universe_history(session, limit=1)
        transaction_mode = session.execute(text("SHOW transaction_read_only")).scalar_one()
        assigned_transaction_id = session.execute(
            text("SELECT txid_current_if_assigned()")
        ).scalar_one()
        observed.append((str(transaction_mode), assigned_transaction_id))
        return result

    def ranking_read_only_probe(session: Any, **_kwargs: object) -> RankingHistory:
        result = get_ranking_history(session, limit=1)
        transaction_mode = session.execute(text("SHOW transaction_read_only")).scalar_one()
        assigned_transaction_id = session.execute(
            text("SELECT txid_current_if_assigned()")
        ).scalar_one()
        observed.append((str(transaction_mode), assigned_transaction_id))
        return result

    def factor_read_only_probe(session: Any, **_kwargs: object) -> FactorHistory:
        result = get_factor_history(session, limit=1)
        transaction_mode = session.execute(text("SHOW transaction_read_only")).scalar_one()
        assigned_transaction_id = session.execute(
            text("SELECT txid_current_if_assigned()")
        ).scalar_one()
        observed.append((str(transaction_mode), assigned_transaction_id))
        return result

    def sector_read_only_probe(session: Any, **_kwargs: object) -> SectorHistory:
        result = get_sector_regime_history(session, limit=1)
        transaction_mode = session.execute(text("SHOW transaction_read_only")).scalar_one()
        assigned_transaction_id = session.execute(
            text("SELECT txid_current_if_assigned()")
        ).scalar_one()
        observed.append((str(transaction_mode), assigned_transaction_id))
        return result

    app = create_app(Settings())
    monkeypatch.setattr("services.api.main.get_universe_history", universe_read_only_probe)
    monkeypatch.setattr("services.api.main.get_ranking_history", ranking_read_only_probe)
    monkeypatch.setattr("services.api.main.get_factor_history", factor_read_only_probe)
    monkeypatch.setattr("services.api.main.get_sector_regime_history", sector_read_only_probe)
    with _client(app) as client:
        universe_response = client.get("/api/v1/research/universes?limit=1")
        ranking_response = client.get("/api/v1/research/ranking-snapshots?limit=1")
        factor_response = client.get("/api/v1/research/factor-snapshots?limit=1")
        sector_response = client.get("/api/v1/research/sector-regime-snapshots?limit=1")

    assert universe_response.status_code == 200
    assert "items" in universe_response.json()
    assert ranking_response.status_code == 200
    assert "items" in ranking_response.json()
    assert factor_response.status_code == 200
    assert "items" in factor_response.json()
    assert sector_response.status_code == 200
    assert "items" in sector_response.json()
    assert observed == [("on", None)] * 4
