from __future__ import annotations

import base64
import json
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from typing import Any

import pytest
from sqlalchemy.dialects import postgresql
from sqlalchemy.sql import Select

from core.market_data.canonical import (
    canonical_json_bytes,
    canonical_sha256,
    decode_canonical_json_bytes,
)
from core.market_data.portfolio import _delta_values, _holding_values, _snapshot_values
from core.read_models import portfolio_authority as authority
from core.read_models import portfolios as reads
from core.read_models.portfolio_contracts import PortfolioReadLimitError
from core.read_models.research_common import ResearchIntegrityError, ResearchNotFound
from core.read_models.rights import datasets_displayable
from tests.test_market_data_portfolio import T2, _authority, _definition, _derive, _prices
from tests.test_research_read_models import (
    MappingResult,
    UniverseReadSession,
    _rights_row,
    _universe_fixture,
)


class Result(MappingResult):
    def one(self) -> dict[str, Any]:
        assert len(self.rows) == 1
        return self.rows[0]

    def one_or_none(self) -> dict[str, Any] | None:
        assert len(self.rows) <= 1
        return self.rows[0] if self.rows else None


class PortfolioSession:
    """SQL SELECT contract double; authority is stored independently of children."""

    def __init__(self, snapshots: list[Any]) -> None:
        self.parents = {}
        self.holdings = {}
        self.deltas = {}
        self.statements: list[Any] = []
        for index, snapshot in enumerate(snapshots):
            sha = snapshot.portfolio_snapshot_sha256
            self.parents[sha] = {
                **_snapshot_values(snapshot),
                "publication_state": "PUBLISHED",
                "published_at": datetime(2026, 10, 1, 12, index, tzinfo=UTC),
            }
            self.holdings[sha] = [_holding_values(snapshot, h) for h in snapshot.holdings]
            self.deltas[sha] = [_delta_values(snapshot, d) for d in snapshot.rebalance_deltas]

    def execute(self, statement: Any) -> Result:
        assert isinstance(statement, Select), "Portfolio product reads must be SELECT only"
        self.statements.append(statement)
        compiled = statement.compile(dialect=postgresql.dialect())
        params = compiled.params
        keys = set(statement.selected_columns.keys())
        table = statement.get_final_froms()[0].name
        sha = params.get("portfolio_snapshot_sha256_1")
        if table == "portfolio_snapshots":
            rows = (
                list(self.parents.values())
                if sha is None
                else ([self.parents[sha]] if sha in self.parents else [])
            )
            rows = [row for row in rows if row["publication_state"] == "PUBLISHED"]
            if keys == {"snapshot", "definition"}:
                return Result(
                    [
                        {
                            "snapshot": row["canonical_snapshot"],
                            "definition": row["canonical_definition"],
                        }
                        for row in rows
                    ]
                )
            if "canonical_size" in keys:
                return Result(
                    [
                        {
                            **row,
                            "canonical_size": len(row["canonical_snapshot"]),
                            "definition_size": len(row["canonical_definition"]),
                        }
                        for row in rows
                    ]
                )
            rows.sort(
                key=lambda row: (-row["published_at"].timestamp(), row["portfolio_snapshot_sha256"])
            )
            stamp = params.get("published_at_1")
            anchor = params.get("portfolio_snapshot_sha256_1")
            if stamp is not None and anchor is not None:
                rows = [
                    row
                    for row in rows
                    if row["published_at"] < stamp
                    or (row["published_at"] == stamp and row["portfolio_snapshot_sha256"] > anchor)
                ]
            return Result(rows[: params.get("param_1", 101)])
        children = self.holdings if table == "portfolio_holdings" else self.deltas
        rows = children.get(sha, [])
        if "count" in keys:
            name = "canonical_holding" if table == "portfolio_holdings" else "canonical_delta"
            sizes = [len(row[name]) for row in rows]
            return Result(
                [
                    {
                        "count": len(rows),
                        f"sum_{name}": sum(sizes),
                        f"max_{name}": max(sizes, default=0),
                    }
                ]
            )
        return Result(rows)


@pytest.fixture
def genesis() -> Any:
    return _derive((("000001", 1, "sector A"), ("000002", 2, "sector B")))


