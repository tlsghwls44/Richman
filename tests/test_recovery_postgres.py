"""Real PG17 service-container failures; CI may never turn tool absence into PASS."""

from __future__ import annotations

import copy
import os
import re
import shutil
import subprocess
from dataclasses import replace
from pathlib import Path
from unittest.mock import Mock
from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, event, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.pool import NullPool

from core.market_data.artifact_store import TemporaryLocalArtifactStore
from core.recovery_drill import backup as backup_module
from core.recovery_drill.backup import build_backup, external_inventory, restore_backup
from core.recovery_drill.contracts import BASELINE, MAX_DUMP, MAX_SQL, DrillError, Failure
from core.recovery_drill.files import OwnedRoot
from core.recovery_drill.inventory import (
    CATALOG,
    TABLES,
    Snapshot,
    capture,
    readonly,
    require_authority_equal,
    verify_domains,
)
from core.recovery_drill.ownership import PostgresHarness, bootstrap_url
from core.recovery_drill.quarantine import QuarantineGate
from core.recovery_drill.rollback import Installation, worker_environment
from tests.test_recovery_drill import public_schema_baseline, release
from tools.drill_recovery import CANARIES
from tools.recovery_fixture import seed

ROOT = Path(__file__).resolve().parents[1]
pytestmark = pytest.mark.integration


@pytest.fixture
def recovery_source(tmp_path, monkeypatch):
    required = os.environ.get("RECOVERY_DRILL_REQUIRED") == "true"
    available = (
        os.environ.get("GITHUB_ACTIONS") == "true"
        and os.environ.get("RECOVERY_POSTGRES_CONTAINER_ID")
        and shutil.which("docker")
        and os.environ.get("TEST_DATABASE_URL")
    )
    if not available:
        if required:
            pytest.fail("Required Linux PostgreSQL recovery harness is unavailable")
        pytest.skip("PG17 service-container recovery is unverified locally; CI is authoritative")
    for key, value in {
        "APP_ENV": "DEVELOPMENT",
        "TRADING_ENABLED": "false",
        "LIVE_TRADING_ENABLED": "false",
    }.items():
        monkeypatch.setenv(key, value)
    harness = PostgresHarness(
        bootstrap_url(os.environ["TEST_DATABASE_URL"], "DEVELOPMENT"),
        os.environ["RECOVERY_POSTGRES_CONTAINER_ID"],
        uuid4(),
    )
    try:
        source = harness.create()
        monkeypatch.setenv("DATABASE_URL", source.url.render_as_string(hide_password=False))
        cfg = Config(str(ROOT / "alembic.ini"))
        cfg.set_main_option("script_location", str(ROOT / "migrations"))
        command.upgrade(cfg, "head")
        fixture = tmp_path / "fixture"
        fixture.mkdir(mode=0o700)
        objects = OwnedRoot.create(fixture / "synthetic-artifacts")
        seed(source.engine, fixture)
        backup = build_backup(
            harness,
            source,
            objects,
            OwnedRoot.create(tmp_path / "backup"),
            release(),
            BASELINE,
            CANARIES,
        )
        yield harness, source, objects, backup
    finally:
        harness.close()


def restored(recovery_source, tmp_path):
    harness, source, objects, backup = recovery_source
    target = harness.create()
    root = OwnedRoot.create(tmp_path / ("restored-" + uuid4().hex))
    value, _, _ = restore_backup(harness, backup, target, root)
    return target, root, value


@pytest.mark.parametrize("isolation", ["AUTOCOMMIT", "READ COMMITTED"])
def test_quiescence_rejects_checked_out_session_without_termination(recovery_source, isolation):
    harness, source, _, _ = recovery_source
    assert isinstance(source.engine.pool, NullPool)
    with source.engine.connect().execution_options(isolation_level=isolation) as connection:
        assert connection.execute(text("SELECT 1")).scalar_one() == 1
        with pytest.raises(DrillError, match=Failure.PREFLIGHT.value) as failure:
            harness.quiescent(source)
        notes = " ".join(failure.value.__notes__)
        assert "source_session_count=1;" in notes
        assert f"idle_in_transaction_session_count={int(isolation == 'READ COMMITTED')};" in notes
        assert source.name not in notes and source.commitment not in notes
        assert connection.execute(text("SELECT 2")).scalar_one() == 2
    harness.quiescent(source)


