from __future__ import annotations

import base64
import hashlib
import json
from datetime import UTC, date, datetime, timedelta
from typing import Any
from uuid import uuid4

import pytest
from sqlalchemy.dialects import postgresql
from sqlalchemy.sql import Executable, Select

from core.market_data.canonical import canonical_json_bytes
from core.market_data.contracts import DatasetVersionRef, PinnedDatasetRef
from core.market_data.factors import FACTOR_SET_V1
from core.market_data.krx_normalization import KrxMarket
from core.market_data.ranking import (
    RANKING_DEFINITION_V1,
    ExactRational,
    ExactRationalScore,
    FactorContribution,
    FactorNormalizedScore,
    RankingDirection,
    RankingEntry,
    RankingSnapshot,
)
from core.market_data.universe import (
    UniverseDecisionEvidence,
    UniverseDecisionStatus,
    UniverseDefinition,
    UniverseMembershipDecision,
    UniverseReasonCode,
    UniverseRef,
    UniverseSnapshot,
)
from core.market_data.validation import (
    SYNTHETIC_NORMALIZATION_PURPOSE,
    SYNTHETIC_NORMALIZATION_STORAGE,
    SYNTHETIC_VALIDATION_PURPOSE,
    SYNTHETIC_VALIDATION_STORAGE,
)
from core.read_models.research import (
    RankingDetail,
    ResearchIntegrityError,
    ResearchNotFound,
    get_ranking_detail,
    get_ranking_entries,
    get_ranking_history,
    get_universe_detail,
    get_universe_history,
    get_universe_memberships,
)
from core.read_models.research_common import _cursor_decode, _cursor_encode
from core.read_models.research_ranking_validation import _ranking_rows
from core.read_models.research_rankings import _ranking_entry_dto
from core.read_models.rights import datasets_displayable


class MappingResult:
    def __init__(self, rows: list[dict[str, Any]] | None = None) -> None:
        self.rows = rows or []

    def mappings(self) -> MappingResult:
        return self

    def all(self) -> list[dict[str, Any]]:
        return self.rows

    def first(self) -> dict[str, Any] | None:
        return self.rows[0] if self.rows else None


class UniverseReadSession:
    def __init__(
        self,
        header: dict[str, Any] | None,
        decisions: list[dict[str, Any]],
        *,
        page_rows: list[list[dict[str, Any]]] | None = None,
        rights_rows: list[dict[str, Any]] | None = None,
    ) -> None:
        self.header = header
        self.decisions = decisions
        self.page_rows = list(page_rows or [])
        self.rights_rows = rights_rows if rights_rows is not None else [_rights_row()]
        self.page_call = 0
        self.statements: list[Select[Any]] = []

    def execute(self, statement: Executable) -> MappingResult:
        assert isinstance(statement, Select)
        self.statements.append(statement)
        sql = str(statement.compile(dialect=postgresql.dialect()))
        if "dataset_version_captures" in sql and "data_source_policy_versions" not in sql:
            assert self.header is not None
            return MappingResult(
                [
                    {
                        "dataset_id": self.header["source_dataset_id"],
                        "dataset_version": self.header["source_dataset_version"],
                    }
                ]
            )
        if "data_source_policy_versions" in sql:
            return MappingResult(self.rights_rows)
        if "universe_membership_decisions" in sql:
            keys = set(statement.selected_columns.keys())
            if "universe_id" in keys and "universe_version" in keys:
                return MappingResult(self.decisions)
            if self.page_rows:
                response = self.page_rows[min(self.page_call, len(self.page_rows) - 1)]
            else:
                response = self.decisions
            self.page_call += 1
            return MappingResult(response)
        if "universe_snapshots" in sql:
            return MappingResult([self.header] if self.header is not None else [])
        raise AssertionError(f"Unexpected SELECT in research read model: {sql}")


def _rights_row(*, status: str = "ACTIVE") -> dict[str, Any]:
    now = datetime.now(UTC)
    return {
        "source_key": "krx_open_api",
        "policy_version": "test.current",
        "license_status": status,
        "valid_from": now - timedelta(days=1),
        "valid_until": now + timedelta(days=1),
        "permitted_purposes": [
            SYNTHETIC_VALIDATION_PURPOSE,
            SYNTHETIC_NORMALIZATION_PURPOSE,
        ],
        "permitted_storage": [
            SYNTHETIC_VALIDATION_STORAGE,
            SYNTHETIC_NORMALIZATION_STORAGE,
        ],
        "retention_class": "synthetic.test",
        "purge_dependency": "test.end",
    }


