from __future__ import annotations

import copy
import os
import sys
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest.mock import MagicMock, Mock
from uuid import uuid4

import pytest
from psycopg._queries import _query2pg
from pydantic import ValidationError
from sqlalchemy.dialects.postgresql.psycopg import PGDialect_psycopg
from sqlalchemy.engine import make_url

from core.recovery_drill import backup as backups
from core.recovery_drill import ownership
from core.recovery_drill.contracts import (
    BASELINE,
    AuthoritySummary,
    BackupManifestV1,
    DrillError,
    Failure,
    Member,
    ReleaseIdentity,
    RestoreQuarantineReceiptV1,
    RestoreReceiptV1,
    RollbackDrillReceiptV1,
    SafetyResult,
    TableSummary,
    ToolVersions,
    backup_set_digest,
    canonical,
    digest,
)
from core.recovery_drill.files import OwnedRoot, check_canaries
from core.recovery_drill.inventory import (
    CATALOG,
    TABLES,
    Snapshot,
    require_public_schema_baseline,
    tagged,
)
from core.recovery_drill.ownership import (
    OwnedDatabase,
    PostgresHarness,
    bootstrap_url,
    bounded_command,
)
from core.recovery_drill.quarantine import QuarantineGate
from core.recovery_drill.rollback import Installation, LogicalSelection, safety, worker_environment


def summary() -> AuthoritySummary:
    return AuthoritySummary(
        tables=tuple(TableSummary(table=name, row_count=0, sha256="1" * 64) for name in TABLES),
        domain_digest="2" * 64,
        operations_digest="3" * 64,
        catalog_digest="4" * 64,
    )


def release(sha: str = BASELINE, *, origin: str = "SOURCE_REBUILT") -> ReleaseIdentity:
    return ReleaseIdentity(
        source_git_sha=sha,
        build_id="richman-" + digest(sha.encode()),
        bundle_digest="1" * 64,
        manifest_digest="2" * 64,
        wheel_digest="3" * 64,
        runtime_lock_digest="4" * 64,
        origin=origin,
    )


def manifest() -> BackupManifestV1:
    return BackupManifestV1(
        backup_id=uuid4(),
        created_at=datetime.now(UTC),
        source_release=release(),
        fixture_generator_sha="a" * 40,
        fixture_contract="ACCEPTED_SYNTHETIC_KRX_FULL_AUTHORITY_V1",
        source_database_fingerprint="a" * 64,
        tools=ToolVersions(
            server="17.11",
            pg_dump="pg_dump (PostgreSQL) 17.11",
            pg_restore="pg_restore (PostgreSQL) 17.11",
            image_digest="sha256:" + "b" * 64,
        ),
        dump=Member(path="database.dump", size=5, sha256=digest(b"PGDMP")),
        external_members=(),
        external_inventory_digest=digest(canonical([])),
        authority=summary(),
    )


def test_manifest_frozen_canonical_external_digest_binding() -> None:
    value = manifest()
    raw = value.canonical_bytes()
    assert BackupManifestV1.model_validate_json(raw) == value
    with pytest.raises(ValidationError):
        value.created_at = datetime.now(UTC)
    m, s = backup_set_digest(value)
    assert m == digest(raw) and s != m
    changed = value.model_dump()
    changed["created_at"] += timedelta(seconds=1)
    assert backup_set_digest(BackupManifestV1.model_validate(changed)) != (m, s)


@pytest.mark.parametrize(
    "change",
    [
        {"schema_version": 2},
        {"schema_version": True},
        {"restore_contract_version": 2},
        {"restore_contract_version": True},
        {"DATABASE_URL": "fake"},
        {"created_at": datetime(2026, 1, 1)},
        {"external_inventory_digest": "0" * 64},
        {"classification": "PRODUCTION"},
    ],
)
def test_manifest_rejects_invalid_contract(change: dict) -> None:
    values = manifest().model_dump()
    values.update(change)
    with pytest.raises(ValidationError):
        BackupManifestV1.model_validate(values)


