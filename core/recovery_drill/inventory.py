"""Whole-database type-preserving equality plus existing SELECT-only authority checks."""

from __future__ import annotations

import re
import time
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

from sqlalchemy import Engine, event, text
from sqlalchemy.orm import Session

from core.market_data.artifact_store import TemporaryLocalArtifactStore
from core.market_data.canonical import (
    canonical_json_bytes,
    decode_canonical_json_bytes,
    decode_p2_09_manifest,
)
from core.market_data.dataset_publication import (
    DatasetMaterialization,
    dataset_materialization_sha256,
)
from core.market_data.krx import krx_validation_rules
from core.market_data.krx_normalization import (
    KrxDailyNormalizationResult,
    KrxMasterNormalizationResult,
    _lineage_from_subject,
    _market_for_resource,
    _normalize_daily_row,
    _normalize_master_row,
    _validated_rows,
)
from core.market_data.validation import (
    _execute_rule,
    _finding_id,
    _load_findings,
    _prepare_rules,
    _verify_existing_configured_findings,
    read_krx_normalization_capture,
    validation_rule_set_fingerprint,
)
from core.operations.recovery import inspect_authority
from core.recovery_drill.contracts import (
    MAX_AUTHORITY,
    MAX_ROWS,
    AuthoritySummary,
    DrillError,
    Failure,
    TableSummary,
    canonical,
    digest,
    require,
)
from core.release.contract import HEAD

MARKET_TABLES = tuple(
    sorted(
        """
data_source_policy_versions ingestion_runs raw_artifacts artifact_captures validation_findings
dataset_versions dataset_version_captures dataset_version_findings universe_snapshots
universe_membership_decisions research_run_input_pins factor_snapshots factor_observations
ranking_snapshots ranking_entries ranking_factor_contributions sector_regime_snapshots
sector_exposures sector_assignments sector_breadth_observations backtest_runs backtest_steps
backtest_fills portfolio_snapshots portfolio_holdings portfolio_rebalance_deltas trading_batches
trading_intents trading_risk_decisions oms_orders oms_events reconciliation_runs
reconciliation_findings
kis_paper_submission_attempts kis_paper_broker_order_references
""".split()
    )
)
TABLES = tuple(
    sorted(
        [
            *("market_data." + n for n in MARKET_TABLES),
            "operations.worker_leases",
            "operations.worker_progress",
            "operations.worker_audit",
            "public.alembic_version",
        ]
    )
)


def tagged(value: Any) -> Any:
    if value is None:
        return ["null"]
    if type(value) is bool:
        return ["bool", value]
    if type(value) is int:
        return ["int", str(value)]
    if isinstance(value, str):
        return ["text", value]
    if isinstance(value, UUID):
        return ["uuid", str(value)]
    if isinstance(value, datetime):
        require(value.tzinfo is not None, Failure.AUTHORITY)
        return ["timestamp", value.astimezone(UTC).isoformat(timespec="microseconds")]
    if isinstance(value, date):
        return ["date", value.isoformat()]
    if isinstance(value, Decimal):
        return ["decimal", str(value)]
    if isinstance(value, (bytes, memoryview)):
        return ["bytea", bytes(value).hex()]
    if isinstance(value, (list, tuple)):
        return ["array", [tagged(v) for v in value]]
    if isinstance(value, dict):
        return ["map", [[k, tagged(v)] for k, v in sorted(value.items())]]
    require(False, Failure.AUTHORITY)