def test_quiescence_rejects_foreign_idle_pool_session_without_termination(recovery_source):
    harness, source, _, _ = recovery_source
    foreign = create_engine(source.url, isolation_level="AUTOCOMMIT", hide_parameters=True)
    try:
        with foreign.connect() as c:
            pid = c.exec_driver_sql("SELECT pg_backend_pid()").scalar_one()
        with pytest.raises(DrillError, match=Failure.PREFLIGHT.value) as failure:
            harness.quiescent(source)
        assert "source_session_count=1;" in " ".join(failure.value.__notes__)
        with foreign.connect() as c:
            assert c.exec_driver_sql("SELECT pg_backend_pid()").scalar_one() == pid
    finally:
        foreign.dispose()
    harness.quiescent(source)


def test_pg17_archive_toc_contains_full_authority_without_public_creation(recovery_source):
    harness, _, _, backup = recovery_source
    dump = backup_module.verify_backup(backup)
    toc = harness.client("pg_restore", ["--list"], payload=dump, maximum=MAX_SQL).decode()
    assert re.search(r" SCHEMA - market_data richman$", toc, re.M)
    assert re.search(r" SCHEMA - operations richman$", toc, re.M)
    assert not re.search(r" SCHEMA - public ", toc)
    for kind in ("TABLE", "TABLE DATA", "ROW SECURITY"):
        tables = re.findall(rf" {kind} (\w+) (\w+) richman$", toc, re.M)
        assert sorted(f"{schema}.{table}" for schema, table in tables) == list(TABLES)
    assert "_richman_drill_control" not in toc
    decoded = harness.client("pg_restore", ["--file=-"], payload=dump, maximum=MAX_SQL)
    assert not re.search(rb'CREATE SCHEMA\s+"?public"?\s*;', decoded)
    backup_module.verify_archive_toc(harness, dump)


def test_pg17_schema_and_table_selection_is_not_a_union(recovery_source):
    harness, source, _, _ = recovery_source
    dump = harness.client(
        "pg_dump",
        [
            "-U",
            "richman",
            "-h",
            "/var/run/postgresql",
            "-d",
            source.name,
            "--format=custom",
            "--compress=none",
            "--lock-wait-timeout=3s",
            "--schema=market_data",
            "--schema=operations",
            "--table=public.alembic_version",
        ],
        maximum=MAX_DUMP,
    )
    toc = harness.client("pg_restore", ["--list"], payload=dump, maximum=MAX_SQL).decode()
    assert " TABLE public alembic_version richman" in toc
    assert " SCHEMA - market_data " not in toc and " SCHEMA - operations " not in toc
    with pytest.raises(DrillError, match=Failure.INTEGRITY.value):
        backup_module.verify_archive_toc(harness, dump)