@pytest.mark.parametrize(
    "path", ["../escape", "/absolute", "a//b", "a/./b", "a\\b", "a:drive", "a\x00b"]
)
def test_member_path_rejection(path: str) -> None:
    with pytest.raises(ValidationError):
        Member(path=path, size=0, sha256="0" * 64)


def test_external_duplicate_and_size_bounds() -> None:
    member = Member(path="objects/raw", size=1, sha256="1" * 64)
    data = manifest().model_dump()
    members = (member, member)
    data.update(
        external_members=members,
        external_inventory_digest=digest(canonical([m.model_dump(mode="json") for m in members])),
    )
    with pytest.raises(ValidationError):
        BackupManifestV1.model_validate(data)
    with pytest.raises(ValidationError):
        Member(path="dump", size=33 * 1024 * 1024, sha256="0" * 64)


@pytest.mark.skipif(os.name != "posix", reason="Linux descriptor security is authoritative")
def test_secure_root_rejects_overwrite_link_alias_and_oversize(tmp_path: Path) -> None:
    root = OwnedRoot.create(tmp_path / "owned")
    root.write("objects/raw", b"abc")
    assert root.read("objects/raw", 3) == b"abc"
    with pytest.raises((DrillError, FileExistsError)):
        root.write("objects/raw", b"overwrite")
    with pytest.raises(DrillError):
        root.read("objects/raw", 2)
    with pytest.raises(DrillError):
        replace(root).validate()
    os.link(root.path / "objects/raw", root.path / "hardlink")
    with pytest.raises(DrillError):
        root.inventory()
    (root.path / "hardlink").unlink()
    (root.path / "alias").symlink_to(tmp_path)
    with pytest.raises(DrillError):
        root.inventory()
    with pytest.raises(DrillError):
        root.write("alias/escape", b"x")


@pytest.mark.parametrize(
    "url,env",
    [
        ("postgresql+psycopg://richman:ci_disposable_only@remote:5432/richman_test", "DEVELOPMENT"),
        (
            "postgresql+psycopg://richman:ci_disposable_only@localhost:5432/richman_test",
            "DEVELOPMENT",
        ),
        (
            "postgresql+psycopg://richman:ci_disposable_only@127.0.0.1:5432/richman_test?hostaddr=remote",
            "DEVELOPMENT",
        ),
        ("postgresql+psycopg://richman:ci_disposable_only@127.0.0.1:5432/user_db", "DEVELOPMENT"),
        ("postgresql+psycopg://richman:ci_disposable_only@127.0.0.1:5432/richman_test", "PAPER"),
        (
            "postgresql+psycopg://richman:ci_disposable_only@127.0.0.1:5432/richman_test",
            "PRODUCTION",
        ),
    ],
)
def test_remote_shared_or_wrong_environment_rejected(url: str, env: str) -> None:
    with pytest.raises(DrillError):
        bootstrap_url(url, env)


def capability() -> OwnedDatabase:
    run_id, name = uuid4(), "richman_recovery_" + uuid4().hex
    fingerprint = digest(
        canonical(
            {"run": str(run_id), "name": name, "oid": 100, "owner": "richman", "binding": "e" * 64}
        )
    )
    token = b"x" * 32
    return OwnedDatabase(
        run_id,
        os.getpid(),
        name,
        100,
        "richman",
        fingerprint,
        digest(token + fingerprint.encode()),
        token,
        MagicMock(),
        make_url("postgresql+psycopg://richman:ci_disposable_only@127.0.0.1:5432/richman_test"),
        "e" * 64,
    )


@pytest.mark.parametrize(
    "change", [{}, {"pid": -1}, {"oid": 101}, {"token": b"z" * 32}, {"binding_digest": "d" * 64}]
)
def test_ownership_forgery_replay_rejection_before_io(change: dict) -> None:
    cap = capability()
    harness = object.__new__(PostgresHarness)
    harness.registry = {cap.name: cap}
    harness.run_id, harness.binding = cap.run_id, cap.binding_digest
    forged = replace(cap, **change)
    with pytest.raises(DrillError):
        harness.validate(forged)
    harness.registry.clear()
    with pytest.raises(DrillError):
        harness.cleanup(cap)
    cap.engine.dispose.assert_not_called()


