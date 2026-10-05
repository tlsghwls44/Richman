"""Trusted in-process backup sets; no arbitrary archive or database interface."""

from __future__ import annotations

import os
import re
import time
from dataclasses import dataclass
from datetime import UTC, datetime
from uuid import UUID, uuid4

from core.market_data.artifact_store import TemporaryLocalArtifactStore
from core.market_data.contracts import RawArtifactIdentity
from core.recovery_drill.contracts import (
    MAX_DUMP,
    MAX_EXTERNAL,
    MAX_MEMBER,
    MAX_SET,
    MAX_SQL,
    BackupManifestV1,
    Failure,
    Member,
    ReleaseIdentity,
    backup_set_digest,
    canonical,
    digest,
    require,
)
from core.recovery_drill.files import OwnedRoot, check_canaries
from core.recovery_drill.inventory import TABLES, Snapshot, capture, require_authority_equal
from core.recovery_drill.ownership import OwnedDatabase, PostgresHarness

_BACKUPS: dict[UUID, VerifiedBackup] = {}


@dataclass(frozen=True, repr=False)
class VerifiedBackup:
    pid: int
    source: OwnedDatabase
    root: OwnedRoot
    manifest: BackupManifestV1
    manifest_digest: str
    set_digest: str
    before: Snapshot
    duration_ms: int


def external_inventory(value: Snapshot, root: OwnedRoot) -> tuple[Member, ...]:
    members = []
    for row in value.rows["market_data.raw_artifacts"]:
        identity = RawArtifactIdentity(
            content_sha256=row["content_sha256"], content_length=row["content_length"]
        )
        path = TemporaryLocalArtifactStore.object_key(identity)
        payload = root.read(path, MAX_MEMBER)
        require(
            len(payload) == identity.content_length and digest(payload) == identity.content_sha256
        )
        members.append(
            Member(
                path=path,
                size=len(payload),
                sha256=digest(payload),
                linkage_digest=digest(
                    canonical([identity.content_sha256, identity.content_length])
                ),
            )
        )
    result = tuple(sorted(members, key=lambda x: x.path))
    require(len(result) <= 32 and sum(m.size for m in result) <= MAX_EXTERNAL, Failure.LIMIT)
    require(root.inventory() == tuple(m.path for m in result), Failure.INTEGRITY)
    return result


def verify_archive_toc(harness: PostgresHarness, dump: bytes) -> None:
    """Inspect the actual PG17 archive before publishing or executing it."""
    toc = harness.client("pg_restore", ["--list"], payload=dump, maximum=MAX_SQL)
    entries = []
    for line in toc.splitlines():
        if not line or line.startswith(b";"):
            continue
        match = re.fullmatch(rb"\d+;\s+\d+\s+\d+\s+(.+)", line)
        require(match is not None, Failure.INTEGRITY)
        assert match is not None
        entries.append(match[1])
    require(
        sorted(e for e in entries if e.startswith(b"SCHEMA "))
        == [b"SCHEMA - market_data richman", b"SCHEMA - operations richman"],
        Failure.INTEGRITY,
    )
    # Exact sets also reject table-only dumps, missing data/RLS and leaked control tables.
    for kind in ("TABLE", "TABLE DATA", "ROW SECURITY"):
        expected = sorted(f"{kind} {table.replace('.', ' ')} richman".encode() for table in TABLES)
        actual = sorted(
            e
            for e in entries
            if e.startswith(kind.encode() + b" ")
            and (kind != "TABLE" or not e.startswith(b"TABLE DATA "))
        )
        require(actual == expected, Failure.INTEGRITY)
    require(not any(b"_richman_drill_control" in e for e in entries), Failure.INTEGRITY)