@contextmanager
def readonly(engine: Engine) -> Iterator[Session]:
    deadline = time.monotonic() + 30
    with engine.connect().execution_options(isolation_level="REPEATABLE READ") as c, c.begin():
        c.exec_driver_sql("SET TRANSACTION READ ONLY")
        c.exec_driver_sql("SET LOCAL statement_timeout=3000")
        c.exec_driver_sql("SET LOCAL search_path=pg_catalog")

        def guard(_c: Any, _cursor: Any, statement: str, *_args: Any) -> None:
            require(time.monotonic() < deadline, Failure.TIMEOUT)
            require(
                bool(re.match(r"^\s*(SELECT|SET|SHOW)\b", statement, re.I))
                and not re.search(r"\bFOR\s+(UPDATE|SHARE)\b", statement, re.I),
                Failure.AUTHORITY,
            )

        event.listen(c, "before_cursor_execute", guard)
        try:
            with Session(bind=c) as session:
                yield session
        finally:
            event.remove(c, "before_cursor_execute", guard)


CATALOG = {
    # NULL means PostgreSQL's hard-wired object default, not an empty ACL. Preserve
    # every explicit ACL, including privilege/grant-option/grantor/order differences.
    "schemas": (
        "SELECT n.nspname, r.rolname owner, "
        "coalesce(n.nspacl,pg_catalog.acldefault('n',n.nspowner))::text acl "
        "FROM pg_namespace n JOIN pg_roles r ON r.oid=n.nspowner "
        "WHERE n.nspname IN ('market_data','operations','public') ORDER BY 1"
    ),
    "tables": (
        "SELECT n.nspname,c.relname,c.relkind,c.relrowsecurity,c.relforcerowsecurity,"
        "r.rolname owner,coalesce(c.relacl,pg_catalog.acldefault('r',c.relowner))::text acl,"
        "c.reloptions FROM pg_clas"
        "s c JOIN pg_namespace n ON n.oid=c.relnamespace JOIN pg_roles r ON r"
        ".oid=c.relowner WHERE n.nspname IN ('market_data','operations','publ"
        "ic') AND c.relkind IN ('r','p','v','m','S','f') ORDER BY 1,2"
    ),
    "columns": (
        "SELECT n.nspname,c.relname,a.attname,a.attnum,format_type(a.atttypid"
        ",a.atttypmod) type,a.attnotnull,a.attidentity,a.attgenerated,pg_get_"
        "expr(d.adbin,d.adrelid) default_expression FROM pg_attribute a JOIN "
        "pg_class c ON c.oid=a.attrelid JOIN pg_namespace n ON n.oid=c.relnam"
        "espace LEFT JOIN pg_attrdef d ON d.adrelid=c.oid AND d.adnum=a.attnu"
        "m WHERE a.attnum>0 AND NOT a.attisdropped AND c.relkind='r' AND n.ns"
        "pname IN ('market_data','operations','public') ORDER BY 1,2,4"
    ),
    "constraints": (
        "SELECT n.nspname,c.relname,k.conname,k.contype,k.convalidated,k.cond"
        "eferrable,k.condeferred,pg_get_constraintdef(k.oid,true) definition "
        "FROM pg_constraint k JOIN pg_class c ON c.oid=k.conrelid JOIN pg_nam"
        "espace n ON n.oid=c.relnamespace WHERE n.nspname IN ('market_data','"
        "operations','public') ORDER BY 1,2,3"
    ),
    "indexes": (
        "SELECT n.nspname,c.relname,i.relname,indexes.indisvalid,indexes.indi"
        "sready,pg_get_indexdef(i.oid) definition FROM pg_index indexes JOIN "
        "pg_class c ON c.oid=indexes.indrelid JOIN pg_class i ON i.oid=indexe"
        "s.indexrelid JOIN pg_namespace n ON n.oid=c.relnamespace WHERE n.nsp"
        "name IN ('market_data','operations','public') ORDER BY 1,2,3"
    ),
    "functions": (
        "SELECT n.nspname,p.proname,pg_get_function_identity_arguments(p.oid)"
        " arguments,pg_get_functiondef(p.oid) definition,p.provolatile,p.pros"
        "ecdef,p.proconfig,r.rolname owner,p.proacl::text acl FROM pg_proc p "
        "JOIN pg_namespace n ON n.oid=p.pronamespace JOIN pg_roles r ON r.oid"
        "=p.proowner WHERE n.nspname IN ('market_data','operations','public')"
        " ORDER BY 1,2,3"
    ),
    "triggers": (
        "SELECT n.nspname,c.relname,t.tgname,t.tgenabled,pg_get_triggerdef(t."
        "oid,true) definition FROM pg_trigger t JOIN pg_class c ON c.oid=t.tg"
        "relid JOIN pg_namespace n ON n.oid=c.relnamespace WHERE NOT t.tgisin"
        "ternal AND n.nspname IN ('market_data','operations','public') ORDER "
        "BY 1,2,3"
    ),
    "policies": (
        "SELECT schemaname,tablename,policyname,permissive,roles,cmd,qual,wit"
        "h_check FROM pg_policies WHERE schemaname IN ('market_data','operati"
        "ons','public') ORDER BY 1,2,3"
    ),
    "extensions": ("SELECT extname,extversion FROM pg_extension ORDER BY 1"),
    "defaults": (
        "SELECT n.nspname,r.rolname owner,a.defaclobjtype,a.defaclacl::text a"
        "cl FROM pg_default_acl a LEFT JOIN pg_namespace n ON n.oid=a.defacln"
        "amespace JOIN pg_roles r ON r.oid=a.defaclrole ORDER BY 1,2,3"
    ),
    "types": (
        "SELECT n.nspname,t.typname,t.typtype,t.typcategory,t.typlen,t.typbyval,"
        "t.typnotnull,format_type(t.typbasetype,NULL) base_type,"
        "format_type(t.typelem,NULL) element_type,t.typdefault,r.rolname owner,"
        "t.typacl::text acl,ARRAY(SELECT e.enumlabel FROM pg_enum e "
        "WHERE e.enumtypid=t.oid ORDER BY e.enumsortorder) enum_labels "
        "FROM pg_type t JOIN pg_namespace n ON n.oid=t.typnamespace "
        "JOIN pg_roles r ON r.oid=t.typowner WHERE n.nspname IN "
        "('market_data','operations','public') ORDER BY 1,2"
    ),
    "integrity_triggers": (
        "SELECT n.nspname,c.relname,k.conname,p.proname,t.tgtype,t.tgenabled,"
        "t.tgdeferrable,t.tginitdeferred FROM pg_trigger t "
        "JOIN pg_class c ON c.oid=t.tgrelid JOIN pg_namespace n ON n.oid=c.relnamespace "
        "JOIN pg_constraint k ON k.oid=t.tgconstraint JOIN pg_proc p ON p.oid=t.tgfoid "
        "WHERE t.tgisinternal AND n.nspname IN ('market_data','operations','public') "
        "ORDER BY 1,2,3,4,5"
    ),
    "column_storage_collation": (
        "SELECT n.nspname,c.relname,a.attname,a.attstorage,a.attcompression,"
        "a.attislocal,a.attinhcount,a.attndims,cn.nspname collation_schema,col.collname "
        "FROM pg_attribute a JOIN pg_class c ON c.oid=a.attrelid "
        "JOIN pg_namespace n ON n.oid=c.relnamespace "
        "LEFT JOIN pg_collation col ON col.oid=a.attcollation "
        "LEFT JOIN pg_namespace cn ON cn.oid=col.collnamespace "
        "WHERE a.attnum>0 AND NOT a.attisdropped AND c.relkind='r' "
        "AND n.nspname IN ('market_data','operations','public') ORDER BY 1,2,3"
    ),
}


