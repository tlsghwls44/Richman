"""Managed unit variants without weakening the frozen release unit policy."""

from __future__ import annotations

import configparser
import sys
from importlib.resources import files
from pathlib import Path
from typing import Literal

from core.managed_runtime.contracts import (
    Code,
    PolicyPredicate,
    PolicyRole,
    PolicyStage,
    Profile,
    require,
    require_policy,
)
from core.release.systemd import render as render_legacy
from core.release.systemd import verify_policy as verify_legacy


def profile_path(profile: Profile) -> Path:
    return Path(profile.control) / (profile.unit_name + ".json")


def exec_argv(profile: Profile) -> list[str]:
    return [
        profile.release + "/venv/bin/python",
        "-I",
        "-B",
        "-m",
        "core.managed_runtime.cli",
        "worker" if profile.role == "worker" else "observe-once",
        "--profile",
        str(profile_path(profile)).replace("\\", "/"),
    ]


SECCOMP_DIRECTIVES = (
    "SystemCallArchitectures=native\n"
    "SystemCallFilter=~bind listen io_uring_setup io_uring_enter io_uring_register\n"
    "SystemCallErrorNumber=EPERM\n"
)


def probe_argv(profile: Profile) -> str:
    return (
        f"{profile.release}/venv/bin/python -I -B -m core.managed_runtime.probe "
        f"--profile {profile_path(profile)}"
    )


def managed_sandbox(value: str, profile: Profile) -> str:
    require_policy(
        value.count("SocketBindDeny=any\n") == 1,
        PolicyRole(profile.role.upper()),
        PolicyStage.RENDER,
        PolicyPredicate.SOCKET_BIND_ANCHOR,
    )
    return value.replace(
        "SocketBindDeny=any\n",
        "SocketBindDeny=any\n" + SECCOMP_DIRECTIVES + "ExecStartPre=" + probe_argv(profile) + "\n",
    )


def render(profile: Profile, *, timer: bool = False, worker_template: str = "") -> str:
    # Revalidate callers that used unchecked model_copy/model_construct.
    profile = Profile.model_validate(profile.model_dump())
    if timer:
        require_policy(
            profile.role == "observer",
            PolicyRole.TIMER,
            PolicyStage.RENDER,
            PolicyPredicate.TIMER_ROLE,
        )
        value = (
            files("core.managed_runtime")
            .joinpath("templates/richman-observe.timer.in")
            .read_text(encoding="utf-8")
        )
        return value.replace("@INTERVAL@", str(profile.interval_seconds)).replace(
            "@OBSERVER@", profile.unit_name
        )
    if profile.role == "worker":
        if sys.platform == "linux":
            value = render_legacy(
                worker_template,
                Path(profile.release),
                Path(profile.state),
                Path(profile.environment_file),
            )
        else:
            # Static policy tests on Windows: preserve the frozen exact dictionary
            # check. Actual filesystem/unit installation is Linux-only and checks resolve().
            local = (
                worker_template.replace("@RELEASE@", str(Path(profile.release)))
                .replace("@STATE@", str(Path(profile.state)))
                .replace("@ENVIRONMENT_FILE@", str(Path(profile.environment_file)))
            )
            verify_legacy(
                local, Path(profile.release), Path(profile.state), Path(profile.environment_file)
            )
            value = (
                worker_template.replace("@RELEASE@", profile.release)
                .replace("@STATE@", profile.state)
                .replace("@ENVIRONMENT_FILE@", profile.environment_file)
            )
        value = value.replace(
            f"ExecStart={profile.release}/venv/bin/richman-worker run",
            "ExecStart=" + " ".join(exec_argv(profile)),
        ).replace(
            f"WorkingDirectory={profile.state}", f"WorkingDirectory={profile.working_directory}"
        )
        value = value.replace(
            f"EnvironmentFile={profile.environment_file}\n",
            f"EnvironmentFile={profile.environment_file}\nUnsetEnvironment=SGX_AESM_ADDR\n",
        )
        return managed_sandbox(value, profile)
    value = (
        files("core.managed_runtime")
        .joinpath("templates/richman-observe.service.in")
        .read_text(encoding="utf-8")
    )
    replacements = {
        "@EXEC_START@": " ".join(exec_argv(profile)),
        "@CWD@": profile.working_directory,
        "@ENVIRONMENT_FILE@": profile.environment_file,
        "@RELEASE@": profile.release,
        "@STATE@": profile.state,
        "@METRICS@": profile.metrics,
    }
    for old, new in replacements.items():
        require_policy(
            new is not None,
            PolicyRole.OBSERVER,
            PolicyStage.RENDER,
            PolicyPredicate.TEMPLATE_BINDING,
        )
        assert new is not None
        value = value.replace(old, new)
    return managed_sandbox(value, profile)


def verify_policy(
    text: str, profile: Profile, *, timer: bool = False, worker_template: str = ""
) -> None:
    require(len(text.encode()) <= 16384, Code.LIMIT)
    role = PolicyRole.TIMER if timer else PolicyRole(profile.role.upper())
    require_policy(
        text == render(profile, timer=timer, worker_template=worker_template),
        role,
        PolicyStage.STATIC,
        PolicyPredicate.RENDER_MATCH,
    )
    if not timer:
        service = directives(text, "Service")
        require_policy(
            service.get("SystemCallArchitectures") == "native"
            and service.get("SystemCallFilter")
            == "~bind listen io_uring_setup io_uring_enter io_uring_register"
            and service.get("SystemCallErrorNumber") == "EPERM"
            and service.get("ExecStartPre") == probe_argv(profile)
            and service.get("SocketBindDeny") == "any"
            and service.get("NoNewPrivileges") == "true",
            role,
            PolicyStage.STATIC,
            PolicyPredicate.SANDBOX_DIRECTIVES,
        )
        require_policy(
            text.count("UnsetEnvironment=SGX_AESM_ADDR\n") == 1
            and service.get("UnsetEnvironment") == "SGX_AESM_ADDR",
            role,
            PolicyStage.STATIC,
            PolicyPredicate.ENV_SANITIZATION,
        )


def directives(text: str, section: Literal["Service", "Timer"]) -> dict[str, str]:
    class UnitParser(configparser.ConfigParser):
        def optionxform(self, optionstr: str) -> str:
            return optionstr

    parser = UnitParser(interpolation=None, strict=True)
    parser.read_string(text)
    return dict(parser[section])


def verify_schedule(starts: list[int], finishes: list[int], interval: int) -> None:
    require(type(interval) is int and 1 <= interval <= 60, Code.CONFIG)
    require(len(starts) == len(finishes) and len(starts) >= 2, Code.TIMING)
    require(all(type(t) is int and t >= 0 for t in starts + finishes), Code.CLOCK)
    for index, (start, finish) in enumerate(zip(starts, finishes, strict=True)):
        require(finish >= start, Code.CLOCK)
        if index:
            # Application completion precedes systemd inactive by a small scheduling delay.
            gap = start - finishes[index - 1]
            require(interval * 1_000_000 <= gap <= (interval + 5) * 1_000_000, Code.TIMING)
