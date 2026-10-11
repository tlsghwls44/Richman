"""Exact-source packaging and hostile-input acceptance; no runtime credentials."""

from __future__ import annotations

import copy
import io
import json
import shutil
import subprocess
import sys
import tarfile
import zipfile
from pathlib import Path, PurePosixPath
from typing import Any

import pytest

from core.release.contract import (
    HEAD,
    IDENTITY_PATH,
    MAX_FILE,
    PREVIOUS,
    ReleaseError,
    canonical,
    digest,
    inventory,
    verify,
)
from core.release.database import classify_revision
from core.release.install import install, pip_offline
from core.release.systemd import analyze, render, verify_policy
from tools.release import ROOT, build, write_tar

CANARIES = (
    "RELEASE_FAKE_KIS_SECRET_12B1",
    "RELEASE_FAKE_DATABASE_URL_12B1",
    "Bearer_RELEASE_FAKE_AUTHORIZATION_12B1",
    "99887766_RELEASE_FAKE_ACCOUNT_12B1",
)


@pytest.fixture(scope="session")
def release_candidate(tmp_path_factory: pytest.TempPathFactory) -> tuple[Path, dict[str, Any]]:
    # Exercise the exact-commit builder without an intermediate feature commit.
    # This disposable fixture repository snapshots only git-allowlisted files.
    directory = tmp_path_factory.mktemp("release-source")
    source = directory / "source"
    source.mkdir()
    names = (
        subprocess.check_output(
            ["git", "ls-files", "--cached", "--others", "--exclude-standard", "-z"], cwd=ROOT
        )
        .decode()
        .split("\0")
    )
    for name in filter(None, names):
        path = ROOT / name
        if path.is_file():
            target = source / name
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(path, target)
    for command in (
        ["git", "init", "--quiet"],
        ["git", "add", "."],
        [
            "git",
            "-c",
            "user.name=Release Fixture",
            "-c",
            "user.email=fixture@example.invalid",
            "commit",
            "--quiet",
            "-m",
            "Disposable candidate test snapshot",
        ],
    ):
        subprocess.run(command, cwd=source, check=True, capture_output=True)
    sha = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=source).decode().strip()
    output = directory / "candidate"
    monkeypatch = pytest.MonkeyPatch()
    for name, value in zip(
        ("KIS_APP_SECRET", "DATABASE_URL", "AUTHORIZATION", "KIS_ACCOUNT_ID"), CANARIES, strict=True
    ):
        monkeypatch.setenv(name, value)
    try:
        cached = ROOT / "dist/phase12b1-wheelhouse"
        evidence = build(source, sha, output, cached if cached.is_dir() else None)
    finally:
        monkeypatch.undo()
    return output / "release.tar", evidence


def read_members(bundle: Path) -> dict[str, bytes]:
    with tarfile.open(bundle) as archive:
        return {m.name: archive.extractfile(m).read() for m in archive}  # type: ignore[union-attr]


def accepted(bundle: Path, evidence: dict[str, Any]) -> Any:
    return verify(
        bundle,
        expected_source_sha=evidence["source_git_sha"],
        expected_bundle_digest=evidence["bundle_digest"],
    )


def test_real_bundle_identity_inventory_lock_and_canaries(release_candidate: Any) -> None:
    bundle, evidence = release_candidate
    verified = accepted(bundle, evidence)
    from tools.check_release_artifact import check

    check(bundle.parent, evidence["source_git_sha"])
    assert verified.manifest["migration"]["supported_db_revisions"] == [HEAD]
    assert len(verified.manifest["wheelhouse"]) == 25
    assert verified.manifest["build_id"] == "richman-" + verified.manifest["build_input_digest"]
    assert verified.manifest["schema_version"] == 1
    members = read_members(bundle)
    assert b"# Phase 12B2 observability and alert foundation" in members["RELEASE_RUNBOOK.md"]
    assert b"# Phase 12C managed runtime scheduling" in members["RELEASE_RUNBOOK.md"]
    assert "systemd/richman-observe.service.in" not in members
    assert "systemd/richman-observe.timer.in" not in members
    with zipfile.ZipFile(io.BytesIO(members[verified.manifest["wheel"]["path"]])) as wheel:
        for name in (
            "core/observability/reader.py",
            "core/notifications/engine.py",
            "services/observability/cli.py",
            "core/managed_runtime/cli.py",
            "core/managed_runtime/contracts.py",
            "core/managed_runtime/guards.py",
            "core/managed_runtime/guard_probe.py",
            "core/managed_runtime/templates/richman-observe.service.in",
            "core/managed_runtime/templates/richman-observe.timer.in",
        ):
            assert name in wheel.namelist()
        entries = next(
            name for name in wheel.namelist() if name.endswith(".dist-info/entry_points.txt")
        )
        assert b"richman-observe = services.observability.cli:main" in wheel.read(entries)
    for canary in CANARIES:
        assert canary.encode() not in bundle.read_bytes()
        for path in bundle.parent.iterdir():
            assert canary.encode() not in path.read_bytes()


