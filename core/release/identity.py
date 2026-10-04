"""Embedded build output and verified installed receipt; never consult Git."""

from __future__ import annotations

import re
import stat
import sys
from pathlib import Path
from typing import Any

from core.release.contract import (
    HEAD,
    IDENTITY_PATH,
    SCOPE,
    ReleaseError,
    canonical,
    digest,
    metadata,
    require,
    wheel_contents,
)

RECEIPT_KEYS = {
    "schema_version",
    "manifest_digest",
    "bundle_digest",
    "wheel_digest",
    "build_id",
    "source_git_sha",
    "migration_expectation",
    "installed_path",
    "installation_utc",
    "verification_status",
    "operational_scope",
    "runtime_python",
    "runtime_platform",
}


def embedded() -> dict[str, Any] | None:
    path = Path(__file__).with_name("_build_identity.json")
    if not path.exists():
        return None
    require(not path.is_symlink(), "UNSAFE_EMBEDDED_IDENTITY")
    value = metadata(path.read_bytes())
    require(
        set(value)
        == {
            "schema_version",
            "source_git_sha",
            "application_version",
            "build_id",
            "build_input_digest",
            "operational_scope",
            "expected_migration_revision",
        }
        and value["schema_version"] == 1
        and value["operational_scope"] == SCOPE
        and value["expected_migration_revision"] == HEAD,
        "INVALID_EMBEDDED_IDENTITY",
    )
    require(
        re.fullmatch(r"[0-9a-f]{40}", str(value["source_git_sha"])) is not None
        and re.fullmatch(r"[0-9a-f]{64}", str(value["build_input_digest"])) is not None
        and value["build_id"] == "richman-" + value["build_input_digest"],
        "INVALID_EMBEDDED_BUILD_ID",
    )
    return value


def verify_installed_files(wheel: bytes, site_packages: Path) -> None:
    contents = wheel_contents(wheel)
    expected = {p for p in contents if p.startswith(("core/", "services/"))}
    actual = {
        p.relative_to(site_packages).as_posix()
        for package in ("core", "services")
        for p in (site_packages / package).rglob("*")
        if p.is_file() and "__pycache__" not in p.parts
    }
    require(actual == expected, "INSTALLED_INVENTORY_MISMATCH")
    for name, data in contents.items():
        # pip creates dist-info RECORD/INSTALLER and console scripts. Verify all
        # application modules/resources against the exact accepted wheel bytes.
        if name.startswith(("core/", "services/")):
            path = site_packages.joinpath(*name.split("/"))
            require(path.is_file() and not path.is_symlink(), "INSTALLED_FILE_MISSING")
            require(path.resolve().is_relative_to(site_packages.resolve()), "UNSAFE_INSTALLED_PATH")
            require(digest(path.read_bytes()) == digest(data), "INSTALLED_FILE_MISMATCH")


def receipt(identity: dict[str, Any]) -> dict[str, Any] | None:
    release = Path(sys.prefix).parent
    path = release / "installation-receipt.json"
    if not path.exists():
        return None
    require(Path(sys.prefix).name == "venv" and not path.is_symlink(), "UNSAFE_RECEIPT_PATH")
    value = metadata(path.read_bytes())
    require(set(value) == RECEIPT_KEYS and value["schema_version"] == 1, "INVALID_RECEIPT")
    require(stat.S_IMODE(path.stat().st_mode) & 0o222 == 0, "WRITABLE_RECEIPT")
    require(
        all(
            re.fullmatch(r"[0-9a-f]{64}", str(value[key])) is not None
            for key in ("manifest_digest", "bundle_digest", "wheel_digest")
        ),
        "INVALID_RECEIPT_DIGEST",
    )
    require(
        value["verification_status"] == "VERIFIED"
        and value["installed_path"] == str(release.resolve()),
        "RECEIPT_PATH_MISMATCH",
    )
    manifest_path = release / "manifest.json"
    require(
        manifest_path.is_file() and not manifest_path.is_symlink(), "MISSING_INSTALLED_MANIFEST"
    )
    manifest_bytes = manifest_path.read_bytes()
    require(digest(manifest_bytes) == value["manifest_digest"], "RECEIPT_MANIFEST_MISMATCH")
    manifest = metadata(manifest_bytes)
    for key in ("source_git_sha", "build_id", "operational_scope"):
        require(value[key] == identity[key] == manifest[key], "RECEIPT_IDENTITY_MISMATCH")
    require(
        value["migration_expectation"] == identity["expected_migration_revision"] == HEAD,
        "RECEIPT_MIGRATION_MISMATCH",
    )
    require(value["wheel_digest"] == manifest["wheel"]["sha256"], "RECEIPT_WHEEL_MISMATCH")
    wheel_path = release.joinpath(*manifest["wheel"]["path"].split("/"))
    require(
        wheel_path.is_file()
        and not wheel_path.is_symlink()
        and wheel_path.resolve().is_relative_to(release.resolve()),
        "UNSAFE_INSTALLED_WHEEL",
    )
    wheel = wheel_path.read_bytes()
    require(digest(wheel) == value["wheel_digest"], "INSTALLED_WHEEL_MISMATCH")
    require(
        wheel_contents(wheel)[IDENTITY_PATH] == canonical(identity), "INSTALLED_IDENTITY_MISMATCH"
    )
    verify_installed_files(wheel, Path(__file__).resolve().parents[2])
    return value


def runtime_identity() -> dict[str, str]:
    identity = embedded()
    result = {
        "source_git_sha": "UNKNOWN",
        "build_id": "UNAVAILABLE",
        "build_identity": "UNAVAILABLE",
        "manifest_digest": "UNAVAILABLE",
        "bundle_digest": "UNAVAILABLE",
        "wheel_digest": "UNAVAILABLE",
        "receipt_verification_status": "UNVERIFIED",
    }
    if identity is None:
        return result
    result.update(
        source_git_sha=identity["source_git_sha"],
        build_id=identity["build_id"],
        build_identity=identity["build_id"],
    )
    accepted = receipt(identity)
    if accepted is not None:
        result.update(
            manifest_digest=accepted["manifest_digest"],
            bundle_digest=accepted["bundle_digest"],
            wheel_digest=accepted["wheel_digest"],
            receipt_verification_status="VERIFIED",
        )
    return result


def require_release_identity(
    git_sha: str, expected_sha: str | None, *, runtime: bool = False
) -> str:
    identity = embedded()
    if identity is None:
        return git_sha
    sha = identity["source_git_sha"]
    require(
        git_sha in {"unknown-local", sha} and expected_sha in {None, sha}, "RELEASE_SHA_MISMATCH"
    )
    if runtime and receipt(identity) is None:
        raise ReleaseError("VERIFIED_RECEIPT_REQUIRED")
    return str(sha)
