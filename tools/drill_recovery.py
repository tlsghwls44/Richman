"""SYNTHETIC DISPOSABLE recovery drill only; no production backup/deployment."""

from __future__ import annotations

import argparse
import os
import re
import signal
import subprocess
import sys
import tempfile
import time
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from core.market_data.artifact_store import TemporaryLocalArtifactStore  # noqa: E402
from core.recovery_drill.backup import build_backup, restore_backup  # noqa: E402
from core.recovery_drill.contracts import (  # noqa: E402
    BASELINE,
    DrillError,
    Failure,
    ReleaseIdentity,
    RestoreReceiptV1,
    RollbackDrillReceiptV1,
    canonical,
    digest,
    require,
)
from core.recovery_drill.evidence import verify_evidence  # noqa: E402
from core.recovery_drill.files import OwnedRoot, check_canaries  # noqa: E402
from core.recovery_drill.inventory import capture  # noqa: E402
from core.recovery_drill.ownership import PostgresHarness, bootstrap_url  # noqa: E402
from core.recovery_drill.quarantine import QuarantineGate  # noqa: E402
from core.recovery_drill.rollback import (  # noqa: E402
    ActiveCandidate,
    Installation,
    LogicalSelection,
    verify_installed,
)
from core.release.contract import HEAD, VerifiedBundle, verify  # noqa: E402
from core.release.install import install, safe_environment  # noqa: E402
from tools.drill_release import INSTALLED_GUARD  # noqa: E402
from tools.recovery_fixture import seed  # noqa: E402
from tools.release import build  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
CANARIES = (
    b"RECOVERY_FAKE_KIS_SECRET_12B3",
    b"RECOVERY_FAKE_AUTHORIZATION_12B3",
    b"RECOVERY_FAKE_ACCOUNT_12B3",
    b"RECOVERY_FAKE_DATABASE_URL_12B3",
    b"ci_disposable_only",
)


def identity(release: VerifiedBundle, origin: str) -> ReleaseIdentity:
    return ReleaseIdentity(
        source_git_sha=release.manifest["source_git_sha"],
        build_id=release.manifest["build_id"],
        bundle_digest=release.bundle_digest,
        manifest_digest=release.manifest_digest,
        wheel_digest=release.manifest["wheel"]["sha256"],
        runtime_lock_digest=release.manifest["runtime_lock_sha256"],
        origin=origin,
    )


def git_head(path: Path) -> str:
    result = subprocess.run(
        ["git", "-C", str(path), "rev-parse", "HEAD"], capture_output=True, timeout=5, check=False
    )
    require(result.returncode == 0, Failure.PREFLIGHT)
    return result.stdout.decode().strip()


def installed(bundle: Path, release: VerifiedBundle, root: Path, origin: str) -> Installation:
    values = identity(release, origin)
    path = root / values.build_id
    install(
        bundle,
        path,
        expected_source_sha=values.source_git_sha,
        expected_bundle_digest=values.bundle_digest,
    )
    return Installation(path, values)


