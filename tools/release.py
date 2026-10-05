"""Trusted delivery CLI. Run from independently reviewed source/tool distribution."""

from __future__ import annotations

import argparse
import io
import os
import platform
import shutil
import subprocess
import sys
import tarfile
import tempfile
import tomllib
from datetime import UTC, datetime
from importlib.metadata import version
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from core.release.contract import (  # noqa: E402
    FORMAT,
    HEAD,
    IDENTITY_PATH,
    SCOPE,
    TARGET,
    archive_bytes,
    build_inputs,
    canonical,
    digest,
    embedded_identity,
    inventory,
    migration_files,
    require,
    safe_path,
    verify,
    verify_wheelhouse,
)
from core.release.install import install, safe_environment  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]


def run(command: list[str], cwd: Path, env: dict[str, str] | None = None) -> bytes:
    result = subprocess.run(
        command, cwd=cwd, env=env, capture_output=True, timeout=180, check=False
    )
    require(result.returncode == 0, "BUILD_COMMAND_FAILED")
    return result.stdout


def write_tar(path: Path, files: dict[str, bytes]) -> None:
    path.write_bytes(archive_bytes(files))


def source_snapshot(repo: Path, sha: str, target: Path) -> None:
    require(
        len(sha) == 40
        and run(["git", "rev-parse", sha + "^{commit}"], repo).decode().strip() == sha,
        "SOURCE_COMMIT_REQUIRED",
    )
    archive_bytes = run(["git", "archive", "--format=tar", sha], repo)
    with tarfile.open(fileobj=io.BytesIO(archive_bytes)) as archive:
        for member in archive:
            if member.isdir():
                continue
            # Only source inputs needed for application packaging/delivery enter
            # the build tree. Frontend route names are outside this contract.
            if not (
                member.name.startswith(("core/", "services/", "migrations/"))
                or member.name
                in {
                    "pyproject.toml",
                    "README.md",
                    "requirements-runtime.lock",
                    "deploy/systemd/richman-worker.service.in",
                    "docs/phase12/RELEASE_DELIVERY.md",
                    "docs/phase12/OBSERVABILITY_ALERTS.md",
                    "docs/phase12/MANAGED_RUNTIME_SCHEDULING.md",
                }
            ):
                continue
            name = safe_path(member.name)
            require(member.isreg(), "UNSAFE_SOURCE_MEMBER")
            stream = archive.extractfile(member)
            assert stream is not None
            path = target.joinpath(*name.split("/"))
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(stream.read())


