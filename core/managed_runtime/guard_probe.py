"""Isolated installed-wheel guard probe and bounded failure attribution."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from core.managed_runtime.cli import expected_environment
from core.managed_runtime.contracts import (
    PROBE_EXIT_CODES,
    Code,
    ManagedError,
    ProbeStage,
    Profile,
    require,
)
from core.managed_runtime.ownership import command
from core.managed_runtime.systemd import profile_path

FAILURE_MARKER = b"GUARD_PROBE_CHILD_FAILED\n"
PASS_MARKER = b"GUARD_PROBE_PASS\n"
STAGE_BY_EXIT = {status: stage for stage, status in PROBE_EXIT_CODES.items()}

# The child imports only installed packages: -I removes the checkout and Python
# environment variables from its import path. No exception or input is printed.
GUARD_PROBE_SCRIPT = (
    "CODES = "
    + repr({stage.value: status for stage, status in PROBE_EXIT_CODES.items()})
    + "\nFAILURE_MARKER = "
    + repr(FAILURE_MARKER)
    + "\n"
    + """
import os, sys

def fail(stage):
    try:
        os.write(1, FAILURE_MARKER)
    finally:
        os._exit(CODES[stage])

try:
    import importlib
    from collections import Counter
    from pathlib import Path
    from core.managed_runtime.cli import validate_environment, validate_identity
    from core.managed_runtime.ownership import load_profile
    from core.managed_runtime.guards import CallGuard, TARGETS
    from core.managed_runtime.contracts import Code, ManagedError
except BaseException:
    fail('IMPORT')

try:
    profile = load_profile(Path(sys.argv[1]))
except BaseException:
    fail('PROFILE')
try:
    validate_environment(profile, os.environ)
except BaseException:
    fail('ENVIRONMENT')
try:
    validate_identity(profile)
except BaseException:
    fail('IDENTITY')
try:
    guard = CallGuard(profile, os.environ['INVOCATION_ID'])
    guard.__enter__()
except BaseException:
    fail('GUARD_ARM')

for module, qualified, category in TARGETS:
    try:
        target = importlib.import_module(module)
        for part in qualified.split('.'):
            target = getattr(target, part)
        try:
            target()
        except ManagedError as exc:
            if exc.code != Code.GUARD:
                fail('TARGETS')
        else:
            fail('TARGETS')
    except BaseException:
        fail('TARGETS')
try:
    expected = dict(Counter(category for _, _, category in TARGETS))
    actual = guard.record.calls.model_dump()
    assert all(count > 0 for count in actual.values())
    assert actual == expected
except BaseException:
    fail('COUNTERS')
try:
    try:
        guard.finish(2)
    except ManagedError as exc:
        assert exc.code == Code.GUARD
    else:
        fail('FINISH')
except BaseException:
    fail('FINISH')
try:
    guard.__exit__(None, None, None)
except BaseException:
    fail('GUARD_CLOSE')
os.write(1, b'GUARD_PROBE_PASS\\n')
"""
)


@dataclass
class ProbeDiagnostic:
    stage: ProbeStage = ProbeStage.UNKNOWN
    exit_code: int | None = None

    def observe(self, kind: Literal["SPAWN", "EXIT"], status: int | None, output: bytes) -> None:
        if kind == "SPAWN":
            self.stage = ProbeStage.SPAWN
            self.exit_code = None
            return
        self.exit_code = status if type(status) is int and 1 <= status <= 255 else None
        self.stage = (
            STAGE_BY_EXIT[status]
            if output == FAILURE_MARKER and status in STAGE_BY_EXIT
            else ProbeStage.UNKNOWN
        )


def probe_argv(profile: Profile) -> list[str]:
    return [
        "setpriv",
        "--reuid",
        str(profile.uid),
        "--regid",
        str(profile.gid),
        "--clear-groups",
        "--inh-caps=-all",
        "--ambient-caps=-all",
        "--bounding-set=-all",
        "--no-new-privs",
        "--",
        profile.release + "/venv/bin/python",
        "-I",
        "-B",
        "-c",
        GUARD_PROBE_SCRIPT,
        str(profile_path(profile)),
    ]


def probe_environment(profile: Profile, database_url: str, invocation_id: str) -> dict[str, str]:
    env = expected_environment(profile, database_url)
    env.update(INVOCATION_ID=invocation_id, PATH="/usr/bin:/bin", LANG="C.UTF-8")
    return env


def run_guard_probe(profile: Profile, env: dict[str, str], diagnostic: ProbeDiagnostic) -> None:
    output = command(
        probe_argv(profile),
        env=env,
        cwd=Path(profile.working_directory),
        timeout=30,
        failure_observer=diagnostic.observe,
    )
    if output != PASS_MARKER:
        diagnostic.stage = ProbeStage.SUCCESS_MARKER
        raise ManagedError(Code.GUARD)
    require(diagnostic.stage == ProbeStage.UNKNOWN and diagnostic.exit_code is None, Code.GUARD)
