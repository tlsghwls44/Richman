from __future__ import annotations

from datetime import UTC, date, datetime
from hashlib import sha256
from types import SimpleNamespace
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError
from sqlalchemy.dialects import postgresql

from core.config import Settings
from core.market_data.canonical import canonical_json_bytes
from core.market_data.factors import FACTOR_SET_V1, FactorObservation
from core.market_data.krx_normalization import KrxMarket
from core.market_data.sector_regime import (
    ExactSectorRegimeRational,
    SectorExposure,
    SectorThresholdStatus,
)
from core.read_models import research_factors, research_sector_regime
from core.read_models.research_common import (
    ExactRationalValue,
    ResearchIntegrityError,
    ResearchNotFound,
    SignedExactRationalValue,
)
from core.read_models.research_factors import FactorDetail, FactorHistory, FactorObservationPage
from core.read_models.research_rankings import RankingEntryValue
from core.read_models.research_sector_regime import SectorDetail, SectorHistory
from services.api.main import create_app, get_read_session

FACTOR_SHA = "a" * 64
SECTOR_SHA = "b" * 64
RANKING_SHA = "c" * 64


@pytest.mark.parametrize(
    ("numerator", "denominator"),
    [("0", "1"), ("1", "3"), ("-1", "3")],
)
def test_signed_rational_accepts_canonical_positive_zero_and_negative_values(
    numerator: str, denominator: str
) -> None:
    value = SignedExactRationalValue(numerator=numerator, denominator=denominator)
    assert (value.numerator, value.denominator) == (numerator, denominator)


@pytest.mark.parametrize(
    ("numerator", "denominator"),
    [("-0", "1"), ("01", "1"), ("-01", "1"), ("+1", "1"), ("1", "0"), ("2", "4")],
)
def test_signed_rational_rejects_noncanonical_values(numerator: str, denominator: str) -> None:
    with pytest.raises(ValidationError):
        SignedExactRationalValue(numerator=numerator, denominator=denominator)


def test_unsigned_ranking_and_exposure_rationals_still_reject_negative_values() -> None:
    with pytest.raises(ValidationError):
        ExactRationalValue(numerator="-1", denominator="3")
    with pytest.raises(ValidationError):
        RankingEntryValue.model_validate(
            {
                "rank": "1",
                "market": "KOSPI",
                "short_code": "000001",
                "standard_code": None,
                "composite_score": {"numerator": "-1", "denominator": "3"},
                "factor_contributions": [],
            }
        )
    with pytest.raises(ValidationError):
        research_sector_regime.SectorExposureValue.model_validate(
            {
                "source_sector_label": "Opaque label",
                "member_count": "1",
                "member_share": {"numerator": "-1", "denominator": "3"},
                "threshold": {"numerator": "0", "denominator": "1"},
                "threshold_status": "AT_OR_BELOW_THRESHOLD",
            }
        )


def _factor_observations() -> tuple[FactorObservation, ...]:
    observations: list[FactorObservation] = []
    for code in ("000001", "000002"):
        for factor in FACTOR_SET_V1.factors:
            observations.append(
                FactorObservation(
                    as_of_date=date(2026, 9, 25),
                    market=KrxMarket.KOSPI,
                    short_code=code,
                    standard_code=f"KR7{code}000001",
                    factor_id=factor.factor_id,
                    factor_version=factor.factor_version,
                    factor_definition_sha256=factor.factor_definition_sha256,
                    source_metric=factor.source_metric,
                    raw_value=9_007_199_254_740_993_123,
                    research_run_id=uuid4(),
                    input_pin_sha256="1" * 64,
                    universe_id="universe.synthetic",
                    universe_version="v1",
                    universe_sha256="2" * 64,
                    universe_decision_sha256="3" * 64,
                    source_evidence_sha256="4" * 64,
                )
            )
    return tuple(observations)


