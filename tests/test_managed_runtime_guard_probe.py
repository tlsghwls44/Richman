"""Probe command diagnostics; actual setpriv/installed wheel runs in Linux CI."""

import json
import os
import subprocess
import sys
from pathlib import Path
from unittest.mock import Mock

import pytest

from core.managed_runtime import cli as managed_cli
from core.managed_runtime import guard_probe
from core.managed_runtime import ownership as managed_ownership
from core.managed_runtime.contracts import (
    PROBE_EXIT_CODES,
    Code,
    ManagedError,
    ProbeStage,
    canonical,
)
from core.managed_runtime.systemd import profile_path
from core.recovery_drill.contracts import DrillError, Failure
from tests.managed_runtime_support import ROOT, profile


def test_probe_argv_requires_installed_isolated_python_and_dropped_privileges():
    p = profile()
    argv = guard_probe.probe_argv(p)
    assert argv[:2] == ["setpriv", "--reuid"]
    assert argv[2:5] == [str(p.uid), "--regid", str(p.gid)]
    assert argv[5:10] == [
        "--clear-groups",
        "--inh-caps=-all",
        "--ambient-caps=-all",
        "--bounding-set=-all",
        "--no-new-privs",
    ]
    assert argv[10:15] == ["--", p.release + "/venv/bin/python", "-I", "-B", "-c"]
    assert argv[-1] == str(profile_path(p))
    compile(argv[-2], "<installed-guard-probe>", "exec")


def test_probe_environment_is_explicit_and_still_rejects_lc_ctype():
    p = profile()
    url = "postgresql+psycopg://richman:ci_disposable_only@127.0.0.1:5432/" + p.database_name
    env = guard_probe.probe_environment(p, url, "a" * 32)
    assert env["LANG"] == "C.UTF-8"
    assert env["PATH"] == "/usr/bin:/bin"
    assert "LC_ALL" not in env and "LC_CTYPE" not in env
    managed_cli.validate_environment(p, env)
    with pytest.raises(ManagedError, match=Code.CONFIG_ENV_KEYS.value) as rejected:
        managed_cli.validate_environment(p, {**env, "LC_CTYPE": "C.UTF-8"})
    assert rejected.value.unexpected_keys == ("LC_CTYPE",)


@pytest.mark.skipif(sys.platform != "linux", reason="CPython locale coercion requires Linux")
def test_isolated_python_locale_coercion_and_probe_environment(tmp_path):
    p = profile()
    url = "postgresql+psycopg://richman:ci_disposable_only@127.0.0.1:5432/" + p.database_name
    env = guard_probe.probe_environment(p, url, "a" * 32)

    def child_environment(values):
        result = subprocess.run(
            [
                sys.executable,
                "-I",
                "-B",
                "-c",
                "import json, os; print(json.dumps(dict(os.environ)))",
            ],
            cwd=tmp_path,
            env=values,
            capture_output=True,
            timeout=15,
            check=True,
        )
        assert result.stderr == b""
        return json.loads(result.stdout)

    coerced = child_environment({key: value for key, value in env.items() if key != "LANG"})
    assert coerced["LC_CTYPE"] == "C.UTF-8"
    with pytest.raises(ManagedError, match=Code.CONFIG_ENV_KEYS.value) as rejected:
        managed_cli.validate_environment(p, coerced)
    assert rejected.value.unexpected_keys == ("LC_CTYPE",)

    actual = child_environment(env)
    assert actual == env
    managed_cli.validate_environment(p, actual)


@pytest.mark.parametrize("stage,status", list(PROBE_EXIT_CODES.items()))
def test_child_stage_requires_exact_marker_and_exit(stage, status):
    diagnostic = guard_probe.ProbeDiagnostic()
    diagnostic.observe("EXIT", status, guard_probe.FAILURE_MARKER)
    assert (diagnostic.stage, diagnostic.exit_code) == (stage, status)
    diagnostic.observe("EXIT", status, b"PRIVATE_STDOUT_VALUE")
    assert (diagnostic.stage, diagnostic.exit_code) == (ProbeStage.UNKNOWN, status)