@pytest.mark.parametrize(
    "mismatch", ["database", "oid", "owner", "cluster", "sentinel", "container"]
)
def test_live_ownership_mismatch_prevents_drop_and_dispose(mismatch: str) -> None:
    cap = capability()
    harness = object.__new__(PostgresHarness)
    harness.registry, harness.run_id, harness.binding = (
        {cap.name: cap},
        cap.run_id,
        cap.binding_digest,
    )
    harness.cluster, harness.image_digest = "123", "sha256:" + "1" * 64
    harness._container_binding = Mock(return_value=harness.image_digest)
    row = [cap.name, cap.oid, cap.owner, harness.cluster]
    sentinel = [(cap.run_id, cap.commitment)]
    if mismatch == "container":
        harness._container_binding.return_value = "sha256:" + "2" * 64
    elif mismatch == "sentinel":
        sentinel = [(uuid4(), cap.commitment)]
    else:
        index = {"database": 0, "oid": 1, "owner": 2, "cluster": 3}[mismatch]
        row[index] = 101 if mismatch == "oid" else "mismatched"
    connection = cap.engine.connect.return_value.__enter__.return_value
    connection.exec_driver_sql.side_effect = [
        Mock(one=Mock(return_value=tuple(row))),
        Mock(all=Mock(return_value=sentinel)),
    ]
    harness.admin = Mock()
    with pytest.raises(DrillError, match=Failure.OWNERSHIP.value):
        harness.cleanup(cap)
    harness.admin.connect.assert_not_called()
    cap.engine.dispose.assert_not_called()


def test_cleanup_validates_whole_capability_set_before_any_drop() -> None:
    first, second = capability(), capability()
    harness = object.__new__(PostgresHarness)
    harness.registry = {first.name: first, second.name: second}
    harness.validate = Mock(side_effect=[None, DrillError(Failure.OWNERSHIP)])
    harness.cleanup = Mock()
    with pytest.raises(DrillError):
        harness.close()
    harness.cleanup.assert_not_called()


def test_empty_target_catalog_queries_preserve_literal_percent_through_psycopg() -> None:
    cap, source = capability(), capability()
    harness = object.__new__(PostgresHarness)
    harness.validate = Mock()
    connection = cap.engine.connect.return_value.__enter__.return_value
    patterns = []

    def driver(statement):
        # Use the real driver parser with the empty parameter mapping SQLAlchemy supplies.
        sql = _query2pg(statement.encode(), "utf-8")[0].decode()
        result = Mock()
        if "NOT LIKE" in sql:
            patterns.append(sql)
            assert "NOT LIKE 'pg_%'" in sql
        if "SELECT n.nspname,c.relname" in sql:
            result.all.return_value = [
                ("_richman_drill_control", "ownership"),
                ("_richman_drill_control", "ownership_pkey"),
            ]
        elif sql == CATALOG["schemas"]:
            result.mappings.return_value = [public_schema_baseline()]
        elif "SELECT extname" in sql:
            result.scalars.return_value.all.return_value = ["plpgsql"]
        elif "SELECT nspname" in sql:
            result.scalars.return_value.all.return_value = ["public", "_richman_drill_control"]
        else:
            result.scalar_one.return_value = 0
        return result

    connection.exec_driver_sql.side_effect = driver
    connection.execute.side_effect = lambda statement: driver(
        str(statement.compile(dialect=PGDialect_psycopg()))
    )
    harness.empty_target(cap, source)
    assert len(patterns) == 4
    assert any("pg_class" in sql for sql in patterns)
    assert any("pg_namespace WHERE" in sql for sql in patterns)
    assert any("pg_proc" in sql for sql in patterns)
    assert any("pg_collation" in sql for sql in patterns)


def public_schema_baseline() -> dict:
    return {
        "nspname": "public",
        "owner": "pg_database_owner",
        "acl": "{pg_database_owner=UC/pg_database_owner,=U/pg_database_owner}",
    }


