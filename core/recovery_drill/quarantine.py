"""Restore scope deny gate enforced before environment construction or spawn."""

from __future__ import annotations

import re
from uuid import UUID

from core.recovery_drill.contracts import (
    Failure,
    RestoreQuarantineReceiptV1,
    canonical,
    digest,
    require,
)
from core.recovery_drill.files import OwnedRoot
from core.recovery_drill.inventory import Snapshot, capture
from core.recovery_drill.ownership import OwnedDatabase, PostgresHarness


def scope_digest(environment: str, scope: UUID) -> str:
    return digest(canonical([environment, str(scope)]))


class QuarantineGate:
    def __init__(
        self,
        harness: PostgresHarness,
        target: OwnedDatabase,
        original: Snapshot,
        root: OwnedRoot,
        backup_id: UUID,
        restore_id: UUID,
    ) -> None:
        harness.validate(target)
        self.harness, self.target, self.original, self.root = harness, target, original, root
        pairs = {
            (r["environment"], r["runtime_scope"])
            for name, rows in original.rows.items()
            if name.startswith("operations.")
            for r in rows
        }
        self.restored_scopes = frozenset(scope for _, scope in pairs)
        self.approved: dict[UUID, str] = {}
        self.consumed: set[UUID] = set()
        self.receipt = RestoreQuarantineReceiptV1(
            backup_id=backup_id,
            restore_id=restore_id,
            target_database_fingerprint=target.fingerprint,
            restored_scopes=tuple(sorted(scope_digest(env, scope) for env, scope in pairs)),
            original_operations_digest=original.summary.operations_digest,
            status="QUARANTINED_REGARDLESS_OF_CLOCK",
            isolation="CURRENT_HARNESS_OWNED",
            previous_process_proof="NO_SENDER_PROCESS_CREATED",
        )
        self.expected_digest = digest(self.receipt.canonical_bytes())
        root.write("quarantine.json", self.receipt.canonical_bytes())

    def validate(self) -> None:
        self.harness.validate(self.target)
        raw = self.root.read("quarantine.json", 256 * 1024)
        require(
            digest(raw) == self.expected_digest
            and RestoreQuarantineReceiptV1.model_validate_json(raw) == self.receipt,
            Failure.QUARANTINE,
        )
        current = capture(self.target.engine, new_scopes=frozenset(self.approved))
        require(current.summary == self.original.summary, Failure.AUTHORITY)

    def approve(self, scope: UUID, deployment_sha: str) -> None:
        require(
            isinstance(scope, UUID)
            and scope.version == 4
            and bool(re.fullmatch(r"[0-9a-f]{40}", deployment_sha))
            and len(self.approved) < 4
            and scope not in self.restored_scopes
            and scope not in self.approved,
            Failure.QUARANTINE,
        )
        self.validate()
        full = capture(self.target.engine)
        require(
            not any(
                r["runtime_scope"] == scope
                for table, rows in full.rows.items()
                if table.startswith("operations.")
                for r in rows
            ),
            Failure.QUARANTINE,
        )
        self.approved[scope] = deployment_sha

    def before_spawn(self, scope: UUID, deployment_sha: str) -> None:
        require(
            scope not in self.restored_scopes
            and scope not in self.consumed
            and self.approved.get(scope) == deployment_sha,
            Failure.QUARANTINE,
        )
        self.validate()
        self.consumed.add(scope)

    def after_recovery(self) -> None:
        self.validate()
        full = capture(self.target.engine)
        for table, rows in full.rows.items():
            if not table.startswith("operations."):
                continue
            for row in rows:
                scope = row["runtime_scope"]
                if scope in self.approved:
                    require(row["environment"] == "DEVELOPMENT", Failure.AUTHORITY)
                    if "deployment_sha" in row:
                        require(row["deployment_sha"] == self.approved[scope], Failure.AUTHORITY)