@pytest.mark.parametrize("kind", ["tamper", "missing", "extra"])
def test_managed_templates_are_protected_by_installed_file_verification(
    release_candidate: Any, tmp_path: Path, kind: str
) -> None:
    from core.release.contract import wheel_contents
    from core.release.identity import verify_installed_files

    bundle, evidence = release_candidate
    verified = accepted(bundle, evidence)
    wheel = verified.files[verified.manifest["wheel"]["path"]]
    site = tmp_path / "site-packages"
    for name, data in wheel_contents(wheel).items():
        if name.startswith(("core/", "services/")):
            target = site / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data)
    verify_installed_files(wheel, site)
    template = site / "core/managed_runtime/templates/richman-observe.service.in"
    if kind == "tamper":
        template.write_bytes(template.read_bytes() + b"SuccessExitStatus=1\n")
    elif kind == "missing":
        template.unlink()
    else:
        (template.parent / "unexpected.service").write_bytes(b"[Service]\nUser=root\n")
    with pytest.raises(ReleaseError, match="INSTALLED_(FILE|INVENTORY)_MISMATCH"):
        verify_installed_files(wheel, site)


@pytest.mark.parametrize("kind", ["digest", "source", "missing-external", "manifest-digest"])
def test_external_identity_cannot_be_self_authorized(release_candidate: Any, kind: str) -> None:
    bundle, evidence = release_candidate
    args = {
        "expected_source_sha": evidence["source_git_sha"],
        "expected_bundle_digest": evidence["bundle_digest"],
    }
    if kind == "digest":
        args["expected_bundle_digest"] = "f" * 64
    elif kind == "source":
        args["expected_source_sha"] = "f" * 40
    elif kind == "manifest-digest":
        args["expected_manifest_digest"] = "f" * 64
    else:
        args.pop("expected_bundle_digest")
    with pytest.raises(ReleaseError):
        verify(bundle, **args)


@pytest.mark.parametrize(
    "kind",
    [
        "schema",
        "scope",
        "platform",
        "abi",
        "migration-head",
        "supported-revisions",
        "build-id",
        "wheel-identity",
        "wheel",
        "lock",
        "migration",
        "missing",
        "unexpected",
        "inventory-duplicate",
        "bad-manifest",
        "malformed-utf8",
        "checksums",
        "digest-substitution",
    ],
)
def test_tampered_staging_does_not_touch_prior_release(
    release_candidate: Any, tmp_path: Path, kind: str
) -> None:
    bundle, evidence = release_candidate
    members = read_members(bundle)
    manifest = json.loads(members["manifest.json"])
    prior = tmp_path / "previous-verified"
    prior.mkdir()
    marker = prior / "identity"
    marker.write_bytes(b"ACCEPTED_PREVIOUS_RELEASE")
    if kind == "schema":
        manifest["schema_version"] = 999
    elif kind == "scope":
        manifest["operational_scope"] = "PAPER"
    elif kind in {"platform", "abi"}:
        manifest["target"]["os" if kind == "platform" else "abi"] = "unsupported"
    elif kind == "migration-head":
        manifest["migration"]["migration_head"] = PREVIOUS
    elif kind == "supported-revisions":
        manifest["migration"]["supported_db_revisions"].append(PREVIOUS)
    elif kind == "build-id":
        manifest["build_id"] = "richman-" + "f" * 64
    elif kind in {"wheel", "wheel-identity"}:
        members[manifest["wheel"]["path"]] += b"CORRUPT"
    elif kind == "lock":
        members["requirements-runtime.lock"] += b"\n--extra-index-url https://invalid.example\n"
    elif kind == "migration":
        members["migrations/env.py"] += b"\n# TAMPER\n"
    elif kind == "missing":
        members.pop("migrations/env.py")
    elif kind == "unexpected":
        members["credentials.json"] = b"UNEXPECTED"
    elif kind == "inventory-duplicate":
        manifest["file_inventory"].append(copy.deepcopy(manifest["file_inventory"][0]))
    elif kind == "checksums":
        members["SHA256SUMS"] += b"CORRUPT"
    elif kind == "digest-substitution":
        manifest["wheel"]["sha256"] = manifest["runtime_lock_sha256"]
    members["manifest.json"] = canonical(manifest)
    if kind == "bad-manifest":
        members["manifest.json"] = b"{}"
    elif kind == "malformed-utf8":
        members["manifest.json"] = b"\xff\xff"
    path = tmp_path / "malicious.tar"
    write_tar(path, members)
    with pytest.raises(ReleaseError):
        verify(
            path,
            expected_source_sha=evidence["source_git_sha"],
            expected_bundle_digest=digest(path.read_bytes()),
        )
    # Installer performs exactly the same verification before creating any staging path.
    staging = tmp_path / evidence["build_id"]
    with pytest.raises(ReleaseError):
        install(
            path,
            staging,
            expected_source_sha=evidence["source_git_sha"],
            expected_bundle_digest=digest(path.read_bytes()),
        )
    assert not staging.exists()
    assert marker.read_bytes() == b"ACCEPTED_PREVIOUS_RELEASE"
    assert list(prior.iterdir()) == [marker]