def build(repo: Path, sha: str, output: Path, wheelhouse: Path | None = None) -> dict[str, Any]:
    require(sys.version_info[:2] == (3, 12), "BUILDER_PYTHON_312_REQUIRED")
    require(not output.exists(), "BUILD_OUTPUT_EXISTS")
    with tempfile.TemporaryDirectory(prefix="richman-release-build-") as temporary:
        source = Path(temporary) / "source"
        source.mkdir()
        source_snapshot(repo, sha, source)
        project = tomllib.loads((source / "pyproject.toml").read_text(encoding="utf-8"))
        app_version = project["project"]["version"]
        files = {
            "requirements-runtime.lock": (source / "requirements-runtime.lock").read_bytes(),
            "alembic.ini": (
                b"[alembic]\nscript_location = %(here)s/migrations\npath_separator = os\n"
            ),
            "systemd/richman-worker.service.in": (
                source / "deploy/systemd/richman-worker.service.in"
            ).read_bytes(),
            "RELEASE_RUNBOOK.md": (
                (source / "docs/phase12/RELEASE_DELIVERY.md").read_bytes()
                + b"\n\n---\n\n"
                + (source / "docs/phase12/OBSERVABILITY_ALERTS.md").read_bytes()
            ),
        }
        managed_runbook = source / "docs/phase12/MANAGED_RUNTIME_SCHEDULING.md"
        # Historical source-rebuilt rollback candidates predate Phase 12C.
        if managed_runbook.is_file():
            files["RELEASE_RUNBOOK.md"] += b"\n\n---\n\n" + managed_runbook.read_bytes()
        for path in sorted((source / "migrations").rglob("*")):
            if path.is_file() and (path.suffix == ".py" or path.name == "script.py.mako"):
                files[path.relative_to(source).as_posix()] = path.read_bytes()
        migration_inventory = inventory(migration_files(files))
        inputs = build_inputs(
            sha,
            app_version,
            digest(files["requirements-runtime.lock"]),
            digest(canonical(migration_inventory)),
        )
        identity = embedded_identity(inputs)
        (source / IDENTITY_PATH).write_bytes(canonical(identity))
        env = safe_environment()
        env["SOURCE_DATE_EPOCH"] = (
            run(["git", "show", "-s", "--format=%ct", sha], repo).decode().strip()
        )
        run(
            [
                sys.executable,
                "-I",
                "-m",
                "build",
                "--no-isolation",
                "--wheel",
                "--outdir",
                str(Path(temporary) / "wheel"),
                str(source),
            ],
            source,
            env,
        )
        app_wheels = list((Path(temporary) / "wheel").glob("*.whl"))
        require(len(app_wheels) == 1, "APPLICATION_WHEEL_REQUIRED")
        wheel_path = "application/" + app_wheels[0].name
        files[wheel_path] = app_wheels[0].read_bytes()
        dependencies = Path(temporary) / "wheelhouse"
        dependencies.mkdir()
        if wheelhouse is None:
            run(
                [
                    sys.executable,
                    "-I",
                    "-m",
                    "pip",
                    "--isolated",
                    "--disable-pip-version-check",
                    "download",
                    "--require-hashes",
                    "--only-binary",
                    ":all:",
                    "--no-deps",
                    "--platform",
                    "manylinux_2_28_x86_64",
                    "--platform",
                    "manylinux_2_17_x86_64",
                    "--platform",
                    "manylinux2014_x86_64",
                    "--implementation",
                    "cp",
                    "--python-version",
                    "3.12",
                    "--abi",
                    "cp312",
                    "--abi",
                    "abi3",
                    "--abi",
                    "none",
                    "--dest",
                    str(dependencies),
                    "-r",
                    str(source / "requirements-runtime.lock"),
                ],
                source,
                env,
            )
        else:
            require(wheelhouse.is_dir() and not wheelhouse.is_symlink(), "UNSAFE_WHEELHOUSE")
            for path in wheelhouse.iterdir():
                require(
                    path.is_file() and not path.is_symlink() and path.suffix == ".whl",
                    "UNSAFE_WHEELHOUSE_MEMBER",
                )
                shutil.copyfile(path, dependencies / path.name)
        for path in sorted(dependencies.iterdir()):
            files["wheelhouse/" + path.name] = path.read_bytes()
        dependency_files = {p: b for p, b in files.items() if p.startswith("wheelhouse/")}
        verify_wheelhouse(dependency_files, files["requirements-runtime.lock"])
        # Only constrained numeric/event observation fields are admitted from CI.
        ci_id, ci_attempt = (
            os.environ.get("GITHUB_RUN_ID", "UNAVAILABLE"),
            os.environ.get("GITHUB_RUN_ATTEMPT", "UNAVAILABLE"),
        )
        require(
            all(v == "UNAVAILABLE" or v.isdecimal() for v in (ci_id, ci_attempt)),
            "INVALID_CI_OBSERVATION",
        )
        event = os.environ.get("GITHUB_EVENT_NAME", "local")
        require(event in {"local", "push", "pull_request", "workflow_dispatch"}, "INVALID_CI_EVENT")
        manifest = {
            "schema_version": 1,
            "artifact_format": FORMAT,
            "artifact_format_version": 1,
            "application_version": app_version,
            "source_git_sha": sha,
            "build_id": identity["build_id"],
            "build_input_digest": identity["build_input_digest"],
            "build_inputs": inputs,
            "target": TARGET,
            "wheel": inventory({wheel_path: files[wheel_path]})[0],
            "runtime_lock_sha256": digest(files["requirements-runtime.lock"]),
            "wheelhouse": inventory(dependency_files),
            "migration": {
                "inventory": migration_inventory,
                "inventory_digest": digest(canonical(migration_inventory)),
                "migration_head": HEAD,
                "supported_db_revisions": [HEAD],
                "n_minus_1_compatibility": "NOT_VERIFIED",
            },
            "operational_scope": SCOPE,
            "file_inventory": inventory(files),
            "reproducibility_claim": "IDENTITY_REPRODUCIBILITY_ONLY",
            "candidate_classification": "DISABLED_FOUNDATION_RELEASE_CANDIDATE",
            "observation": {
                "build_utc": datetime.now(UTC).isoformat(),
                "builder_python": platform.python_version(),
                "builder_platform": sys.platform + "/" + platform.machine(),
                "build_tool": "hatchling/" + version("hatchling"),
                "ci_run_id": ci_id,
                "ci_attempt": ci_attempt,
                "ci_event": event,
                "verification_target_sha": sha,
            },
        }
        files["manifest.json"] = canonical(manifest)
        files["SHA256SUMS"] = "".join(
            f"{digest(b)}  {p}\n" for p, b in sorted(files.items())
        ).encode()
        candidate = Path(temporary) / "candidate.tar"
        write_tar(candidate, files)
        verified = verify(
            candidate,
            expected_source_sha=sha,
            expected_bundle_digest=digest(candidate.read_bytes()),
        )
        output.mkdir(parents=True)
        shutil.copyfile(candidate, output / "release.tar")
        (output / "manifest.json").write_bytes(files["manifest.json"])
        (output / "SHA256SUMS").write_bytes(files["SHA256SUMS"])
        evidence = {
            "source_git_sha": sha,
            "build_id": identity["build_id"],
            "bundle_digest": verified.bundle_digest,
            "manifest_digest": verified.manifest_digest,
            "candidate_classification": manifest["candidate_classification"],
        }
        (output / "acceptance-inputs.json").write_bytes(canonical(evidence))
        return evidence


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    builder = commands.add_parser("build")
    builder.add_argument("--repo", type=Path, default=ROOT)
    builder.add_argument("--source-sha", required=True)
    builder.add_argument("--output", type=Path, required=True)
    builder.add_argument("--wheelhouse", type=Path)
    for name in ("verify", "install"):
        command = commands.add_parser(name)
        command.add_argument("bundle", type=Path)
        command.add_argument("--expected-source-sha", required=True)
        command.add_argument("--expected-bundle-digest", required=True)
        if name == "install":
            command.add_argument("--release", type=Path, required=True)
        else:
            command.add_argument("--require-host", action="store_true")
    args = parser.parse_args()
    try:
        if args.command == "build":
            result = build(
                args.repo.resolve(), args.source_sha, args.output.resolve(), args.wheelhouse
            )
        elif args.command == "install":
            result = install(
                args.bundle,
                args.release,
                expected_source_sha=args.expected_source_sha,
                expected_bundle_digest=args.expected_bundle_digest,
            )
        else:
            verified = verify(
                args.bundle,
                expected_source_sha=args.expected_source_sha,
                expected_bundle_digest=args.expected_bundle_digest,
                require_host=args.require_host,
            )
            result = {
                "verification": "PASS",
                "build_id": verified.manifest["build_id"],
                "bundle_digest": verified.bundle_digest,
                "manifest_digest": verified.manifest_digest,
            }
        print(canonical(result).decode())
        return 0
    except Exception:
        # CLI diagnostics never include supplied paths, credentials or subprocess logs.
        print('{"release_delivery":"FAILED"}', file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
