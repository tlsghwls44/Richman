"""Bounded metadata evidence verification; never accepts a dump or private token."""

from __future__ import annotations

import os
import stat
from pathlib import Path
from typing import Literal

from pydantic import Field

from core.recovery_drill.contracts import (
    BASELINE,
    MAX_METADATA,
    BackupManifestV1,
    Failure,
    FrozenV1,
    GitSHA,
    RestoreQuarantineReceiptV1,
    RestoreReceiptV1,
    RollbackDrillReceiptV1,
    backup_set_digest,
    canonical,
    digest,
    require,
)
from core.recovery_drill.files import check_canaries

MEMBERS = (
    "authority-summary.json",
    "backup-manifest.json",
    "dump-digest.json",
    "external-inventory.json",
    "quarantine-receipt.json",
    "restore-receipt.json",
    "result.json",
    "rollback-receipt.json",
)


class EvidenceResultV1(FrozenV1):
    verification: Literal["PASS"]
    source_git_sha: GitSHA
    ci_run_id: str = Field(pattern=r"^[0-9]{1,20}$")
    ci_attempt: str = Field(pattern=r"^[0-9]{1,5}$")
    event: Literal["push", "pull_request", "workflow_dispatch"]
    rpo: Literal["UNDEFINED"]
    rto: Literal["UNDEFINED"]
    quarantined_scope_count: int = Field(ge=5, le=4096)
    approved_new_scope_count: Literal[4]
    failure_injections: tuple[Literal["PRE_ACTIVATION_FAILED", "ACTIVATION_SMOKE_FAILED"], ...] = (
        "PRE_ACTIVATION_FAILED",
        "ACTIVATION_SMOKE_FAILED",
    )


def verify_evidence(path: Path, source_sha: str, canaries: tuple[bytes, ...]) -> None:
    require(path.is_absolute() and path == path.resolve() and path.is_dir(), Failure.PATH)
    expected = (*MEMBERS, "SHA256SUMS.json")
    require(set(p.name for p in path.iterdir()) == set(expected), Failure.INTEGRITY)
    payloads: dict[str, bytes] = {}
    root_fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        for name in expected:
            fd = os.open(name, os.O_RDONLY | os.O_NOFOLLOW, dir_fd=root_fd)
            with os.fdopen(fd, "rb") as stream:
                info = os.fstat(stream.fileno())
                require(
                    stat.S_ISREG(info.st_mode)
                    and info.st_nlink == 1
                    and info.st_size <= MAX_METADATA,
                    Failure.PATH,
                )
                payloads[name] = stream.read(MAX_METADATA + 1)
                require(len(payloads[name]) == info.st_size, Failure.INTEGRITY)
    finally:
        os.close(root_fd)
    check_canaries(list(payloads.values()), canaries)
    inventory = canonical(
        [
            {"path": name, "size": len(payloads[name]), "sha256": digest(payloads[name])}
            for name in MEMBERS
        ]
    )
    require(payloads["SHA256SUMS.json"] == inventory, Failure.INTEGRITY)
    backup = BackupManifestV1.model_validate_json(payloads["backup-manifest.json"])
    restore = RestoreReceiptV1.model_validate_json(payloads["restore-receipt.json"])
    quarantine = RestoreQuarantineReceiptV1.model_validate_json(payloads["quarantine-receipt.json"])
    rollback = RollbackDrillReceiptV1.model_validate_json(payloads["rollback-receipt.json"])
    result = EvidenceResultV1.model_validate_json(payloads["result.json"])
    for name, model in (
        ("backup-manifest.json", backup),
        ("restore-receipt.json", restore),
        ("quarantine-receipt.json", quarantine),
        ("rollback-receipt.json", rollback),
        ("result.json", result),
    ):
        require(payloads[name] == model.canonical_bytes(), Failure.INTEGRITY)
    require(
        payloads["dump-digest.json"] == canonical(backup.dump)
        and payloads["external-inventory.json"]
        == canonical([m.model_dump(mode="json") for m in backup.external_members])
        and payloads["authority-summary.json"] == canonical(backup.authority)
    )
    require(
        (restore.manifest_digest, restore.backup_set_digest) == backup_set_digest(backup)
        and restore.backup_id == quarantine.backup_id == backup.backup_id
        and restore.restore_id == quarantine.restore_id
        and restore.authority == backup.authority
        and restore.tools == backup.tools
        and restore.target_database_fingerprint == quarantine.target_database_fingerprint
        and restore.quarantine_digest
        == rollback.quarantine_digest
        == digest(quarantine.canonical_bytes())
        and quarantine.original_operations_digest == backup.authority.operations_digest
        and rollback.original_operations_digest == backup.authority.operations_digest
        and rollback.authority_before_digest == backup.authority.domain_digest
        and rollback.n == backup.source_release == restore.release
        and rollback.n.source_git_sha == BASELINE
        and rollback.n_plus_1.source_git_sha == result.source_git_sha == source_sha
        and source_sha != BASELINE
        and restore.safety == rollback.safety
        and restore.safety.unknown_order_count == 1
        and len(quarantine.restored_scopes) == result.quarantined_scope_count
        and result.failure_injections == ("PRE_ACTIVATION_FAILED", "ACTIVATION_SMOKE_FAILED"),
        Failure.INTEGRITY,
    )