def _universe_fixture() -> tuple[dict[str, Any], list[dict[str, Any]], UniverseSnapshot]:
    as_of = date(2026, 9, 25)
    manifest = canonical_json_bytes({"manifest": "synthetic accepted test"})
    manifest_sha = hashlib.sha256(manifest).hexdigest()
    pin = PinnedDatasetRef(
        dataset=DatasetVersionRef(dataset_id="dataset.synthetic", dataset_version="v1"),
        manifest_sha256=manifest_sha,
    )
    definition = UniverseDefinition(
        universe_id="universe.krx",
        universe_version="v1",
        pinned_dataset=pin,
        as_of_date=as_of,
        selected_markets=(KrxMarket.KOSPI, KrxMarket.KOSDAQ),
        rule_version="bounded-v1",
    )
    decisions: list[UniverseMembershipDecision] = []
    for index, (market, code, status, reasons) in enumerate(
        (
            (
                KrxMarket.KOSDAQ,
                "0003",
                UniverseDecisionStatus.INCLUDED,
                (UniverseReasonCode.INCLUDED_BOUNDED_RESEARCH_ELIGIBLE,),
            ),
            (
                KrxMarket.KOSPI,
                "0002",
                UniverseDecisionStatus.EXCLUDED,
                (UniverseReasonCode.BELOW_MIN_MARKET_CAP,),
            ),
            (
                KrxMarket.KOSPI,
                "0001",
                UniverseDecisionStatus.INCLUDED,
                (UniverseReasonCode.INCLUDED_BOUNDED_RESEARCH_ELIGIBLE,),
            ),
        )
    ):
        evidence = UniverseDecisionEvidence(
            pinned_dataset=pin,
            as_of_date=as_of,
            source_snapshot_sha256="b" * 64,
            daily_capture_id=uuid4(),
            daily_artifact_sha256=("c", "d", "e")[index] * 64,
            daily_row_sha256=("f", "0", "1")[index] * 64,
        )
        decisions.append(
            UniverseMembershipDecision(
                as_of_date=as_of,
                market=market,
                short_code=code,
                standard_code=f"STD{index}",
                status=status,
                reason_codes=reasons,
                evidence=evidence,
            )
        )
    snapshot = UniverseSnapshot(
        definition=definition,
        source_materialization_sha256="e" * 64,
        decisions=tuple(decisions),
    )
    child_rows = [
        {
            "universe_id": definition.universe_id,
            "universe_version": definition.universe_version,
            "as_of_date": decision.as_of_date,
            "market": decision.market.value,
            "short_code": decision.short_code,
            "standard_code": decision.standard_code,
            "status": decision.status.value,
            "reason_codes": [item.value for item in decision.reason_codes],
            "decision_sha256": decision.decision_sha256,
            "evidence_sha256": decision.evidence_sha256,
            "canonical_evidence": canonical_json_bytes(decision.evidence),
        }
        for decision in snapshot.decisions
    ]
    header = {
        "universe_id": definition.universe_id,
        "universe_version": definition.universe_version,
        "as_of_date": as_of,
        "source_dataset_id": pin.dataset.dataset_id,
        "source_dataset_version": pin.dataset.dataset_version,
        "source_manifest_sha256": manifest_sha,
        "source_materialization_sha256": snapshot.source_materialization_sha256,
        "selected_markets": [item.value for item in definition.selected_markets],
        "rule_version": definition.rule_version,
        "rule_config_sha256": definition.rule_config_sha256,
        "rule_config": canonical_json_bytes(definition.rule_configuration),
        "canonical_definition": canonical_json_bytes(definition),
        "universe_sha256": snapshot.universe_sha256,
        "included_count": snapshot.included_count,
        "excluded_count": snapshot.excluded_count,
        "publication_state": "PUBLISHED",
        "published_at": datetime(2026, 9, 25, 8, 0, tzinfo=UTC),
        "created_at": datetime(2026, 9, 25, 7, 0, tzinfo=UTC),
        "dataset_manifest_sha256": manifest_sha,
        "dataset_publication_state": "PUBLISHED",
        "dataset_canonical_manifest": manifest,
        "bounded_grade": "BOUNDED_RESEARCH",
    }
    return header, child_rows, snapshot


