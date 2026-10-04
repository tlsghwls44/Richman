"""Versioned, bounded, standard-library-only release verification contract."""

from __future__ import annotations

import ast
import hashlib
import io
import json
import platform
import re
import stat
import sys
import tarfile
import zipfile
from dataclasses import dataclass
from email.parser import BytesParser
from pathlib import Path, PurePosixPath
from typing import Any, cast

SCOPE = "DISABLED_SYNTHETIC_FOUNDATION"
HEAD = "0013_phase12a_worker_operations"
PREVIOUS = "0012_phase10_kis_paper_adapter"
FORMAT = "RICHMAN_RELEASE_TAR_V1"
TARGET = {
    "python_version": "3.12",
    "implementation": "cpython",
    "abi": "cp312",
    "os": "linux",
    "architecture": "x86_64",
    "platform_tag": "manylinux_2_28_x86_64",
    "wheel_tag": "cp312-cp312-manylinux_2_28_x86_64",
}
MAX_FILE = 32 * 1024 * 1024
MAX_BUNDLE = 128 * 1024 * 1024
MAX_METADATA = 1024 * 1024
IDENTITY_PATH = "core/release/_build_identity.json"
FIXED_PAYLOAD = {
    "requirements-runtime.lock",
    "alembic.ini",
    "migrations/env.py",
    "migrations/script.py.mako",
    "systemd/richman-worker.service.in",
    "RELEASE_RUNBOOK.md",
}


class ReleaseError(ValueError):
    """Safe error codes only; never echo untrusted values or subprocess output."""


def require(condition: bool, code: str) -> None:
    if not condition:
        raise ReleaseError(code)


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def canonical(value: Any) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode()