@pytest.mark.parametrize(
    "change",
    [
        {"owner": "richman"},
        {"acl": None},
        {"acl": "{pg_database_owner=UC/pg_database_owner,=UC/pg_database_owner}"},
        {"acl": "{richman=UC/richman,=U/richman}"},
        {"nspname": "missing"},
    ],
)
def test_public_schema_authority_must_equal_builtin_baseline(change) -> None:
    require_public_schema_baseline([public_schema_baseline()])
    with pytest.raises(DrillError, match=Failure.AUTHORITY.value):
        require_public_schema_baseline([public_schema_baseline() | change])


@pytest.mark.parametrize(
    "fault",
    ["none", "public", "schema", "table", "data", "rls", "duplicate", "control", "malformed"],
)
def test_archive_toc_contract_rejects_incomplete_or_colliding_archive(fault) -> None:
    entries = ["SCHEMA - market_data richman", "SCHEMA - operations richman"]
    entries += [
        f"{kind} {table.replace('.', ' ')} richman"
        for kind in ("TABLE", "TABLE DATA", "ROW SECURITY")
        for table in TABLES
    ]
    remove = {
        "schema": "SCHEMA - operations richman",
        "table": "TABLE public alembic_version richman",
        "data": "TABLE DATA public alembic_version richman",
        "rls": "ROW SECURITY public alembic_version richman",
    }
    if fault in remove:
        entries.remove(remove[fault])
    elif fault == "public":
        entries.append("SCHEMA - public pg_database_owner")
    elif fault == "duplicate":
        entries.append("TABLE public alembic_version richman")
    elif fault == "control":
        entries.append("ACL _richman_drill_control TABLE ownership richman")
    toc = b"; Archive created by pg_dump\n" + b"\n".join(
        f"{i}; 0 0 {entry}".encode() for i, entry in enumerate(entries, 1)
    )
    if fault == "malformed":
        toc += b"\nnot a TOC entry"
    harness = Mock()
    harness.client.return_value = toc
    if fault == "none":
        backups.verify_archive_toc(harness, b"PGDMP")
    else:
        with pytest.raises(DrillError, match=Failure.INTEGRITY.value):
            backups.verify_archive_toc(harness, b"PGDMP")


@pytest.mark.parametrize("residual", [False, True])
def test_quiescence_waits_only_for_observed_residual_sessions(monkeypatch, residual) -> None:
    cap = capability()
    harness = object.__new__(PostgresHarness)
    harness.validate, harness.admin = Mock(), MagicMock()
    connection = harness.admin.connect.return_value.__enter__.return_value
    samples = [(1, 0, 0), (0, 0, 0)] if residual else [(0, 0, 0)]
    connection.execute.return_value.one.side_effect = samples
    clock = Mock(monotonic=Mock(return_value=0), sleep=Mock())
    monkeypatch.setattr(ownership, "time", clock)
    harness.quiescent(cap)
    harness.validate.assert_called_once_with(cap)
    cap.engine.dispose.assert_called_once_with()
    assert connection.execute.call_count == len(samples)
    assert clock.sleep.call_count == int(residual)


@pytest.mark.parametrize("counts", [(1, 1, 0), (1, 0, 1), (1, 0, 0)])
def test_quiescence_timeout_rejects_every_remaining_session_with_count_only_notes(
    monkeypatch, counts
) -> None:
    cap = capability()
    harness = object.__new__(PostgresHarness)
    harness.validate, harness.admin = Mock(), MagicMock()
    connection = harness.admin.connect.return_value.__enter__.return_value
    connection.execute.return_value.one.return_value = counts
    clock = Mock(monotonic=Mock(side_effect=[0, 1, 3]), sleep=Mock())
    monkeypatch.setattr(ownership, "time", clock)
    with pytest.raises(DrillError, match=Failure.PREFLIGHT.value) as failure:
        harness.quiescent(cap)
    notes = " ".join(failure.value.__notes__)
    assert f"source_session_count={counts[0]}" in notes
    assert f"active_session_count={counts[1]}" in notes
    assert f"idle_in_transaction_session_count={counts[2]}" in notes
    assert cap.name not in notes and cap.commitment not in notes
    assert connection.execute.call_count == 2
    clock.sleep.assert_called_once_with(0.05)
    for call in connection.execute.call_args_list:
        sql, params = call.args
        assert str(sql).startswith("SELECT count(*)") and params == {"oid": cap.oid}
        assert "pg_terminate_backend" not in str(sql)
        assert "query" not in str(sql) and "application_name" not in str(sql)