def test_universe_history_is_bounded_ordered_and_returns_only_allowlisted_metadata() -> None:
    header, children, snapshot = _universe_fixture()
    session = UniverseReadSession(header, children)

    result = get_universe_history(session, limit=5)  # type: ignore[arg-type]

    assert [item.snapshot_sha256 for item in result.items] == [snapshot.universe_sha256]
    item = result.items[0].model_dump(mode="json")
    assert item["included_count"] == "2"
    assert item["excluded_count"] == "1"
    assert item["market_scope"] == ["KOSDAQ", "KOSPI"]
    assert "canonical_definition" not in item
    history_statement = session.statements[0]
    sql = str(history_statement.compile(dialect=postgresql.dialect()))
    assert "universe_snapshots.as_of_date DESC" in sql
    assert "universe_snapshots.published_at DESC" in sql
    assert "universe_snapshots.universe_sha256 ASC" in sql
    assert all(isinstance(statement, Select) for statement in session.statements)


def test_universe_history_fails_closed_when_pinned_manifest_is_corrupt() -> None:
    header, children, _snapshot = _universe_fixture()
    header["dataset_canonical_manifest"] = b"not-canonical-json"
    session = UniverseReadSession(header, children)

    with pytest.raises(ResearchIntegrityError):
        get_universe_history(session, limit=5)  # type: ignore[arg-type]


def test_universe_exact_detail_checks_rights_and_manifest_without_exposing_evidence() -> None:
    header, children, snapshot = _universe_fixture()
    session = UniverseReadSession(header, children)

    detail = get_universe_detail(session, snapshot.universe_sha256)  # type: ignore[arg-type]

    assert detail.snapshot_sha256 == snapshot.universe_sha256
    assert detail.source_manifest_sha256 == header["source_manifest_sha256"]
    assert detail.included_count == "2"
    assert "capture" not in detail.model_dump_json().lower()
    assert all(
        "INSERT" not in str(statement.compile(dialect=postgresql.dialect())).upper()
        and "UPDATE" not in str(statement.compile(dialect=postgresql.dialect())).upper()
        and "DELETE" not in str(statement.compile(dialect=postgresql.dialect())).upper()
        for statement in session.statements
    )


def test_universe_memberships_use_keyset_cursor_and_keep_decision_fields_bounded() -> None:
    header, children, snapshot = _universe_fixture()
    ordered = sorted(children, key=lambda row: (row["market"], row["short_code"]))
    session = UniverseReadSession(header, ordered, page_rows=[ordered[:3], ordered[2:]])

    first_page = get_universe_memberships(
        session,
        snapshot.universe_sha256,
        limit=2,  # type: ignore[arg-type]
    )
    assert [(item.market, item.short_code) for item in first_page.items] == [
        ("KOSDAQ", "0003"),
        ("KOSPI", "0001"),
    ]
    assert first_page.next_cursor is not None
    assert "canonical_evidence" not in first_page.model_dump_json()
    assert "daily_capture_id" not in first_page.model_dump_json()

    second_page = get_universe_memberships(
        session,
        snapshot.universe_sha256,
        limit=2,
        cursor=first_page.next_cursor,
    )  # type: ignore[arg-type]
    assert [(item.market, item.short_code) for item in second_page.items] == [("KOSPI", "0002")]
    assert second_page.next_cursor is None
    page_sql = [
        str(statement.compile(dialect=postgresql.dialect()))
        for statement in session.statements
        if "universe_membership_decisions" in str(statement)
        and "canonical_evidence" in statement.selected_columns.keys()
        and "universe_id" not in statement.selected_columns.keys()
    ]
    assert all(
        "ORDER BY" in sql and "market_data.universe_membership_decisions.market" in sql
        for sql in page_sql
    )
    assert all(" OFFSET " not in sql.upper() for sql in page_sql)


