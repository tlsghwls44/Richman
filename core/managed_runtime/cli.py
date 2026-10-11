"""Same-process dispatch to accepted applications; no Worker/observer business loop."""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import Never

from sqlalchemy.engine import make_url
from sqlalchemy.exc import ArgumentError

from core.managed_runtime.contracts import Code, ManagedError, Profile, digest, require
from core.managed_runtime.guards import CallGuard
from core.managed_runtime.ownership import load_profile, read_checked
from core.observability.files import FileCode, LocalFileError, SecureDirectory
from core.release.identity import embedded, receipt

SYSTEM_ENV = frozenset(
    {
        "PATH",
        "LANG",
        "LC_ALL",
        "USER",
        "LOGNAME",
        "HOME",
        "SHELL",
        "INVOCATION_ID",
        "JOURNAL_STREAM",
        "SYSTEMD_EXEC_PID",
        "MEMORY_PRESSURE_WATCH",
        "MEMORY_PRESSURE_WRITE",
        "TRIGGER_UNIT",
        "TRIGGER_TIMER_REALTIME_USEC",
        "TRIGGER_TIMER_MONOTONIC_USEC",
    }
)


def expected_environment(profile: Profile, database_url: str) -> dict[str, str]:
    return {
        "APP_ENV": "DEVELOPMENT",
        "TRADING_MODE": "PAPER",
        "TRADING_ENABLED": "false",
        "LIVE_TRADING_ENABLED": "false",
        "AUTO_RESUBMIT": "FORBIDDEN",
        "GIT_SHA": profile.candidate_sha,
        "WORKER_EXPECTED_GIT_SHA": profile.candidate_sha,
        "WORKER_SCOPE": "DISABLED_SYNTHETIC_FOUNDATION",
        "WORKER_DATABASE_SCOPE": "DISABLED_SYNTHETIC_FOUNDATION",
        "WORKER_RUNTIME_SCOPE": profile.runtime_scope,
        "WORKER_HOST_REFERENCE": profile.host_reference,
        "WORKER_DATABASE_NAME": profile.database_name,
        "WORKER_TRANSPORT": "UNAVAILABLE",
        "KIS_PAPER_TRANSPORT_ENABLED": "false",
        "KIS_EXECUTION_TRANSPORT_ENABLED": "false",
        "KIS_LIVE_TRANSPORT_ENABLED": "false",
        "DATABASE_URL": database_url,
        "HEARTBEAT_INTERVAL": "0.5",
        "HEARTBEAT_STALE_THRESHOLD": "15",
        "LEASE_TTL": "30",
    }


def validate_environment(profile: Profile, values: Mapping[str, str]) -> None:
    expected = expected_environment(profile, values.get("DATABASE_URL", ""))
    unexpected = set(values) - set(expected) - SYSTEM_ENV
    if unexpected:
        raise ManagedError(Code.CONFIG_ENV_KEYS, unexpected_keys=unexpected)
    require(
        all(values.get(k) == v for k, v in expected.items() if k != "DATABASE_URL"),
        Code.CONFIG_ENV_VALUE,
    )
    try:
        url = make_url(values["DATABASE_URL"])
        require(
            url.drivername == "postgresql+psycopg"
            and url.host == "127.0.0.1"
            and url.port == 5432
            and url.database == profile.database_name
            and url.username == "richman"
            and url.password == "ci_disposable_only"
            and not url.query,
            Code.CONFIG_DATABASE_URL,
        )
    except ManagedError:
        raise
    except (ArgumentError, ValueError, KeyError, TypeError):
        raise ManagedError(Code.CONFIG_DATABASE_URL) from None
    require(
        bool(re.fullmatch(r"[0-9a-f]{32}", values.get("INVOCATION_ID", ""))),
        Code.CONFIG_INVOCATION_ID,
    )