def test_full_39_table_restore_is_select_only_exact_and_all_scopes_quarantined(
    recovery_source, tmp_path, monkeypatch
):
    harness, source, objects, backup = recovery_source
    target, root, value = restored(recovery_source, tmp_path)
    assert value.summary == backup.before.summary
    assert value.catalog == backup.before.catalog
    assert [r for r in value.catalog["schemas"] if r["nspname"] == "public"] == [
        public_schema_baseline()
    ]
    assert value.rows["public.alembic_version"] == backup.before.rows["public.alembic_version"]
    assert len(value.summary.tables) == 39 and all(x.row_count > 0 for x in value.summary.tables)
    assert external_inventory(value, root) == external_inventory(backup.before, objects)
    for member in backup.manifest.external_members:
        assert root.read(member.path, member.size) == objects.read(member.path, member.size)
    assert any(
        root.read(m.path, m.size) == b"SYNTHETIC_UNPUBLISHED_RECOVERY_RAW_V1"
        for m in external_inventory(value, root)
    )
    statements = []

    def record(_c, _cursor, sql, *_args):
        statements.append(sql)

    event.listen(target.engine, "before_cursor_execute", record)
    try:
        assert (
            capture(target.engine, TemporaryLocalArtifactStore(root.path)).summary == value.summary
        )
    finally:
        event.remove(target.engine, "before_cursor_execute", record)
    assert statements and all(
        s.lstrip().split()[0] in {"SELECT", "SET", "SHOW"} for s in statements
    )
    gate = QuarantineGate(
        harness,
        target,
        value,
        OwnedRoot.create(tmp_path / "gate"),
        backup.manifest.backup_id,
        uuid4(),
    )
    assert len(gate.restored_scopes) == 5
    # Even guard/environment construction cannot be reached for any original scope state.
    original_popen = subprocess.Popen
    with monkeypatch.context() as patch:
        spawn = Mock(side_effect=AssertionError("Must not spawn"))
        patch.setattr("core.recovery_drill.rollback.subprocess.Popen", spawn)
        for scope in gate.restored_scopes:
            with pytest.raises(DrillError, match=Failure.QUARANTINE.value):
                worker_environment(gate, Installation(tmp_path, release()), scope)
        spawn.assert_not_called()
    # Ownership/container validation needs the shared subprocess module's real Popen.
    assert subprocess.Popen is original_popen
    assert capture(target.engine).summary == value.summary
    fresh = uuid4()
    gate.approve(fresh, BASELINE)
    # Check the deployment SHA before the successful call consumes the fresh scope.
    with pytest.raises(DrillError, match=Failure.QUARANTINE.value):
        gate.before_spawn(fresh, "a" * 40)
    gate.before_spawn(fresh, BASELINE)


@pytest.mark.parametrize("fault", ["oid", "owner", "token", "binding", "copy", "sentinel"])
def test_ownership_forgery_mismatch_never_drops(recovery_source, fault, monkeypatch):
    harness, source, _, _ = recovery_source
    if fault == "sentinel":
        with source.engine.begin() as c:
            c.exec_driver_sql(
                "UPDATE _richman_drill_control.ownership SET commitment=repeat('0',64)"
            )
        forged = source
    else:
        changes = {
            "oid": {"oid": source.oid + 1},
            "owner": {"owner": "other"},
            "token": {"token": b"0" * 32},
            "binding": {"binding_digest": "0" * 64},
            "copy": {},
        }
        forged = replace(source, **changes[fault])
    drop = Mock(side_effect=AssertionError("Unproven DB must not be dropped"))
    with monkeypatch.context() as patch:
        patch.setattr(harness.admin, "connect", drop)
        with pytest.raises(DrillError, match=Failure.OWNERSHIP.value):
            harness.cleanup(forged)
        drop.assert_not_called()
    if fault == "sentinel":
        # Fixture restores its own sentinel only after proving the original process capability.
        assert harness.registry[source.name] is source
        with source.engine.begin() as c:
            c.execute(
                text("UPDATE _richman_drill_control.ownership SET commitment=:c"),
                {"c": source.commitment},
            )
    harness.validate(source)


@pytest.mark.parametrize("kind", ["table", "schema", "function", "type"])
def test_nonempty_target_rejected_before_restore(recovery_source, kind, monkeypatch):
    harness, source, _, _ = recovery_source
    target = harness.create()
    statement = {
        "table": "CREATE TABLE public.unexpected (x integer)",
        "schema": "CREATE SCHEMA unexpected",
        "function": (
            "CREATE FUNCTION public.unexpected() RETURNS integer LANGUAGE SQL AS 'SELECT 1'"
        ),
        "type": "CREATE TYPE public.unexpected AS ENUM ('x')",
    }[kind]
    with target.engine.begin() as c:
        c.exec_driver_sql(statement)
    client = Mock(side_effect=AssertionError("pg_restore must not run"))
    monkeypatch.setattr(harness, "client", client)
    with pytest.raises(DrillError, match=Failure.PREFLIGHT.value):
        harness.empty_target(target, source)
    client.assert_not_called()


