"""Render and statically verify the template only. Never install/start services."""

import configparser
import re
import shutil
import subprocess
from pathlib import Path

from core.release.contract import require


class UnitParser(configparser.ConfigParser):
    def optionxform(self, optionstr: str) -> str:
        return optionstr


def render(template: str, release: Path, state: Path, environment_file: Path) -> str:
    paths = (release, state, environment_file)
    require(
        all(
            p.is_absolute()
            and p == p.resolve()
            and re.fullmatch(r"/[A-Za-z0-9_./-]+", str(p)) is not None
            for p in paths
        ),
        "UNSAFE_SYSTEMD_PATH",
    )
    require(
        not state.is_relative_to(release)
        and not environment_file.is_relative_to(release)
        and state != release,
        "UNSAFE_SYSTEMD_PLACEMENT",
    )
    value = (
        template.replace("@RELEASE@", str(release))
        .replace("@STATE@", str(state))
        .replace("@ENVIRONMENT_FILE@", str(environment_file))
    )
    verify_policy(value, release, state, environment_file)
    return value


def verify_policy(unit: str, release: Path, state: Path, environment_file: Path) -> None:
    parser = UnitParser(interpolation=None, strict=True)
    parser.read_string(unit)
    require(set(parser.sections()) == {"Unit", "Service", "Install"}, "SYSTEMD_SECTION_MISMATCH")
    service = dict(parser["Service"])
    expected = {
        "Type": "simple",
        "User": "richman-worker",
        "Group": "richman-worker",
        "ExecStart": f"{release}/venv/bin/richman-worker run",
        "WorkingDirectory": str(state),
        "EnvironmentFile": str(environment_file),
        "Restart": "on-failure",
        "RestartSec": "5s",
        "RestartPreventExitStatus": "2 3",
        "KillSignal": "SIGTERM",
        "KillMode": "control-group",
        "TimeoutStopSec": "60s",
        "ProtectSystem": "strict",
        "ProtectHome": "true",
        "ReadOnlyPaths": str(release),
        "ReadWritePaths": str(state),
        "NoNewPrivileges": "true",
        "UMask": "0077",
        "StandardOutput": "journal",
        "StandardError": "journal",
        "RestrictAddressFamilies": "AF_UNIX AF_INET AF_INET6",
        "IPAddressDeny": "any",
        "IPAddressAllow": "localhost",
        "SocketBindDeny": "any",
    }
    require(service == expected, "SYSTEMD_SERVICE_POLICY_MISMATCH")
    require(
        dict(parser["Unit"])
        == {
            "Description": "Richman disabled synthetic foundation Worker candidate",
            "StartLimitIntervalSec": "300s",
            "StartLimitBurst": "3",
        },
        "SYSTEMD_RESTART_LIMIT_MISMATCH",
    )
    require(
        dict(parser["Install"]) == {"WantedBy": "multi-user.target"},
        "SYSTEMD_INSTALL_POLICY_MISMATCH",
    )


def analyze(unit_path: Path) -> str:
    executable = shutil.which("systemd-analyze")
    if executable is None:
        return "UNAVAILABLE"
    result = subprocess.run(
        [executable, "verify", str(unit_path)],
        capture_output=True,
        text=True,
        timeout=20,
        check=False,
    )
    require(result.returncode == 0, "SYSTEMD_ANALYZE_FAILED")
    return "PASS"