def test_quiescence_ownership_failure_precedes_dispose_poll_and_sleep(monkeypatch) -> None:
    cap = capability()
    harness = object.__new__(PostgresHarness)
    harness.registry, harness.run_id, harness.binding = (
        {cap.name: cap},
        cap.run_id,
        cap.binding_digest,
    )
    harness.admin = Mock()
    clock = Mock()
    monkeypatch.setattr(ownership, "time", clock)
    with pytest.raises(DrillError, match=Failure.OWNERSHIP.value):
        harness.quiescent(replace(cap))
    cap.engine.dispose.assert_not_called()
    harness.admin.connect.assert_not_called()
    clock.monotonic.assert_not_called()
    clock.sleep.assert_not_called()


def test_quiescence_late_empty_observation_does_not_extend_deadline(monkeypatch) -> None:
    cap = capability()
    harness = object.__new__(PostgresHarness)
    harness.validate, harness.admin = Mock(), MagicMock()
    connection = harness.admin.connect.return_value.__enter__.return_value
    connection.execute.return_value.one.side_effect = [(1, 0, 0), (0, 0, 0)]
    clock = Mock(monotonic=Mock(side_effect=[0, 1, 4]), sleep=Mock())
    monkeypatch.setattr(ownership, "time", clock)
    with pytest.raises(DrillError, match=Failure.PREFLIGHT.value):
        harness.quiescent(cap)
    assert connection.execute.call_count == 2
    clock.sleep.assert_called_once_with(0.05)


def test_tagged_equality_preserves_exact_numeric_bytes_null_and_array_order() -> None:
    assert tagged(9007199254740993) != tagged("9007199254740993")
    assert tagged(None) != tagged("") != tagged(b"")
    assert tagged([1, 2]) != tagged([2, 1])
    assert tagged(b"{}") != tagged(b"{ }")
    with pytest.raises(DrillError):
        tagged(1.5)


@pytest.mark.skipif(os.name != "posix", reason="Linux subprocess bounds authoritative")
def test_bounded_command_failure_timeout_output_limit() -> None:
    assert bounded_command([sys.executable, "-c", "print('ok')"]) == b"ok\n"
    for script, code, kwargs in [
        ("raise SystemExit(9)", Failure.COMMAND, {}),
        ("import time; time.sleep(1)", Failure.TIMEOUT, {"timeout": 0.02}),
        ("print('x'*10000)", Failure.LIMIT, {"maximum": 20}),
    ]:
        with pytest.raises(DrillError) as error:
            bounded_command([sys.executable, "-c", script], **kwargs)
        assert error.value.code == code


@pytest.mark.skipif(os.name != "posix", reason="Linux descriptor security authoritative")
@pytest.mark.parametrize("tamper", ["dump", "manifest", "extra", "forged"])
def test_verified_backup_rejects_tamper_before_restore(tmp_path: Path, tamper: str) -> None:
    root = OwnedRoot.create(tmp_path / "backup")
    value = manifest()
    root.write("database.dump", b"PGDMP")
    root.write("backup-manifest.json", value.canonical_bytes())
    m, s = backup_set_digest(value)
    before = Snapshot(value.authority, {}, {})
    backup = backups.VerifiedBackup(os.getpid(), capability(), root, value, m, s, before, 1)
    backups._BACKUPS[value.backup_id] = backup
    assert backups.verify_backup(backup) == b"PGDMP"
    if tamper == "dump":
        (root.path / "database.dump").write_bytes(b"PGDXX")
    if tamper == "manifest":
        (root.path / "backup-manifest.json").write_bytes(value.canonical_bytes() + b" ")
    if tamper == "extra":
        root.write("unexpected", b"x")
    if tamper == "forged":
        backup = replace(backup)
    with pytest.raises((DrillError, ValidationError)):
        backups.verify_backup(backup)