@pytest.mark.parametrize("location", ["source", "target"])
@pytest.mark.parametrize("change", ["owner", "acl"])
def test_public_schema_baseline_mismatch_rejected_before_client(
    recovery_source, tmp_path, monkeypatch, location, change
):
    harness, source, objects, backup = recovery_source
    database = source if location == "source" else harness.create()
    with database.engine.begin() as c:
        c.exec_driver_sql(
            "ALTER SCHEMA public OWNER TO richman"
            if change == "owner"
            else "GRANT CREATE ON SCHEMA public TO PUBLIC"
        )
    client = Mock(side_effect=AssertionError("No client may run with unexpected public authority"))
    monkeypatch.setattr(harness, "client", client)
    with pytest.raises(DrillError, match=Failure.AUTHORITY.value):
        if location == "source":
            build_backup(
                harness,
                source,
                objects,
                OwnedRoot.create(tmp_path / "rejected"),
                release(),
                BASELINE,
                CANARIES,
            )
        else:
            restore_backup(harness, backup, database, OwnedRoot.create(tmp_path / "rejected"))
    client.assert_not_called()


def raw_catalog_acls(engine, collection):
    sql = {
        "schemas": (
            "SELECT nspname identity,nspacl::text raw_acl,"
            "pg_catalog.acldefault('n',nspowner)::text default_acl "
            "FROM pg_namespace WHERE nspname IN ('market_data','operations','public')"
        ),
        "tables": (
            "SELECT n.nspname||'.'||c.relname identity,c.relacl::text raw_acl,"
            "pg_catalog.acldefault('r',c.relowner)::text default_acl "
            "FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace "
            "WHERE n.nspname IN ('market_data','operations','public') AND c.relkind='r'"
        ),
    }[collection]
    with engine.connect() as c:
        return {r["identity"]: dict(r) for r in c.execute(text(sql)).mappings()}


def test_pg17_null_and_explicit_default_acls_have_equal_catalog_authority(
    recovery_source, tmp_path
):
    _, source, _, backup = recovery_source
    # The migrations materialize default ACLs on both application schemas and all
    # 38 application tables. Materialize the revision table default too, using DDL
    # rather than editing pg_catalog or hard-coding PG17's privilege list.
    with source.engine.begin() as c:
        c.exec_driver_sql("REVOKE ALL ON public.alembic_version FROM PUBLIC")
    explicit = capture(source.engine)
    target, _, implicit = restored(recovery_source, tmp_path)
    for collection, identities in (
        ("schemas", ("market_data", "operations")),
        ("tables", TABLES),
    ):
        source_acls = raw_catalog_acls(source.engine, collection)
        target_acls = raw_catalog_acls(target.engine, collection)
        for identity in identities:
            before, after = source_acls[identity], target_acls[identity]
            assert before["raw_acl"] is not None
            assert before["raw_acl"] == before["default_acl"] == after["default_acl"]
            assert after["raw_acl"] is None
            row = next(
                r
                for r in implicit.catalog[collection]
                if r["nspname"] + ("." + r["relname"] if collection == "tables" else "") == identity
            )
            assert row["acl"] == after["default_acl"].replace("richman", "HARNESS_OWNER")
    assert explicit.catalog == implicit.catalog == backup.before.catalog
    assert explicit.summary == implicit.summary == backup.before.summary
    require_authority_equal(explicit, implicit)