@pytest.mark.parametrize(
    "status,expected", [(-9, None), (0, None), (1, 1), (255, 255), (256, None)]
)
def test_exit_code_boundary_and_unknown_classification(status, expected):
    diagnostic = guard_probe.ProbeDiagnostic()
    diagnostic.observe("EXIT", status, b"PRIVATE_STDOUT_VALUE")
    assert diagnostic.stage == ProbeStage.UNKNOWN and diagnostic.exit_code == expected
    diagnostic.observe("SPAWN", None, b"")
    assert diagnostic.stage == ProbeStage.SPAWN and diagnostic.exit_code is None


def test_probe_runner_requires_exact_success_and_never_renders_failure(monkeypatch):
    p = profile()
    env = {"PRIVATE_PASSWORD": "NEVER_RENDER_THIS_SECRET"}
    diagnostic = guard_probe.ProbeDiagnostic()
    command = Mock(return_value=guard_probe.PASS_MARKER)
    monkeypatch.setattr(guard_probe, "command", command)
    guard_probe.run_guard_probe(p, env, diagnostic)
    assert command.call_args.kwargs["cwd"] == Path(p.working_directory)
    assert command.call_args.kwargs["env"] is env
    assert command.call_args.kwargs["timeout"] == 30

    command.return_value = b"PRIVATE_STDOUT_VALUE"
    with pytest.raises(ManagedError, match=Code.GUARD.value) as caught:
        guard_probe.run_guard_probe(p, env, diagnostic)
    assert diagnostic.stage == ProbeStage.SUCCESS_MARKER
    assert "PRIVATE" not in str(caught.value)


@pytest.mark.parametrize("failure", ["SPAWN", "EXIT"])
def test_probe_only_command_failure_metadata_does_not_render_child_output(monkeypatch, failure):
    def failed(_argv, **kwargs):
        observer = kwargs["failure_observer"]
        if failure == "SPAWN":
            observer("SPAWN", None, b"")
            raise OSError("PRIVATE_SPAWN_DETAIL")
        observer("EXIT", PROBE_EXIT_CODES[ProbeStage.ENVIRONMENT], guard_probe.FAILURE_MARKER)
        raise DrillError(Failure.COMMAND)

    monkeypatch.setattr(managed_ownership, "bounded_command", failed)
    p = profile()
    diagnostic = guard_probe.ProbeDiagnostic()
    with pytest.raises((OSError, ManagedError)) as caught:
        guard_probe.run_guard_probe(p, {}, diagnostic)
    assert diagnostic.stage == (ProbeStage.SPAWN if failure == "SPAWN" else ProbeStage.ENVIRONMENT)
    if failure == "EXIT":
        assert diagnostic.exit_code == PROBE_EXIT_CODES[ProbeStage.ENVIRONMENT]
        assert str(caught.value) == Code.COMMAND.value


def test_linux_installed_fixture_is_required_before_full_acceptance():
    workflow = (ROOT / ".github/workflows/ci.yml").read_text()
    assert "--guard-probe-only" in workflow
    assert "Required actual systemd managed runtime" in workflow
    assert workflow.index("--guard-probe-only") < workflow.index(
        "Required actual systemd managed runtime"
    )
    assert "--expected-bundle-digest" in workflow
    assert "Enforce independent guard probe fixture" in workflow
    assert "steps.guard_probe_fixture.outcome" in workflow
    assert json.dumps(ProbeStage.UNKNOWN.value) == '"UNKNOWN"'


def test_isolated_installed_child_import_and_profile_stage(tmp_path):
    # The CI test setup installs the candidate wheel before pytest. With -I,
    # the checkout and PYTHONPATH cannot satisfy these imports.
    canary = "PRIVATE_PROBE_CREDENTIAL_CANARY"
    result = subprocess.run(
        [
            sys.executable,
            "-I",
            "-B",
            "-c",
            guard_probe.GUARD_PROBE_SCRIPT,
            str(tmp_path / "missing-profile.json"),
        ],
        cwd=tmp_path,
        env={**os.environ, "PYTHONPATH": str(ROOT), "PRIVATE_PASSWORD": canary},
        capture_output=True,
        timeout=15,
        check=False,
    )
    assert result.returncode == PROBE_EXIT_CODES[ProbeStage.PROFILE]
    assert result.stdout == guard_probe.FAILURE_MARKER
    assert result.stderr == b""
    assert canary.encode() not in result.stdout + result.stderr