def run(args: argparse.Namespace, evidence: OwnedRoot) -> None:
    run_number = os.environ.get("GITHUB_RUN_ID", "")
    attempt = os.environ.get("GITHUB_RUN_ATTEMPT", "")
    event = os.environ.get("GITHUB_EVENT_NAME", "")
    require(
        bool(re.fullmatch(r"[0-9]{1,20}", run_number))
        and bool(re.fullmatch(r"[0-9]{1,5}", attempt))
        and event in {"push", "pull_request", "workflow_dispatch"},
        Failure.PREFLIGHT,
    )
    require(
        git_head(ROOT) == args.expected_source_sha and args.expected_source_sha != BASELINE,
        Failure.PREFLIGHT,
    )
    require(git_head(args.baseline_checkout) == BASELINE, Failure.PREFLIGHT)
    candidate = verify(
        args.candidate_bundle,
        expected_source_sha=args.expected_source_sha,
        expected_bundle_digest=args.expected_bundle_digest,
        require_host=True,
    )
    run_id, restore_id = uuid4(), uuid4()
    started = datetime.now(UTC)
    with tempfile.TemporaryDirectory(prefix="richman-synthetic-disposable-recovery-") as temp:
        root = Path(temp).resolve()
        wheels = OwnedRoot.create(root / "baseline-wheelhouse")
        for name, payload in candidate.files.items():
            if name.startswith("wheelhouse/"):
                wheels.write(name.split("/", 1)[1], payload)
        old_output = root / "source-rebuilt-n"
        built = build(args.baseline_checkout, BASELINE, old_output, wheelhouse=wheels.path)
        n_bundle = old_output / "release.tar"
        n_verified = verify(
            n_bundle,
            expected_source_sha=BASELINE,
            expected_bundle_digest=built["bundle_digest"],
            require_host=True,
        )
        require(
            n_verified.manifest["runtime_lock_sha256"] == candidate.manifest["runtime_lock_sha256"],
            Failure.COMPATIBILITY,
        )
        n = installed(n_bundle, n_verified, root, "SOURCE_REBUILT")
        n1 = installed(args.candidate_bundle, candidate, root, "CANDIDATE")
        harness = PostgresHarness(
            bootstrap_url(os.environ.get("TEST_DATABASE_URL", ""), os.environ.get("APP_ENV", "")),
            os.environ.get("RECOVERY_POSTGRES_CONTAINER_ID", ""),
            run_id,
        )
        try:
            source, target = harness.create(), harness.create()
            env = safe_environment()
            env.update(
                APP_ENV="DEVELOPMENT",
                TRADING_ENABLED="false",
                LIVE_TRADING_ENABLED="false",
                DATABASE_URL=source.url.render_as_string(hide_password=False),
            )
            migrated = subprocess.run(
                [
                    str(n.path / "venv/bin/alembic"),
                    "-c",
                    str(n.path / "alembic.ini"),
                    "upgrade",
                    HEAD,
                ],
                env=env,
                cwd=root,
                capture_output=True,
                timeout=60,
                check=False,
            )
            require(migrated.returncode == 0, Failure.COMPATIBILITY)
            source_fixture = root / "source-fixture"
            source_fixture.mkdir(mode=0o700)
            objects = OwnedRoot.create(source_fixture / "synthetic-artifacts")
            seed(source.engine, source_fixture)
            backup = build_backup(
                harness,
                source,
                objects,
                OwnedRoot.create(root / "backup"),
                n.identity,
                args.expected_source_sha,
                CANARIES,
            )
            restored_objects = OwnedRoot.create(root / "restored-objects")
            restored, restore_ms, verify_ms = restore_backup(
                harness, backup, target, restored_objects
            )
            quarantine = QuarantineGate(
                harness,
                target,
                restored,
                OwnedRoot.create(root / "quarantine"),
                backup.manifest.backup_id,
                restore_id,
            )
            # All original states are denied before worker_environment/Popen or DB writes.
            for old_scope in quarantine.restored_scopes:
                try:
                    quarantine.before_spawn(old_scope, BASELINE)
                except DrillError as failure:
                    require(failure.code == Failure.QUARANTINE)
                else:
                    require(False, Failure.QUARANTINE)
            n_safety = verify_installed(quarantine, n, INSTALLED_GUARD)
            restore_receipt = RestoreReceiptV1(
                restore_id=restore_id,
                backup_id=backup.manifest.backup_id,
                manifest_digest=backup.manifest_digest,
                backup_set_digest=backup.set_digest,
                target_database_fingerprint=target.fingerprint,
                external_root_fingerprint=restored_objects.fingerprint,
                authority=restored.summary,
                external_verification="EXACT_BYTES_AND_DB_LINKAGE",
                quarantine_digest=quarantine.expected_digest,
                safety=n_safety,
                release=n.identity,
                tools=harness.versions,
                started_at=started,
                completed_at=datetime.now(UTC),
                backup_duration_ms=backup.duration_ms,
                restore_duration_ms=restore_ms,
                verification_duration_ms=verify_ms,
            )
            rollback_start, rollback_clock = datetime.now(UTC), time.monotonic()
            verify_installed(quarantine, n1, INSTALLED_GUARD)
            selection = LogicalSelection(n)
            try:
                selection.activate(n1, smoke_ok=False)
            except DrillError as error:
                require(error.code == Failure.PRE_ACTIVATION and selection.active is n)
            else:
                require(False, Failure.PRE_ACTIVATION)
            child = ActiveCandidate(quarantine, n1, INSTALLED_GUARD)
            try:
                selection.activate(n1, smoke_ok=True)
                require(selection.active is n1)
                try:
                    # Fail while the logically selected N+1 Worker is still alive.
                    require(child.process.poll() is None, Failure.COMPATIBILITY)
                    raise DrillError(Failure.ACTIVATION)
                except DrillError as injected:
                    require(injected.code == Failure.ACTIVATION)
            finally:
                child.stop()
            selection.activate(n, smoke_ok=True)
            final_safety = verify_installed(quarantine, selection.active, INSTALLED_GUARD)
            after = capture(
                target.engine,
                TemporaryLocalArtifactStore(restored_objects.path),
                new_scopes=frozenset(quarantine.approved),
            )
            require(after.summary == restored.summary, Failure.AUTHORITY)
            require(capture(source.engine).summary == backup.before.summary, Failure.AUTHORITY)
            rollback_receipt = RollbackDrillReceiptV1(
                rollback_id=uuid4(),
                artifact_model="SOURCE_REBUILT_ROLLBACK_DRILL",
                n=n.identity,
                n_plus_1=n1.identity,
                compatibility="COMPATIBLE",
                pre_activation_failure="PRE_ACTIVATION_FAILED",
                post_activation_failure="ACTIVATION_SMOKE_FAILED",
                candidate_stopped_joined=True,
                selected_source_sha=selection.active.identity.source_git_sha,
                authority_before_digest=restored.summary.domain_digest,
                authority_after_digest=after.summary.domain_digest,
                original_operations_digest=after.summary.operations_digest,
                quarantine_digest=quarantine.expected_digest,
                safety=final_safety,
                started_at=rollback_start,
                completed_at=datetime.now(UTC),
                duration_ms=int((time.monotonic() - rollback_clock) * 1000),
            )
            members = {
                "backup-manifest.json": backup.manifest.canonical_bytes(),
                "dump-digest.json": canonical(backup.manifest.dump),
                "external-inventory.json": canonical(
                    [m.model_dump(mode="json") for m in backup.manifest.external_members]
                ),
                "authority-summary.json": canonical(restored.summary),
                "quarantine-receipt.json": quarantine.receipt.canonical_bytes(),
                "restore-receipt.json": restore_receipt.canonical_bytes(),
                "rollback-receipt.json": rollback_receipt.canonical_bytes(),
                "result.json": canonical(
                    {
                        "schema_version": 1,
                        "classification": "SYNTHETIC_DISPOSABLE",
                        "verification": "PASS",
                        "source_git_sha": args.expected_source_sha,
                        "ci_run_id": run_number,
                        "ci_attempt": attempt,
                        "event": event,
                        "rpo": "UNDEFINED",
                        "rto": "UNDEFINED",
                        "quarantined_scope_count": len(quarantine.restored_scopes),
                        "approved_new_scope_count": len(quarantine.approved),
                        "failure_injections": [
                            Failure.PRE_ACTIVATION.value,
                            Failure.ACTIVATION.value,
                        ],
                    }
                ),
            }
            check_canaries(list(members.values()), CANARIES)
        finally:
            harness.close()
    # Publish PASS only after owned DB cleanup and temporary payload cleanup succeed.
    for name, payload in members.items():
        evidence.write(name, payload)
    inventory = [
        {"path": name, "size": len(data), "sha256": digest(data)}
        for name, data in sorted(members.items())
    ]
    evidence.write("SHA256SUMS.json", canonical(inventory))
    require(evidence.inventory() == tuple(sorted([*members, "SHA256SUMS.json"])))
    verify_evidence(evidence.path, args.expected_source_sha, CANARIES)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=["synthetic-disposable-backup-restore-rollback"])
    parser.add_argument("--candidate-bundle", type=Path, required=True)
    parser.add_argument("--expected-source-sha", required=True)
    parser.add_argument("--expected-bundle-digest", required=True)
    parser.add_argument("--baseline-checkout", type=Path, required=True)
    parser.add_argument("--evidence-output", type=Path, required=True)
    args = parser.parse_args()
    evidence = None

    def deadline(*_: object) -> None:
        raise DrillError(Failure.TIMEOUT)

    try:
        require(os.name == "posix" and hasattr(signal, "SIGALRM"), Failure.PREFLIGHT)
        signal.signal(signal.SIGALRM, deadline)
        signal.alarm(600)
        evidence = OwnedRoot.create(args.evidence_output)
        run(args, evidence)
        print('{"classification":"SYNTHETIC_DISPOSABLE","verification":"PASS"}')
        return 0
    except Exception as error:
        code = error.code.value if isinstance(error, DrillError) else Failure.PREFLIGHT.value
        failure = canonical(
            {
                "classification": "SYNTHETIC_DISPOSABLE",
                "verification": "FAILED",
                "failure_code": code,
            }
        )
        if evidence is not None and "result.json" not in evidence.inventory():
            evidence.write("result.json", failure)
        print(failure.decode())
        return 2
    finally:
        if hasattr(signal, "SIGALRM"):
            signal.alarm(0)


if __name__ == "__main__":
    raise SystemExit(main())