@pytest.mark.parametrize(
    "collection,identity,setup,statement,field",
    [
        pytest.param(
            "tables",
            "market_data.raw_artifacts",
            None,
            "GRANT SELECT ON market_data.raw_artifacts TO PUBLIC",
            "acl",
            id="public-select",
        ),
        pytest.param(
            "tables",
            "market_data.raw_artifacts",
            None,
            "GRANT SELECT ON market_data.raw_artifacts TO pg_monitor",
            "acl",
            id="role-select",
        ),
        pytest.param(
            "tables",
            "market_data.raw_artifacts",
            None,
            "REVOKE ALL ON market_data.raw_artifacts FROM richman",
            "acl",
            id="empty-explicit-acl",
        ),
        pytest.param(
            "tables",
            "market_data.raw_artifacts",
            "GRANT SELECT ON market_data.raw_artifacts TO pg_monitor",
            "GRANT SELECT ON market_data.raw_artifacts TO pg_monitor WITH GRANT OPTION",
            "acl",
            id="grant-option",
        ),
        pytest.param(
            "tables",
            "market_data.raw_artifacts",
            None,
            "ALTER TABLE market_data.raw_artifacts OWNER TO pg_database_owner",
            "owner",
            id="table-owner",
        ),
        pytest.param(
            "schemas",
            "market_data",
            None,
            "GRANT USAGE ON SCHEMA market_data TO PUBLIC",
            "acl",
            id="schema-usage",
        ),
        pytest.param(
            "schemas",
            "operations",
            None,
            "GRANT CREATE ON SCHEMA operations TO PUBLIC",
            "acl",
            id="schema-create",
        ),
        pytest.param(
            "schemas",
            "operations",
            None,
            "ALTER SCHEMA operations OWNER TO pg_database_owner",
            "owner",
            id="schema-owner",
        ),
        pytest.param(
            "tables",
            "public.alembic_version",
            None,
            "GRANT SELECT ON public.alembic_version TO PUBLIC",
            "acl",
            id="revision-acl",
        ),
    ],
)
def test_pg17_nondefault_acl_and_owner_changes_remain_authority_failures(
    recovery_source, collection, identity, setup, statement, field
):
    _, source, _, _ = recovery_source
    if setup is not None:
        with source.engine.begin() as c:
            c.exec_driver_sql(setup)
    before = capture(source.engine)
    with source.engine.begin() as c:
        c.exec_driver_sql(statement)
    after = capture(source.engine)
    assert before.summary.tables == after.summary.tables
    assert before.summary.domain_digest == after.summary.domain_digest
    assert before.summary.operations_digest == after.summary.operations_digest
    assert before.summary.revision == after.summary.revision
    assert before.summary.catalog_digest != after.summary.catalog_digest
    row = next(
        r
        for r in after.catalog[collection]
        if r["nspname"] + ("." + r["relname"] if collection == "tables" else "") == identity
    )
    raw = raw_catalog_acls(source.engine, collection)[identity]
    # COALESCE must retain an explicit non-default ACL, not replace it with the
    # owner's default or a lossy privilege/role/grant-option representation.
    assert raw["raw_acl"] is not None
    assert row["acl"] == raw["raw_acl"].replace("richman", "HARNESS_OWNER")
    if field == "acl":
        assert raw["raw_acl"] != raw["default_acl"]
    with pytest.raises(DrillError, match=Failure.AUTHORITY.value) as caught:
        require_authority_equal(before, after)
    notes = caught.value.__notes__
    assert "AUTHORITY_CATALOG_DIGEST_MATCH=false" in notes
    assert any(
        f"collection={collection}; object={identity};" in note
        and field in note.split("fields=", 1)[-1].split(";", 1)[0].split(",")
        for note in notes
    )
    if field == "owner":
        assert any("owner_match=false" in note for note in notes)
    assert raw["raw_acl"] not in "\n".join(notes)


def test_public_alembic_acl_policy_and_rls_survive_restore(recovery_source, tmp_path):
    harness, source, objects, _ = recovery_source
    with source.engine.begin() as c:
        c.exec_driver_sql("GRANT SELECT ON public.alembic_version TO PUBLIC")
        c.exec_driver_sql(
            "CREATE POLICY recovery_revision_read ON public.alembic_version "
            "FOR SELECT TO PUBLIC USING (true)"
        )
    backup = build_backup(
        harness,
        source,
        objects,
        OwnedRoot.create(tmp_path / "acl-backup"),
        release(),
        BASELINE,
        CANARIES,
    )
    dump = backup_module.verify_backup(backup)
    toc = harness.client("pg_restore", ["--list"], payload=dump, maximum=MAX_SQL).decode()
    assert " ACL public TABLE alembic_version richman" in toc
    assert " POLICY public alembic_version recovery_revision_read richman" in toc
    target = harness.create()
    value, _, _ = restore_backup(
        harness, backup, target, OwnedRoot.create(tmp_path / "acl-objects")
    )
    assert value.summary == backup.before.summary and value.catalog == backup.before.catalog
    table = next(r for r in value.catalog["tables"] if r["relname"] == "alembic_version")
    assert table["relrowsecurity"] and "=r/" in table["acl"]
    assert [r for r in value.catalog["schemas"] if r["nspname"] == "public"] == [
        public_schema_baseline()
    ]