@dataclass(frozen=True, repr=False)
class Snapshot:
    summary: AuthoritySummary
    rows: dict[str, list[dict[str, Any]]]
    catalog: dict[str, Any]


MAX_AUTHORITY_DIAGNOSTIC_NOTES = 64
MAX_AUTHORITY_DIAGNOSTIC_NOTE_BYTES = 256
MAX_AUTHORITY_DIAGNOSTIC_BYTES = 16 * 1024


# Diagnostic labels mirror only these two queries; never derive labels from catalog keys.
CATALOG_DIAGNOSTIC_FIELDS = {
    "schemas": ("acl", "nspname", "owner"),
    "tables": (
        "acl",
        "nspname",
        "owner",
        "relforcerowsecurity",
        "relkind",
        "relname",
        "reloptions",
        "relrowsecurity",
    ),
}


def _catalog_row_diagnostic_notes(source: Snapshot, restored: Snapshot) -> Iterator[str]:
    def find_row(records: Any, identity: dict[str, str]) -> dict[str, Any] | None:
        if not isinstance(records, list) or len(records) > MAX_ROWS:
            return None
        matches = [
            row
            for row in records
            if isinstance(row, dict)
            and all(row.get(key) == value for key, value in identity.items())
        ]
        # Missing, malformed or duplicate identities retain the collection digest diagnostic.
        return matches[0] if len(matches) == 1 else None

    for collection, objects in (
        ("schemas", ("market_data", "operations", "public")),
        ("tables", TABLES),
    ):
        for name in objects:
            identity = {"nspname": name}
            if collection == "tables":
                schema, table = name.split(".")
                identity = {"nspname": schema, "relname": table}
            before = find_row(source.catalog.get(collection), identity)
            after = find_row(restored.catalog.get(collection), identity)
            if before is None or after is None:
                continue
            fields = sorted(
                field
                for field in CATALOG_DIAGNOSTIC_FIELDS[collection]
                if (field in before) != (field in after)
                or tagged(before.get(field)) != tagged(after.get(field))
            )
            if not fields:
                continue
            location = f"collection={collection}; object={name}"
            note = f"AUTHORITY_CATALOG_ROW_MISMATCH {location}; fields={','.join(fields)}"
            shapes = ["owner_match=false"] if "owner" in fields else []
            for field in ("acl", "reloptions"):
                if field in fields and field in before and field in after:
                    shapes.append(
                        f"{field}_source_null={str(before[field] is None).lower()}; "
                        f"{field}_restored_null={str(after[field] is None).lower()}"
                    )
            for shape in shapes:
                # Keep the complete field list even when shapes need a separate bounded note.
                if len(f"{note}; {shape}".encode()) > MAX_AUTHORITY_DIAGNOSTIC_NOTE_BYTES:
                    yield note
                    note = f"AUTHORITY_CATALOG_ROW_SHAPE {location}; {shape}"
                else:
                    note += f"; {shape}"
            yield note