@pytest.mark.parametrize(
    "kind",
    ["traversal", "absolute", "duplicate", "symlink", "hardlink", "fifo", "directory", "oversized"],
)
def test_malicious_archive_member_rejected_before_extraction(
    release_candidate: Any, tmp_path: Path, kind: str
) -> None:
    bundle, evidence = release_candidate
    members = read_members(bundle)
    path = tmp_path / "hostile.tar"
    with tarfile.open(path, "w", format=tarfile.USTAR_FORMAT) as archive:
        for name, data in members.items():
            member = tarfile.TarInfo(name)
            member.size = len(data)
            archive.addfile(member, io.BytesIO(data))
        member = tarfile.TarInfo(
            {"traversal": "../escape", "absolute": "/escape", "duplicate": "manifest.json"}.get(
                kind, "hostile"
            )
        )
        member.size = 1
        if kind in {"symlink", "hardlink"}:
            member.type = tarfile.SYMTYPE if kind == "symlink" else tarfile.LNKTYPE
            member.linkname = "../escape"
            member.size = 0
        elif kind in {"fifo", "directory"}:
            member.type = tarfile.FIFOTYPE if kind == "fifo" else tarfile.DIRTYPE
            member.size = 0
        elif kind == "oversized":
            member.size = MAX_FILE + 1
        # Header-only oversized member is rejected on its declared size, before reading.
        if kind == "oversized":
            archive.fileobj.write(member.tobuf(format=tarfile.USTAR_FORMAT))
        else:
            archive.addfile(member, io.BytesIO(b"x") if member.size else None)
    with pytest.raises(ReleaseError):
        verify(
            path,
            expected_source_sha=evidence["source_git_sha"],
            expected_bundle_digest=digest(path.read_bytes()),
        )
    assert not (tmp_path.parent / "escape").exists()


@pytest.mark.parametrize(
    "revision,classification",
    [
        (HEAD, "COMPATIBLE"),
        (PREVIOUS, "UPGRADE_REQUIRED"),
        (None, "INCOMPATIBLE"),
        ("0014_future", "INCOMPATIBLE"),
    ],
)
def test_exact_database_revision_classifier(revision: str | None, classification: str) -> None:
    assert classify_revision(revision) == classification


def test_runtime_lock_keeps_accepted_versions_and_excludes_development() -> None:
    from core.release.contract import lock_packages

    runtime = lock_packages((ROOT / "requirements-runtime.lock").read_bytes())
    accepted_versions = dict(
        __import__("re").findall(
            r"^([a-z0-9-]+)==([^\s;]+)",
            (ROOT / "requirements.lock").read_text(),
            flags=__import__("re").M,
        )
    )
    assert all(accepted_versions[name] == version for name, (version, _) in runtime.items())
    assert not {"pytest", "ruff", "mypy", "build", "hatchling", "pip-audit"} & runtime.keys()