@pytest.mark.parametrize("change", ["acl", "rls", "trigger", "revision", "extra_table"])
def test_normalized_catalog_and_revision_mismatch(recovery_source, tmp_path, change):
    target, _, value = restored(recovery_source, tmp_path)
    with target.engine.begin() as c:
        if change == "acl":
            c.exec_driver_sql("GRANT SELECT ON market_data.raw_artifacts TO PUBLIC")
        elif change == "rls":
            c.exec_driver_sql("ALTER TABLE market_data.raw_artifacts DISABLE ROW LEVEL SECURITY")
        elif change == "trigger":
            row = value.catalog["triggers"][0]
            quote = target.engine.dialect.identifier_preparer.quote
            c.exec_driver_sql(
                f"ALTER TRIGGER {quote(row['tgname'])} ON "
                f"{quote(row['nspname'])}.{quote(row['relname'])} RENAME TO mismatch"
            )
        elif change == "revision":
            c.exec_driver_sql("UPDATE public.alembic_version SET version_num='unsupported' ")
        else:
            c.exec_driver_sql("CREATE TABLE public.unexpected (x integer)")
    try:
        after = capture(target.engine)
    except DrillError as error:
        assert error.code in {Failure.AUTHORITY, Failure.COMPATIBILITY}
    else:
        assert after.summary != value.summary


@pytest.mark.parametrize("fault", ["missing", "tamper"])
def test_external_exact_bytes_failure(recovery_source, tmp_path, fault):
    target, root, value = restored(recovery_source, tmp_path)
    member = external_inventory(value, root)[0]
    path = root.path / member.path
    if fault == "missing":
        path.unlink()
    else:
        path.write_bytes(b"synthetic-tamper")
    with pytest.raises(DrillError):
        external_inventory(value, root)
    assert capture(target.engine).summary == value.summary


@pytest.mark.parametrize("stage", ["before_restore", "after_data"])
def test_actual_restore_command_failure_is_atomic(recovery_source, stage):
    harness, source, _, backup = recovery_source
    target = harness.create()
    harness.empty_target(target, source)
    with target.engine.connect() as c:
        baseline = {name: c.execute(text(sql)).all() for name, sql in CATALOG.items()}
        public_oid = c.exec_driver_sql(
            "SELECT oid FROM pg_namespace WHERE nspname='public'"
        ).scalar_one()
    if stage == "after_data":
        with target.engine.begin() as c:
            # Sequence advancement survives rollback and proves the failure occurred after
            # all 39 table definitions and their data, not at the old public collision.
            c.exec_driver_sql("CREATE SEQUENCE _richman_drill_control.atomic_probe")
            c.execute(
                text("""
                CREATE FUNCTION _richman_drill_control.fail_restore() RETURNS event_trigger
                LANGUAGE plpgsql AS $$
                DECLARE
                    relation record;
                    has_data boolean;
                BEGIN
                    IF TG_TAG = 'ALTER TABLE'
                       AND (SELECT count(*) FROM pg_class c JOIN pg_namespace n
                            ON n.oid=c.relnamespace WHERE c.relkind='r'
                            AND n.nspname IN ('market_data','operations','public')) = 39
                    THEN
                        FOR relation IN SELECT n.nspname,c.relname FROM pg_class c
                            JOIN pg_namespace n ON n.oid=c.relnamespace WHERE c.relkind='r'
                            AND n.nspname IN ('market_data','operations','public')
                        LOOP
                            EXECUTE format('SELECT EXISTS (SELECT 1 FROM %I.%I)',
                                           relation.nspname, relation.relname) INTO has_data;
                            IF NOT has_data THEN
                                RETURN;
                            END IF;
                        END LOOP;
                        PERFORM nextval('_richman_drill_control.atomic_probe');
                        RAISE EXCEPTION 'synthetic recovery atomicity failure';
                    END IF;
                END
                $$
            """)
            )
            c.exec_driver_sql(
                "CREATE EVENT TRIGGER recovery_atomic_probe ON ddl_command_end "
                "WHEN TAG IN ('ALTER TABLE') "
                "EXECUTE FUNCTION _richman_drill_control.fail_restore()"
            )
    with pytest.raises(DrillError, match=Failure.COMMAND.value):
        harness.client(
            "pg_restore",
            [
                "-U",
                "richman",
                "-h",
                "/var/run/postgresql",
                "-d",
                target.name,
                "--single-transaction",
                "--exit-on-error",
                "--no-owner",
                "--no-tablespaces",
                *(
                    ["--role=missing_recovery_role_" + uuid4().hex]
                    if stage == "before_restore"
                    else []
                ),
            ],
            payload=backup_module.verify_backup(backup),
        )
    if stage == "after_data":
        with target.engine.begin() as c:
            assert c.exec_driver_sql(
                "SELECT is_called FROM _richman_drill_control.atomic_probe"
            ).scalar_one()
            c.exec_driver_sql("DROP EVENT TRIGGER recovery_atomic_probe")
            c.exec_driver_sql("DROP FUNCTION _richman_drill_control.fail_restore()")
            c.exec_driver_sql("DROP SEQUENCE _richman_drill_control.atomic_probe")
    harness.empty_target(target, source)
    with target.engine.connect() as c:
        assert {name: c.execute(text(sql)).all() for name, sql in CATALOG.items()} == baseline
        assert (
            c.exec_driver_sql("SELECT oid FROM pg_namespace WHERE nspname='public'").scalar_one()
            == public_oid
        )