@pytest.mark.skipif(os.name != "posix", reason="Linux quarantine receipt file authoritative")
def test_quarantine_all_original_states_rejected_before_spawn_or_write(
    tmp_path: Path, monkeypatch
) -> None:
    cap, harness = capability(), Mock()
    scopes = [uuid4() for _ in range(5)]
    rows = {
        "operations.worker_leases": [
            dict(environment="DEVELOPMENT", runtime_scope=s, state=state)
            for s, state in zip(
                scopes, ("old", "expired", "fresh", "future", "released"), strict=True
            )
        ]
    }
    original = Snapshot(summary(), rows, {})
    monkeypatch.setattr("core.recovery_drill.quarantine.capture", lambda *_a, **_kw: original)
    gate = QuarantineGate(
        harness, cap, original, OwnedRoot.create(tmp_path / "q"), uuid4(), uuid4()
    )
    harness.reset_mock()
    saved = copy.deepcopy(rows)
    for scope in scopes:
        with pytest.raises(DrillError):
            worker_environment(gate, Installation(tmp_path, release()), scope)
    harness.validate.assert_not_called()
    assert rows == saved
    fresh = uuid4()
    gate.approve(fresh, BASELINE)
    gate.before_spawn(fresh, BASELINE)
    with pytest.raises(DrillError):
        gate.before_spawn(fresh, BASELINE)  # Consumed approvals cannot spawn a second process.
    with pytest.raises(DrillError):
        gate.before_spawn(fresh, "a" * 40)
    (gate.root.path / "quarantine.json").write_bytes(b"{}")
    with pytest.raises(DrillError):
        gate.before_spawn(fresh, BASELINE)


def test_pre_activation_failure_keeps_n_and_post_failure_reselects_n(tmp_path: Path) -> None:
    n = Installation(tmp_path / "n", release())
    candidate = Installation(tmp_path / "candidate", release("a" * 40, origin="CANDIDATE"))
    selection = LogicalSelection(n)
    with pytest.raises(DrillError):
        selection.activate(candidate, smoke_ok=False)
    assert selection.active is n
    selection.activate(candidate, smoke_ok=True)
    assert selection.active is candidate
    selection.activate(n, smoke_ok=True)
    assert selection.active is n


def test_secret_canaries_and_nonzero_safety_fail_closed() -> None:
    canary = b"RECOVERY_FAKE_SECRET_CANARY"
    check_canaries([b"safe"], (canary,))
    with pytest.raises(DrillError):
        check_canaries([canary], (canary,))
    for raw in (
        b'{"broker_calls":1,"retry_order_construction":0}',
        b'{"broker_calls":false,"retry_order_construction":0}',
        b"{}",
        b'{"broker_calls":1,"broker_calls":0,"retry_order_construction":0}',
        b'{"broker_calls":0,"retry_order_construction":0}\nRAW_PRIVATE_TEXT',
        b"null",
    ):
        with pytest.raises(DrillError):
            safety(raw)


def test_receipts_forbid_original_artifact_claim_and_wrong_rollback_identity() -> None:
    now = datetime.now(UTC)
    data = dict(
        rollback_id=uuid4(),
        artifact_model="SOURCE_REBUILT_ROLLBACK_DRILL",
        n=release(),
        n_plus_1=release("a" * 40, origin="CANDIDATE"),
        compatibility="COMPATIBLE",
        pre_activation_failure="PRE_ACTIVATION_FAILED",
        post_activation_failure="ACTIVATION_SMOKE_FAILED",
        candidate_stopped_joined=True,
        selected_source_sha=BASELINE,
        authority_before_digest="1" * 64,
        authority_after_digest="1" * 64,
        original_operations_digest="2" * 64,
        quarantine_digest="3" * 64,
        safety=SafetyResult(unknown_order_count=1, recovery="COMPLETE_DISABLED_DEGRADED"),
        started_at=now,
        completed_at=now,
        duration_ms=1,
    )
    value = RollbackDrillReceiptV1(**data)
    assert RollbackDrillReceiptV1.model_validate_json(value.canonical_bytes()) == value
    for change in (
        {"artifact_model": "ORIGINAL_ACCEPTED_ARTIFACT"},
        {"selected_source_sha": "b" * 40},
        {"authority_after_digest": "f" * 64},
    ):
        with pytest.raises(ValidationError):
            RollbackDrillReceiptV1(**(data | change))
    with pytest.raises(ValidationError):
        RestoreQuarantineReceiptV1.model_validate({"schema_version": 2})