def test_factor_observation_pages_preserve_large_raw_values_and_bind_cursor(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    observations = _factor_observations()
    monkeypatch.setattr(research_factors, "_factor_rows", lambda *_args, **_kwargs: [{}])
    monkeypatch.setattr(
        research_factors,
        "_verify_factor_authority",
        lambda *_args: (None, SimpleNamespace(observations=observations)),
    )

    first = research_factors.get_factor_observations(object(), FACTOR_SHA, limit=2)  # type: ignore[arg-type]
    assert len(first.items) == 2
    assert first.items[0].raw_value == "9007199254740993123"
    assert first.items[0].unit in {"KRW", "SHARES"}
    assert first.next_cursor is not None

    second = research_factors.get_factor_observations(
        object(), FACTOR_SHA, limit=2, cursor=first.next_cursor
    )  # type: ignore[arg-type]
    assert len(second.items) == 2
    assert second.items[0].short_code == "000001"
    assert second.items[0].factor_id != first.items[-1].factor_id

    with pytest.raises(ValueError):
        research_factors.get_factor_observations(
            object(), FACTOR_SHA, limit=2, cursor=first.next_cursor, market="KOSPI"
        )  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        research_factors.get_factor_observations(
            object(), "d" * 64, limit=2, cursor=first.next_cursor
        )  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        research_factors.get_factor_observations(
            object(), FACTOR_SHA, limit=2, cursor=f"{first.next_cursor}!"
        )  # type: ignore[arg-type]
    selected = research_factors.get_factor_observations(
        object(),
        FACTOR_SHA,
        market="KOSPI",
        short_code="000002",
        factor_id="SIZE_MARKET_CAP_RAW",
    )  # type: ignore[arg-type]
    assert len(selected.items) == 1
    assert selected.items[0].short_code == "000002"
    assert selected.items[0].factor_id == "SIZE_MARKET_CAP_RAW"


def test_factor_and_sector_history_use_bounded_filters_and_reject_bad_exact_sha(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    factor_calls: list[dict[str, object]] = []
    sector_calls: list[dict[str, object]] = []
    monkeypatch.setattr(
        research_factors,
        "_factor_rows",
        lambda _session, **kwargs: factor_calls.append(kwargs) or [],
    )
    monkeypatch.setattr(
        research_sector_regime,
        "_sector_rows",
        lambda _session, **kwargs: sector_calls.append(kwargs) or [],
    )

    assert research_factors.get_factor_history(object()).items == ()  # type: ignore[arg-type]
    assert factor_calls[-1] == {
        "limit": 25,
        "factor_set_id": None,
        "factor_set_version": None,
        "universe_sha256": None,
        "as_of_date": None,
    }
    assert research_sector_regime.get_sector_regime_history(object()).items == ()  # type: ignore[arg-type]
    assert sector_calls[-1] == {
        "limit": 25,
        "definition_id": None,
        "definition_version": None,
        "ranking_snapshot_sha256": None,
        "as_of_date": None,
    }
    research_factors.get_factor_history(
        object(),
        limit=50,
        factor_set_id="raw-market-observations",
        factor_set_version="v1",
        universe_sha256="d" * 64,
        as_of_date=date(2026, 9, 25),
    )  # type: ignore[arg-type]
    assert factor_calls[-1]["limit"] == 50
    assert factor_calls[-1]["factor_set_id"] == "raw-market-observations"
    research_sector_regime.get_sector_regime_history(
        object(),
        limit=50,
        definition_id="source-sector-breadth",
        definition_version="v1",
        ranking_snapshot_sha256=RANKING_SHA,
        as_of_date=date(2026, 9, 25),
    )  # type: ignore[arg-type]
    assert sector_calls[-1]["limit"] == 50
    assert sector_calls[-1]["ranking_snapshot_sha256"] == RANKING_SHA
    for history in (
        research_factors.get_factor_history,
        research_sector_regime.get_sector_regime_history,
    ):
        with pytest.raises(ValueError):
            history(object(), limit=51)  # type: ignore[arg-type]
    for detail in (
        research_factors.get_factor_detail,
        research_sector_regime.get_sector_regime_detail,
    ):
        with pytest.raises(ValueError):
            detail(object(), "A" * 64)  # type: ignore[arg-type]


def test_history_sql_filters_published_rows_and_uses_stable_order() -> None:
    class EmptyMappings:
        def mappings(self):
            return self

        def all(self):
            return []

    class RecordingSession:
        statement = None

        def execute(self, statement):
            self.statement = statement
            return EmptyMappings()

    factor_session = RecordingSession()
    research_factors._factor_rows(
        factor_session,  # type: ignore[arg-type]
        limit=50,
        factor_set_id="raw-market-observations",
        factor_set_version="v1",
        universe_sha256="d" * 64,
        as_of_date=date(2026, 9, 25),
    )
    factor_sql = str(
        factor_session.statement.compile(
            dialect=postgresql.dialect(), compile_kwargs={"literal_binds": True}
        )
    )
    assert "factor_snapshots.publication_state = 'PUBLISHED'" in factor_sql
    assert "factor_snapshots.factor_set_id = 'raw-market-observations'" in factor_sql
    assert "factor_snapshots.factor_set_version = 'v1'" in factor_sql
    assert "factor_snapshots.universe_sha256 = '" + "d" * 64 + "'" in factor_sql
    assert "factor_snapshots.as_of_date = '2026-09-25'" in factor_sql
    assert "factor_snapshot_sha256 ASC" in factor_sql
    assert "LIMIT 50" in factor_sql

    sector_session = RecordingSession()
    research_sector_regime._sector_rows(
        sector_session,  # type: ignore[arg-type]
        limit=50,
        definition_id="source-sector-breadth",
        definition_version="v1",
        ranking_snapshot_sha256=RANKING_SHA,
        as_of_date=date(2026, 9, 25),
    )
    sector_sql = str(
        sector_session.statement.compile(
            dialect=postgresql.dialect(), compile_kwargs={"literal_binds": True}
        )
    )
    assert "sector_regime_snapshots.publication_state = 'PUBLISHED'" in sector_sql
    assert "sector_regime_snapshots.definition_id = 'source-sector-breadth'" in sector_sql
    assert "sector_regime_snapshots.definition_version = 'v1'" in sector_sql
    assert f"sector_regime_snapshots.ranking_snapshot_sha256 = '{RANKING_SHA}'" in sector_sql
    assert "sector_regime_snapshots.as_of_date = '2026-09-25'" in sector_sql
    assert "sector_regime_snapshot_sha256 ASC" in sector_sql
    assert "LIMIT 50" in sector_sql


def test_factor_exact_authority_requires_full_included_universe_coverage(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    observations = _factor_observations()
    decisions = tuple(
        SimpleNamespace(
            market=SimpleNamespace(value="KOSPI"),
            short_code=items[0].short_code,
            status=SimpleNamespace(value="INCLUDED"),
            standard_code=items[0].standard_code,
            decision_sha256=items[0].universe_decision_sha256,
            evidence_sha256=items[0].source_evidence_sha256,
        )
        for code in ("000001", "000002")
        for items in ([item for item in observations if item.short_code == code],)
    )
    monkeypatch.setattr(research_factors, "datasets_displayable", lambda *_args, **_kwargs: True)
    monkeypatch.setattr(research_factors, "_dataset_manifest_valid", lambda *_args, **_kwargs: True)
    monkeypatch.setattr(research_factors, "_get_universe_row", lambda *_args, **_kwargs: {})
    monkeypatch.setattr(research_factors, "_verify_universe_dataset_manifest", lambda *_args: None)
    monkeypatch.setattr(research_factors, "_universe_header", lambda *_args: None)
    monkeypatch.setattr(
        research_factors,
        "_verify_universe_snapshot",
        lambda *_args: (SimpleNamespace(decisions=decisions), decisions),
    )
    monkeypatch.setattr(research_factors, "_universe_dto", lambda *_args: None)
    current_observations = {"value": observations}
    monkeypatch.setattr(
        research_factors,
        "_factor_snapshot_integrity",
        lambda *_args: SimpleNamespace(observations=current_observations["value"]),
    )
    row = {
        "factor_factor_snapshot_sha256": FACTOR_SHA,
        "factor_universe_sha256": "d" * 64,
        "factor_publication_state": "PUBLISHED",
        "factor_published_at": datetime(2026, 9, 25, 8, 0, tzinfo=UTC),
        "factor_dataset_publication_state": "PUBLISHED",
        "universe_dataset_publication_state": "PUBLISHED",
        "factor_dataset_id": "factor.dataset",
        "factor_dataset_version": "v1",
        "universe_source_dataset_id": "universe.dataset",
        "universe_source_dataset_version": "v1",
        "factor_manifest_sha256": "1" * 64,
        "factor_dataset_manifest_sha256": "1" * 64,
        "universe_source_manifest_sha256": "2" * 64,
        "universe_dataset_manifest_sha256": "2" * 64,
        "factor_dataset_canonical_manifest": b"{}",
        "universe_dataset_canonical_manifest": b"{}",
        "factor_factor_set_id": FACTOR_SET_V1.factor_set_id,
        "factor_factor_set_version": FACTOR_SET_V1.factor_set_version,
        "factor_as_of_date": date(2026, 9, 25),
        "factor_bounded_grade": "BOUNDED_RESEARCH",
    }
    detail, _ = research_factors._verify_factor_authority(object(), row)  # type: ignore[arg-type]
    assert detail.snapshot_sha256 == FACTOR_SHA
    current_observations["value"] = observations[:3]
    with pytest.raises(ResearchIntegrityError, match="exactly cover"):
        research_factors._verify_factor_authority(object(), row)  # type: ignore[arg-type]


def test_factor_and_sector_rights_denial_and_publication_state_fail_closed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(research_factors, "datasets_displayable", lambda *_args, **_kwargs: False)
    factor_row = {
        "factor_factor_snapshot_sha256": FACTOR_SHA,
        "factor_universe_sha256": "d" * 64,
        "factor_publication_state": "DRAFT",
        "factor_published_at": None,
        "factor_dataset_publication_state": "PUBLISHED",
        "universe_dataset_publication_state": "PUBLISHED",
        "factor_dataset_id": "factor.dataset",
        "factor_dataset_version": "v1",
        "universe_source_dataset_id": "universe.dataset",
        "universe_source_dataset_version": "v1",
    }
    with pytest.raises(ResearchNotFound):
        research_factors._verify_factor_authority(object(), factor_row)  # type: ignore[arg-type]
    factor_row["factor_publication_state"] = "PUBLISHED"
    factor_row["factor_published_at"] = datetime(2026, 9, 25, 8, 0, tzinfo=UTC)
    with pytest.raises(ResearchNotFound):
        research_factors._verify_factor_authority(object(), factor_row)  # type: ignore[arg-type]

    manifest = b"{}"
    manifest_sha = sha256(manifest).hexdigest()
    monkeypatch.setattr(
        research_sector_regime, "datasets_displayable", lambda *_args, **_kwargs: False
    )
    sector_row = {
        "sector_sector_regime_snapshot_sha256": SECTOR_SHA,
        "sector_ranking_snapshot_sha256": RANKING_SHA,
        "sector_published_at": datetime(2026, 9, 25, 8, 0, tzinfo=UTC),
        "sector_dataset_publication_state": "PUBLISHED",
        "sector_manifest_sha256": manifest_sha,
        "sector_dataset_manifest_sha256": manifest_sha,
        "sector_dataset_canonical_manifest": manifest,
        "sector_dataset_id": "sector.dataset",
        "sector_dataset_version": "v1",
    }
    with pytest.raises(ResearchNotFound):
        research_sector_regime._verify_sector_authority(object(), sector_row)  # type: ignore[arg-type]


def test_sector_canonical_child_digest_corruption_fails_closed() -> None:
    child = SectorExposure(
        source_sector_label="Opaque label",
        member_count=1,
        member_share=ExactSectorRegimeRational(numerator=1, denominator=1),
        threshold=ExactSectorRegimeRational(numerator=1, denominator=2),
        threshold_status=SectorThresholdStatus.ABOVE_THRESHOLD,
    )
    valid = canonical_json_bytes({"exposure": child, "exposure_sha256": child.exposure_sha256})
    assert (
        research_sector_regime._parse_child(
            valid,
            wrapper_field="exposure",
            hash_field="exposure_sha256",
            contract=SectorExposure,
        )
        == child
    )
    corrupt = canonical_json_bytes({"exposure": child, "exposure_sha256": "0" * 64})
    with pytest.raises(ResearchIntegrityError):
        research_sector_regime._parse_child(
            corrupt,
            wrapper_field="exposure",
            hash_field="exposure_sha256",
            contract=SectorExposure,
        )


def _sector_children() -> tuple[tuple[SimpleNamespace, ...], tuple[SimpleNamespace, ...]]:
    assignments = tuple(
        SimpleNamespace(
            market=SimpleNamespace(value="KOSPI"),
            short_code=f"00000{index}",
            standard_code=f"KR700000000{index}",
            source_sector_label="  source / label  " if index == 1 else "Other source label",
            ranking_entry_sha256=RANKING_SHA,
        )
        for index in (1, 2)
    )
    exposures = tuple(
        SimpleNamespace(
            source_sector_label=label,
            member_count=1,
            member_share=SimpleNamespace(numerator=1, denominator=2),
            threshold=SimpleNamespace(numerator=1, denominator=2),
            threshold_status=SimpleNamespace(value="AT_OR_BELOW_THRESHOLD"),
        )
        for label in ("  source / label  ", "Other source label")
    )
    return assignments, exposures


def test_sector_assignment_and_composition_pages_keep_labels_and_bind_cursors(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    assignments, exposures = _sector_children()
    monkeypatch.setattr(research_sector_regime, "_sector_rows", lambda *_args, **_kwargs: [{}])
    monkeypatch.setattr(
        research_sector_regime,
        "_verify_sector_authority",
        lambda *_args: (None, None, assignments, exposures),
    )

    first = research_sector_regime.get_sector_regime_assignments(object(), SECTOR_SHA, limit=1)  # type: ignore[arg-type]
    assert len(first.items) == 1
    assert first.items[0].source_sector_label == "  source / label  "
    assert first.next_cursor is not None
    second = research_sector_regime.get_sector_regime_assignments(
        object(), SECTOR_SHA, limit=1, cursor=first.next_cursor
    )  # type: ignore[arg-type]
    assert second.items[0].short_code == "000002"
    with pytest.raises(ValueError):
        research_sector_regime.get_sector_regime_assignments(
            object(), SECTOR_SHA, limit=1, cursor=first.next_cursor, market="KOSPI"
        )  # type: ignore[arg-type]
    exact_label = research_sector_regime.get_sector_regime_assignments(
        object(), SECTOR_SHA, limit=1, source_sector_label="  source / label  "
    )  # type: ignore[arg-type]
    assert len(exact_label.items) == 1
    assert exact_label.items[0].source_sector_label == "  source / label  "
    with pytest.raises(ValueError):
        research_sector_regime.get_sector_regime_assignments(
            object(), SECTOR_SHA, limit=1, cursor=f"{first.next_cursor}!"
        )  # type: ignore[arg-type]

    composition = research_sector_regime.get_sector_regime_exposures(object(), SECTOR_SHA, limit=1)  # type: ignore[arg-type]
    assert composition.items[0].source_sector_label == "  source / label  "
    assert composition.items[0].member_share == ExactRationalValue(numerator="1", denominator="2")
    exact_exposure_label = research_sector_regime.get_sector_regime_exposures(
        object(), SECTOR_SHA, limit=1, source_sector_label="  source / label  "
    )  # type: ignore[arg-type]
    assert len(exact_exposure_label.items) == 1
    assert exact_exposure_label.items[0].source_sector_label == "  source / label  "
    with pytest.raises(ValueError):
        research_sector_regime.get_sector_regime_exposures(
            object(),
            SECTOR_SHA,
            limit=1,
            cursor=composition.next_cursor,
            source_sector_label="Other source label",
        )  # type: ignore[arg-type]


def test_factor_and_sector_api_routes_share_local_read_session_and_stay_get_only(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    timestamp = datetime(2026, 9, 25, 8, 0, tzinfo=UTC)
    factor_detail = FactorDetail(
        snapshot_sha256=FACTOR_SHA,
        factor_set_id="raw-market-observations",
        factor_set_version="v1",
        as_of_date=date(2026, 9, 25),
        published_at=timestamp,
        universe_snapshot_sha256="d" * 64,
        bounded_grade="BOUNDED_RESEARCH",
        dataset_id="dataset.test",
        dataset_version="v1",
        manifest_sha256="e" * 64,
    )
    sector_detail = SectorDetail(
        sector_regime_snapshot_sha256=SECTOR_SHA,
        ranking_snapshot_sha256=RANKING_SHA,
        definition_id="source-sector-breadth",
        definition_version="v1",
        definition_sha256="d" * 64,
        as_of_date=date(2026, 9, 25),
        published_at=timestamp,
        result_grade="BOUNDED_SECTOR_REGIME_RESEARCH",
        dataset_id="dataset.test",
        dataset_version="v1",
        manifest_sha256="e" * 64,
        breadth=research_sector_regime.SectorBreadthSummaryValue(
            advancing_count="0",
            unchanged_count="1",
            declining_count="2",
            net_breadth=SignedExactRationalValue(numerator="-1", denominator="3"),
            positive_threshold=ExactRationalValue(numerator="1", denominator="3"),
            negative_threshold=SignedExactRationalValue(numerator="-1", denominator="3"),
            regime_classification="NEGATIVE_BREADTH",
        ),
    )
    assignment_page = research_sector_regime.SectorAssignmentPage(items=(), next_cursor=None)
    exposure_page = research_sector_regime.SectorExposurePage(items=(), next_cursor=None)
    sentinel = object()
    session_calls: list[object] = []
    service_calls: list[object] = []

    def bind_service(model: object):
        def service(session: object, *_args: object, **_kwargs: object) -> object:
            service_calls.append(session)
            return model

        return service

    app = create_app(Settings())
    app.dependency_overrides[get_read_session] = lambda: session_calls.append(sentinel) or sentinel
    monkeypatch.setattr(
        "services.api.main.get_factor_history", bind_service(FactorHistory(items=()))
    )
    monkeypatch.setattr("services.api.main.get_factor_detail", bind_service(factor_detail))
    monkeypatch.setattr(
        "services.api.main.get_factor_observations",
        bind_service(FactorObservationPage(items=(), next_cursor=None)),
    )
    monkeypatch.setattr(
        "services.api.main.get_sector_regime_history", bind_service(SectorHistory(items=()))
    )
    monkeypatch.setattr("services.api.main.get_sector_regime_detail", bind_service(sector_detail))
    monkeypatch.setattr(
        "services.api.main.get_sector_regime_assignments", bind_service(assignment_page)
    )
    monkeypatch.setattr(
        "services.api.main.get_sector_regime_exposures", bind_service(exposure_page)
    )

    with TestClient(app, client=("127.0.0.1", 43121)) as client:
        responses = [
            client.get("/api/v1/research/factor-snapshots?limit=50"),
            client.get(f"/api/v1/research/factor-snapshots/{FACTOR_SHA}"),
            client.get(f"/api/v1/research/factor-snapshots/{FACTOR_SHA}/observations?limit=100"),
            client.get("/api/v1/research/sector-regime-snapshots?limit=50"),
            client.get(f"/api/v1/research/sector-regime-snapshots/{SECTOR_SHA}"),
            client.get(
                f"/api/v1/research/sector-regime-snapshots/{SECTOR_SHA}/assignments?limit=100"
            ),
            client.get(
                f"/api/v1/research/sector-regime-snapshots/{SECTOR_SHA}/exposures?limit=100"
            ),
        ]
        malformed = client.get("/api/v1/research/factor-snapshots/" + "A" * 64)
        out_of_range = client.get("/api/v1/research/sector-regime-snapshots?limit=51")
        put = client.put("/api/v1/research/factor-snapshots")
    assert [response.status_code for response in responses] == [200] * 7
    assert all(response.headers["cache-control"] == "no-store" for response in responses)
    assert all(response.headers["x-request-id"] for response in responses)
    assert len(service_calls) == 7
    assert len(session_calls) >= len(service_calls)
    assert all(session is sentinel for session in service_calls)
    assert malformed.status_code == out_of_range.status_code == 422
    assert put.status_code == 405

    with TestClient(app, client=("192.0.2.44", 43121)) as remote_client:
        remote = remote_client.get("/api/v1/research/factor-snapshots?limit=1")
    assert remote.status_code == 404
    assert len(service_calls) == 7