def test_source_mutation_during_dump_is_rejected(recovery_source, tmp_path, monkeypatch):
    harness, source, objects, _ = recovery_source
    original = harness.client

    def changed(tool, args, **kwargs):
        data = original(tool, args, **kwargs)
        if tool == "pg_dump":
            with source.engine.begin() as c:
                # Synthetic operations fixture only: canonical source cannot change during backup.
                c.exec_driver_sql(
                    "UPDATE operations.worker_progress SET progress_at=progress_at "
                    "+ interval '1 second'"
                )
        return data

    monkeypatch.setattr(harness, "client", changed)
    with pytest.raises(DrillError, match=Failure.AUTHORITY.value):
        build_backup(
            harness,
            source,
            objects,
            OwnedRoot.create(tmp_path / "mutated-backup"),
            release(),
            BASELINE,
            CANARIES,
        )


@pytest.mark.parametrize("code", [Failure.COMMAND, Failure.TIMEOUT])
def test_dump_failure_or_timeout_never_publishes_manifest(
    recovery_source, tmp_path, monkeypatch, code
):
    harness, source, objects, _ = recovery_source
    output = OwnedRoot.create(tmp_path / "failed-backup")

    def fail(*_a, **_kw):
        raise DrillError(code)

    monkeypatch.setattr(harness, "client", fail)
    with pytest.raises(DrillError, match=code.value):
        build_backup(harness, source, objects, output, release(), BASELINE, CANARIES)
    assert "backup-manifest.json" not in output.inventory()


def test_orphan_lineage_cannot_enter_forward_database(recovery_source, tmp_path):
    target, _, before = restored(recovery_source, tmp_path)
    with pytest.raises(IntegrityError) as failure, target.engine.begin() as c:
        c.execute(
            text(
                "INSERT INTO market_data.dataset_version_findings "
                "(dataset_id,dataset_version,finding_id) VALUES (:d,'v1',:f)"
            ),
            {"d": "missing-" + uuid4().hex, "f": uuid4()},
        )
    assert getattr(failure.value.orig, "sqlstate", None) == "23503"
    assert capture(target.engine).summary == before.summary


@pytest.mark.parametrize("field", ["canonical_manifest", "replay_recipe"])
def test_canonical_authority_tamper_is_rejected(recovery_source, tmp_path, field):
    target, root, value = restored(recovery_source, tmp_path)
    rows = copy.deepcopy(value.rows)
    rows["market_data.dataset_versions"][0][field] = b"{}"
    changed = Snapshot(value.summary, rows, value.catalog)
    with readonly(target.engine) as session, pytest.raises(ValueError):
        verify_domains(session, target.engine, TemporaryLocalArtifactStore(root.path), changed)
    assert capture(target.engine).summary == value.summary


def test_required_gate_cannot_skip(monkeypatch, tmp_path):
    # Exercise the availability condition itself without touching any database.
    monkeypatch.setenv("RECOVERY_DRILL_REQUIRED", "true")
    monkeypatch.delenv("RECOVERY_POSTGRES_CONTAINER_ID", raising=False)
    with pytest.raises(pytest.fail.Exception, match="Required Linux PostgreSQL"):
        next(recovery_source.__wrapped__(tmp_path, monkeypatch))
