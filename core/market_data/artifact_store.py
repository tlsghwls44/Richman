"""Temporary synthetic-only local storage for raw artifact bytes.

This bounded store is intentionally unencrypted and non-durable. It is not
approved for licensed provider payloads. Durable storage, encryption, backup,
retention, and purge execution remain later work packages.
"""

from __future__ import annotations

import os
import tempfile
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

from core.market_data.canonical import raw_artifact_identity, sha256_bytes
from core.market_data.contracts import RawArtifactIdentity


class ArtifactStoreError(RuntimeError):
    """Base error for the bounded temporary artifact store."""


class ArtifactNotFoundError(ArtifactStoreError):
    """Raised when a requested content-addressed object does not exist."""


class ArtifactIntegrityError(ArtifactStoreError):
    """Raised when stored bytes do not match their immutable identity."""


@dataclass(frozen=True, slots=True)
class StoredArtifact:
    """Result of storing or reusing one content-addressed object."""

    identity: RawArtifactIdentity
    object_key: str
    created: bool


class TemporaryLocalArtifactStore:
    """Content-addressed store for temporary, synthetic test fixtures only."""

    def __init__(self, root: Path) -> None:
        if not isinstance(root, Path):
            raise TypeError("root must be a pathlib.Path")
        self._root = root

    @property
    def root(self) -> Path:
        return self._root

    @staticmethod
    def object_key(identity: RawArtifactIdentity) -> str:
        """Derive a safe key from validated content identity only."""

        if not isinstance(identity, RawArtifactIdentity):
            raise TypeError("identity must be a RawArtifactIdentity")
        return str(
            PurePosixPath(
                "objects",
                "sha256",
                identity.content_sha256[:2],
                f"{identity.content_sha256}-{identity.content_length}",
            )
        )

    def object_path(self, identity: RawArtifactIdentity) -> Path:
        """Resolve an identity-derived object key below the injected root."""

        return self._root.joinpath(*PurePosixPath(self.object_key(identity)).parts)

    def put(self, payload: bytes) -> StoredArtifact:
        """Atomically install bytes without replacing an existing object."""

        identity = raw_artifact_identity(payload)
        object_key = self.object_key(identity)
        final_path = self.object_path(identity)

        if final_path.exists():
            self._read_verified_path(final_path, identity)
            return StoredArtifact(identity=identity, object_key=object_key, created=False)

        final_path.parent.mkdir(parents=True, exist_ok=True)
        descriptor, temporary_name = tempfile.mkstemp(
            prefix=".artifact-tmp-",
            dir=final_path.parent,
        )
        temporary_path = Path(temporary_name)
        try:
            with os.fdopen(descriptor, "wb") as handle:
                handle.write(payload)
                handle.flush()
                os.fsync(handle.fileno())

            self._read_verified_path(temporary_path, identity)
            try:
                # Hard-link installation is atomic and fails rather than replacing
                # an object installed by a concurrent writer.
                os.link(temporary_path, final_path)
            except FileExistsError:
                self._read_verified_path(final_path, identity)
                created = False
            else:
                created = True
        finally:
            temporary_path.unlink(missing_ok=True)

        return StoredArtifact(identity=identity, object_key=object_key, created=created)

    def read(self, identity: RawArtifactIdentity) -> bytes:
        """Return bytes only after full length and SHA-256 verification."""

        path = self.object_path(identity)
        if not path.is_file():
            raise ArtifactNotFoundError("content-addressed artifact does not exist")
        return self._read_verified_path(path, identity)

    @staticmethod
    def _read_verified_path(path: Path, identity: RawArtifactIdentity) -> bytes:
        payload = path.read_bytes()
        if len(payload) != identity.content_length:
            raise ArtifactIntegrityError("artifact content length does not match identity")
        if sha256_bytes(payload) != identity.content_sha256:
            raise ArtifactIntegrityError("artifact SHA-256 does not match identity")
        return payload


__all__ = [
    "ArtifactIntegrityError",
    "ArtifactNotFoundError",
    "ArtifactStoreError",
    "StoredArtifact",
    "TemporaryLocalArtifactStore",
]