def build_backup(
    harness: PostgresHarness,
    source: OwnedDatabase,
    objects: OwnedRoot,
    output: OwnedRoot,
    release: ReleaseIdentity,
    generator_sha: str,
    canaries: tuple[bytes, ...],
) -> VerifiedBackup:
    harness.validate(source)
    require(output.inventory() == (), Failure.PATH)
    started = time.monotonic()
    store = TemporaryLocalArtifactStore(objects.path)
    before = capture(source.engine)
    external = external_inventory(before, objects)
    require(capture(source.engine, store).summary == before.summary, Failure.AUTHORITY)
    harness.quiescent(source)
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
            # PG17's default selection omits built-in public creation; explicit --schema
            # bypasses that special case. capture() admits only our three authority schemas
            # plus this sentinel schema, and proves public's template0 owner/ACL first.
            "--exclude-schema=_richman_drill_control",
        ],
        maximum=MAX_DUMP,
    )
    require(dump.startswith(b"PGDMP") and len(dump) <= MAX_DUMP, Failure.INTEGRITY)
    verify_archive_toc(harness, dump)
    decoded = harness.client("pg_restore", ["--file=-"], payload=dump, maximum=MAX_SQL)
    payloads = [dump, decoded]
    for member in external:
        payload = objects.read(member.path, MAX_MEMBER)
        output.write(member.path, payload)
        payloads.append(payload)
    # Decode canonical bytea separately: SQL hex escaping is not a canary scan proof.
    for values in before.rows.values():
        for row in values:
            for value in row.values():
                if isinstance(value, (bytes, memoryview)):
                    payloads.append(bytes(value))
    check_canaries(payloads, canaries)
    output.write("database.dump", dump)
    after = capture(source.engine, store)
    require(
        before.summary == after.summary and external_inventory(after, objects) == external,
        Failure.AUTHORITY,
    )
    harness.validate(source)
    harness.quiescent(source)
    manifest = BackupManifestV1(
        backup_id=uuid4(),
        created_at=datetime.now(UTC),
        source_release=release,
        fixture_generator_sha=generator_sha,
        fixture_contract="ACCEPTED_SYNTHETIC_KRX_FULL_AUTHORITY_V1",
        source_database_fingerprint=source.fingerprint,
        tools=harness.versions,
        dump=Member(path="database.dump", size=len(dump), sha256=digest(dump)),
        external_members=external,
        external_inventory_digest=digest(canonical([m.model_dump(mode="json") for m in external])),
        authority=before.summary,
    )
    check_canaries([manifest.canonical_bytes()], canaries)
    require(
        len(dump) + sum(m.size for m in external) + len(manifest.canonical_bytes()) <= MAX_SET,
        Failure.LIMIT,
    )
    output.write("backup-manifest.json", manifest.canonical_bytes())
    m, s = backup_set_digest(manifest)
    result = VerifiedBackup(
        os.getpid(),
        source,
        output,
        manifest,
        m,
        s,
        before,
        int((time.monotonic() - started) * 1000),
    )
    _BACKUPS[manifest.backup_id] = result
    return result


def verify_backup(backup: VerifiedBackup) -> bytes:
    require(
        _BACKUPS.get(backup.manifest.backup_id) is backup and backup.pid == os.getpid(),
        Failure.OWNERSHIP,
    )
    manifest_bytes = backup.root.read("backup-manifest.json", 256 * 1024)
    manifest = BackupManifestV1.model_validate_json(manifest_bytes)
    require(
        manifest_bytes == backup.manifest.canonical_bytes()
        and manifest == backup.manifest
        and backup_set_digest(manifest) == (backup.manifest_digest, backup.set_digest)
    )
    expected = tuple(
        sorted(
            [
                "backup-manifest.json",
                manifest.dump.path,
                *(m.path for m in manifest.external_members),
            ]
        )
    )
    require(backup.root.inventory() == expected)
    for member in (manifest.dump, *manifest.external_members):
        payload = backup.root.read(member.path, member.size)
        require(len(payload) == member.size and digest(payload) == member.sha256)
    return backup.root.read(manifest.dump.path, MAX_DUMP)


def restore_backup(
    harness: PostgresHarness, backup: VerifiedBackup, target: OwnedDatabase, objects: OwnedRoot
) -> tuple[Snapshot, int, int]:
    dump = verify_backup(backup)  # External acceptance binding before executing any archive SQL.
    harness.empty_target(target, backup.source)
    require(objects.inventory() == (), Failure.PATH)
    verify_archive_toc(harness, dump)
    start = time.monotonic()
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
        ],
        payload=dump,
    )
    restore_ms = int((time.monotonic() - start) * 1000)
    for member in backup.manifest.external_members:
        objects.write(member.path, backup.root.read(member.path, MAX_MEMBER))
    start = time.monotonic()
    restored = capture(target.engine, TemporaryLocalArtifactStore(objects.path))
    require_authority_equal(backup.before, restored)
    require(external_inventory(restored, objects) == backup.manifest.external_members)
    harness.validate(target)
    return restored, restore_ms, int((time.monotonic() - start) * 1000)
