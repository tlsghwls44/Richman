"""Atomic old-or-new visibility and safe filesystem failure classification."""

import os
import stat
import sys
from pathlib import Path

import pytest

from core.observability.files import FileCode, LocalFileError, SecureDirectory, atomic_publish
from core.observability.metrics import render
from tests.observability_support import snapshot


@pytest.mark.parametrize("failure", ["write", "file_fsync", "replace"])
def test_failure_before_replace_preserves_old_complete_file(tmp_path, monkeypatch, failure):
    path = tmp_path / "metrics/richman.prom"
    old = render(snapshot())
    atomic_publish(path, old, limit=65536)

    def fail(*_args, **_kwargs):
        raise OSError("SECRET_CANARY_RAW_FILESYSTEM_EXCEPTION")

    if failure == "write":
        monkeypatch.setattr(SecureDirectory, "_write", fail)
    elif failure == "file_fsync":
        monkeypatch.setattr(os, "fsync", fail)
    else:
        monkeypatch.setattr(os, "replace", fail)
    with pytest.raises(LocalFileError) as error:
        atomic_publish(path, b"new complete\n", limit=65536)
    assert not error.value.durability_uncertain
    assert "SECRET_CANARY" not in str(error.value)
    assert path.read_bytes() == old
    assert list(path.parent.iterdir()) == [path]


@pytest.mark.skipif(
    sys.platform == "win32", reason="Directory fsync requires supported POSIX runtime"
)
def test_directory_fsync_failure_reports_new_file_durability_uncertain(tmp_path, monkeypatch):
    path = tmp_path / "metrics/richman.prom"
    atomic_publish(path, b"old\n", limit=65536)
    original = os.fsync

    def fail_directory(fd):
        if stat.S_ISDIR(os.fstat(fd).st_mode):
            raise OSError("SECRET_CANARY")
        original(fd)

    monkeypatch.setattr(os, "fsync", fail_directory)
    with pytest.raises(LocalFileError) as error:
        atomic_publish(path, b"new complete\n", limit=65536)
    assert error.value.code == FileCode.DURABILITY_UNCERTAIN
    assert error.value.durability_uncertain
    assert path.read_bytes() == b"new complete\n"


def test_exclusive_same_directory_non_prom_temporary_and_full_bytes_before_replace(
    tmp_path, monkeypatch
):
    path = tmp_path / "metrics/richman.prom"
    atomic_publish(path, b"old\n", limit=65536)
    replace = os.replace
    observed = []

    def checked(source, destination, **kwargs):
        name = Path(source).name
        assert name.endswith(".tmp") and not name.endswith(".prom")
        assert path.read_bytes() == b"old\n"
        assert (path.parent / name).read_bytes() == b"new complete\n"
        observed.append(name)
        return replace(source, destination, **kwargs)

    monkeypatch.setattr(os, "replace", checked)
    atomic_publish(path, b"new complete\n", limit=65536)
    assert len(observed) == 1 and path.read_bytes() == b"new complete\n"


def test_oversize_nonregular_hardlink_and_parent_traversal_rejected(tmp_path):
    path = tmp_path / "metrics/richman.prom"
    atomic_publish(path, b"old\n", limit=65536)
    with pytest.raises(LocalFileError, match="SIZE_LIMIT"):
        atomic_publish(path, b"x" * 65537, limit=65536)
    assert path.read_bytes() == b"old\n"
    folder = path.parent / "directory.prom"
    folder.mkdir()
    with pytest.raises(LocalFileError, match="UNSAFE_PATH"):
        atomic_publish(folder, b"new\n", limit=65536)
    link = path.parent / "hardlink.prom"
    os.link(path, link)
    with pytest.raises(LocalFileError, match="UNSAFE_PATH"):
        atomic_publish(path, b"new\n", limit=65536)
    with pytest.raises(LocalFileError, match="UNSAFE_PATH"):
        atomic_publish(tmp_path / "metrics/../escaped.prom", b"bad\n", limit=65536)


@pytest.mark.skipif(
    sys.platform == "win32", reason="POSIX modes and symlink creation are CI authority"
)
@pytest.mark.parametrize(
    "kind",
    ["target_symlink", "parent_symlink", "writable_file", "writable_directory", "ancestor_symlink"],
)
def test_unsafe_modes_and_symlink_redirection_rejected(tmp_path, kind):
    path = tmp_path / "metrics/richman.prom"
    atomic_publish(path, b"old\n", limit=65536)
    outside = tmp_path / "outside"
    outside.write_bytes(b"outside unchanged\n")
    if kind == "target_symlink":
        path.unlink()
        path.symlink_to(outside)
    elif kind in {"parent_symlink", "ancestor_symlink"}:
        (tmp_path / "alias").symlink_to(path.parent, target_is_directory=True)
        path = (
            tmp_path / "alias/richman.prom"
            if kind == "parent_symlink"
            else tmp_path / "alias/nested/richman.prom"
        )
    elif kind == "writable_file":
        path.chmod(0o666)
    else:
        path.parent.chmod(0o777)
    with pytest.raises(LocalFileError, match="UNSAFE_PATH"):
        atomic_publish(path, b"new\n", limit=65536)
    assert outside.read_bytes() == b"outside unchanged\n"


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX mode enforcement is CI authority")
def test_explicit_modes_override_umask_and_private_state(tmp_path):
    original = os.umask(0o077)
    try:
        path = tmp_path / "metrics/richman.prom"
        atomic_publish(path, b"safe\n", limit=65536)
        assert stat.S_IMODE(path.parent.stat().st_mode) == 0o750
        assert stat.S_IMODE(path.stat().st_mode) == 0o640
        state = tmp_path / "state"
        with SecureDirectory(state, 0o700) as directory, directory.lock():
            directory.publish("alerts.json", b"{}\n", 256 * 1024, 0o600)
        assert stat.S_IMODE(state.stat().st_mode) == 0o700
        assert stat.S_IMODE((state / "alerts.json").stat().st_mode) == 0o600
        assert stat.S_IMODE((state / "writer.lock").stat().st_mode) == 0o600
    finally:
        os.umask(original)


def test_local_notification_rejects_corruption_without_replacement(tmp_path):
    from core.notifications.adapters import LocalFileNotificationAdapter
    from core.notifications.contracts import DeliveryCode
    from tests.test_observability_alerts import unknown
    from tests.test_observability_journal import make_engine

    engine, memory, clock, _ = make_engine(tmp_path)
    assert engine.once(unknown(), now=clock.now)
    sink = tmp_path / "sink"
    with SecureDirectory(sink, 0o700) as directory:
        directory.publish("notifications.json", b"{SECRET_CANARY", 256 * 1024, 0o600)
    assert (
        LocalFileNotificationAdapter(sink).deliver(memory.requests[0]).code == DeliveryCode.REJECTED
    )
    assert (sink / "notifications.json").read_bytes() == b"{SECRET_CANARY"