def _authority_diagnostic_notes(source: Snapshot, restored: Snapshot) -> Iterator[str]:
    for label, field in (
        ("DOMAIN_DIGEST", "domain_digest"),
        ("OPERATIONS_DIGEST", "operations_digest"),
        ("CATALOG_DIGEST", "catalog_digest"),
        ("REVISION", "revision"),
    ):
        matches = getattr(source.summary, field) == getattr(restored.summary, field)
        yield f"AUTHORITY_{label}_MATCH={str(matches).lower()}"

    def row_count(item: TableSummary | None) -> str:
        if item is None:
            return "MISSING"
        count = item.row_count
        return str(count) if type(count) is int and 0 <= count <= MAX_ROWS else "OUT_OF_BOUND"

    # Render names only from the fixed authority allowlists, never from snapshot values.
    source_tables = {item.table: item for item in source.summary.tables[: len(TABLES)]}
    restored_tables = {item.table: item for item in restored.summary.tables[: len(TABLES)]}
    for name in TABLES:
        before, after = source_tables.get(name), restored_tables.get(name)
        if before != after:
            hash_match = before is not None and after is not None and before.sha256 == after.sha256
            yield (
                f"AUTHORITY_TABLE_MISMATCH table={name}; source_row_count={row_count(before)}; "
                f"restored_row_count={row_count(after)}; hash_match={str(hash_match).lower()}"
            )
    for name in CATALOG:
        # Use the same type tags, canonical encoding and collection order as catalog_digest.
        before_digest = digest(canonical(tagged(source.catalog.get(name))))
        after_digest = digest(canonical(tagged(restored.catalog.get(name))))
        if before_digest != after_digest:
            yield (
                f"AUTHORITY_CATALOG_MISMATCH collection={name}; "
                f"source_digest={before_digest}; restored_digest={after_digest}"
            )
    # Collection digests take priority over extra row detail under the existing output bounds.
    yield from _catalog_row_diagnostic_notes(source, restored)