@pytest.fixture
def chain(genesis: Any) -> tuple[Any, Any]:
    members = (("000002", 1, "sector B"), ("000003", 2, "sector C"))
    prices = _prices((("000001", 3, "sector A"), *members), as_of=T2)
    return genesis, _derive(
        members,
        as_of=T2,
        prices=prices,
        previous=genesis,
        previous_sha=genesis.portfolio_snapshot_sha256,
    )


@pytest.fixture
def no_sources(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(authority, "_verify_sources", lambda *_args: None)
    monkeypatch.setattr(authority, "datasets_displayable", lambda *_args, **_kwargs: True)


def test_exact_canonical_tags_roundtrip_and_semantic_hash(genesis: Any) -> None:
    payload = canonical_json_bytes(genesis)
    decoded = authority.decode_snapshot(payload)
    assert decoded == genesis
    assert canonical_json_bytes(decoded) == payload
    assert isinstance(decoded.as_of_date, type(genesis.as_of_date))
    assert (
        decoded.holdings[0].reference_price.daily_capture_id
        == genesis.holdings[0].reference_price.daily_capture_id
    )
    import hashlib

    assert hashlib.sha256(payload).hexdigest() != genesis.portfolio_snapshot_sha256


@pytest.mark.parametrize(
    "payload", [b"not-json", b"{}", b'{"$date":"bad"}', b'{"a":1,"a":1}', b'{"x":1.5}']
)
def test_malformed_canonical_fails_closed(payload: bytes) -> None:
    with pytest.raises(ResearchIntegrityError):
        authority.decode_snapshot(payload)


def test_noncanonical_bytes(genesis: Any) -> None:
    with pytest.raises(ResearchIntegrityError):
        authority.decode_snapshot(canonical_json_bytes(genesis) + b"\n")


@pytest.mark.parametrize(
    "path,value",
    [
        (("portfolio_snapshot_sha256",), "0" * 64),
        (("definition_sha256",), "0" * 64),
        (("holdings", 0, "target_quantity"), 5),
        (("holdings", 0, "holding_value_krw"), 401),
        (("ending_cash_krw",), 201),
        (("investable_budget_krw",), 899),
        (("ideal_target_notional_krw", "numerator"), 451),
        (("holdings", 0, "realized_weight", "numerator"), 3),
        (("cash_weight", "numerator"), 2),
        (("sector_weights", 0, "holding_value_krw"), 401),
        (("rebalance_deltas", 0, "quantity_delta"), 5),
        (("rebalance_deltas", 0, "absolute_delta_notional_krw"), 401),
        (("gross_trade_notional_krw",), 801),
        (("turnover", "numerator"), 3),
        (("constraint_summary", "selected_count"), 3),
        (("constraint_summary", "cash_reserve_met"), False),
    ],
)
def test_canonical_arithmetic_and_identity_mutations(
    genesis: Any, path: tuple[Any, ...], value: Any
) -> None:
    data = decode_canonical_json_bytes(canonical_json_bytes(genesis))
    target = data
    for key in path[:-1]:
        target = target[key]
    target[path[-1]] = value
    # Rehash mutated semantics so arithmetic failures cannot hide behind a stale SHA.
    for name, hash_key in (("holdings", "holding_sha256"), ("rebalance_deltas", "delta_sha256")):
        for item in data[name]:
            if path != ("portfolio_snapshot_sha256",):
                item[hash_key] = canonical_sha256({k: v for k, v in item.items() if k != hash_key})
    if path != ("portfolio_snapshot_sha256",):
        data["portfolio_snapshot_sha256"] = canonical_sha256(
            {k: v for k, v in data.items() if k != "portfolio_snapshot_sha256"}
        )
    with pytest.raises(ResearchIntegrityError):
        authority.decode_snapshot(canonical_json_bytes(data))


@pytest.mark.parametrize(
    "collection,column,value",
    [
        ("parents", "definition_sha256", "0" * 64),
        ("parents", "pretrade_equity_krw", "1001"),
        ("parents", "holding_count", 3),
        ("parents", "delta_count", 3),
        ("parents", "canonical_definition", b"{}"),
        ("holdings", "target_quantity", "5"),
        ("holdings", "holding_sha256", "0" * 64),
        ("holdings", "canonical_holding", b"{}"),
        ("deltas", "current_quantity", "1"),
        ("deltas", "delta_sha256", "0" * 64),
        ("deltas", "canonical_delta", b"{}"),
    ],
)
def test_parent_and_each_persisted_child_are_verified(
    genesis: Any, no_sources: None, collection: str, column: str, value: Any
) -> None:
    session = PortfolioSession([genesis])
    rows = getattr(session, collection)[genesis.portfolio_snapshot_sha256]
    row = rows if collection == "parents" else rows[0]
    row[column] = value
    with pytest.raises(ResearchIntegrityError):
        authority.verify_portfolio(session, genesis.portfolio_snapshot_sha256)


@pytest.mark.parametrize(
    "collection,extra",
    [("holdings", True), ("holdings", False), ("deltas", True), ("deltas", False)],
)
def test_extra_missing_children(
    genesis: Any, no_sources: None, collection: str, extra: bool
) -> None:
    session = PortfolioSession([genesis])
    rows = getattr(session, collection)[genesis.portfolio_snapshot_sha256]
    if extra:
        rows.append(dict(rows[0]))
    else:
        rows.pop()
    with pytest.raises(ResearchIntegrityError):
        authority.verify_portfolio(session, genesis.portfolio_snapshot_sha256)


def test_added_removed_unchanged_and_exact_previous_cash(
    chain: tuple[Any, Any], no_sources: None
) -> None:
    old, new = chain
    result = authority.verify_portfolio(PortfolioSession([old, new]), new.portfolio_snapshot_sha256)
    assert [d.quantity_delta for d in result.snapshot.rebalance_deltas] == [-4, 0, 4]
    assert result.snapshot.previous_cash_krw == old.ending_cash_krw


@pytest.mark.parametrize(
    "mutation",
    ["cash", "quantity", "date", "identity", "dangling", "sector_duplicate", "reference"],
)
def test_explicit_cross_record_relations(chain: tuple[Any, Any], mutation: str) -> None:
    old, new = chain
    if mutation == "cash":
        new = new.model_copy(update={"previous_cash_krw": 201})
    if mutation == "quantity":
        new = new.model_copy(
            update={
                "rebalance_deltas": (
                    new.rebalance_deltas[0].model_copy(update={"current_quantity": 5}),
                    *new.rebalance_deltas[1:],
                )
            }
        )
    if mutation == "date":
        old = old.model_copy(update={"as_of_date": new.as_of_date})
    if mutation == "identity":
        old = old.model_copy(update={"portfolio_id": "another"})
    if mutation == "dangling":
        old = None
    if mutation == "sector_duplicate":
        new = new.model_copy(
            update={"sector_weights": (new.sector_weights[0], new.sector_weights[0])}
        )
    if mutation == "reference":
        h = new.holdings[0]
        new = new.model_copy(
            update={
                "holdings": (
                    h.model_copy(
                        update={
                            "reference_price": h.reference_price.model_copy(
                                update={"daily_evidence_sha256": "0" * 64}
                            )
                        }
                    ),
                    *new.holdings[1:],
                )
            }
        )
    with pytest.raises(ResearchIntegrityError):
        authority.verify_relations(new, old)


def test_cycle_dangling_and_preflight_before_large_read(genesis: Any, no_sources: None) -> None:
    for parent in (genesis.portfolio_snapshot_sha256, "0" * 64):
        session = PortfolioSession([genesis])
        session.parents[genesis.portfolio_snapshot_sha256]["previous_portfolio_snapshot_sha256"] = (
            parent
        )
        with pytest.raises(ResearchIntegrityError):
            authority.verify_portfolio(session, genesis.portfolio_snapshot_sha256)
        assert not any("snapshot" in s.selected_columns.keys() for s in session.statements)


def test_read_limits_before_content(
    genesis: Any, monkeypatch: pytest.MonkeyPatch, no_sources: None
) -> None:
    monkeypatch.setattr(authority, "MAX_PORTFOLIO_CANONICAL_BYTES", 100)
    session = PortfolioSession([genesis])
    with pytest.raises(PortfolioReadLimitError):
        authority.verify_portfolio(session, genesis.portfolio_snapshot_sha256)
    assert len(session.statements) == 1
    with pytest.raises(PortfolioReadLimitError):
        authority.ReadBudget().reserve(128 * 1024 * 1024 + 1)


def test_large_integers_rationals_and_child_cursor_scope(no_sources: None) -> None:
    snapshot = _derive(
        (("000001", 1, "sector A"), ("000002", 2, "sector B")),
        definition=_definition(
            initial_cash_krw=10**24,
            minimum_cash_reserve_krw=10**23,
            max_single_name_weight={"numerator": 1, "denominator": 2},
            max_sector_weight={"numerator": 1, "denominator": 2},
            max_turnover={"numerator": 2, "denominator": 1},
        ),
    )
    session = PortfolioSession([snapshot])
    sha = snapshot.portfolio_snapshot_sha256
    detail = reads.get_portfolio_detail(session, sha)
    assert detail.definition.initial_cash_krw == str(10**24)
    assert detail.definition.max_turnover.model_dump() == {"numerator": "2", "denominator": "1"}
    assert not any(
        k in detail.model_dump() for k in ("holdings", "rebalance_deltas", "sector_weights")
    )
    page = reads.get_portfolio_holdings(session, sha, limit=1)
    assert page.next_cursor
    assert (
        reads.get_portfolio_holdings(session, sha, limit=1, cursor=page.next_cursor)
        .items[0]
        .short_code
        == "000002"
    )
    with pytest.raises(ValueError):
        reads.get_portfolio_holdings(session, sha, market="KOSDAQ", cursor=page.next_cursor)
    with pytest.raises(ValueError):
        reads.get_portfolio_rebalance_deltas(session, sha, cursor=page.next_cursor)
    payload = json.loads(
        base64.urlsafe_b64decode(page.next_cursor + "=" * (-len(page.next_cursor) % 4))
    )
    payload["parent"] = "0" * 64
    tampered = (
        base64.urlsafe_b64encode(
            json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()
        )
        .decode()
        .rstrip("=")
    )
    with pytest.raises(ValueError):
        reads.get_portfolio_holdings(session, sha, cursor=tampered)
    assert not reads.get_portfolio_sector_weights(
        session, sha, source_sector_label=" sector A "
    ).items


def test_history_safe_cursor_order_and_filter_binding(
    genesis: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    values = [
        authority.VerifiedPortfolio(
            genesis.model_copy(update={"portfolio_snapshot_sha256": c * 64}),
            datetime(2026, 10, 1, tzinfo=UTC),
        )
        for c in ("a", "b", "c")
    ]
    session = PortfolioSession([v.snapshot for v in values])
    for row in session.parents.values():
        row["published_at"] = values[0].published_at
    lookup = {v.snapshot.portfolio_snapshot_sha256: v for v in values}

    def verify(_session: Any, sha: str, _budget: Any = None) -> Any:
        if sha == "b" * 64:
            raise ResearchNotFound
        return lookup[sha]

    monkeypatch.setattr(reads, "verify_portfolio", verify)
    result = reads.get_portfolio_history(session, limit=1)
    assert result.items[0].portfolio_snapshot_sha256 == "a" * 64
    cursor = result.next_cursor
    assert cursor
    decoded = json.loads(base64.urlsafe_b64decode(cursor + "=" * (-len(cursor) % 4)))
    assert decoded["last"][1] == "a" * 64 and "b" * 64 not in str(decoded)
    sql = str(session.statements[0].compile(dialect=postgresql.dialect()))
    assert "published_at DESC" in sql and "portfolio_snapshot_sha256 ASC" in sql
    with pytest.raises(ValueError):
        reads.get_portfolio_history(session, cursor=cursor, portfolio_id="other")
    monkeypatch.setattr(
        reads, "verify_portfolio", lambda *_args: (_ for _ in ()).throw(ResearchNotFound())
    )
    session.parents = {
        f"{i:064x}": {
            **next(iter(session.parents.values())),
            "portfolio_snapshot_sha256": f"{i:064x}",
        }
        for i in range(101)
    }
    with pytest.raises(PortfolioReadLimitError):
        reads.get_portfolio_history(session)


@pytest.mark.parametrize("status", ["REVOKED", "UNKNOWN", "UNSUPPORTED"])
def test_current_shared_rights_fail_closed(status: str) -> None:
    header, children, _ = _universe_fixture()
    session = UniverseReadSession(header, children, rights_rows=[_rights_row(status=status)])
    assert not datasets_displayable(
        session,
        [(header["source_dataset_id"], header["source_dataset_version"])],
        at=datetime.now(UTC),
    )


def test_expired_and_missing_pinned_policy() -> None:
    header, children, _ = _universe_fixture()
    expired = _rights_row()
    expired["valid_until"] = datetime.now(UTC) - timedelta(days=1)
    expired["valid_from"] = datetime.now(UTC) - timedelta(days=2)
    for rows in (
        [expired],
        [],
        [_rights_row(), {**_rights_row(), "source_key": None, "policy_version": None}],
    ):
        session = UniverseReadSession(header, children, rights_rows=rows)
        assert not datasets_displayable(
            session,
            [(header["source_dataset_id"], header["source_dataset_version"])],
            at=datetime.now(UTC),
        )


@pytest.mark.parametrize("mutation", ["membership", "entry", "rank", "assignment", "label", "date"])
def test_exact_ranking_and_sector_relations(
    genesis: Any, monkeypatch: pytest.MonkeyPatch, mutation: str
) -> None:
    ranking, sector = _authority((("000001", 1, "sector A"), ("000002", 2, "sector B")))
    sector.materialization_sha256 = genesis.materialization_sha256
    if mutation == "membership":
        ranking.entries = ranking.entries[:1]
    if mutation == "entry":
        ranking.entries[0].entry_sha256 = "0" * 64
    if mutation == "rank":
        ranking.entries[0].rank = 2
    if mutation == "assignment":
        sector.assignments[0].assignment_sha256 = "0" * 64
    if mutation == "label":
        sector.assignments[0].source_sector_label = "wrong"
    if mutation == "date":
        ranking.as_of_date = T2
    monkeypatch.setattr(authority, "_research_preflight", lambda *_args: None)
    monkeypatch.setattr(authority, "_ranking_rows", lambda *_args, **_kwargs: [{}])
    monkeypatch.setattr(authority, "_sector_rows", lambda *_args, **_kwargs: [{}])
    detail = SimpleNamespace(
        dataset_id=genesis.dataset_id,
        dataset_version=genesis.dataset_version,
        manifest_sha256=genesis.manifest_sha256,
    )
    monkeypatch.setattr(
        authority, "_prepare_ranking_authority", lambda *_args: (detail, None, None, ranking)
    )
    monkeypatch.setattr(
        authority, "_verify_sector_authority", lambda *_args: (None, sector, sector.assignments, ())
    )
    with pytest.raises(ResearchIntegrityError):
        authority._verify_sources(None, genesis, authority.ReadBudget())


@pytest.mark.parametrize(
    "name,maximum", [("holdings", 1000), ("sector_weights", 1000), ("rebalance_deltas", 2000)]
)
def test_each_canonical_collection_budget(genesis: Any, name: str, maximum: int) -> None:
    data = decode_canonical_json_bytes(canonical_json_bytes(genesis))
    data[name] = [data[name][0]] * (maximum + 1)
    with pytest.raises(PortfolioReadLimitError):
        authority.decode_snapshot(canonical_json_bytes(data))


def test_decoded_nodes_depth_and_lineage_budgets(
    genesis: Any, monkeypatch: pytest.MonkeyPatch, no_sources: None
) -> None:
    monkeypatch.setattr(authority, "MAX_CANONICAL_DECODED_NODES", 5)
    with pytest.raises(PortfolioReadLimitError):
        authority.decode_snapshot(canonical_json_bytes(genesis))
    with pytest.raises(PortfolioReadLimitError):
        authority.decode_snapshot(b"[" * 65 + b"0" + b"]" * 65)
    monkeypatch.setattr(authority, "MAX_PORTFOLIO_LINEAGE_NODES", 0)
    with pytest.raises(PortfolioReadLimitError):
        authority.verify_portfolio(PortfolioSession([genesis]), genesis.portfolio_snapshot_sha256)


def test_child_canonical_byte_budget_precedes_content(
    genesis: Any, monkeypatch: pytest.MonkeyPatch, no_sources: None
) -> None:
    monkeypatch.setattr(authority, "MAX_PORTFOLIO_CHILD_CANONICAL_BYTES", 1)
    session = PortfolioSession([genesis])
    with pytest.raises(PortfolioReadLimitError):
        authority.verify_portfolio(session, genesis.portfolio_snapshot_sha256)
    assert not any(
        "snapshot" in statement.selected_columns.keys() for statement in session.statements
    )


def test_restricted_preflight_does_not_decode_or_load_children(
    genesis: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(authority, "datasets_displayable", lambda *_args, **_kwargs: False)
    session = PortfolioSession([genesis])
    session.parents[genesis.portfolio_snapshot_sha256]["canonical_snapshot"] = b"malformed"
    with pytest.raises(ResearchNotFound):
        authority.verify_portfolio(session, genesis.portfolio_snapshot_sha256)
    assert len(session.statements) == 1


def test_source_pin_preflight_only_selects_metadata(genesis: Any) -> None:
    class SourceSession:
        def __init__(self) -> None:
            self.statements = []

        def execute(self, statement: Any) -> Result:
            assert isinstance(statement, Select)
            self.statements.append(statement)
            return Result(
                [
                    {
                        "factor_snapshot_sha256": "f" * 64,
                        "ranking_snapshot_sha256": genesis.ranking_snapshot_sha256,
                        "universe_id": genesis.universe_id,
                        "universe_version": genesis.universe_version,
                        "as_of_date": genesis.as_of_date,
                        "dataset_id": "wrong",
                        "dataset_version": "v1",
                        "manifest_sha256": "c" * 64,
                    }
                ]
            )

    session = SourceSession()
    with pytest.raises(ResearchIntegrityError):
        authority._research_preflight(session, genesis, authority.ReadBudget())
    assert all(
        not any("canonical" in key for key in statement.selected_columns.keys())
        for statement in session.statements
    )


@pytest.mark.parametrize(
    "restricted,missing_capture", [(False, False), (True, False), (False, True)]
)
def test_reference_capture_coverage_and_shared_rights_include_removed_security(
    chain: tuple[Any, Any], monkeypatch: pytest.MonkeyPatch, restricted: bool, missing_capture: bool
) -> None:
    _, snapshot = chain
    ranking, sector = _authority((("000002", 1, "sector B"), ("000003", 2, "sector C")), as_of=T2)
    sector.materialization_sha256 = snapshot.materialization_sha256
    # Phase 8 takes authoritative standard_code from the Sector assignment;
    # Ranking standard_code is optional and must not redefine that authority.
    for entry in ranking.entries:
        entry.standard_code = None
    detail = SimpleNamespace(
        dataset_id=snapshot.dataset_id,
        dataset_version=snapshot.dataset_version,
        manifest_sha256=snapshot.manifest_sha256,
    )
    monkeypatch.setattr(authority, "_research_preflight", lambda *_args: None)
    monkeypatch.setattr(authority, "_ranking_rows", lambda *_args, **_kwargs: [{}])
    monkeypatch.setattr(authority, "_sector_rows", lambda *_args, **_kwargs: [{}])
    monkeypatch.setattr(
        authority, "_prepare_ranking_authority", lambda *_args: (detail, None, None, ranking)
    )
    monkeypatch.setattr(
        authority, "_verify_sector_authority", lambda *_args: (None, sector, sector.assignments, ())
    )
    checked = []
    monkeypatch.setattr(
        authority,
        "datasets_displayable",
        lambda _session, keys, **_kwargs: checked.append(keys) or not restricted,
    )

    class CaptureSession:
        def execute(self, statement: Any) -> Result:
            assert isinstance(statement, Select)
            keys = set(statement.selected_columns.keys())
            if "materialization_sha256" in keys:
                return Result(
                    [
                        {
                            "manifest_sha256": snapshot.manifest_sha256,
                            "materialization_sha256": snapshot.materialization_sha256,
                        }
                    ]
                )
            expected_ids = {d.reference_price.daily_capture_id for d in snapshot.rebalance_deltas}
            assert set(statement.compile().params["capture_id_1"]) == expected_ids
            assert snapshot.rebalance_deltas[0].target_quantity == 0
            captures = [
                {
                    "capture_id": d.reference_price.daily_capture_id,
                    "content_sha256": d.reference_price.daily_content_sha256,
                }
                for d in snapshot.rebalance_deltas
            ]
            return Result(captures[1:] if missing_capture else captures)

    if restricted or missing_capture:
        with pytest.raises(ResearchNotFound if restricted else ResearchIntegrityError):
            authority._verify_sources(CaptureSession(), snapshot, authority.ReadBudget())
    else:
        authority._verify_sources(CaptureSession(), snapshot, authority.ReadBudget())
        assert checked == [((snapshot.dataset_id, snapshot.dataset_version),)]