def test_rehashed_wheel_cannot_substitute_embedded_source_identity(
    release_candidate: Any, tmp_path: Path
) -> None:
    bundle, evidence = release_candidate
    members = read_members(bundle)
    manifest = json.loads(members["manifest.json"])
    wheel_path = manifest["wheel"]["path"]
    stream = io.BytesIO()
    with (
        zipfile.ZipFile(io.BytesIO(members[wheel_path])) as original,
        zipfile.ZipFile(stream, "w") as changed,
    ):
        for entry in original.infolist():
            data = original.read(entry)
            if entry.filename == IDENTITY_PATH:
                identity = json.loads(data)
                identity["source_git_sha"] = "f" * 40
                data = canonical(identity)
            changed.writestr(entry, data)
    members[wheel_path] = stream.getvalue()
    manifest["wheel"] = inventory({wheel_path: members[wheel_path]})[0]
    manifest["file_inventory"] = inventory(
        {p: b for p, b in members.items() if p not in {"manifest.json", "SHA256SUMS"}}
    )
    members["manifest.json"] = canonical(manifest)
    members["SHA256SUMS"] = "".join(
        f"{digest(b)}  {p}\n" for p, b in sorted(members.items()) if p != "SHA256SUMS"
    ).encode()
    path = tmp_path / "rehashed.tar"
    write_tar(path, members)
    with pytest.raises(ReleaseError, match="WHEEL_IDENTITY_MISMATCH"):
        verify(
            path,
            expected_source_sha=evidence["source_git_sha"],
            expected_bundle_digest=digest(path.read_bytes()),
        )