def require_authority_equal(source: Snapshot, restored: Snapshot) -> None:
    """Keep exact summary equality; attach bounded, value-free notes only on failure."""
    if restored.summary == source.summary:
        return
    error = DrillError(Failure.AUTHORITY)
    incomplete = "AUTHORITY_DIAGNOSTIC_INCOMPLETE=true"
    count = size = 0
    try:
        for note in _authority_diagnostic_notes(source, restored):
            note_size = len(note.encode("utf-8"))
            # Reserve one note and its newline for truncation or diagnostic failure.
            if (
                count >= MAX_AUTHORITY_DIAGNOSTIC_NOTES - 1
                or note_size > MAX_AUTHORITY_DIAGNOSTIC_NOTE_BYTES
                or size + note_size + 1 + len(incomplete) + 1 > MAX_AUTHORITY_DIAGNOSTIC_BYTES
            ):
                error.add_note(incomplete)
                break
            error.add_note(note)
            count += 1
            size += note_size + 1
    except (TypeError, ValueError, OverflowError, RecursionError):
        # A diagnostic failure must not replace AUTHORITY_MISMATCH or render private values.
        error.add_note(incomplete)
    raise error from None


def require_public_schema_baseline(schemas: list[dict[str, Any]]) -> None:
    # PG17 template0 authority, checked before any owner/ACL normalization.
    require(
        [row for row in schemas if row["nspname"] == "public"]
        == [
            {
                "nspname": "public",
                "owner": "pg_database_owner",
                "acl": "{pg_database_owner=UC/pg_database_owner,=U/pg_database_owner}",
            }
        ],
        Failure.AUTHORITY,
    )