@pytest.mark.parametrize(
    "stage",
    [ProbeStage.IMPORT, ProbeStage.ENVIRONMENT, ProbeStage.IDENTITY, ProbeStage.GUARD_ARM],
)
def test_isolated_child_reports_only_fixed_stage_marker(tmp_path, stage):
    p = profile()
    if stage == ProbeStage.IMPORT:
        setup = "import sys; sys.modules['core.managed_runtime.cli'] = None\n"
    else:
        setup = (
            "import core.managed_runtime.ownership as ownership\n"
            "import core.managed_runtime.cli as cli\n"
            "from core.managed_runtime.contracts import Profile\n"
            f"owned = Profile.model_validate_json({canonical(p).decode()!r})\n"
            "ownership.load_profile = lambda _: owned\n"
        )
        if stage in {ProbeStage.IDENTITY, ProbeStage.GUARD_ARM}:
            setup += "cli.validate_environment = lambda *_: None\n"
        if stage == ProbeStage.GUARD_ARM:
            setup += (
                "import core.managed_runtime.guards as guards\n"
                "cli.validate_identity = lambda *_: None\n"
                "def reject(*_): raise RuntimeError('PRIVATE_CHILD_EXCEPTION')\n"
                "guards.CallGuard = reject\n"
            )
    result = subprocess.run(
        [sys.executable, "-I", "-B", "-c", setup + guard_probe.GUARD_PROBE_SCRIPT, "/missing"],
        cwd=tmp_path,
        env={
            **os.environ,
            "PYTHONPATH": str(ROOT),
            "PRIVATE_PASSWORD": "PRIVATE_CREDENTIAL",
            "INVOCATION_ID": "a" * 32,
        },
        capture_output=True,
        timeout=15,
        check=False,
    )
    assert result.returncode == PROBE_EXIT_CODES[stage]
    assert result.stdout == guard_probe.FAILURE_MARKER
    assert result.stderr == b""


@pytest.mark.parametrize(
    "stage",
    [ProbeStage.TARGETS, ProbeStage.COUNTERS, ProbeStage.FINISH, ProbeStage.GUARD_CLOSE],
)
def test_isolated_child_target_counter_and_finish_stage(tmp_path, stage):
    p = profile()
    setup = (
        "import builtins\n"
        "import core.managed_runtime.ownership as ownership\n"
        "import core.managed_runtime.cli as cli\n"
        "import core.managed_runtime.guards as guards\n"
        "from core.managed_runtime.contracts import Profile, ManagedError, Code\n"
        f"owned = Profile.model_validate_json({canonical(p).decode()!r})\n"
        "ownership.load_profile = lambda _: owned\n"
        "cli.validate_environment = lambda *_: None\n"
        "cli.validate_identity = lambda *_: None\n"
        "class CallsStub:\n"
        "    def model_dump(self): return {'http': 0 if MODE == 'COUNTERS' else 1}\n"
        "class RecordStub:\n"
        "    calls = CallsStub()\n"
        "class GuardStub:\n"
        "    def __init__(self, *_): self.record = RecordStub()\n"
        "    def __enter__(self): return self\n"
        "    def finish(self, *_):\n"
        "        if MODE != 'FINISH': raise ManagedError(Code.GUARD)\n"
        "    def __exit__(self, *_):\n"
        "        if MODE == 'GUARD_CLOSE': raise RuntimeError('PRIVATE_CLOSE_EXCEPTION')\n"
        "def denied(): raise ManagedError(Code.GUARD)\n"
        "builtins.denied = denied\n"
        "guards.CallGuard = GuardStub\n"
        "guards.TARGETS = (('builtins', 'len', 'http'),) if MODE == 'TARGETS' "
        "else () if MODE == 'COUNTERS' else (('builtins', 'denied', 'http'),)\n"
    )
    result = subprocess.run(
        [
            sys.executable,
            "-I",
            "-B",
            "-c",
            "MODE = " + repr(stage.value) + "\n" + setup + guard_probe.GUARD_PROBE_SCRIPT,
            "/missing",
        ],
        cwd=tmp_path,
        env={
            **os.environ,
            "PYTHONPATH": str(ROOT),
            "PRIVATE_PASSWORD": "PRIVATE_CREDENTIAL",
            "INVOCATION_ID": "a" * 32,
        },
        capture_output=True,
        timeout=15,
        check=False,
    )
    assert result.returncode == PROBE_EXIT_CODES[stage]
    assert result.stdout == guard_probe.FAILURE_MARKER
    assert result.stderr == b""
