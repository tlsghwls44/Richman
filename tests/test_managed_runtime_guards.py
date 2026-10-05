import importlib
import os
import subprocess
import sys
import time
from pathlib import Path
from uuid import uuid4

import pytest

from core.managed_runtime.cli import invoke
from core.managed_runtime.contracts import Code, GuardRecord, ManagedError, canonical, decode
from core.managed_runtime.guards import TARGETS, CallGuard
from core.observability.files import SecureDirectory
from tests.managed_runtime_support import ROOT, local_profile


@pytest.mark.parametrize("target", TARGETS, ids=[m + "." + p for m, p, c in TARGETS])
def test_every_guard_target_records_before_denial(tmp_path, target):
    p = local_profile(tmp_path)
    invocation = uuid4().hex
    with CallGuard(p, invocation) as guard:
        module, qualified, category = target
        function = importlib.import_module(module)
        for part in qualified.split("."):
            function = getattr(function, part)
        with pytest.raises(ManagedError, match=Code.GUARD.value):
            function()
        persisted = decode(
            (Path(p.state) / "guards" / (invocation + ".json")).read_bytes(), GuardRecord
        )
        assert persisted.calls.model_dump()[category] == 1
        assert sum(persisted.calls.model_dump().values()) == 1
        with pytest.raises(ManagedError):
            guard.finish(0)


def test_failed_attempt_publication_still_denies_call(tmp_path, monkeypatch):
    p = local_profile(tmp_path)
    with CallGuard(p, uuid4().hex) as guard:
        monkeypatch.setattr(guard, "persist", lambda: (_ for _ in ()).throw(OSError("disk full")))
        import httpx

        with pytest.raises(OSError, match="disk full"):
            httpx.Client.request(None)


def test_missing_hook_fails_before_application(tmp_path, monkeypatch):
    import core.managed_runtime.guards as guards

    monkeypatch.setattr(guards, "TARGETS", (("httpx", "nonexistent_hook", "http"),))
    invoked = []
    monkeypatch.setenv("INVOCATION_ID", uuid4().hex)
    with pytest.raises(ManagedError, match=Code.GUARD_MISSING.value):
        invoke(local_profile(tmp_path, "worker"), lambda: invoked.append(1) or 0, lambda: 0)
    assert not invoked


@pytest.mark.parametrize("failure_site", ["persist", "import", "patch", "construct"])
def test_guard_setup_failure_is_bounded_and_application_is_not_called(
    tmp_path, monkeypatch, failure_site
):
    import core.managed_runtime.cli as managed_cli
    import core.managed_runtime.guards as guards

    p = local_profile(tmp_path, "worker")
    monkeypatch.setenv("INVOCATION_ID", uuid4().hex)
    invoked = []
    secret = "SECRET_GUARD_SETUP_DETAILS"

    def fail(*_args, **_kwargs):
        raise OSError(secret)

    if failure_site == "persist":
        monkeypatch.setattr(CallGuard, "persist", fail)
    elif failure_site == "import":
        monkeypatch.setattr(guards, "TARGETS", (("missing_guard_module", "symbol", "http"),))
        monkeypatch.setattr(guards.importlib, "import_module", fail)
    elif failure_site == "patch":
        monkeypatch.setattr(guards, "TARGETS", (("httpx", "nonexistent_hook", "http"),))
    else:
        monkeypatch.setattr(managed_cli, "CallGuard", fail)
    with pytest.raises(ManagedError, match=Code.GUARD_MISSING.value) as rejected:
        invoke(p, lambda: invoked.append(1) or 0, lambda: 0)
    assert not invoked and secret not in str(rejected.value)


def test_guard_setup_preserves_explicit_managed_error(tmp_path, monkeypatch):
    p = local_profile(tmp_path, "worker")
    monkeypatch.setenv("INVOCATION_ID", uuid4().hex)

    def reject(*_args):
        raise ManagedError(Code.PATH)

    monkeypatch.setattr(CallGuard, "persist", reject)
    with pytest.raises(ManagedError, match=Code.PATH.value):
        invoke(p, lambda: pytest.fail("Application must not run"), lambda: 0)


def test_full_invocation_lock_and_exit_one_preserved(tmp_path, monkeypatch):
    p = local_profile(tmp_path)
    monkeypatch.setenv("INVOCATION_ID", uuid4().hex)
    effects = []
    with SecureDirectory(Path(p.state), 0o700) as directory, directory.lock("invocation.lock"):
        with pytest.raises(ManagedError, match=Code.CONFLICT.value):
            invoke(p, lambda: 0, lambda: effects.append("database") or 1)
        assert effects == []
        assert not (Path(p.state) / "guards").exists()
    assert invoke(p, lambda: 0, lambda: effects.append("whole-once") or 1) == 1
    assert effects == ["whole-once"]
    data = next((Path(p.state) / "guards").glob("*.json")).read_bytes()
    record = decode(data, GuardRecord)
    assert record.exit_code == 1 and record.stage == "FINISHED" and record.calls.zero()
    assert (Path(p.state) / "invocation.lock").exists()
    assert not (Path(p.state) / "writer.lock").exists()


CHILD = """
import json, os, sys, time
from pathlib import Path
from core.managed_runtime.contracts import Profile
from core.managed_runtime.cli import invoke
p = Profile.model_construct(**json.loads(sys.argv[1]))
root = Path(sys.argv[2])
def once():
    (root / 'held').write_text('LOCKED')
    deadline = time.monotonic() + 10
    while not (root / 'release').exists():
        if time.monotonic() >= deadline:
            raise RuntimeError('TEST_GATE_TIMEOUT')
        time.sleep(0.01)
    (root / 'effect').write_text('ONCE')
    return 1
raise SystemExit(invoke(p, lambda: 0, once))
"""


@pytest.mark.parametrize("crash", [False, True])
def test_real_process_slow_conflict_and_crash_release(tmp_path, monkeypatch, crash):
    p = local_profile(tmp_path)
    process = subprocess.Popen(
        [sys.executable, "-c", CHILD, canonical(p).decode(), str(tmp_path)],
        cwd=ROOT,
        env={**os.environ, "INVOCATION_ID": uuid4().hex},
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    try:
        deadline = time.monotonic() + 10
        while not (tmp_path / "held").exists():
            assert process.poll() is None
            assert time.monotonic() < deadline
            time.sleep(0.01)
        lock = Path(p.state) / "invocation.lock"
        inode = lock.stat().st_ino
        effects = []
        monkeypatch.setenv("INVOCATION_ID", uuid4().hex)
        with pytest.raises(ManagedError, match=Code.CONFLICT.value):
            invoke(p, lambda: 0, lambda: effects.append(1) or 0)
        assert not effects and not (tmp_path / "effect").exists()
        if crash:
            process.kill()
        else:
            (tmp_path / "release").write_text("RESUME")
        process.communicate(timeout=10)
        if not crash:
            assert process.returncode == 1
            assert (tmp_path / "effect").read_text() == "ONCE"
        assert lock.stat().st_ino == inode
        assert invoke(p, lambda: 0, lambda: 0) == 0
        assert lock.stat().st_ino == inode
    finally:
        if process.poll() is None:
            process.kill()
        process.communicate(timeout=5)


def test_guard_records_cannot_be_reused_for_another_invocation(tmp_path):
    p, invocation = local_profile(tmp_path), uuid4().hex
    with CallGuard(p, invocation) as guard:
        guard.finish(1)
    with pytest.raises(ManagedError, match=Code.GUARD_MISSING.value):
        with CallGuard(p, invocation):
            pytest.fail("A previous invocation may not be overwritten")