def snapshot(session: Session, *, new_scopes: frozenset[UUID] = frozenset()) -> Snapshot:
    catalog: dict[str, Any] = {}
    catalog_bytes = 0
    for name, sql in CATALOG.items():
        records: list[dict[str, Any]] = []
        for catalog_row in session.execute(text(sql)).mappings():
            require(len(records) < MAX_ROWS, Failure.LIMIT)
            record = dict(catalog_row)
            catalog_bytes += len(canonical(tagged(record)))
            require(catalog_bytes <= MAX_AUTHORITY, Failure.LIMIT)
            records.append(record)
        catalog[name] = records
    schemas = (
        session.execute(
            text(
                "SELECT nspname FROM pg_namespace WHERE nspname NOT LIKE "
                "'pg_%' AND nspname <> 'information_schema'"
            )
        )
        .scalars()
        .all()
    )
    require(
        set(schemas) == {"market_data", "operations", "public", "_richman_drill_control"},
        Failure.AUTHORITY,
    )
    # No unmodelled cluster extensions, event triggers or user collation definitions are admitted.
    unsupported = session.execute(
        text(
            "SELECT (SELECT count(*) FROM pg_event_trigger) + "
            "(SELECT count(*) FROM pg_collation c JOIN pg_namespace n ON n.oid=c.collnamespace "
            "WHERE n.nspname NOT LIKE 'pg_%' AND n.nspname <> 'information_schema')"
        )
    ).scalar_one()
    require(unsupported == 0, Failure.AUTHORITY)
    actual = sorted(row["nspname"] + "." + row["relname"] for row in catalog["tables"])
    require(
        tuple(actual) == TABLES
        and all(row["relkind"] == "r" and row["relrowsecurity"] for row in catalog["tables"]),
        Failure.AUTHORITY,
    )
    require([x["extname"] for x in catalog["extensions"]] == ["plpgsql"], Failure.AUTHORITY)
    require(
        all(not x["attidentity"] and not x["attgenerated"] for x in catalog["columns"]),
        Failure.AUTHORITY,
    )
    require_public_schema_baseline(catalog["schemas"])
    # Same controlled role at source/target; normalize owner labels only, never business fields.
    for collection in catalog.values():
        for row in collection:
            if row.get("owner") == "richman":
                row["owner"] = "HARNESS_OWNER"
            if isinstance(row.get("acl"), str):
                row["acl"] = row["acl"].replace("richman", "HARNESS_OWNER")
    rows: dict[str, list[dict[str, Any]]] = {}
    summaries: list[TableSummary] = []
    total_rows = total_bytes = 0
    for table in TABLES:
        schema, name = table.split(".")
        identifier = f'"{schema}"."{name}"'
        size = session.execute(
            text(
                "SELECT count(*) count, "
                f"coalesce(sum(octet_length(to_jsonb(t)::text)),0) size FROM {identifier} t"
            )
        ).one()
        require(
            size._mapping["count"] <= MAX_ROWS and size._mapping["size"] <= MAX_AUTHORITY,
            Failure.LIMIT,
        )
        values = [
            dict(row)
            for row in session.execute(text(f"SELECT * FROM {identifier}")).mappings().all()
        ]
        total_rows += len(values)
        require(total_rows <= MAX_ROWS, Failure.LIMIT)
        for row in values:
            for value in row.values():
                if isinstance(value, (bytes, memoryview)):
                    blob = bytes(value)
                    decoded = decode_canonical_json_bytes(blob)
                    require(canonical_json_bytes(decoded) == blob, Failure.AUTHORITY)
        if schema == "operations":
            values = [r for r in values if r["runtime_scope"] not in new_scopes]
        encoded = sorted(canonical(tagged(row)) for row in values)
        total_bytes += sum(map(len, encoded))
        require(total_bytes <= MAX_AUTHORITY, Failure.LIMIT)
        rows[table] = values
        summaries.append(
            TableSummary(
                table=table,
                row_count=len(values),
                sha256=digest(canonical([x.decode() for x in encoded])),
            )
        )
    require(rows["public.alembic_version"] == [{"version_num": HEAD}], Failure.COMPATIBILITY)
    domain = [x.model_dump(mode="json") for x in summaries if not x.table.startswith("operations.")]
    operations = [x.model_dump(mode="json") for x in summaries if x.table.startswith("operations.")]
    result = AuthoritySummary(
        tables=tuple(summaries),
        domain_digest=digest(canonical(domain)),
        operations_digest=digest(canonical(operations)),
        catalog_digest=digest(canonical(tagged(catalog))),
    )
    return Snapshot(result, rows, catalog)


