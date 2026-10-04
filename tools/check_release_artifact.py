"""Nonempty exact-CI-head candidate inventory and fake-secret canary guard."""

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from core.release.contract import canonical, digest, require, verify, wheel_contents  # noqa: E402

CANARIES = (
    b"RELEASE_FAKE_KIS_SECRET_12B1",
    b"RELEASE_FAKE_DATABASE_URL_12B1",
    b"Bearer_RELEASE_FAKE_AUTHORIZATION_12B1",
    b"99887766_RELEASE_FAKE_ACCOUNT_12B1",
)


def check(directory: Path, expected_source_sha: str) -> None:
    expected = {"release.tar", "manifest.json", "SHA256SUMS", "acceptance-inputs.json"}
    require({p.name for p in directory.iterdir()} == expected, "CI_ARTIFACT_MEMBERS_MISMATCH")
    for path in directory.iterdir():
        require(
            path.is_file() and not path.is_symlink() and path.stat().st_size > 0,
            "CI_ARTIFACT_EMPTY",
        )
        require(not any(c in path.read_bytes() for c in CANARIES), "CI_ARTIFACT_SECRET_CANARY")
    evidence = json.loads((directory / "acceptance-inputs.json").read_bytes())
    require(evidence["source_git_sha"] == expected_source_sha, "CI_ARTIFACT_SHA_MISMATCH")
    verified = verify(
        directory / "release.tar",
        expected_source_sha=expected_source_sha,
        expected_bundle_digest=evidence["bundle_digest"],
        expected_manifest_digest=evidence["manifest_digest"],
    )
    require(
        (directory / "manifest.json").read_bytes() == canonical(verified.manifest),
        "CI_MANIFEST_SIDECAR_MISMATCH",
    )
    expected_sums = "".join(
        f"{digest(data)}  {name}\n"
        for name, data in sorted(
            {
                **verified.files,
                "manifest.json": canonical(verified.manifest),
            }.items()
        )
    ).encode()
    require(
        (directory / "SHA256SUMS").read_bytes() == expected_sums, "CI_CHECKSUM_SIDECAR_MISMATCH"
    )
    require(
        evidence["build_id"] == verified.manifest["build_id"]
        and evidence["candidate_classification"] == verified.manifest["candidate_classification"],
        "CI_CANDIDATE_IDENTITY_MISMATCH",
    )
    for name, data in verified.files.items():
        payloads = wheel_contents(data).values() if name.endswith(".whl") else [data]
        require(
            not any(canary in data for data in payloads for canary in CANARIES),
            "CI_WHEEL_SECRET_CANARY",
        )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--expected-source-sha", required=True)
    args = parser.parse_args()
    try:
        check(args.directory, args.expected_source_sha)
        print("CI_RELEASE_ARTIFACT_NONEMPTY=PASS CI_RUNTIME_FINANCIAL_SECRETS=NONE")
        return 0
    except Exception:
        print("CI_RELEASE_ARTIFACT=FAILED")
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