def test_verifier_has_no_network_and_rejects_hidden_trailing_archive(
    release_candidate: Any, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    bundle, evidence = release_candidate

    def forbidden(*args: Any, **kwargs: Any) -> Any:
        raise AssertionError("Offline verifier attempted network")

    monkeypatch.setattr("socket.socket.connect", forbidden)
    monkeypatch.setattr("socket.getaddrinfo", forbidden)
    accepted(bundle, evidence)
    path = tmp_path / "trailing.tar"
    path.write_bytes(bundle.read_bytes() + b"HIDDEN_UNALLOWLISTED_BYTES")
    with pytest.raises(ReleaseError, match="NONCANONICAL_ARCHIVE"):
        verify(
            path,
            expected_source_sha=evidence["source_git_sha"],
            expected_bundle_digest=digest(path.read_bytes()),
        )


def test_systemd_policy_is_checked_on_development_platform() -> None:
    release = PurePosixPath("/opt/richman/releases/richman-test")
    state = PurePosixPath("/var/lib/richman-worker")
    environment = PurePosixPath("/etc/richman/worker.environment")
    template = (ROOT / "deploy/systemd/richman-worker.service.in").read_text()
    unit = (
        template.replace("@RELEASE@", str(release))
        .replace("@STATE@", str(state))
        .replace("@ENVIRONMENT_FILE@", str(environment))
    )
    verify_policy(unit, release, state, environment)  # type: ignore[arg-type]
    mutations = {
        "User=richman-worker": "User=root",
        "Group=richman-worker": "Group=root",
        "ExecStart=": "ExecStart=/usr/bin/",
        "EnvironmentFile=": "Environment=",
        "RestartSec=5s": "RestartSec=0s",
        "RestartPreventExitStatus=2 3": "RestartPreventExitStatus=2",
        "StartLimitBurst=3": "StartLimitBurst=0",
        "StartLimitIntervalSec=300s": "StartLimitIntervalSec=0",
        "KillSignal=SIGTERM": "KillSignal=SIGKILL",
        "TimeoutStopSec=60s": "TimeoutStopSec=infinity",
        "ReadOnlyPaths=": "ReadOnlyPaths=/tmp/",
        "ReadWritePaths=": "ReadWritePaths=/",
        "SocketBindDeny=any": "SocketBindDeny=none",
        "StandardOutput=journal": "StandardOutput=null",
    }
    for old, new in mutations.items():
        with pytest.raises(ReleaseError):
            verify_policy(unit.replace(old, new), release, state, environment)  # type: ignore[arg-type]
    for canary in CANARIES:
        assert canary not in unit


def test_stable_build_identity_ignores_uncommitted_edits_and_observation(
    release_candidate: Any, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    bundle, evidence = release_candidate
    source = bundle.parent.parent / "source"
    path = source / "core/__init__.py"
    path.write_text(path.read_text() + "\n# UNCOMMITTED_RELEASE_CANARY\n")
    monkeypatch.setenv("GITHUB_RUN_ID", "12345")
    cached = ROOT / "dist/phase12b1-wheelhouse"
    second = build(
        source,
        evidence["source_git_sha"],
        tmp_path / "rebuild",
        cached if cached.is_dir() else None,
    )
    assert second["build_id"] == evidence["build_id"]
    assert b"UNCOMMITTED_RELEASE_CANARY" not in (tmp_path / "rebuild/release.tar").read_bytes()


def test_development_identity_explicitly_unverified() -> None:
    from core.operations.config import WorkerSettings

    identity = WorkerSettings(_env_file=None).identity()
    assert identity.source_git_sha == "UNKNOWN"
    assert identity.build_id == identity.manifest_digest == identity.bundle_digest == "UNAVAILABLE"
    assert identity.receipt_verification_status == "UNVERIFIED"


@pytest.mark.skipif(sys.platform != "linux", reason="Supported installed runtime is Linux only")
def test_real_offline_install_no_git_no_checkout_receipt_and_failure_safety(
    release_candidate: Any, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    bundle, evidence = release_candidate
    release = tmp_path / evidence["build_id"]
    receipt = install(
        bundle,
        release,
        expected_source_sha=evidence["source_git_sha"],
        expected_bundle_digest=evidence["bundle_digest"],
    )
    assert receipt["verification_status"] == "VERIFIED"
    outside = tmp_path / "outside"
    outside.mkdir()
    env = {
        "PATH": str(release / "venv/bin"),
        "APP_ENV": "DEVELOPMENT",
        "TRADING_ENABLED": "false",
        "LIVE_TRADING_ENABLED": "false",
    }
    worker = release / "venv/bin/richman-worker"
    result = subprocess.run(
        [str(worker), "version"],
        cwd=outside,
        env=env,
        capture_output=True,
        text=True,
        check=True,
        timeout=10,
    )
    assert json.loads(result.stdout)["receipt_verification_status"] == "VERIFIED"
    status = subprocess.run(
        [str(worker), "status"],
        cwd=outside,
        env=env,
        capture_output=True,
        text=True,
        timeout=10,
        check=False,
    )
    assert status.returncode == 2
    status_identity = json.loads(status.stdout)
    assert status_identity["bundle_digest"] == receipt["bundle_digest"]
    assert status_identity["source_git_sha"] == evidence["source_git_sha"]
    # The accepted offline release also includes the observer entrypoint. Only the
    # venv is on PATH, cwd is empty and no source/Git lookup can satisfy this smoke.
    from uuid import uuid4

    observe_env = {
        **env,
        "WORKER_RUNTIME_SCOPE": str(uuid4()),
        "WORKER_HOST_REFERENCE": str(uuid4()),
        "WORKER_DATABASE_NAME": "observe_unavailable",
        "DATABASE_URL": "postgresql+psycopg://synthetic:OBSERVE_RELEASE_CANARY@127.0.0.1:1/observe_unavailable",
    }
    observed = subprocess.run(
        [
            str(release / "venv/bin/richman-observe"),
            "once",
            "--metrics-directory",
            str(outside / "metrics"),
            "--state-directory",
            str(outside / "state"),
        ],
        cwd=outside,
        env=observe_env,
        capture_output=True,
        text=True,
        timeout=20,
        check=False,
    )
    assert observed.returncode == 1
    assert json.loads(observed.stdout)["result"] == "OBSERVATION_DEGRADED"
    assert all(
        json.loads(line)["component"] == "richman-observe" for line in observed.stderr.splitlines()
    )
    assert "OBSERVE_RELEASE_CANARY" not in observed.stdout + observed.stderr
    metrics = (outside / "metrics/richman.prom").read_bytes()
    assert b"richman_worker_db_check_success" in metrics
    assert b"richman_worker_unknown_order_count{" not in metrics
    alerts = json.loads((outside / "state/notifications.json").read_bytes())
    assert alerts["events"][0]["reason_code"] == "DB_UNAVAILABLE"
    for path in outside.rglob("*"):
        if path.is_file():
            assert b"OBSERVE_RELEASE_CANARY" not in path.read_bytes()
    for canary in CANARIES:
        assert canary not in result.stdout + result.stderr + json.dumps(receipt)
    env["GIT_SHA"] = "f" * 40
    rejected = subprocess.run(
        [str(worker), "version"],
        cwd=outside,
        env=env,
        capture_output=True,
        text=True,
        timeout=10,
        check=False,
    )
    assert rejected.returncode == 2 and json.loads(rejected.stdout)["error"] == "CONFIG_REJECTED"
    env.pop("GIT_SHA")
    env.update(
        KIS_APP_SECRET=CANARIES[0],
        DATABASE_URL=CANARIES[1],
        AUTHORIZATION=CANARIES[2],
        KIS_ACCOUNT_ID=CANARIES[3],
    )
    secret_rejected = subprocess.run(
        [str(worker), "version"],
        cwd=outside,
        env=env,
        capture_output=True,
        text=True,
        timeout=10,
        check=False,
    )
    assert secret_rejected.returncode == 2
    assert all(canary not in secret_rejected.stdout + secret_rejected.stderr for canary in CANARIES)
    prior = (release / "installation-receipt.json").read_bytes()
    with pytest.raises(ReleaseError):
        install(
            bundle,
            release,
            expected_source_sha=evidence["source_git_sha"],
            expected_bundle_digest=evidence["bundle_digest"],
        )
    # Force an actual staging failure after creating a new final-path venv.
    other = tmp_path / "other"
    other.mkdir()

    def failed(*args: Any, **kwargs: Any) -> None:
        raise ReleaseError("INJECTED_INSTALL_FAILURE")

    monkeypatch.setattr("core.release.install.pip_offline", failed)
    with pytest.raises(ReleaseError):
        install(
            bundle,
            other / evidence["build_id"],
            expected_source_sha=evidence["source_git_sha"],
            expected_bundle_digest=evidence["bundle_digest"],
        )
    assert (other / evidence["build_id"] / "INSTALLATION_INCOMPLETE").is_file()
    assert (release / "installation-receipt.json").read_bytes() == prior


def test_pip_network_instrumentation_fails_even_if_caught(tmp_path: Path) -> None:
    from core.release.install import PIP_OFFLINE

    # The network call occurs inside pip's execution boundary and is caught;
    # instrumentation must still turn the process into a failed install.
    code = PIP_OFFLINE.replace(
        "runpy.run_module('pip', run_name='__main__')", "socket.getaddrinfo('example.invalid', 443)"
    ).replace("except SystemExit as e:", "except OSError:\n    pass\nexcept SystemExit as e:")
    result = subprocess.run(
        [sys.executable, "-I", "-c", code],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 1 and "RICHMAN_INSTALL_NETWORK_CALLS=1" in result.stderr
    pip_offline(Path(sys.executable), ["--version"], tmp_path)


@pytest.mark.skipif(sys.platform != "linux", reason="Linux systemd render/analyze acceptance")
def test_systemd_actual_release_static_policy(release_candidate: Any, tmp_path: Path) -> None:
    bundle, evidence = release_candidate
    release = tmp_path / evidence["build_id"]
    install(
        bundle,
        release,
        expected_source_sha=evidence["source_git_sha"],
        expected_bundle_digest=evidence["bundle_digest"],
    )
    state = tmp_path / "state"
    state.mkdir()
    env_file = tmp_path / "worker.environment"
    env_file.write_text("TRADING_ENABLED=false\nLIVE_TRADING_ENABLED=false\n")
    template = (release / "systemd/richman-worker.service.in").read_text()
    unit = render(template, release, state, env_file)
    unit_path = tmp_path / "richman-worker.service"
    unit_path.write_text(unit)
    assert analyze(unit_path) == "PASS"
    for canary in CANARIES:
        assert canary not in unit
    for old, new in (
        ("User=richman-worker", "User=root"),
        ("RestartPreventExitStatus=2 3", "RestartPreventExitStatus=2"),
        ("RestartSec=5s", "RestartSec=0s"),
        ("KillSignal=SIGTERM", "KillSignal=SIGKILL"),
        ("TimeoutStopSec=60s", "TimeoutStopSec=infinity"),
        ("SocketBindDeny=any", "SocketBindDeny=none"),
        ("ProtectSystem=strict", "ProtectSystem=false"),
    ):
        with pytest.raises(ReleaseError):
            verify_policy(unit.replace(old, new), release, state, env_file)