def test_universe_membership_filters_and_cursor_binding_fail_closed() -> None:
    header, children, snapshot = _universe_fixture()
    excluded = next(row for row in children if row["status"] == "EXCLUDED")
    session = UniverseReadSession(header, children, page_rows=[[excluded]])
    filtered = get_universe_memberships(
        session,
        snapshot.universe_sha256,
        limit=5,
        status="excluded",
    )  # type: ignore[arg-type]
    assert len(filtered.items) == 1
    assert filtered.items[0].status == "EXCLUDED"
    page_sql = str(session.statements[-1].compile(dialect=postgresql.dialect()))
    assert "market_data.universe_membership_decisions.status =" in page_sql
    assert (
        "EXCLUDED" in session.statements[-1].compile(dialect=postgresql.dialect()).params.values()
    )

    cursor = _cursor_encode(
        snapshot.universe_sha256,
        {"market": None, "short_code": None, "status": None},
        ["KOSPI", "0001"],
    )
    with pytest.raises(ValueError):
        _cursor_decode(
            cursor,
            parent_sha="f" * 64,
            filters={"market": None, "short_code": None, "status": None},
            last_length=2,
        )
    with pytest.raises(ValueError):
        _cursor_decode(
            cursor,
            parent_sha=snapshot.universe_sha256,
            filters={"market": "KOSPI", "short_code": None, "status": None},
            last_length=2,
        )
    with pytest.raises(ValueError):
        _cursor_decode(
            "not-a-cursor!", parent_sha=snapshot.universe_sha256, filters={}, last_length=2
        )
    tampered_payload = json.dumps(
        {
            "v": True,
            "parent": snapshot.universe_sha256,
            "filters": {"market": None, "short_code": None, "status": None},
            "last": ["KOSPI", "0001"],
        },
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    tampered_cursor = base64.urlsafe_b64encode(tampered_payload).decode("ascii").rstrip("=")
    with pytest.raises(ValueError):
        _cursor_decode(
            tampered_cursor,
            parent_sha=snapshot.universe_sha256,
            filters={"market": None, "short_code": None, "status": None},
            last_length=2,
        )


def test_universe_missing_rights_exact_sha_and_corrupted_children_are_safe() -> None:
    header, children, snapshot = _universe_fixture()
    restricted = UniverseReadSession(header, children, rights_rows=[_rights_row(status="REVOKED")])
    with pytest.raises(ResearchNotFound):
        get_universe_detail(restricted, snapshot.universe_sha256)  # type: ignore[arg-type]

    missing = UniverseReadSession(None, [])
    with pytest.raises(ResearchNotFound):
        get_universe_detail(missing, "f" * 64)  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        get_universe_detail(missing, "A" * 64)  # type: ignore[arg-type]

    corrupted = [dict(children[0]), *children[1:]]
    corrupted[0]["decision_sha256"] = "0" * 64
    session = UniverseReadSession(header, corrupted)
    with pytest.raises(Exception, match="membership hash changed"):
        get_universe_detail(session, snapshot.universe_sha256)  # type: ignore[arg-type]


def _ranking_entry(
    market: KrxMarket,
    short_code: str,
    rank: int,
    *,
    positive: bool,
    large_raw_value: int,
) -> RankingEntry:
    contributions: list[FactorContribution] = []
    for definition in FACTOR_SET_V1.factors:
        score = (
            ExactRationalScore(numerator=1, denominator=2)
            if positive
            else ExactRationalScore(numerator=0, denominator=1)
        )
        normalized = FactorNormalizedScore(
            market=market,
            short_code=short_code,
            factor_id=definition.factor_id,
            factor_version=definition.factor_version,
            factor_definition_sha256=definition.factor_definition_sha256,
            raw_value=large_raw_value,
            normalized_score=score,
            direction=RankingDirection.HIGHER_IS_BETTER,
            source_factor_observation_sha256="9" * 64,
        )
        contributions.append(
            FactorContribution(
                normalized=normalized,
                weight=1,
                weighted_contribution=ExactRational(
                    numerator=score.numerator,
                    denominator=score.denominator,
                ),
            )
        )
    return RankingEntry(
        market=market,
        short_code=short_code,
        factor_snapshot_sha256="8" * 64,
        composite_score=ExactRational(numerator=3, denominator=2)
        if positive
        else ExactRational(numerator=0, denominator=1),
        rank=rank,
        contributions=tuple(contributions),
    )


def _ranking_snapshot_fixture() -> RankingSnapshot:
    large = 9_007_199_254_740_993_000_000_000_000_000_000
    entries = (
        _ranking_entry(KrxMarket.KOSPI, "0001", 1, positive=True, large_raw_value=large),
        _ranking_entry(KrxMarket.KOSDAQ, "0002", 1, positive=True, large_raw_value=large + 1),
        _ranking_entry(KrxMarket.KOSPI, "0003", 3, positive=False, large_raw_value=large + 2),
    )
    return RankingSnapshot(
        research_run_id=uuid4(),
        input_pin_sha256="7" * 64,
        pinned_dataset=PinnedDatasetRef(
            dataset=DatasetVersionRef(dataset_id="dataset.synthetic", dataset_version="v1"),
            manifest_sha256="6" * 64,
        ),
        universe=UniverseRef(
            universe_id="universe.krx",
            universe_version="v1",
            as_of_date=date(2026, 9, 25),
            universe_sha256="5" * 64,
        ),
        as_of_date=date(2026, 9, 25),
        factor_snapshot_sha256="8" * 64,
        factor_set_sha256=FACTOR_SET_V1.factor_set_sha256,
        ranking_definition=RANKING_DEFINITION_V1,
        ranking_definition_sha256=RANKING_DEFINITION_V1.ranking_definition_sha256,
        entries=entries,
    )


def _ranking_detail_fixture(snapshot: RankingSnapshot) -> RankingDetail:
    sha = snapshot.ranking_snapshot_sha256
    return RankingDetail(
        snapshot_sha256=sha,
        ranking_id="ranking.synthetic",
        ranking_version="v1",
        as_of_date=snapshot.as_of_date,
        published_at=datetime(2026, 9, 25, 8, 0, tzinfo=UTC),
        universe_snapshot_sha256=snapshot.universe.universe_sha256,
        factor_snapshot_sha256=snapshot.factor_snapshot_sha256,
        bounded_grade="BOUNDED_RESEARCH",
        ranking_definition_sha256=snapshot.ranking_definition_sha256,
        factor_set_id=FACTOR_SET_V1.factor_set_id,
        factor_set_version=FACTOR_SET_V1.factor_set_version,
        dataset_id="dataset.synthetic",
        dataset_version="v1",
        manifest_sha256="6" * 64,
        factor_dataset_id="dataset.synthetic",
        factor_dataset_version="v1",
        factor_manifest_sha256="6" * 64,
        universe_dataset_id="dataset.synthetic",
        universe_dataset_version="v1",
        universe_manifest_sha256="6" * 64,
    )


class RankingPageSession:
    def __init__(self, pages: list[list[dict[str, Any]]]) -> None:
        self.pages = pages
        self.statements: list[Executable] = []

    def execute(self, statement: Executable) -> MappingResult:
        assert isinstance(statement, Select)
        self.statements.append(statement)
        return MappingResult(self.pages.pop(0))


def test_ranking_competition_ties_and_large_exact_values_remain_strings() -> None:
    snapshot = _ranking_snapshot_fixture()
    large = 9_007_199_254_740_993_000_000_000_000_000_000

    dumped = [_ranking_entry_dto(entry).model_dump(mode="json") for entry in snapshot.entries]
    by_code = {item["short_code"]: item for item in dumped}
    assert [by_code[code]["rank"] for code in ("0001", "0002", "0003")] == ["1", "1", "3"]
    assert by_code["0001"]["composite_score"] == {"numerator": "3", "denominator": "2"}
    assert by_code["0001"]["factor_contributions"][0]["raw_value_integer"] == str(large)
    assert int(by_code["0001"]["factor_contributions"][0]["raw_value_integer"]) == large


def test_ranking_history_and_exact_detail_apply_rights_and_safe_metadata(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    snapshot = _ranking_snapshot_fixture()
    detail = _ranking_detail_fixture(snapshot)
    row: dict[str, Any] = {
        "ranking_snapshot_sha256": detail.snapshot_sha256,
        "entry_count": snapshot.entry_count,
    }
    monkeypatch.setattr(
        "core.read_models.research_rankings._ranking_rows", lambda *_args, **_kwargs: [row]
    )
    monkeypatch.setattr(
        "core.read_models.research_rankings._ranking_dataset_keys",
        lambda _row: (("dataset.synthetic", "v1"),),
    )
    monkeypatch.setattr(
        "core.read_models.research_rankings.datasets_displayable",
        lambda *_args, **_kwargs: True,
    )
    monkeypatch.setattr(
        "core.read_models.research_rankings._ranking_detail", lambda _session, _row: detail
    )

    history = get_ranking_history(object())  # type: ignore[arg-type]
    assert len(history.items) == 1
    assert history.items[0].snapshot_sha256 == detail.snapshot_sha256
    assert history.items[0].universe_snapshot_sha256 == detail.universe_snapshot_sha256
    assert "manifest_sha256" not in history.items[0].model_dump_json()

    monkeypatch.setattr(
        "core.read_models.research_rankings.datasets_displayable",
        lambda *_args, **_kwargs: False,
    )
    assert get_ranking_history(object()).items == ()  # type: ignore[arg-type]

    monkeypatch.setattr(
        "core.read_models.research_rankings._ranking_rows", lambda *_args, **_kwargs: []
    )
    with pytest.raises(ResearchNotFound):
        get_ranking_detail(object(), "f" * 64)  # type: ignore[arg-type]


def test_ranking_entry_keyset_pages_keep_ties_filters_and_exact_values(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    snapshot = _ranking_snapshot_fixture()
    detail = _ranking_detail_fixture(snapshot)
    large = 9_007_199_254_740_993_000_000_000_000_000_000
    row = {"ranking_snapshot_sha256": detail.snapshot_sha256}
    monkeypatch.setattr(
        "core.read_models.research_rankings._ranking_rows", lambda *_args, **_kwargs: [row]
    )
    monkeypatch.setattr(
        "core.read_models.research_rankings._prepare_ranking_authority",
        lambda *_args, **_kwargs: (detail, None, None, snapshot),
    )
    order = sorted(
        snapshot.entries, key=lambda item: (item.rank, item.market.value, item.short_code)
    )
    persisted = [
        {"rank": item.rank, "market": item.market.value, "short_code": item.short_code}
        for item in order
    ]
    first_session = RankingPageSession([persisted[:3]])
    first = get_ranking_entries(
        first_session,  # type: ignore[arg-type]
        detail.snapshot_sha256,
        limit=2,
    )
    assert [item.rank for item in first.items] == ["1", "1"]
    assert first.next_cursor is not None
    assert first.items[0].composite_score.numerator == "3"
    assert first.items[0].composite_score.denominator == "2"
    assert first.items[0].factor_contributions[0].raw_value_integer == str(large + 1)
    first_sql = str(first_session.statements[0].compile(dialect=postgresql.dialect()))
    assert "ORDER BY market_data.ranking_entries.rank" in first_sql
    assert "market_data.ranking_entries.market" in first_sql
    assert " OFFSET " not in first_sql.upper()

    second_session = RankingPageSession([persisted[2:]])
    second = get_ranking_entries(
        second_session,  # type: ignore[arg-type]
        detail.snapshot_sha256,
        limit=2,
        cursor=first.next_cursor,
    )
    assert [item.rank for item in second.items] == ["3"]

    filtered = get_ranking_entries(
        RankingPageSession([persisted[2:]]),  # type: ignore[arg-type]
        detail.snapshot_sha256,
        limit=2,
        market="kospi",
        rank_min="3",
        rank_max="3",
    )
    assert [(item.market, item.short_code, item.rank) for item in filtered.items] == [
        ("KOSPI", "0003", "3")
    ]
    with pytest.raises(ValueError):
        get_ranking_entries(
            RankingPageSession([]),  # type: ignore[arg-type]
            detail.snapshot_sha256,
            market="KOSDAQ",
            cursor=first.next_cursor,
        )


def test_ranking_history_query_has_stable_publication_order() -> None:
    session = RankingPageSession([[]])
    _ranking_rows(session, limit=5)  # type: ignore[arg-type]
    sql = str(session.statements[0].compile(dialect=postgresql.dialect()))
    assert "ranking_snapshots.as_of_date DESC" in sql
    assert "ranking_snapshots.published_at DESC" in sql
    assert "ranking_snapshots.ranking_snapshot_sha256 ASC" in sql


def test_current_rights_authority_denies_missing_or_unknown_policy() -> None:
    class RightsSession:
        def execute(self, statement: Executable) -> MappingResult:
            assert isinstance(statement, Select)
            return MappingResult([])

    assert not datasets_displayable(
        RightsSession(),  # type: ignore[arg-type]
        (("dataset.synthetic", "v1"),),
        at=datetime.now(UTC),
    )
