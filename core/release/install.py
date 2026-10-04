"""Verify first, create a new final-path venv, then install without network."""

from __future__ import annotations

import os
import platform
import subprocess
import sys
import venv
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from core.release.contract import HEAD, SCOPE, canonical, digest, require, verify

# Instrument every pip invocation: any network lookup/connection is a failure,
# even when pip catches the exception. This also provides acceptance evidence.
PIP_OFFLINE = """
import runpy, socket, sys
calls = []
def blocked(*args, **kwargs):
    calls.append(1)
    raise OSError('INSTALL_NETWORK_FORBIDDEN')
class OfflineSocket(socket.socket):
    connect = blocked
    connect_ex = blocked
socket.socket = OfflineSocket
socket.create_connection = blocked
socket.getaddrinfo = blocked
code = 0
try:
    runpy.run_module('pip', run_name='__main__')
except SystemExit as e:
    code = e.code
sys.stderr.write('RICHMAN_INSTALL_NETWORK_CALLS=' + str(len(calls)) + '\\n')
sys.exit(1 if calls else code)
"""


def safe_environment() -> dict[str, str]:
    # Never inherit application/database/Broker values, PYTHONPATH, index/proxy
    # settings or caller pip configuration. -I and --isolated add independent guards.
    return {
        k: v
        for k, v in os.environ.items()
        if k.upper() in {"PATH", "SYSTEMROOT", "WINDIR", "TEMP", "TMP", "LANG", "LC_ALL"}
    }


def run_checked(command: list[str], cwd: Path, env: dict[str, str], code: str) -> str:
    result = subprocess.run(
        command, cwd=cwd, env=env, capture_output=True, text=True, timeout=180, check=False
    )
    require(result.returncode == 0, code)
    return result.stdout


def pip_offline(python: Path, args: list[str], cwd: Path) -> None:
    result = subprocess.run(
        [str(python), "-I", "-c", PIP_OFFLINE, "--isolated", "--disable-pip-version-check", *args],
        cwd=cwd,
        env=safe_environment(),
        capture_output=True,
        text=True,
        timeout=180,
        check=False,
    )
    require(
        result.returncode == 0 and "RICHMAN_INSTALL_NETWORK_CALLS=0" in result.stderr,
        "OFFLINE_INSTALL_FAILED",
    )


def install(
    bundle: Path, release: Path, *, expected_source_sha: str, expected_bundle_digest: str
) -> dict[str, Any]:
    verified = verify(
        bundle,
        expected_source_sha=expected_source_sha,
        expected_bundle_digest=expected_bundle_digest,
        require_host=True,
    )
    # Resolve every parent first. Reject aliases, symlinks, and arbitrary reuse.
    require(release.is_absolute() and release == release.resolve(), "UNSAFE_RELEASE_PATH")
    require(not release.exists() and not release.is_symlink(), "RELEASE_ALREADY_EXISTS")
    require(release.parent.is_dir(), "RELEASE_PARENT_MISSING")
    require(release.name == verified.manifest["build_id"], "RELEASE_DIRECTORY_IDENTITY_MISMATCH")
    release.mkdir(mode=0o700)  # Exclusive creation; partial failures remain inspectable.
    (release / "INSTALLATION_INCOMPLETE").write_text("UNVERIFIED\n", encoding="utf-8")
    for name, data in verified.files.items():
        path = release.joinpath(*name.split("/"))
        path.parent.mkdir(parents=True, exist_ok=True)
        require(
            path.resolve().is_relative_to(release) and not path.exists(), "UNSAFE_EXTRACTION_TARGET"
        )
        with path.open("xb") as stream:
            stream.write(data)
    (release / "manifest.json").write_bytes(canonical(verified.manifest))
    # The manifest is canonical in the builder; retain exactly its external digest.
    require(
        verified.manifest_digest == digest(canonical(verified.manifest)),
        "NONCANONICAL_MANIFEST",
    )
    venv.EnvBuilder(with_pip=True).create(release / "venv")
    python = release / "venv/bin/python"
    pip_offline(
        python,
        [
            "install",
            "--no-index",
            "--no-cache-dir",
            "--require-hashes",
            "--only-binary",
            ":all:",
            "--no-deps",
            "--find-links",
            str(release / "wheelhouse"),
            "-r",
            str(release / "requirements-runtime.lock"),
        ],
        release,
    )
    wheel = release / verified.manifest["wheel"]["path"]
    app_lock = release / "application-install.lock"
    app_lock.write_text(
        f"{wheel.as_uri()} --hash=sha256:{verified.manifest['wheel']['sha256']}\n", encoding="utf-8"
    )
    pip_offline(
        python,
        [
            "install",
            "--no-index",
            "--no-cache-dir",
            "--require-hashes",
            "--only-binary",
            ":all:",
            "--no-deps",
            "-r",
            str(app_lock),
        ],
        release,
    )
    pip_offline(python, ["check"], release)
    env = safe_environment()
    # No PATH entry for Git and no cwd checkout: use absolute installed commands.
    env["PATH"] = str(python.parent)
    check_code = (
        "from pathlib import Path; "
        "from core.release.identity import embedded, verify_installed_files; import core; "
        f"assert embedded()['build_id'] == {verified.manifest['build_id']!r}; "
        f"verify_installed_files(Path({str(wheel)!r}).read_bytes(), "
        "Path(core.__file__).parent.parent)"
    )
    run_checked([str(python), "-I", "-c", check_code], release, env, "INSTALLED_IDENTITY_FAILED")
    receipt = {
        "schema_version": 1,
        "manifest_digest": verified.manifest_digest,
        "bundle_digest": verified.bundle_digest,
        "wheel_digest": verified.manifest["wheel"]["sha256"],
        "build_id": verified.manifest["build_id"],
        "source_git_sha": expected_source_sha,
        "migration_expectation": HEAD,
        "installed_path": str(release),
        "installation_utc": datetime.now(UTC).isoformat(),
        "verification_status": "VERIFIED",
        "operational_scope": SCOPE,
        "runtime_python": platform.python_version(),
        "runtime_platform": sys.platform + "/" + platform.machine(),
    }
    receipt_path = release / "installation-receipt.json"
    with receipt_path.open("xb") as stream:
        stream.write(canonical(receipt))
    receipt_path.chmod(0o444)
    env.update(APP_ENV="DEVELOPMENT", TRADING_ENABLED="false", LIVE_TRADING_ENABLED="false")
    from core.release.contract import metadata

    version = metadata(
        run_checked(
            [str(python), "-I", "-m", "services.worker", "version"],
            release,
            env,
            "WORKER_VERSION_SMOKE_FAILED",
        ).encode()
    )
    require(
        version["receipt_verification_status"] == "VERIFIED"
        and version["source_git_sha"] == expected_source_sha,
        "WORKER_IDENTITY_SMOKE_FAILED",
    )
    status = subprocess.run(
        [str(release / "venv/bin/richman-worker"), "status"],
        cwd=release,
        env=env,
        capture_output=True,
        text=True,
        timeout=10,
        check=False,
    )
    require(
        status.returncode == 2 and metadata(status.stdout.encode())["state"] == "FAILED",
        "WORKER_STATUS_SMOKE_FAILED",
    )
    (release / "INSTALLATION_INCOMPLETE").unlink()
    app_lock.unlink()
    return receipt
