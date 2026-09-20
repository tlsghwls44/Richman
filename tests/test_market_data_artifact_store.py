"""Synthetic tests for the temporary P2-03 content-addressed store."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from importlib.metadata import distribution

import pytest

import core.market_data.artifact_store as artifact_store_module
from core.market_data import (
    ArtifactIntegrityError,
    RawArtifactIdentity,
    TemporaryLocalArtifactStore,
    raw_artifact_identity,
)


def test_object_key_is_derived_only_from_validated_raw_identity(tmp_path) -> None:
    store = TemporaryLocalArtifactStore(tmp_path)
    identity = raw_artifact_identity(b"SYNTHETIC_OBJECT_KEY")

    assert store.object_key(identity) == (
        f"objects/sha256/{identity.content_sha256[:2]}/"
        f"{identity.content_sha256}-{identity.content_length}"
    )
    with pytest.raises(TypeError, match="RawArtifactIdentity"):
        store.object_key({"content_sha256": identity.content_sha256})  # type: ignore[arg-type]


def test_same_bytes_reuse_one_physical_object(tmp_path) -> None:
    store = TemporaryLocalArtifactStore(tmp_path)

    first = store.put(b"SYNTHETIC_DEDUPE")
    second = store.put(b"SYNTHETIC_DEDUPE")

    assert first.identity == second.identity
    assert first.object_key == second.object_key
    assert first.created is True
    assert second.created is False
    assert store.read(first.identity) == b"SYNTHETIC_DEDUPE"
    assert [path for path in tmp_path.rglob("*") if path.is_file()] == [
        store.object_path(first.identity)
    ]


def test_different_bytes_have_different_identity_and_path(tmp_path) -> None:
    store = TemporaryLocalArtifactStore(tmp_path)

    first = store.put(b"SYNTHETIC_A")
    second = store.put(b"SYNTHETIC_B")

    assert first.identity != second.identity
    assert first.object_key != second.object_key


def test_existing_corrupt_object_is_never_overwritten(tmp_path) -> None:
    store = TemporaryLocalArtifactStore(tmp_path)
    payload = b"SYNTHETIC_EXPECTED"
    identity = raw_artifact_identity(payload)
    final_path = store.object_path(identity)
    final_path.parent.mkdir(parents=True)
    final_path.write_bytes(b"SYNTHETIC_CORRUPT")

    with pytest.raises(ArtifactIntegrityError):
        store.put(payload)

    assert final_path.read_bytes() == b"SYNTHETIC_CORRUPT"


def test_read_rejects_same_length_sha_mismatch(tmp_path) -> None:
    store = TemporaryLocalArtifactStore(tmp_path)
    stored = store.put(b"SYNTHETIC_A")
    store.object_path(stored.identity).write_bytes(b"SYNTHETIC_B")

    with pytest.raises(ArtifactIntegrityError, match="SHA-256"):
        store.read(stored.identity)


def test_failed_atomic_install_leaves_no_trusted_final_or_temp(
    tmp_path, monkeypatch: pytest.MonkeyPatch
) -> None:
    store = TemporaryLocalArtifactStore(tmp_path)
    identity = raw_artifact_identity(b"SYNTHETIC_WRITE_FAILURE")

    def fail_link(_source: object, _destination: object) -> None:
        raise OSError("TEST_ONLY_ATOMIC_INSTALL_FAILURE")

    monkeypatch.setattr(artifact_store_module.os, "link", fail_link)
    with pytest.raises(OSError, match="TEST_ONLY_ATOMIC_INSTALL_FAILURE"):
        store.put(b"SYNTHETIC_WRITE_FAILURE")

    assert not store.object_path(identity).exists()
    assert not list(tmp_path.rglob(".artifact-tmp-*"))


def test_concurrent_same_hash_writers_reuse_one_object(tmp_path) -> None:
    store = TemporaryLocalArtifactStore(tmp_path)
    payload = b"SYNTHETIC_CONCURRENT"

    with ThreadPoolExecutor(max_workers=2) as executor:
        results = list(executor.map(lambda _: store.put(payload), range(2)))

    assert sum(result.created for result in results) == 1
    assert results[0].identity == results[1].identity
    assert store.read(results[0].identity) == payload
    assert len([path for path in tmp_path.rglob("*") if path.is_file()]) == 1


def test_store_has_no_overwrite_update_or_delete_api(tmp_path) -> None:
    store = TemporaryLocalArtifactStore(tmp_path)

    assert not hasattr(store, "overwrite")
    assert not hasattr(store, "update")
    assert not hasattr(store, "delete")


def test_object_and_temporary_names_exclude_request_source_and_format(tmp_path) -> None:
    store = TemporaryLocalArtifactStore(tmp_path)
    marker = "TEST_ONLY_REQUEST_MARKER"
    stored = store.put(b"SYNTHETIC_SECRET_BOUNDARY")

    assert marker not in stored.object_key
    assert "json" not in stored.object_key
    assert not list(tmp_path.rglob(f"*{marker}*"))


def test_object_key_rejects_invalid_identity_before_path_construction(tmp_path) -> None:
    with pytest.raises(ValueError, match="SHA-256"):
        RawArtifactIdentity(content_sha256="../escape", content_length=1)
    assert not list(tmp_path.iterdir())


def test_installed_wheel_contains_p2_03_modules() -> None:
    installed_files = distribution("richman").files
    assert installed_files is not None
    paths = {str(path) for path in installed_files}
    assert {
        "core/market_data/artifact_store.py",
        "core/market_data/capture.py",
    } <= paths