def write_metadata_evidence(tmp_path: Path) -> OwnedRoot:
    from core.recovery_drill.evidence import EvidenceResultV1

    now, restored_id = datetime.now(UTC), uuid4()
    backup = manifest()
    # Sorted digest inventory is canonical; raw original UUIDs never enter evidence.
    q = RestoreQuarantineReceiptV1(
        backup_id=backup.backup_id,
        restore_id=restored_id,
        target_database_fingerprint="b" * 64,
        restored_scopes=tuple(sorted(digest(str(i).encode()) for i in range(5))),
        original_operations_digest=backup.authority.operations_digest,
        status="QUARANTINED_REGARDLESS_OF_CLOCK",
        isolation="CURRENT_HARNESS_OWNED",
        previous_process_proof="NO_SENDER_PROCESS_CREATED",
    )
    m, s = backup_set_digest(backup)
    safe = SafetyResult(unknown_order_count=1, recovery="COMPLETE_DISABLED_DEGRADED")
    restored = RestoreReceiptV1(
        restore_id=restored_id,
        backup_id=backup.backup_id,
        manifest_digest=m,
        backup_set_digest=s,
        target_database_fingerprint=q.target_database_fingerprint,
        external_root_fingerprint="c" * 64,
        authority=backup.authority,
        external_verification="EXACT_BYTES_AND_DB_LINKAGE",
        quarantine_digest=digest(q.canonical_bytes()),
        safety=safe,
        release=backup.source_release,
        tools=backup.tools,
        started_at=now,
        completed_at=now,
        backup_duration_ms=0,
        restore_duration_ms=0,
        verification_duration_ms=0,
    )
    rollback = RollbackDrillReceiptV1(
        rollback_id=uuid4(),
        artifact_model="SOURCE_REBUILT_ROLLBACK_DRILL",
        n=backup.source_release,
        n_plus_1=release("a" * 40, origin="CANDIDATE"),
        compatibility="COMPATIBLE",
        pre_activation_failure="PRE_ACTIVATION_FAILED",
        post_activation_failure="ACTIVATION_SMOKE_FAILED",
        candidate_stopped_joined=True,
        selected_source_sha=BASELINE,
        authority_before_digest=backup.authority.domain_digest,
        authority_after_digest=backup.authority.domain_digest,
        original_operations_digest=backup.authority.operations_digest,
        quarantine_digest=digest(q.canonical_bytes()),
        safety=safe,
        started_at=now,
        completed_at=now,
        duration_ms=0,
    )
    result = EvidenceResultV1(
        verification="PASS",
        source_git_sha="a" * 40,
        ci_run_id="123",
        ci_attempt="1",
        event="push",
        rpo="UNDEFINED",
        rto="UNDEFINED",
        quarantined_scope_count=5,
        approved_new_scope_count=4,
    )
    data = {
        "backup-manifest.json": backup.canonical_bytes(),
        "quarantine-receipt.json": q.canonical_bytes(),
        "restore-receipt.json": restored.canonical_bytes(),
        "rollback-receipt.json": rollback.canonical_bytes(),
        "result.json": result.canonical_bytes(),
        "dump-digest.json": canonical(backup.dump),
        "authority-summary.json": canonical(backup.authority),
        "external-inventory.json": canonical([]),
    }
    root = OwnedRoot.create(tmp_path / "metadata")
    for name, value in data.items():
        root.write(name, value)
    root.write(
        "SHA256SUMS.json",
        canonical(
            [
                {"path": name, "size": len(value), "sha256": digest(value)}
                for name, value in sorted(data.items())
            ]
        ),
    )
    return root