def _pairs(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        require(key not in result, "DUPLICATE_METADATA_KEY")
        result[key] = value
    return result


def metadata(data: bytes) -> dict[str, Any]:
    require(len(data) <= MAX_METADATA, "METADATA_TOO_LARGE")
    try:
        result = json.loads(data.decode("utf-8"), object_pairs_hook=_pairs)
    except (UnicodeError, ValueError, RecursionError):
        raise ReleaseError("INVALID_METADATA") from None
    require(type(result) is dict, "INVALID_METADATA")
    return cast(dict[str, Any], result)


def safe_path(name: str) -> str:
    require(
        isinstance(name, str)
        and 0 < len(name) <= 240
        and re.fullmatch(r"[A-Za-z0-9_./+-]+", name) is not None,
        "UNSAFE_PATH",
    )
    path = PurePosixPath(name)
    require(
        not path.is_absolute()
        and all(part not in {"", ".", ".."} for part in name.split("/"))
        and str(path) == name,
        "UNSAFE_PATH",
    )
    return name


def inventory(files: dict[str, bytes]) -> list[dict[str, Any]]:
    return [{"path": p, "size": len(files[p]), "sha256": digest(files[p])} for p in sorted(files)]


def archive_bytes(files: dict[str, bytes]) -> bytes:
    """One archive encoding: also rejects hidden/trailing concatenated members."""
    output = io.BytesIO()
    with tarfile.open(fileobj=output, mode="w", format=tarfile.USTAR_FORMAT) as archive:
        for name, data in sorted(files.items()):
            member = tarfile.TarInfo(safe_path(name))
            member.size = len(data)
            member.mode = 0o444
            archive.addfile(member, io.BytesIO(data))
    return output.getvalue()


def inventory_files(rows: Any, files: dict[str, bytes]) -> None:
    require(type(rows) is list and len(rows) <= 128, "INVALID_INVENTORY")
    names: list[str] = []
    for row in rows:
        require(type(row) is dict and set(row) == {"path", "size", "sha256"}, "INVALID_INVENTORY")
        name = safe_path(row["path"])
        require(name not in names, "DUPLICATE_INVENTORY_PATH")
        names.append(name)
        require(type(row["size"]) is int and 0 < row["size"] <= MAX_FILE, "INVALID_FILE_SIZE")
        require(re.fullmatch(r"[0-9a-f]{64}", str(row["sha256"])) is not None, "INVALID_DIGEST")
    require(rows == inventory(files), "INVENTORY_MISMATCH")


def migration_files(files: dict[str, bytes]) -> dict[str, bytes]:
    return {p: b for p, b in files.items() if p.startswith("migrations/") or p == "alembic.ini"}


def migration_chain(files: dict[str, bytes]) -> None:
    previous: str | None = None
    for path in sorted(p for p in files if p.startswith("migrations/versions/")):
        try:
            tree = ast.parse(files[path].decode("utf-8"))
        except (UnicodeError, SyntaxError):
            raise ReleaseError("INVALID_MIGRATION_MATERIAL") from None
        values: dict[str, Any] = {}
        for node in tree.body:
            if isinstance(node, ast.Assign):
                for target in node.targets:
                    if isinstance(target, ast.Name) and target.id in {"revision", "down_revision"}:
                        require(
                            isinstance(node.value, ast.Constant) and target.id not in values,
                            "INVALID_MIGRATION_IDENTITY",
                        )
                        assert isinstance(node.value, ast.Constant)
                        values[target.id] = node.value.value
        expected_revision = (
            "0004_p2_09_runtime"
            if PurePosixPath(path).stem == "0004_p2_09_publication_runtime"
            else PurePosixPath(path).stem
        )
        require(
            values == {"revision": expected_revision, "down_revision": previous},
            "MIGRATION_CHAIN_MISMATCH",
        )
        previous = values["revision"]
    require(previous == HEAD, "MIGRATION_HEAD_MISMATCH")


def build_inputs(sha: str, version: str, lock_digest: str, migration_digest: str) -> dict[str, Any]:
    return {
        "source_git_sha": sha,
        "application_version": version,
        "runtime_lock_sha256": lock_digest,
        "target": TARGET,
        "migration_inventory_digest": migration_digest,
        "migration_head": HEAD,
        "operational_scope": SCOPE,
        "artifact_format": FORMAT,
    }


def embedded_identity(inputs: dict[str, Any]) -> dict[str, Any]:
    bound = digest(canonical(inputs))
    return {
        "schema_version": 1,
        "source_git_sha": inputs["source_git_sha"],
        "application_version": inputs["application_version"],
        "build_id": "richman-" + bound,
        "build_input_digest": bound,
        "operational_scope": SCOPE,
        "expected_migration_revision": HEAD,
    }


def wheel_contents(data: bytes) -> dict[str, bytes]:
    result: dict[str, bytes] = {}
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as wheel:
            total = 0
            seen: set[str] = set()
            for member in wheel.infolist():
                name = safe_path(
                    member.filename.removesuffix("/") if member.is_dir() else member.filename
                )
                mode = member.external_attr >> 16
                require(name not in seen, "DUPLICATE_WHEEL_MEMBER")
                seen.add(name)
                if member.is_dir():
                    require(
                        stat.S_IFMT(mode) in {0, stat.S_IFDIR} and member.file_size == 0,
                        "UNSAFE_WHEEL_DIRECTORY",
                    )
                    continue
                require(
                    name not in result
                    and not member.is_dir()
                    and stat.S_IFMT(mode) in {0, stat.S_IFREG}
                    and not member.flag_bits & 1,
                    "UNSAFE_WHEEL_MEMBER",
                )
                total += member.file_size
                require(
                    0 <= member.file_size <= MAX_FILE and total <= MAX_BUNDLE, "WHEEL_TOO_LARGE"
                )
                result[name] = wheel.read(member)
    except (zipfile.BadZipFile, RuntimeError, EOFError):
        raise ReleaseError("INVALID_WHEEL") from None
    return result


def lock_packages(data: bytes) -> dict[str, tuple[str, set[str]]]:
    try:
        lines = data.decode("utf-8").splitlines()
    except UnicodeError:
        raise ReleaseError("INVALID_LOCK") from None
    packages: dict[str, tuple[str, set[str]]] = {}
    current: str | None = None
    for line in lines:
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        match = re.fullmatch(r"([a-z0-9-]+)==([a-zA-Z0-9.]+)(?: \\)?", line)
        if match:
            current, version = match.groups()
            require(current not in packages, "DUPLICATE_LOCK_PACKAGE")
            packages[current] = (version, set())
        else:
            match = re.fullmatch(r"--hash=sha256:([0-9a-f]{64})(?: \\)?", line)
            require(match is not None and current is not None, "UNSAFE_LOCK_DIRECTIVE")
            assert match is not None and current is not None
            packages[current][1].add(match.group(1))
    require(bool(packages) and all(h for _, h in packages.values()), "UNHASHED_LOCK")
    return packages


def compatible_wheel(name: str) -> bool:
    parts = name.removesuffix(".whl").split("-")
    if not name.endswith(".whl") or len(parts) not in {5, 6}:
        return False
    python, abi, wheel_platform = parts[-3:]
    platforms = set(wheel_platform.split("."))
    accepted = {f"manylinux_2_{minor}_x86_64" for minor in range(5, 29)} | {
        "manylinux1_x86_64",
        "manylinux2010_x86_64",
        "manylinux2014_x86_64",
    }
    return (
        bool(set(python.split(".")) & {"py3", "cp312"})
        and bool(set(abi.split(".")) & {"none", "cp312", "abi3"})
        and (platforms == {"any"} or bool(platforms & accepted))
    )


def verify_wheelhouse(files: dict[str, bytes], lock: bytes) -> None:
    packages = lock_packages(lock)
    seen: set[str] = set()
    for name, data in files.items():
        require(compatible_wheel(PurePosixPath(name).name), "INCOMPATIBLE_DEPENDENCY_WHEEL")
        bits = PurePosixPath(name).name.split("-")
        package = bits[0].replace("_", "-").lower()
        require(package in packages and package not in seen, "WHEELHOUSE_PACKAGE_MISMATCH")
        version, hashes = packages[package]
        require(bits[1] == version and digest(data) in hashes, "WHEELHOUSE_LOCK_MISMATCH")
        contents = wheel_contents(data)
        wheel_metadata = [b for p, b in contents.items() if p.endswith(".dist-info/WHEEL")]
        package_metadata = [b for p, b in contents.items() if p.endswith(".dist-info/METADATA")]
        require(len(wheel_metadata) == len(package_metadata) == 1, "DEPENDENCY_METADATA_MISSING")
        info = BytesParser().parsebytes(package_metadata[0])
        require(
            re.sub(r"[-_.]+", "-", str(info["Name"])).lower() == package
            and info["Version"] == version,
            "DEPENDENCY_INTERNAL_IDENTITY_MISMATCH",
        )
        tags = BytesParser().parsebytes(wheel_metadata[0]).get_all("Tag", [])
        require(
            bool(tags) and all(compatible_wheel("package-1-" + tag + ".whl") for tag in tags),
            "DEPENDENCY_INTERNAL_TAG_MISMATCH",
        )
        seen.add(package)
    require(seen == set(packages), "INCOMPLETE_WHEELHOUSE")


def check_host() -> None:
    require(
        sys.version_info[:2] == (3, 12)
        and platform.python_implementation() == "CPython"
        and sys.platform == "linux"
        and platform.machine() == "x86_64",
        "UNSUPPORTED_INSTALL_TARGET",
    )
    libc, version = platform.libc_ver()
    require(
        libc == "glibc" and tuple(map(int, version.split(".")[:2])) >= (2, 28), "UNSUPPORTED_LIBC"
    )


@dataclass(frozen=True)
class VerifiedBundle:
    manifest: dict[str, Any]
    files: dict[str, bytes]
    manifest_digest: str
    bundle_digest: str


def verify(
    bundle: Path,
    *,
    expected_source_sha: str,
    expected_bundle_digest: str | None = None,
    expected_manifest_digest: str | None = None,
    require_host: bool = False,
) -> VerifiedBundle:
    require(re.fullmatch(r"[0-9a-f]{40}", expected_source_sha) is not None, "EXPECTED_SHA_REQUIRED")
    require(bool(expected_bundle_digest or expected_manifest_digest), "EXTERNAL_DIGEST_REQUIRED")
    for value in (expected_bundle_digest, expected_manifest_digest):
        require(
            value is None or re.fullmatch(r"[0-9a-f]{64}", value) is not None,
            "INVALID_EXPECTED_DIGEST",
        )
    require(bundle.is_file() and not bundle.is_symlink(), "UNSAFE_BUNDLE_PATH")
    require(bundle.stat().st_size <= MAX_BUNDLE, "BUNDLE_TOO_LARGE")
    data = bundle.read_bytes()
    bundle_digest = digest(data)
    require(expected_bundle_digest in {None, bundle_digest}, "BUNDLE_DIGEST_MISMATCH")
    files: dict[str, bytes] = {}
    try:
        with tarfile.open(fileobj=io.BytesIO(data), mode="r:") as archive:
            total = 0
            for member in archive:
                name = safe_path(member.name)
                require(name not in files, "DUPLICATE_MEMBER")
                require(
                    member.isreg() and not member.linkname and not member.sparse,
                    "UNSAFE_MEMBER_TYPE",
                )
                require(not member.pax_headers, "UNSUPPORTED_ARCHIVE_METADATA")
                limit = MAX_METADATA if name in {"manifest.json", "SHA256SUMS"} else MAX_FILE
                total += member.size
                require(
                    0 < member.size <= limit and total <= MAX_BUNDLE and len(files) < 128,
                    "MEMBER_TOO_LARGE",
                )
                stream = archive.extractfile(member)
                require(stream is not None, "MISSING_MEMBER_DATA")
                assert stream is not None
                files[name] = stream.read(limit + 1)
                require(len(files[name]) == member.size, "TRUNCATED_MEMBER")
    except (tarfile.TarError, UnicodeError, EOFError):
        raise ReleaseError("INVALID_ARCHIVE") from None
    require({"manifest.json", "SHA256SUMS"} <= files.keys(), "MISSING_ENVELOPE")
    require(data == archive_bytes(files), "NONCANONICAL_ARCHIVE")
    manifest_bytes = files.pop("manifest.json")
    sums = files.pop("SHA256SUMS")
    manifest_digest = digest(manifest_bytes)
    require(expected_manifest_digest in {None, manifest_digest}, "MANIFEST_DIGEST_MISMATCH")
    manifest = metadata(manifest_bytes)
    require(canonical(manifest) == manifest_bytes, "NONCANONICAL_MANIFEST")
    _verify_manifest(manifest, files, expected_source_sha)
    expected_sums = "".join(
        f"{digest(b)}  {p}\n" for p, b in sorted({**files, "manifest.json": manifest_bytes}.items())
    ).encode()
    require(sums == expected_sums, "CHECKSUMS_MISMATCH")
    if require_host:
        check_host()
    return VerifiedBundle(manifest, files, manifest_digest, bundle_digest)


def _verify_manifest(m: dict[str, Any], files: dict[str, bytes], expected_sha: str) -> None:
    require(
        set(m)
        == {
            "schema_version",
            "artifact_format",
            "artifact_format_version",
            "application_version",
            "source_git_sha",
            "build_id",
            "build_input_digest",
            "build_inputs",
            "target",
            "wheel",
            "runtime_lock_sha256",
            "wheelhouse",
            "migration",
            "operational_scope",
            "observation",
            "file_inventory",
            "reproducibility_claim",
            "candidate_classification",
        },
        "MANIFEST_SCHEMA_MISMATCH",
    )
    require(type(m["schema_version"]) is int and m["schema_version"] == 1, "UNSUPPORTED_SCHEMA")
    require(
        m["artifact_format"] == FORMAT
        and type(m["artifact_format_version"]) is int
        and m["artifact_format_version"] == 1,
        "UNSUPPORTED_FORMAT",
    )
    require(
        type(m["application_version"]) is str
        and re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", m["application_version"]) is not None,
        "INVALID_APPLICATION_VERSION",
    )
    require(m["target"] == TARGET, "TARGET_MISMATCH")
    require(m["source_git_sha"] == expected_sha, "SOURCE_SHA_MISMATCH")
    require(m["operational_scope"] == SCOPE, "SCOPE_MISMATCH")
    require(
        m["reproducibility_claim"] == "IDENTITY_REPRODUCIBILITY_ONLY",
        "INVALID_REPRODUCIBILITY_CLAIM",
    )
    require(
        m["candidate_classification"] == "DISABLED_FOUNDATION_RELEASE_CANDIDATE",
        "INVALID_CANDIDATE",
    )
    inventory_files(m["file_inventory"], files)
    wheels = {p: b for p, b in files.items() if p.startswith("application/")}
    dependencies = {p: b for p, b in files.items() if p.startswith("wheelhouse/")}
    migrations = migration_files(files)
    versions = [p for p in migrations if p.startswith("migrations/versions/")]
    require(
        len(wheels) == 1
        and len(versions) == 13
        and sorted(int(PurePosixPath(p).name[:4]) for p in versions) == list(range(1, 14))
        and all(re.fullmatch(r"migrations/versions/00\d\d_[a-z0-9_]+\.py", p) for p in versions)
        and set(files) == FIXED_PAYLOAD | set(wheels) | set(dependencies) | set(versions),
        "PAYLOAD_ALLOWLIST_MISMATCH",
    )
    require(
        type(m["wheel"]) is dict and set(m["wheel"]) == {"path", "size", "sha256"},
        "INVALID_WHEEL_DESCRIPTOR",
    )
    require(m["wheel"] == inventory(wheels)[0], "WHEEL_DIGEST_MISMATCH")
    wheel_name, wheel_data = next(iter(wheels.items()))
    require(
        PurePosixPath(wheel_name).name == f"richman-{m['application_version']}-py3-none-any.whl",
        "INVALID_APPLICATION_WHEEL",
    )
    require(
        m["runtime_lock_sha256"] == digest(files["requirements-runtime.lock"]),
        "LOCK_DIGEST_MISMATCH",
    )
    inventory_files(m["wheelhouse"], dependencies)
    verify_wheelhouse(dependencies, files["requirements-runtime.lock"])
    migration_inventory = inventory(migrations)
    migration_chain(migrations)
    require(
        m["migration"]
        == {
            "inventory": migration_inventory,
            "inventory_digest": digest(canonical(migration_inventory)),
            "migration_head": HEAD,
            "supported_db_revisions": [HEAD],
            "n_minus_1_compatibility": "NOT_VERIFIED",
        },
        "MIGRATION_MISMATCH",
    )
    inputs = build_inputs(
        expected_sha,
        m["application_version"],
        m["runtime_lock_sha256"],
        m["migration"]["inventory_digest"],
    )
    identity = embedded_identity(inputs)
    require(
        m["build_inputs"] == inputs
        and m["build_input_digest"] == identity["build_input_digest"]
        and m["build_id"] == identity["build_id"],
        "BUILD_ID_MISMATCH",
    )
    contents = wheel_contents(wheel_data)
    require(
        IDENTITY_PATH in contents and metadata(contents[IDENTITY_PATH]) == identity,
        "WHEEL_IDENTITY_MISMATCH",
    )
    dist_metadata = f"richman-{m['application_version']}.dist-info/METADATA"
    require(
        dist_metadata in contents
        and f"Version: {m['application_version']}\n".encode() in contents[dist_metadata],
        "WHEEL_VERSION_MISMATCH",
    )
    observation = m["observation"]
    require(
        type(observation) is dict
        and set(observation)
        == {
            "build_utc",
            "builder_python",
            "builder_platform",
            "build_tool",
            "ci_run_id",
            "ci_attempt",
            "ci_event",
            "verification_target_sha",
        },
        "INVALID_OBSERVATION",
    )
    require(observation["verification_target_sha"] == expected_sha, "VERIFICATION_SHA_MISMATCH")
    require(
        all(type(v) is str and len(v) < 160 for v in observation.values()), "INVALID_OBSERVATION"
    )