def validate_identity(profile: Profile) -> None:
    require(Path(sys.prefix).parent == Path(profile.release), Code.IDENTITY)
    identity = embedded()
    require(identity is not None, Code.IDENTITY)
    assert identity is not None
    accepted = receipt(identity)
    require(accepted is not None, Code.IDENTITY)
    assert accepted is not None
    require(
        identity["source_git_sha"] == accepted["source_git_sha"] == profile.candidate_sha
        and accepted["bundle_digest"] == profile.bundle_sha256
        and accepted["manifest_digest"] == profile.manifest_sha256
        and accepted["wheel_digest"] == profile.wheel_sha256
        and digest(
            read_checked(
                Path(profile.release) / "installation-receipt.json",
                uid=0,
                mode=0o444,
            )
        )
        == profile.receipt_sha256,
        Code.IDENTITY,
    )


def invoke(profile: Profile, worker: Callable[[], int], observer: Callable[[], int]) -> int:
    """A conflict returns before guard publication, DB access or metric publication."""

    def guarded(call: Callable[[], int]) -> int:
        try:
            guard = CallGuard(profile, os.environ["INVOCATION_ID"])
        except ManagedError:
            raise
        except (Exception, SystemExit):
            raise ManagedError(Code.GUARD_MISSING) from None
        with guard:
            # Fixed marker only: journal metadata supplies the unit/invocation/PID.
            print("MANAGED_GUARD=ARMED", flush=True)
            result = call()
            guard.finish(result)
            return result

    if profile.role == "worker":
        return guarded(worker)
    try:
        with SecureDirectory(Path(profile.state), 0o700) as directory:
            with directory.lock("invocation.lock"):
                return guarded(observer)
    except LocalFileError as exc:
        if exc.code == FileCode.LOCK_CONFLICT:
            raise ManagedError(Code.CONFLICT) from None
        raise ManagedError(Code.PATH) from None


def dispatch(profile: Profile) -> int:
    def worker() -> int:
        from services.worker.cli import main

        return main(["run"])

    def observer() -> int:
        # Deterministic CI checkpoint, inside the invocation lock and armed guards.
        # Only a protected root-owned profile can request it; no DB/metric work yet.
        if profile.test_gate == "BEFORE_OBSERVE":
            gate = Path(profile.control) / (
                profile.unit_name + "-" + os.environ["INVOCATION_ID"] + ".continue"
            )
            deadline = time.monotonic() + 25
            while not gate.exists():
                require(time.monotonic() < deadline, Code.TIMEOUT)
                time.sleep(0.01)
            require(
                read_checked(gate, uid=0, mode=0o440, maximum=64).decode()
                == os.environ["INVOCATION_ID"],
                Code.OWNERSHIP,
            )
        from services.observability.cli import main

        assert profile.metrics is not None
        return main(
            [
                "once",
                "--metrics-directory",
                profile.metrics,
                "--state-directory",
                profile.state,
            ]
        )

    return invoke(profile, worker, observer)


def main(argv: Sequence[str] | None = None) -> int:
    from core.release.contract import ReleaseError

    class SafeParser(argparse.ArgumentParser):
        def error(self, message: str) -> Never:
            raise ManagedError(Code.CONFIG_ARGUMENT)

    parser = SafeParser(add_help=False, allow_abbrev=False, exit_on_error=False)
    parser.add_argument("command", choices=("worker", "observe-once"))
    parser.add_argument("--profile", type=Path, required=True)
    try:
        try:
            args = parser.parse_args(argv)
        except argparse.ArgumentError:
            raise ManagedError(Code.CONFIG_ARGUMENT) from None
        profile = load_profile(args.profile)
        require(
            (args.command == "worker") == (profile.role == "worker"),
            Code.CONFIG_PROFILE_ROLE,
        )
        validate_environment(profile, os.environ)
        validate_identity(profile)
        return dispatch(profile)
    except ManagedError as exc:
        code = exc.code
        unexpected_keys = exc.unexpected_keys
    except ReleaseError:
        code = Code.IDENTITY
        unexpected_keys = ()
    except (Exception, SystemExit):
        code = Code.COMMAND
        unexpected_keys = ()
    status = 4 if code == Code.CONFLICT else 2
    output: dict[str, object] = {"schema_version": 1, "result": code.value, "exit_code": status}
    if code == Code.CONFIG_ENV_KEYS:
        output["unexpected_keys"] = list(unexpected_keys)
    print(json.dumps(output, sort_keys=True))
    return status


if __name__ == "__main__":
    raise SystemExit(main())