def verify_domains(
    session: Session, engine: Engine, root: TemporaryLocalArtifactStore, inventory: Snapshot
) -> int:
    from core.read_models.backtest_authority import _verify_published_backtest
    from core.read_models.portfolio_authority import ReadBudget, verify_portfolio
    from core.read_models.research_factors import get_factor_detail
    from core.read_models.research_rankings import get_ranking_detail
    from core.read_models.research_sector_regime import get_sector_regime_detail
    from core.read_models.research_universes import get_universe_detail

    for row in inventory.rows["market_data.dataset_versions"]:
        manifest = decode_p2_09_manifest(bytes(row["canonical_manifest"]))
        require(
            digest(bytes(row["canonical_manifest"])) == row["manifest_sha256"]
            and canonical_json_bytes(manifest.replay_recipe) == bytes(row["replay_recipe"]),
            Failure.AUTHORITY,
        )
        require(not manifest.replay_recipe.financial_pit_inputs, Failure.AUTHORITY)
        daily: list[Any] = []
        master: list[Any] = []
        normalizations: tuple[Any, ...] = (
            (
                manifest.replay_recipe.krx_daily_inputs,
                daily,
                KrxDailyNormalizationResult,
                _normalize_daily_row,
            ),
            (
                manifest.replay_recipe.krx_master_inputs,
                master,
                KrxMasterNormalizationResult,
                _normalize_master_row,
            ),
        )
        for inputs, results, cls, normalizer in normalizations:
            for item in inputs:
                subject = read_krx_normalization_capture(
                    engine=engine,
                    store=root,
                    capture_id=item.capture_id,
                    resource_key=item.resource_key,
                    business_date=item.business_date,
                    connection=session.connection(),
                )
                rules = _prepare_rules(krx_validation_rules(item.resource_key, item.business_date))
                fingerprint = validation_rule_set_fingerprint(
                    krx_validation_rules(item.resource_key, item.business_date)
                )
                ids = tuple(
                    (
                        rule,
                        _finding_id(
                            evaluation_token=item.validation_evaluation_token,
                            capture=subject.capture,
                            rule_set_fingerprint=fingerprint,
                            rule_id=rule.rule_id,
                            rule_version=rule.rule_version,
                        ),
                    )
                    for rule in rules
                )
                findings = _load_findings(session.connection(), tuple(i for _, i in ids))
                verified = _verify_existing_configured_findings(
                    capture=subject.capture, configured_ids=ids, existing=findings
                )
                require(
                    len(verified) == len(ids)
                    and all(f.disposition.value == "VALID" for f in verified),
                    Failure.AUTHORITY,
                )
                indexed = {finding.finding_id: finding for finding in verified}
                for prepared, finding_id in ids:
                    original = indexed[finding_id]
                    require(
                        _execute_rule(
                            prepared,
                            subject=subject,
                            finding_id=finding_id,
                            evaluated_at=original.evaluated_at,
                        )
                        == original,
                        Failure.AUTHORITY,
                    )
                lineage = _lineage_from_subject(
                    subject=subject,
                    business_date=item.business_date,
                    validation_evaluation_token=item.validation_evaluation_token,
                    rule_set_fingerprint=fingerprint,
                )
                result = cls(
                    market=_market_for_resource(item.resource_key),
                    lineage=lineage,
                    observations=tuple(
                        normalizer(r, business_date=item.business_date)
                        for r in _validated_rows(
                            subject=subject,
                            resource_key=item.resource_key,
                            business_date=item.business_date,
                        )
                    ),
                )
                results.append(result)
        materialized = DatasetMaterialization(krx_daily=tuple(daily), krx_master=tuple(master))
        require(
            dataset_materialization_sha256(materialized) == manifest.materialization_sha256,
            Failure.AUTHORITY,
        )
    for name, key, verify in (
        ("universe_snapshots", "universe_sha256", get_universe_detail),
        ("factor_snapshots", "factor_snapshot_sha256", get_factor_detail),
        ("ranking_snapshots", "ranking_snapshot_sha256", get_ranking_detail),
        ("sector_regime_snapshots", "sector_regime_snapshot_sha256", get_sector_regime_detail),
        ("backtest_runs", "backtest_result_sha256", _verify_published_backtest),
    ):
        for row in inventory.rows["market_data." + name]:
            verify(session, row[key])
    budget = ReadBudget()
    for row in inventory.rows["market_data.portfolio_snapshots"]:
        verify_portfolio(session, row["portfolio_snapshot_sha256"], budget)
    recovery = inspect_authority(session)
    require(
        recovery.complete
        and recovery.authority_error_count == 0
        and not recovery.authority_unavailable
        and not recovery.budget_exceeded
        and recovery.unknown_order_count == 1,
        Failure.AUTHORITY,
    )
    return recovery.unknown_order_count


def capture(
    engine: Engine,
    store: TemporaryLocalArtifactStore | None = None,
    *,
    new_scopes: frozenset[UUID] = frozenset(),
) -> Snapshot:
    with readonly(engine) as session:
        value = snapshot(session, new_scopes=new_scopes)
        if store is not None:
            verify_domains(session, engine, store, value)
        return value