@pytest.mark.parametrize(
    "fault", ["none", "tamper", "extra", "missing", "link", "candidate", "token", "binding"]
)
@pytest.mark.skipif(os.name != "posix", reason="Linux evidence descriptor safety authoritative")
def test_metadata_allowlist_and_cross_receipt_verification(tmp_path: Path, fault: str) -> None:
    from core.recovery_drill.evidence import verify_evidence

    root = write_metadata_evidence(tmp_path)
    canary = b"RECOVERY_FAKE_SECRET_CANARY"
    if fault == "none":
        verify_evidence(root.path, "a" * 40, (canary,))
        return
    if fault == "tamper":
        (root.path / "restore-receipt.json").write_bytes(b"{}")
    elif fault == "extra":
        root.write("database.dump", b"must never upload")
    elif fault == "missing":
        (root.path / "authority-summary.json").unlink()
    elif fault == "link":
        (root.path / "result.json").unlink()
        (root.path / "result.json").symlink_to(root.path / "restore-receipt.json")
    elif fault == "token":
        (root.path / "result.json").write_bytes(canary)
    elif fault == "binding":
        import json

        data = json.loads((root.path / "restore-receipt.json").read_bytes())
        data["target_database_fingerprint"] = "f" * 64
        (root.path / "restore-receipt.json").write_bytes(canonical(data))
        (root.path / "SHA256SUMS.json").write_bytes(
            canonical(
                [
                    {
                        "path": name,
                        "size": len((root.path / name).read_bytes()),
                        "sha256": digest((root.path / name).read_bytes()),
                    }
                    for name in sorted(n for n in root.inventory() if n != "SHA256SUMS.json")
                ]
            )
        )
    with pytest.raises((DrillError, OSError, ValidationError)):
        verify_evidence(root.path, "b" * 40 if fault == "candidate" else "a" * 40, (canary,))


@pytest.mark.parametrize(
    "change",
    [
        {"broker_calls": False},
        {"trading_enabled": 0},
        {"live_trading_enabled": True},
        {"auto_resubmit_policy": "ALLOWED"},
    ],
)
def test_disabled_safety_receipt_strict_flags(change: dict) -> None:
    with pytest.raises(ValidationError):
        SafetyResult(unknown_order_count=1, recovery="COMPLETE_DISABLED_DEGRADED", **change)


@pytest.mark.skipif(os.name != "posix", reason="Linux process lifecycle authoritative")
@pytest.mark.parametrize("fault", ["none", "nonzero", "overflow", "shutdown"])
def test_active_candidate_real_process_stop_join_and_failures(tmp_path: Path, fault: str) -> None:
    from core.recovery_drill.rollback import ActiveCandidate

    bin_path = tmp_path / "venv/bin"
    bin_path.mkdir(parents=True)
    (bin_path / "python").symlink_to(sys.executable)
    gate = Mock()
    gate.target.url = capability().url
    gate.target.name = capability().name
    guard = """
import json, time
calls = []
class WorkerSettings:
    trading_enabled = False
    live_trading_enabled = False
settings = WorkerSettings()
class Value:
    value = 'DEGRADED'
class Recovery:
    complete = True
    unknown_order_count = 1
class Worker:
    state = Value()
    recovery = Recovery()
    def step(self): pass
    def shutdown(self):
        value = Value()
        value.value = 'DISABLED'
        return value
class Engine:
    def dispose(self): pass
worker, engine = Worker(), Engine()
assert worker.shutdown().value == 'DISABLED'
"""
    if fault == "nonzero":
        guard = guard.replace("calls = []", "calls = [1]")
    elif fault == "overflow":
        guard = guard.replace("calls = []", "calls = []\nprint('X'*100000, flush=True)")
    elif fault == "shutdown":
        guard = guard.replace("def shutdown(self):", "def shutdown(self):\n        time.sleep(10)")
    install = Installation(tmp_path, release("a" * 40, origin="CANDIDATE"))
    if fault in {"nonzero", "overflow"}:
        with pytest.raises(DrillError):
            ActiveCandidate(gate, install, guard)
        gate.after_recovery.assert_not_called()
        return
    child = ActiveCandidate(gate, install, guard)
    if fault == "shutdown":
        with pytest.raises(DrillError, match=Failure.TIMEOUT.value):
            child.stop()
        gate.after_recovery.assert_not_called()
    else:
        assert child.stop().broker_calls == 0
        gate.after_recovery.assert_called_once()
    assert child.process.poll() is not None and all(not r.is_alive() for r in child.readers)
