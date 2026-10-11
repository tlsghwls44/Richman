"""Protected inputs and current-process capabilities for disposable system units."""

from __future__ import annotations

import json
import os
import re
import shutil
import stat
import sys
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal
from uuid import uuid4

from core.managed_runtime.contracts import (
    Code,
    GuardAttribution,
    GuardPredicate,
    GuardRecord,
    GuardRole,
    GuardStage,
    GuardUnitLabel,
    IntegrityAttribution,
    ManagedError,
    PolicyPredicate,
    PolicyRole,
    PolicyStage,
    ProbeRecord,
    Profile,
    RejectionObservation,
    Role,
    SandboxObservation,
    UnitPolicy,
    bounded_bpf_attach_types,
    bounded_env_keys,
    canonical,
    decode,
    digest,
    require,
    require_policy,
    safe_path,
    unique_object,
)
from core.managed_runtime.guards import COVERAGE_SHA256
from core.managed_runtime.systemd import directives, profile_path, render, verify_policy
from core.recovery_drill.contracts import DrillError
from core.recovery_drill.ownership import bounded_command


def checked_fd(path: Path, *, uid: int, mode: int, directory: bool = False) -> int:
    """Pin every component; permit only root/the resource owner, never writable groups."""
    require(sys.platform == "linux", Code.SYSTEMD)
    safe_path(str(path))
    fd = os.open("/", os.O_RDONLY | os.O_DIRECTORY)
    try:
        for index, part in enumerate(path.parts[1:]):
            final = index == len(path.parts) - 2
            flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
            if not final or directory:
                flags |= os.O_DIRECTORY
            child = os.open(part, flags, dir_fd=fd)
            os.close(fd)
            fd = child
            info = os.fstat(fd)
            require(info.st_uid in {0, uid} and not info.st_mode & 0o022, Code.PATH)
            if final:
                require(info.st_uid == uid and stat.S_IMODE(info.st_mode) == mode, Code.PATH)
                require(
                    stat.S_ISDIR(info.st_mode)
                    if directory
                    else stat.S_ISREG(info.st_mode) and info.st_nlink == 1,
                    Code.PATH,
                )
        return fd
    except BaseException:
        os.close(fd)
        raise


def read_checked(path: Path, *, uid: int, mode: int, maximum: int = 16384) -> bytes:
    try:
        with os.fdopen(checked_fd(path, uid=uid, mode=mode), "rb") as stream:
            require(os.fstat(stream.fileno()).st_size <= maximum, Code.LIMIT)
            data = stream.read(maximum + 1)
            require(len(data) <= maximum, Code.LIMIT)
            return data
    except OSError:
        raise ManagedError(Code.PATH) from None


def check_directory(path: Path, *, uid: int, mode: int) -> None:
    try:
        os.close(checked_fd(path, uid=uid, mode=mode, directory=True))
    except OSError:
        raise ManagedError(Code.PATH) from None


def load_profile(path: Path) -> Profile:
    profile = decode(read_checked(path, uid=0, mode=0o440), Profile, maximum=16384)
    require(path == Path(profile.control) / (profile.unit_name + ".json"), Code.PATH)
    require(os.getuid() == profile.uid and os.getgid() == profile.gid, Code.OWNERSHIP)
    import pwd

    require(pwd.getpwuid(profile.uid).pw_name == "richman-worker", Code.OWNERSHIP)
    check_directory(Path(profile.control), uid=0, mode=0o750)
    check_directory(Path(profile.working_directory), uid=0, mode=0o550)
    require(Path.cwd() == Path(profile.working_directory), Code.PATH)
    require(not any(Path(profile.working_directory).iterdir()), Code.PATH)
    # systemd, not the unprivileged process, reads the mandatory environment file.
    info = Path(profile.environment_file).lstat()
    require(
        stat.S_ISREG(info.st_mode)
        and info.st_uid == 0
        and stat.S_IMODE(info.st_mode) == 0o600
        and info.st_nlink == 1
        and info.st_size <= 8192,
        Code.PATH,
    )
    check_directory(Path(profile.state), uid=profile.uid, mode=0o700)
    if profile.metrics is not None:
        check_directory(Path(profile.metrics), uid=profile.uid, mode=0o750)
    check_directory(Path(profile.release), uid=0, mode=0o550)
    return profile


def command(
    argv: list[str],
    *,
    timeout: float = 60,
    maximum: int = 65536,
    env: dict[str, str] | None = None,
    cwd: Path | None = None,
    failure_observer: Callable[[Literal["SPAWN", "EXIT"], int | None, bytes], None] | None = None,
) -> bytes:
    try:
        if failure_observer is None:
            return bounded_command(argv, timeout=timeout, maximum=maximum, env=env, cwd=cwd)
        return bounded_command(
            argv,
            timeout=timeout,
            maximum=maximum,
            env=env,
            cwd=cwd,
            failure_observer=failure_observer,
        )
    except DrillError as exc:
        mapping = {"COMMAND_TIMEOUT": Code.TIMEOUT, "BOUND_EXCEEDED": Code.LIMIT}
        raise ManagedError(mapping.get(exc.code.value, Code.COMMAND)) from None


def preflight(*, root_required: bool = True) -> str:
    require(sys.platform == "linux", Code.SYSTEMD)
    require(os.environ.get("GITHUB_ACTIONS") == "true", Code.SYSTEMD)
    require(Path("/proc/1/comm").read_text().strip() == "systemd", Code.SYSTEMD)
    require(Path("/run/systemd/system").is_dir(), Code.SYSTEMD)
    require(Path("/sys/fs/cgroup/cgroup.controllers").is_file(), Code.SYSTEMD)
    require(stat.S_ISSOCK(Path("/run/dbus/system_bus_socket").stat().st_mode), Code.SYSTEMD)
    require(
        all(
            shutil.which(x)
            for x in ("systemctl", "systemd-analyze", "sudo", "setpriv", "journalctl")
        ),
        Code.SYSTEMD,
    )
    command(["sudo", "-n", "true"], timeout=5)
    require(not root_required or os.geteuid() == 0, Code.SYSTEMD)
    version = (
        command(["systemctl", "show", "--property=Version", "--value"], timeout=5).decode().strip()
    )
    require(bool(re.fullmatch(r"[0-9]{3}[A-Za-z0-9_.+-]{0,29}", version)), Code.SYSTEMD)
    require(int(version[:3]) >= 255, Code.SYSTEMD)
    bpftool_path()
    return version


def bpftool_path() -> str:
    # Ubuntu's /usr/sbin wrapper requires a package matching the running kernel.
    # linux-tools-generic supplies the userspace binary needed for BPF inspection.
    candidates = sorted(Path("/usr/lib/linux-tools").glob("*/bpftool"))
    require(1 <= len(candidates) <= 32, Code.SYSTEMD)
    path = candidates[-1].resolve()
    require(path.is_relative_to("/usr/lib") and path.is_file(), Code.SYSTEMD)
    for item in (path, *path.parents):
        info = item.stat()
        require(info.st_uid == 0 and not info.st_mode & 0o022, Code.SYSTEMD)
    require(os.access(path, os.X_OK), Code.SYSTEMD)
    return str(path)


@dataclass(frozen=True, repr=False)
class Account:
    pid: int
    uid: int
    gid: int


@dataclass(frozen=True, repr=False)
class OwnedPath:
    pid: int
    path: Path
    device: int
    inode: int


@dataclass(frozen=True, repr=False)
class PrestartRejectionProof:
    """Bounded witnessed rejections retained across later reload/stop."""

    invocation_id: str
    profile_sha256: str
    fragment_sha256: str
    probe_pid: int
    reload_serial: int
    attempts: tuple[tuple[str, int], ...]
    n_restarts: int
    result: str


@dataclass(frozen=True, repr=False)
class InvocationConflictProof:
    invocation_id: str
    profile_sha256: str
    fragment_sha256: str
    main_pid: int
    main_start: str
    probe_pid: int
    reload_serial: int


@dataclass(repr=False)
class OwnedUnit:
    pid: int
    name: str
    role: Role
    profile: Profile
    fragment: OwnedPath
    sha256: str
    content: str
    invocations: dict[str, tuple[int, int]] = field(default_factory=dict)
    killed: dict[str, int] = field(default_factory=dict)
    cgroup_identity: tuple[int, int] | None = None
    verified: bool = False
    empty_verified: bool = False
    prestart_rejection: PrestartRejectionProof | None = None
    invocation_conflict: InvocationConflictProof | None = None


IDENTITY_PROPERTIES = (
    "Id",
    "Names",
    "LoadState",
    "FragmentPath",
    "DropInPaths",
    "ActiveState",
    "SubState",
)

SERVICE_PROPERTIES = (
    # Read dynamic state with Result, command status and invocation/counter fields.
    # The earlier ownership query can belong to the previous restart attempt.
    "ActiveState",
    "SubState",
    "MainPID",
    "ExecMainPID",
    "ExecMainStartTimestampMonotonic",
    "InvocationID",
    "NRestarts",
    "ControlGroup",
    "Result",
    "ExecMainCode",
    "ExecMainStatus",
    "User",
    "Group",
    "Type",
    "WorkingDirectory",
    "Restart",
    "KillMode",
    "KillSignal",
    "ProtectSystem",
    "ProtectHome",
    "NoNewPrivileges",
    "UMask",
    "ReadOnlyPaths",
    "ReadWritePaths",
    "EnvironmentFiles",
    "ExecStart",
    "ExecStartPre",
    "SuccessExitStatus",
    "TimeoutStopUSec",
    "RestrictAddressFamilies",
    "IPAddressDeny",
    "IPAddressAllow",
    "SocketBindDeny",
    "InactiveEnterTimestampMonotonic",
    "ActiveEnterTimestampMonotonic",
)

WORKER_PROPERTIES = (
    *SERVICE_PROPERTIES,
    "RestartPreventExitStatus",
    "RestartUSec",
    "StartLimitIntervalUSec",
    "StartLimitBurst",
)
OBSERVER_PROPERTIES = (*SERVICE_PROPERTIES, "RemainAfterExit", "TimeoutStartUSec")
TIMER_PROPERTIES = (
    "Triggers",
    "Persistent",
    "RandomizedDelayUSec",
    "AccuracyUSec",
)
# systemd 255.4 prints one TimersMonotonic= line per timer entry. The pinned
# template has two entries; this unused array must not enter the scalar query.
# Scheduling remains checked by the pinned render and actual completion intervals.
POLICY_PROPERTIES: dict[Role, tuple[str, ...]] = {
    "worker": WORKER_PROPERTIES,
    "observer": OBSERVER_PROPERTIES,
    "timer": TIMER_PROPERTIES,
}


def exec_command_status(value: str, argv: str) -> tuple[int, str, str]:
    """Read only the owned command identity and last execution status from systemctl show."""
    require(len(value) <= 4096, Code.POLICY)
    match = re.fullmatch(
        r"\{ path=([^;{}]+) ; argv\[\]=([^;{}]+) ; ignore_errors=(yes|no) "
        r"; start_time=\[[^\]\r\n]{1,128}\] ; stop_time=\[[^\]\r\n]{1,128}\] "
        r"; pid=([0-9]{1,10}) ; code=([a-z0-9()-]{1,32}) "
        r"; status=([0-9]{1,3}(?:/[A-Za-z0-9_-]{1,32})?) \}",
        value,
    )
    require(
        match is not None
        and match[1] == argv.split(" ", 1)[0]
        and match[2] == argv
        and match[3] == "no",
        Code.POLICY,
    )
    assert match is not None
    return int(match[4]), match[5], match[6]


@dataclass(frozen=True)
class FailureDetail:
    code: Code
    unexpected_keys: tuple[str, ...] = ()


class SystemdHarness:
    """Only this process may operate objects it exclusively created in this run."""

    def __init__(self, run_id: str, ci_run: str) -> None:
        require(bool(re.fullmatch(r"[0-9]{1,20}", ci_run)), Code.CONFIG)
        self.pid = os.getpid()
        self.run_id = run_id
        self.prefix = "richman-p12c-" + ci_run + "-" + uuid4().hex
        self.root = Path("/var/lib") / self.prefix
        self.root_cap: OwnedPath | None = None
        self.account: Account | None = None
        self.units: dict[str, OwnedUnit] = {}
        self.systemd_version = ""
        self.boot_id_sha256 = ""
        self.paths: dict[Path, OwnedPath] = {}
        self.reload_serial = 0

    def owner(self) -> None:
        require(self.pid == os.getpid() and os.geteuid() == 0, Code.OWNERSHIP)

    def open(self) -> None:
        self.systemd_version = preflight()
        self.owner()
        self.boot_id_sha256 = digest(Path("/proc/sys/kernel/random/boot_id").read_bytes())
        import grp
        import pwd

        for lookup in (pwd.getpwnam, grp.getgrnam):
            try:
                lookup("richman-worker")
            except KeyError:
                continue
            raise ManagedError(Code.OWNERSHIP)
        command(
            [
                "useradd",
                "--system",
                "--no-create-home",
                "--home-dir",
                "/nonexistent",
                "--shell",
                "/usr/sbin/nologin",
                "--user-group",
                "richman-worker",
            ]
        )
        user = pwd.getpwnam("richman-worker")
        self.account = Account(self.pid, user.pw_uid, user.pw_gid)
        self.root_cap = self.mkdir(self.root, 0o750)
        for name, mode in (
            ("control", 0o750),
            ("control/cwd", 0o550),
            ("releases", 0o750),
            ("state", 0o750),
            ("metrics", 0o750),
            ("fixtures", 0o700),
        ):
            self.mkdir(self.root / name, mode)

    def validate_account(self) -> Account:
        self.owner()
        require(self.account is not None and self.account.pid == self.pid, Code.OWNERSHIP)
        assert self.account is not None
        import grp
        import pwd

        user, group = pwd.getpwnam("richman-worker"), grp.getgrnam("richman-worker")
        require(
            user.pw_uid == self.account.uid
            and user.pw_gid == group.gr_gid == self.account.gid
            and user.pw_dir == "/nonexistent"
            and user.pw_shell == "/usr/sbin/nologin"
            and not group.gr_mem,
            Code.OWNERSHIP,
        )
        return self.account

    def remember(self, path: Path) -> OwnedPath:
        self.owner()
        require(path not in self.paths and not path.is_symlink(), Code.OWNERSHIP)
        info = path.lstat()
        cap = OwnedPath(self.pid, path, info.st_dev, info.st_ino)
        self.paths[path] = cap
        return cap

    def validate_path(self, cap: OwnedPath) -> None:
        self.owner()
        require(self.paths.get(cap.path) is cap and cap.pid == self.pid, Code.OWNERSHIP)
        info = cap.path.lstat()
        require(
            not cap.path.is_symlink() and (info.st_dev, info.st_ino) == (cap.device, cap.inode),
            Code.OWNERSHIP,
        )
        require(cap.path == cap.path.resolve(), Code.OWNERSHIP)

    def mkdir(self, path: Path, mode: int, *, service_owned: bool = False) -> OwnedPath:
        account = self.validate_account()
        require(path == self.root or path.is_relative_to(self.root), Code.PATH)
        require(path.parent == path.parent.resolve() and not path.exists(), Code.PATH)
        path.mkdir(mode=mode)
        cap = self.remember(path)
        os.chown(path, account.uid if service_owned else 0, account.gid)
        path.chmod(mode)
        return cap

    def create_file(self, path: Path, data: bytes, mode: int) -> OwnedPath:
        account = self.validate_account()
        require(path.parent == path.parent.resolve(), Code.PATH)
        require(
            path.is_relative_to(self.root / "control")
            or (
                path.parent == Path("/run/systemd/system")
                and path.name.startswith(self.prefix + "-")
                and path.suffix in {".service", ".timer"}
            ),
            Code.PATH,
        )
        with path.open("xb") as stream:
            cap = self.remember(path)
            os.fchown(stream.fileno(), 0, account.gid)
            os.fchmod(stream.fileno(), mode)
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        return cap

    def protect_release(self, release: Path) -> None:
        account = self.validate_account()
        require(release.parent == self.root / "releases", Code.PATH)
        self.remember(release)
        count = 0
        for parent, directories, names in os.walk(release, followlinks=False):
            for name in [*directories, *names]:
                count += 1
                require(count <= 50000, Code.LIMIT)
                path = Path(parent) / name
                if path.is_symlink():
                    relative = path.relative_to(release).as_posix()
                    require(
                        relative
                        in {
                            "venv/bin/python",
                            "venv/bin/python3",
                            "venv/bin/python3.12",
                            "venv/lib64",
                        },
                        Code.PATH,
                    )
                    continue
                info = path.stat()
                require(stat.S_ISREG(info.st_mode) or stat.S_ISDIR(info.st_mode), Code.PATH)
                os.chown(path, 0, account.gid)
                path.chmod(0o550 if path.is_dir() else 0o555 if info.st_mode & 0o111 else 0o444)
        os.chown(release, 0, account.gid)
        release.chmod(0o550)

    def provision_profile(self, profile: Profile, database_url: str) -> None:
        from core.managed_runtime.cli import expected_environment, validate_environment

        account = self.validate_account()
        require(profile.uid == account.uid and profile.gid == account.gid, Code.OWNERSHIP)
        require(profile.run_id == self.run_id and profile.root == str(self.root), Code.OWNERSHIP)
        locations = [(Path(profile.state), 0o700)]
        if profile.metrics is not None:
            locations.append((Path(profile.metrics), 0o750))
        for location, mode in locations:
            if location not in self.paths:
                self.mkdir(location, mode, service_owned=True)
            else:
                self.validate_path(self.paths[location])
        env = expected_environment(profile, database_url)
        require(
            all(
                re.fullmatch(r"[A-Za-z0-9_:/+.-]+", value)
                for key, value in env.items()
                if key != "DATABASE_URL"
            ),
            Code.CONFIG,
        )
        # The URL needs '@' for credentials, but no other EnvironmentFile syntax.
        require(bool(re.fullmatch(r"[A-Za-z0-9_:/+.@-]+", env["DATABASE_URL"])), Code.CONFIG)
        validate_environment(profile, {**env, "INVOCATION_ID": "0" * 32})
        self.create_file(
            Path(profile.environment_file),
            "".join(f"{k}={v}\n" for k, v in sorted(env.items())).encode(),
            0o600,
        )
        self.create_file(profile_path(profile), canonical(profile), 0o440)

    def add(
        self, profile: Profile, database_url: str, worker_template: str, *, timer: bool = False
    ) -> OwnedUnit:
        self.validate_account()
        require(profile.run_id == self.run_id and profile.root == str(self.root), Code.OWNERSHIP)
        name = profile.unit_name.removesuffix(".service") + ".timer" if timer else profile.unit_name
        require(name.startswith(self.prefix + "-") and name not in self.units, Code.OWNERSHIP)
        require(len(self.units) < 32, Code.LIMIT)
        # Never shadow a vendor unit, alias, drop-in, or pre-existing runtime fragment.
        absent = self.show_name(name, role="timer" if timer else profile.role)
        require(
            absent.get("LoadState") == "not-found" and not absent.get("FragmentPath"),
            Code.OWNERSHIP,
        )
        content = render(profile, timer=timer, worker_template=worker_template)
        verify_policy(content, profile, timer=timer, worker_template=worker_template)
        if not timer:
            self.provision_profile(profile, database_url)
        fragment = self.create_file(Path("/run/systemd/system") / name, content.encode(), 0o644)
        unit = OwnedUnit(
            self.pid,
            name,
            "timer" if timer else profile.role,
            profile,
            fragment,
            digest(content.encode()),
            content,
        )
        self.units[name] = unit
        command(["systemd-analyze", "verify", str(fragment.path)], timeout=20)
        self.reload()
        self.validate(unit)
        return unit

    def reload(self) -> None:
        self.owner()
        command(["systemctl", "daemon-reload"], timeout=20)
        self.reload_serial += 1

    def show_name(
        self, name: str, *, role: Role | None = None, policy: bool = False
    ) -> dict[str, str]:
        require(
            bool(re.fullmatch(r"richman-p12c-[a-z0-9-]+\.(service|timer)", name)), Code.OWNERSHIP
        )
        require(not policy or role is not None, Code.OWNERSHIP)
        properties = POLICY_PROPERTIES[role] if policy and role is not None else IDENTITY_PROPERTIES
        raw = command(["systemctl", "show", name, "--property=" + ",".join(properties)])
        values: dict[str, str] = {}
        for line in raw.decode().splitlines():
            key, separator, value = line.partition("=")
            for valid, predicate in (
                (bool(separator), PolicyPredicate.SHOW_MISSING_SEPARATOR),
                (key in properties, PolicyPredicate.SHOW_UNKNOWN_PROPERTY),
                (key not in values, PolicyPredicate.SHOW_DUPLICATE_PROPERTY),
            ):
                if role is None:
                    require(valid, Code.POLICY)
                else:
                    require_policy(valid, PolicyRole(role.upper()), PolicyStage.SHOW, predicate)
            values[key] = value
        return values

    def validate_identity(self, unit: OwnedUnit) -> dict[str, str]:
        """Pin the registered unit and loaded fragment without accepting its policy."""
        self.validate_account()
        require(self.units.get(unit.name) is unit and unit.pid == self.pid, Code.OWNERSHIP)
        expected_name = (
            unit.profile.unit_name.removesuffix(".service") + ".timer"
            if unit.role == "timer"
            else unit.profile.unit_name
        )
        require(
            unit.name == expected_name
            and unit.name.startswith(self.prefix + "-")
            and unit.profile.run_id == self.run_id
            and unit.profile.root == str(self.root)
            and (unit.role != "timer" or unit.profile.role == "observer")
            and unit.fragment.path == Path("/run/systemd/system") / unit.name
            and digest(unit.content.encode()) == unit.sha256,
            Code.OWNERSHIP,
        )
        self.validate_path(unit.fragment)
        require(
            digest(read_checked(unit.fragment.path, uid=0, mode=0o644)) == unit.sha256,
            Code.OWNERSHIP,
        )
        values = self.show_name(unit.name, role=unit.role)
        require(
            values.get("LoadState") == "loaded"
            and values.get("Id") == unit.name
            and values.get("Names") == unit.name
            and values.get("FragmentPath") == str(unit.fragment.path)
            and not values.get("DropInPaths"),
            Code.OWNERSHIP,
        )
        return values

    def validate(self, unit: OwnedUnit) -> dict[str, str]:
        unit.verified = False
        values = self.validate_identity(unit)
        if unit.role != "timer":
            # Missing fields must never fall back to the older identity read.
            values = {key: value for key, value in values.items() if key not in SERVICE_PROPERTIES}
        values = {**values, **self.show_name(unit.name, role=unit.role, policy=True)}
        role = PolicyRole(unit.role.upper())
        stage = PolicyStage.EFFECTIVE
        if unit.role == "timer":
            require_policy(
                values.get("Triggers") == unit.profile.unit_name,
                role,
                stage,
                PolicyPredicate.TRIGGERS,
            )
            require_policy(
                values.get("Persistent") == "no",
                role,
                stage,
                PolicyPredicate.PERSISTENT,
            )
            require_policy(
                values.get("RandomizedDelayUSec") == "0",
                role,
                stage,
                PolicyPredicate.RANDOMIZED_DELAY_USEC,
            )
            unit.verified = True
            return values
        expected = directives(unit.content, "Service")
        direct = (
            ("User", PolicyPredicate.USER),
            ("Group", PolicyPredicate.GROUP),
            ("Type", PolicyPredicate.TYPE),
            ("WorkingDirectory", PolicyPredicate.WORKING_DIRECTORY),
            ("Restart", PolicyPredicate.RESTART),
            ("KillMode", PolicyPredicate.KILL_MODE),
            ("ProtectSystem", PolicyPredicate.PROTECT_SYSTEM),
            ("ReadOnlyPaths", PolicyPredicate.READ_ONLY_PATHS),
            ("ReadWritePaths", PolicyPredicate.READ_WRITE_PATHS),
            ("RestrictAddressFamilies", PolicyPredicate.RESTRICT_ADDRESS_FAMILIES),
        )
        for key, predicate in direct:
            actual = values.get(key, "")
            if key in {"ReadOnlyPaths", "ReadWritePaths", "RestrictAddressFamilies"}:
                require_policy(
                    set(actual.split()) == set(expected[key].split()), role, stage, predicate
                )
            else:
                require_policy(actual == expected[key], role, stage, predicate)
        require_policy(
            values.get("ProtectHome") == "yes", role, stage, PolicyPredicate.PROTECT_HOME
        )
        require_policy(
            values.get("NoNewPrivileges") == "yes", role, stage, PolicyPredicate.NO_NEW_PRIVILEGES
        )
        for key, predicate in (
            ("ExecStartPre", PolicyPredicate.EXEC_START_PRE),
            ("ExecStart", PolicyPredicate.EXEC_START),
        ):
            try:
                exec_command_status(values.get(key, ""), expected[key])
            except ManagedError as exc:
                if exc.code != Code.POLICY:
                    raise
                require_policy(False, role, stage, predicate)
        require_policy(values.get("UMask") == "0077", role, stage, PolicyPredicate.UMASK)
        require_policy(values.get("KillSignal") == "15", role, stage, PolicyPredicate.KILL_SIGNAL)
        require_policy(
            f"{unit.profile.environment_file} (ignore_errors=no)" == values.get("EnvironmentFiles"),
            role,
            stage,
            PolicyPredicate.ENVIRONMENT_FILES,
        )
        require_policy(
            values.get("SuccessExitStatus", "") == "",
            role,
            stage,
            PolicyPredicate.SUCCESS_EXIT_STATUS,
        )
        if unit.role == "worker":
            require_policy(
                values.get("RestartPreventExitStatus") == "2 3",
                role,
                stage,
                PolicyPredicate.RESTART_PREVENT_EXIT_STATUS,
            )
            require_policy(
                values.get("RestartUSec") == "5s",
                role,
                stage,
                PolicyPredicate.RESTART_USEC,
            )
            require_policy(
                values.get("TimeoutStopUSec") == "1min",
                role,
                stage,
                PolicyPredicate.TIMEOUT_STOP_USEC,
            )
        else:
            require_policy(
                values.get("RemainAfterExit") == "no",
                role,
                stage,
                PolicyPredicate.REMAIN_AFTER_EXIT,
            )
            require_policy(
                values.get("TimeoutStartUSec") == "30s",
                role,
                stage,
                PolicyPredicate.TIMEOUT_START_USEC,
            )
            require_policy(
                values.get("TimeoutStopUSec") == "5s",
                role,
                stage,
                PolicyPredicate.TIMEOUT_STOP_USEC,
            )
        unit.verified = True
        return values

    def control(self, action: Literal["start", "stop", "restart"], unit: OwnedUnit) -> None:
        self.validate(unit)
        if action in {"start", "restart"}:
            unit.prestart_rejection = None
            unit.invocation_conflict = None
        argv = ["systemctl"] + (["--no-block"] if action != "stop" else [])
        command([*argv, action, unit.name], timeout=70 if action == "stop" else 10)

    def rejected_before_main(self, unit: OwnedUnit, *, closeout: bool = False) -> None:
        proof = unit.prestart_rejection if closeout else None
        if not closeout:
            unit.prestart_rejection = None
        values = self.validate(unit)
        expected = directives(unit.content, "Service")

        def check(condition: bool, predicate: GuardPredicate) -> None:
            if condition:
                return
            observation = RejectionObservation.from_values(values)
            if closeout:
                self.require_guard(
                    unit,
                    False,
                    GuardStage.EXPECTED_REJECTION,
                    predicate,
                    rejection_observation=observation,
                )
            else:
                raise ManagedError(
                    Code.INTEGRITY,
                    integrity_attribution=IntegrityAttribution(
                        unit_label=self.guard_label(unit),
                        role=GuardRole(unit.role.upper()),
                        predicate=predicate,
                        rejection_observation=observation,
                    ),
                )

        def status(key: str, predicate: GuardPredicate) -> tuple[int, str, str]:
            try:
                return exec_command_status(values.get(key, ""), expected[key])
            except ManagedError:
                if not closeout:
                    raise
                check(False, predicate)
                raise AssertionError("UNREACHABLE") from None

        def snapshot() -> tuple[str, tuple[int, str, str]]:
            main = status("ExecStart", GuardPredicate.MAIN_COMMAND_MISMATCH)
            check(
                main == (0, "(null)", "0/0")
                and values.get("MainPID") == "0"
                and values.get("ExecMainPID") == "0"
                and values.get("ExecMainCode") == "0"
                and values.get("ExecMainStatus") == "0"
                and values.get("ExecMainStartTimestampMonotonic") == "0"
                and not unit.invocations
                and not list(Path(unit.profile.state).glob("sandbox-*.json")),
                GuardPredicate.MAIN_EXECUTION_OBSERVED,
            )
            invocation = values.get("InvocationID", "")
            check(
                bool(re.fullmatch(r"[0-9a-f]{32}", invocation)) and invocation != "0" * 32,
                GuardPredicate.REJECTION_INVOCATION_MISMATCH,
            )
            check(not self.records(unit), GuardPredicate.EXPECTED_REJECTION_MISMATCH)
            return invocation, status("ExecStartPre", GuardPredicate.PRESTART_COMMAND_MISMATCH)

        def completed(probe: tuple[int, str, str]) -> None:
            check(probe[0] > 0, GuardPredicate.PRESTART_PROOF_MISSING)
            check(probe[1:] == ("exited", "2"), GuardPredicate.PRESTART_EXIT_MISMATCH)

        def restart_policy() -> None:
            if unit.role == "worker":
                check(
                    values.get("Restart") == "on-failure"
                    and values.get("RestartUSec") == "5s"
                    and values.get("RestartPreventExitStatus") == "2 3"
                    and values.get("StartLimitIntervalUSec") == "5min"
                    and values.get("StartLimitBurst") == "3",
                    GuardPredicate.REJECTION_RESTART_MISMATCH,
                )

        invocation, probe = snapshot()
        restart_policy()
        if proof is not None:
            check(
                (values.get("ActiveState"), values.get("SubState")) == ("failed", "failed"),
                GuardPredicate.REJECTION_STATE_MISMATCH,
            )
            check(
                values.get("Result") == proof.result,
                GuardPredicate.REJECTION_RESULT_MISMATCH,
            )
            check(
                values.get("NRestarts") == str(proof.n_restarts)
                and (
                    (unit.role == "worker" and proof.n_restarts == 3 and len(proof.attempts) == 3)
                    or (
                        unit.role == "observer"
                        and proof.n_restarts == 0
                        and len(proof.attempts) == 1
                    )
                ),
                GuardPredicate.REJECTION_RESTART_MISMATCH,
            )
            check(
                proof.fragment_sha256 == unit.sha256
                and proof.profile_sha256 == digest(canonical(unit.profile)),
                GuardPredicate.REJECTION_IDENTITY_MISMATCH,
            )
            check(invocation == proof.invocation_id, GuardPredicate.REJECTION_INVOCATION_MISMATCH)
            # systemd 255.4 service_serialize() preserves main status and the
            # invocation ID, but not completed ExecStartPre exec_status. Only
            # a witnessed later daemon-reload may replace our exact exit-2
            # observation with the exact never-executed default tuple.
            check(
                probe == (proof.probe_pid, "exited", "2")
                or (self.reload_serial > proof.reload_serial and probe == (0, "(null)", "0/0")),
                GuardPredicate.PRESTART_EXIT_MISMATCH,
            )
        else:
            if closeout:
                check(
                    (values.get("ActiveState"), values.get("SubState")) == ("failed", "failed"),
                    GuardPredicate.REJECTION_STATE_MISMATCH,
                )
                check(
                    values.get("Result") == "exit-code",
                    GuardPredicate.REJECTION_RESULT_MISMATCH,
                )
                check(False, GuardPredicate.PRESTART_PROOF_MISSING)
            attempts: list[tuple[str, int]] = []
            pending: tuple[str, int] | None = None
            profile_sha256 = digest(canonical(unit.profile))
            fragment_sha256 = unit.sha256
            reload_serial = self.reload_serial
            completed_states = {("failed", "failed")}
            if unit.role == "worker":
                # v255.4 maps FAILED_BEFORE_AUTO_RESTART to ActiveState=failed.
                # This witnesses a completed probe, never final closeout alone.
                completed_states |= {
                    ("failed", "failed-before-auto-restart"),
                    ("activating", "auto-restart"),
                }

            def observe() -> bool:
                nonlocal invocation, probe, pending
                check(
                    digest(canonical(unit.profile)) == profile_sha256
                    and unit.sha256 == fragment_sha256
                    and self.reload_serial == reload_serial,
                    GuardPredicate.REJECTION_IDENTITY_MISMATCH,
                )
                invocation, probe = snapshot()
                restart_policy()
                count = values.get("NRestarts", "")
                # NRestarts counts queued jobs, not executed probes. The first
                # attempt must be witnessed at zero; never infer skipped probes.
                check(
                    count in {str(max(0, len(attempts) - 1)), str(len(attempts))},
                    GuardPredicate.REJECTION_RESTART_MISMATCH,
                )
                state = (values.get("ActiveState"), values.get("SubState"))
                if state == ("failed", "failed") and count == "3":
                    check(
                        unit.role == "worker" and len(attempts) == 3,
                        GuardPredicate.REJECTION_RESTART_MISMATCH,
                    )
                    check(
                        values.get("Result") in {"exit-code", "start-limit-hit"},
                        GuardPredicate.REJECTION_RESULT_MISMATCH,
                    )
                    check(
                        (invocation, probe[0]) == attempts[-1] and pending is None,
                        GuardPredicate.REJECTION_INVOCATION_MISMATCH,
                    )
                    completed(probe)
                    return True
                if state in completed_states:
                    check(
                        values.get("Result") == "exit-code",
                        GuardPredicate.REJECTION_RESULT_MISMATCH,
                    )
                    completed(probe)
                    if attempts and count == str(len(attempts) - 1):
                        check(
                            (invocation, probe[0]) == attempts[-1] and pending is None,
                            GuardPredicate.REJECTION_INVOCATION_MISMATCH,
                        )
                    else:
                        check(len(attempts) < 3, GuardPredicate.REJECTION_RESTART_MISMATCH)
                        check(
                            invocation not in {item[0] for item in attempts}
                            and probe[0] not in {item[1] for item in attempts}
                            and (
                                pending is None
                                or (pending[0] == invocation and pending[1] in {0, probe[0]})
                            ),
                            GuardPredicate.REJECTION_INVOCATION_MISMATCH,
                        )
                        attempts.append((invocation, probe[0]))
                        pending = None
                    return unit.role == "observer"
                if state == ("activating", "auto-restart-queued"):
                    check(
                        unit.role == "worker" and bool(attempts) and count == str(len(attempts)),
                        GuardPredicate.REJECTION_RESTART_MISMATCH,
                    )
                    check(
                        (invocation, probe[0]) == attempts[-1] and pending is None,
                        GuardPredicate.REJECTION_INVOCATION_MISMATCH,
                    )
                    check(
                        values.get("Result") == "exit-code",
                        GuardPredicate.REJECTION_RESULT_MISMATCH,
                    )
                    completed(probe)
                    return False
                check(
                    state == ("activating", "start-pre")
                    or (
                        state[0] == "deactivating"
                        and state[1]
                        in {
                            "stop-sigterm",
                            "stop-sigkill",
                            "stop-post",
                            "final-sigterm",
                            "final-sigkill",
                        }
                    ),
                    GuardPredicate.REJECTION_STATE_MISMATCH,
                )
                check(
                    count == str(len(attempts))
                    and len(attempts) < (3 if unit.role == "worker" else 1),
                    GuardPredicate.REJECTION_RESTART_MISMATCH,
                )
                check(
                    values.get("Result") == ("success" if state[1] == "start-pre" else "exit-code"),
                    GuardPredicate.REJECTION_RESULT_MISMATCH,
                )
                check(
                    invocation not in {item[0] for item in attempts}
                    and (
                        pending is None
                        or (pending[0] == invocation and pending[1] in {0, probe[0]})
                    ),
                    GuardPredicate.REJECTION_INVOCATION_MISMATCH,
                )
                check(
                    probe[1:] == ("(null)", "0/0")
                    or (probe[0] > 0 and probe[1:] == ("exited", "2")),
                    GuardPredicate.PRESTART_EXIT_MISMATCH,
                )
                pending = (invocation, probe[0])
                return False

            def bounded_retries() -> bool:
                nonlocal values
                values = self.validate(unit)
                return observe()

            # One bounded proof owns admission and all retry observations. A
            # startup/queued state can only wait; it never publishes a proof.
            # RestartPreventExitStatus applies to main, so witness all three
            # probe failures and the final rate-limit failure before stop/reload.
            if not observe():
                wait_until(bounded_retries, timeout=30)
            unit.prestart_rejection = PrestartRejectionProof(
                invocation,
                profile_sha256,
                fragment_sha256,
                probe[0],
                reload_serial,
                tuple(attempts),
                int(values["NRestarts"]),
                values["Result"],
            )

    def rejected_invocation_conflict(self, unit: OwnedUnit, *, closeout: bool = False) -> None:
        """No guard is expected only for a witnessed Observer lock rejection."""
        values = self.validate(unit)
        expected = directives(unit.content, "Service")
        proof = unit.invocation_conflict if closeout else None

        def check(condition: bool, predicate: GuardPredicate) -> None:
            self.require_guard(unit, condition, GuardStage.EXPECTED_REJECTION, predicate)

        check(unit.role == "observer", GuardPredicate.LOCK_CONFLICT_MISMATCH)
        probe = exec_command_status(values.get("ExecStartPre", ""), expected["ExecStartPre"])
        main = exec_command_status(values.get("ExecStart", ""), expected["ExecStart"])
        main_pid_text = values.get("ExecMainPID", "")
        main_pid = int(main_pid_text) if main_pid_text.isdecimal() else 0
        invocation = values.get("InvocationID", "")
        start = values.get("ExecMainStartTimestampMonotonic", "")
        check(
            values.get("ActiveState") == "failed"
            and values.get("Result") == "exit-code"
            and values.get("MainPID") == "0"
            and values.get("ExecMainCode") == "1"
            and values.get("ExecMainStatus") == "4"
            and main_pid > 0
            and start.isdecimal()
            and int(start) > 0
            and bool(re.fullmatch(r"[0-9a-f]{32}", invocation))
            and invocation != "0" * 32
            and values.get("NRestarts") == "0"
            and unit.prestart_rejection is None,
            GuardPredicate.LOCK_CONFLICT_MISMATCH,
        )
        check(
            not unit.invocations
            or (
                set(unit.invocations) == {invocation}
                and unit.invocations[invocation][0] == main_pid
                and unit.invocations[invocation][1] > 0
            ),
            GuardPredicate.LOCK_CONFLICT_MISMATCH,
        )
        if closeout:
            check(proof is not None, GuardPredicate.LOCK_CONFLICT_PROOF_MISSING)
            assert proof is not None
            check(
                proof.invocation_id == invocation
                and proof.profile_sha256 == digest(canonical(unit.profile))
                and proof.fragment_sha256 == unit.sha256
                and proof.main_pid == main_pid
                and proof.main_start == start,
                GuardPredicate.LOCK_CONFLICT_MISMATCH,
            )
            check(
                probe == (proof.probe_pid, "exited", "0")
                or (self.reload_serial > proof.reload_serial and probe == (0, "(null)", "0/0")),
                GuardPredicate.PRESTART_EXIT_MISMATCH,
            )
            # Completed ExecStart status is discarded by service_serialize too.
            check(
                main == (proof.main_pid, "exited", "4")
                or (self.reload_serial > proof.reload_serial and main == (0, "(null)", "0/0")),
                GuardPredicate.MAIN_COMMAND_MISMATCH,
            )
        else:
            unit.invocation_conflict = None
            check(
                probe[0] > 0 and probe[1:] == ("exited", "0"), GuardPredicate.PRESTART_EXIT_MISMATCH
            )
            check(main == (main_pid, "exited", "4"), GuardPredicate.MAIN_COMMAND_MISMATCH)
        if not closeout:
            # A completed stream may reach journald just after the manager's exit state.
            try:
                wait_until(lambda: self.failure_code(unit, values) == Code.CONFLICT, timeout=5)
            except ManagedError as exc:
                if exc.code != Code.TIMEOUT:
                    raise
                check(False, GuardPredicate.LOCK_CONFLICT_MISMATCH)
        else:
            check(
                self.failure_code(unit, values) == Code.CONFLICT,
                GuardPredicate.LOCK_CONFLICT_MISMATCH,
            )
        check(not self.records(unit), GuardPredicate.EXPECTED_REJECTION_MISMATCH)
        if not closeout:
            unit.invocation_conflict = InvocationConflictProof(
                invocation,
                digest(canonical(unit.profile)),
                unit.sha256,
                main_pid,
                start,
                probe[0],
                self.reload_serial,
            )

    def bind_running(self, unit: OwnedUnit) -> dict[str, str]:
        values = self.validate(unit)
        require(unit.role != "timer" and int(values.get("MainPID", "0")) > 0, Code.OWNERSHIP)
        pid = int(values["MainPID"])
        invocation = values.get("InvocationID", "")
        require(bool(re.fullmatch(r"[0-9a-f]{32}", invocation)), Code.OWNERSHIP)
        cgroup = "/system.slice/" + unit.name
        require(values.get("ControlGroup") == cgroup, Code.OWNERSHIP)
        require(Path(f"/proc/{pid}/cgroup").read_text().strip() == "0::" + cgroup, Code.OWNERSHIP)
        start = int(Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()[19])
        unit.invocations[invocation] = (pid, start)
        path = Path("/sys/fs/cgroup") / cgroup.lstrip("/")
        info = path.stat()
        unit.cgroup_identity = info.st_dev, info.st_ino
        unit.empty_verified = False
        return values

    def failure_code(self, unit: OwnedUnit, observed: dict[str, str]) -> Code:
        return self.failure_detail(unit, observed).code

    def failure_detail(self, unit: OwnedUnit, observed: dict[str, str]) -> FailureDetail:
        """Classify only a terminal invocation of an owned unit; discard journal text."""
        current = self.validate(unit)
        require(
            current.get("ActiveState") in {"failed", "inactive"}
            and current.get("MainPID") == "0"
            and current.get("InvocationID") == observed.get("InvocationID"),
            Code.OWNERSHIP,
        )
        invocation = current.get("InvocationID", "")
        pid = current.get("ExecMainPID", "")
        status = current.get("ExecMainStatus", "")
        if not re.fullmatch(r"[0-9a-f]{32}", invocation) or not pid.isdecimal() or int(pid) < 1:
            return FailureDetail(Code.WORKER_TERMINATED)
        try:
            data = command(
                [
                    "journalctl",
                    "--no-pager",
                    "--output=json",
                    "--output-fields=MESSAGE,_PID,_SYSTEMD_UNIT,_SYSTEMD_INVOCATION_ID",
                    "--lines=16",
                    "_SYSTEMD_UNIT=" + unit.name,
                    "_SYSTEMD_INVOCATION_ID=" + invocation,
                    "_PID=" + pid,
                ],
                timeout=5,
                maximum=16384,
            )
        except ManagedError:
            return FailureDetail(Code.WORKER_TERMINATED)
        for line in data.splitlines():
            try:
                envelope = json.loads(line)
                if type(envelope) is not dict:
                    continue
                if (
                    envelope.get("_SYSTEMD_UNIT") != unit.name
                    or envelope.get("_SYSTEMD_INVOCATION_ID") != invocation
                    or envelope.get("_PID") != pid
                ):
                    continue
                message = json.loads(envelope["MESSAGE"])
                if (
                    type(message) is dict
                    and type(message.get("schema_version")) is int
                    and message["schema_version"] == 1
                    and type(message.get("exit_code")) is int
                    and message["exit_code"] == int(status)
                    and status in {"2", "4"}
                ):
                    code = Code(message["result"])
                    if status != ("4" if code == Code.CONFLICT else "2"):
                        continue
                    fields = {"schema_version", "result", "exit_code"}
                    if code == Code.CONFIG_ENV_KEYS:
                        keys = message.get("unexpected_keys")
                        if (
                            set(message) == fields | {"unexpected_keys"}
                            and type(keys) is list
                            and len(keys) <= 16
                            and all(type(key) is str for key in keys)
                            and tuple(keys) == bounded_env_keys(keys)
                        ):
                            return FailureDetail(code, tuple(keys))
                    elif set(message) == fields:
                        return FailureDetail(code)
            except (ValueError, TypeError, KeyError, UnicodeError, RecursionError):
                continue
        return FailureDetail(Code.WORKER_TERMINATED)

    def probe_record(self, unit: OwnedUnit, invocation: str) -> ProbeRecord:
        require(bool(re.fullmatch(r"[0-9a-f]{32}", invocation)), Code.POLICY)
        path = Path(unit.profile.state) / ("sandbox-" + invocation + ".json")
        record = decode(
            read_checked(path, uid=unit.profile.uid, mode=0o600, maximum=1024),
            ProbeRecord,
            maximum=1024,
        )
        require(
            record.invocation_id == invocation
            and record.profile_sha256 == digest(canonical(unit.profile)),
            Code.POLICY,
        )
        return record

    def sandbox(self, unit: OwnedUnit) -> SandboxObservation:
        values = self.bind_running(unit)
        path = Path("/sys/fs/cgroup") / values["ControlGroup"].lstrip("/")
        try:
            raw = command([bpftool_path(), "-j", "cgroup", "show", str(path), "effective"])
        except (ManagedError, OSError):
            raise ManagedError(Code.SYSTEMD_BPF_QUERY_FAILED) from None
        try:
            programs = json.loads(raw)
        except (ValueError, TypeError):
            raise ManagedError(Code.SYSTEMD_BPF_RESULT_REJECTED) from None
        require(type(programs) is list and len(programs) <= 64, Code.SYSTEMD_BPF_RESULT_REJECTED)
        attached: set[str] = set()
        for program in programs:
            require(type(program) is dict, Code.SYSTEMD_BPF_RESULT_REJECTED)
            name = program.get("attach_type")
            require(
                type(name) is str
                and re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]{0,63}", name) is not None,
                Code.SYSTEMD_BPF_RESULT_REJECTED,
            )
            attached.add(name)
        require(len(attached) <= 32, Code.SYSTEMD_BPF_RESULT_REJECTED)
        for aliases, code in (
            ({"ingress", "cgroup_inet_ingress"}, Code.SYSTEMD_BPF_INGRESS_MISSING),
            ({"egress", "cgroup_inet_egress"}, Code.SYSTEMD_BPF_EGRESS_MISSING),
        ):
            if not attached & aliases:
                raise ManagedError(code, observed_bpf_attach_types=attached)
        status = Path(f"/proc/{values['MainPID']}/status").read_text()
        require("NoNewPrivs:\t1" in status and "Seccomp:\t2" in status, Code.POLICY)
        policy = directives(unit.content, "Service")
        require(
            unit.verified
            and policy.get("SystemCallArchitectures") == "native"
            and policy.get("SystemCallFilter")
            == "~bind listen io_uring_setup io_uring_enter io_uring_register"
            and policy.get("SystemCallErrorNumber") == "EPERM"
            and policy.get("NoNewPrivileges") == "true",
            Code.POLICY,
        )
        record = self.probe_record(unit, values["InvocationID"])
        require(
            all(
                (
                    record.ipv4_bind_denied,
                    record.ipv6_bind_denied,
                    record.listen_denied,
                    record.postgres_connected,
                    record.unix_ipc_succeeded,
                )
            ),
            Code.POLICY,
        )
        return SandboxObservation(
            name=unit.name,
            role=unit.profile.role,
            seccomp_policy_verified=True,
            no_new_privileges_verified=True,
            ipv4_bind_denied=record.ipv4_bind_denied,
            ipv6_bind_denied=record.ipv6_bind_denied,
            listen_denied=record.listen_denied,
            postgres_connected=record.postgres_connected,
            unix_ipc_succeeded=record.unix_ipc_succeeded,
            observed_bpf_attach_types=bounded_bpf_attach_types(attached),
            bind4_observed=bool(attached & {"bind4", "cgroup_inet4_bind"}),
            bind6_observed=bool(attached & {"bind6", "cgroup_inet6_bind"}),
        )

    def signal(
        self, unit: OwnedUnit, sig: Literal["SIGKILL", "SIGSTOP", "SIGCONT", "SIGTERM"]
    ) -> str:
        values = self.bind_running(unit)
        invocation = values["InvocationID"]
        if sig == "SIGKILL":
            # Wait for the main process's own metadata, including gated Observers.
            wait_until(
                lambda: (
                    int(values["MainPID"]) in self.journal_invocations(unit).get(invocation, set())
                )
            )
        command(["systemctl", "kill", "--kill-whom=all", "--signal=" + sig, unit.name])
        if sig == "SIGKILL":
            unit.killed[invocation] = time.monotonic_ns() // 1000
        return invocation

    def records(self, unit: OwnedUnit) -> list[GuardRecord]:
        require(self.units.get(unit.name) is unit, Code.OWNERSHIP)
        path = Path(unit.profile.state) / "guards"
        if not path.exists():
            return []
        check_directory(path, uid=unit.profile.uid, mode=0o700)
        names = sorted(path.iterdir())
        require(len(names) <= 64, Code.LIMIT)
        result: list[GuardRecord] = []
        for child in names:
            # An in-flight atomic publication is incomplete, never interpreted as zero.
            if child.name.startswith(".observer-"):
                self.require_guard(
                    unit, False, GuardStage.RECORDS, GuardPredicate.GUARD_PUBLICATION_INCOMPLETE
                )
            self.require_guard(
                unit,
                bool(re.fullmatch(r"[0-9a-f]{32}\.json", child.name)),
                GuardStage.RECORDS,
                GuardPredicate.RECORD_IDENTITY_MISMATCH,
            )
            try:
                record = decode(
                    read_checked(child, uid=unit.profile.uid, mode=0o600, maximum=8192), GuardRecord
                )
            except ManagedError as exc:
                if exc.code not in {Code.INTEGRITY, Code.GUARD_MISSING}:
                    raise
                self.require_guard(unit, False, GuardStage.RECORDS, GuardPredicate.RECORD_INVALID)
                raise AssertionError("UNREACHABLE") from None
            owner = self.units.get(record.unit_name)
            require(owner is not None and owner.pid == self.pid, Code.OWNERSHIP)
            assert owner is not None
            self.require_guard(
                unit,
                child.name == record.invocation_id + ".json"
                and owner.role != "timer"
                and owner.profile.state == unit.profile.state
                and owner.profile.run_id == self.run_id
                and record.run_id == self.run_id
                and record.candidate_sha == owner.profile.candidate_sha
                and record.profile_sha256 == digest(canonical(owner.profile))
                and record.coverage_sha256 == COVERAGE_SHA256,
                GuardStage.RECORDS,
                GuardPredicate.RECORD_IDENTITY_MISMATCH,
            )
            if owner is not unit:
                continue
            self.require_guard(
                unit,
                record.invocation_id not in unit.invocations
                or unit.invocations[record.invocation_id][0] == record.pid,
                GuardStage.RECORDS,
                GuardPredicate.RECORD_PID_MISMATCH,
            )
            result.append(record)
            unit.invocations.setdefault(record.invocation_id, (record.pid, 0))
        return sorted(result, key=lambda r: r.started_monotonic_us)

    def require_guard(
        self,
        unit: OwnedUnit,
        condition: bool,
        stage: GuardStage,
        predicate: GuardPredicate,
        *,
        code: Literal[Code.GUARD_MISSING, Code.GUARD] = Code.GUARD_MISSING,
        expected_count: int | None = None,
        observed_count: int | None = None,
        rejection_observation: RejectionObservation | None = None,
    ) -> None:
        if condition:
            return
        require(
            self.units.get(unit.name) is unit and unit.pid == self.pid and unit.role != "timer",
            Code.OWNERSHIP,
        )
        label = self.guard_label(unit)
        raise ManagedError(
            code,
            guard_attribution=GuardAttribution(
                unit_label=label,
                role=GuardRole(unit.role.upper()),
                stage=stage,
                predicate=predicate,
                code=code,
                expected_count=expected_count,
                observed_count=observed_count,
                rejection_observation=rejection_observation,
            ),
        )

    def guard_label(self, unit: OwnedUnit) -> GuardUnitLabel:
        return next(
            (
                label
                for label in GuardUnitLabel
                if unit.name
                == self.prefix + "-" + label.value.lower().replace("_", "-") + ".service"
            ),
            GuardUnitLabel.OTHER_OWNED,
        )

    def journal_invocations(self, unit: OwnedUnit) -> dict[str, set[int]]:
        metadata = command(
            [
                "journalctl",
                "--no-pager",
                "--output=json",
                "--output-fields=_PID,_SYSTEMD_UNIT,_SYSTEMD_INVOCATION_ID",
                "--no-tail",
                "_SYSTEMD_UNIT=" + unit.name,
            ],
            maximum=2 * 1024 * 1024,
        )
        require(len(metadata.splitlines()) <= 4096, Code.LIMIT)
        logged: dict[str, set[int]] = {}
        for line in metadata.splitlines():
            try:
                entry = json.loads(line, object_pairs_hook=unique_object)
                self.require_guard(
                    unit,
                    type(entry) is dict,
                    GuardStage.JOURNAL,
                    GuardPredicate.JOURNAL_INVOCATION_MISMATCH,
                )
                require(entry.get("_SYSTEMD_UNIT") == unit.name, Code.OWNERSHIP)
                invocation, pid = entry.get("_SYSTEMD_INVOCATION_ID"), entry.get("_PID")
                self.require_guard(
                    unit,
                    type(invocation) is str
                    and bool(re.fullmatch(r"[0-9a-f]{32}", invocation))
                    and invocation != "0" * 32,
                    GuardStage.JOURNAL,
                    GuardPredicate.JOURNAL_INVOCATION_MISMATCH,
                )
                self.require_guard(
                    unit,
                    type(pid) is str
                    and bool(re.fullmatch(r"[1-9][0-9]{0,9}", pid))
                    and int(pid) <= 2**31 - 1,
                    GuardStage.JOURNAL,
                    GuardPredicate.JOURNAL_PID_MISMATCH,
                )
                logged.setdefault(invocation, set()).add(int(pid))
            except (ValueError, TypeError, KeyError, RecursionError) as exc:
                if isinstance(exc, ManagedError) and exc.code != Code.INTEGRITY:
                    raise
                self.require_guard(
                    unit, False, GuardStage.JOURNAL, GuardPredicate.JOURNAL_INVOCATION_MISMATCH
                )
        return logged

    def empty_cgroup(self, unit: OwnedUnit) -> None:
        require(self.units.get(unit.name) is unit and unit.pid == self.pid, Code.OWNERSHIP)
        path = Path("/sys/fs/cgroup/system.slice") / unit.name
        if path.exists():
            info = path.stat()
            require(unit.cgroup_identity == (info.st_dev, info.st_ino), Code.OWNERSHIP)
            require(not (path / "cgroup.procs").read_text().strip(), Code.CLEANUP)
            require("populated 0" in (path / "cgroup.events").read_text(), Code.CLEANUP)
        unit.empty_verified = True

    def terminal_records(
        self, unit: OwnedUnit, *, expected_rejection: bool = False
    ) -> list[GuardRecord]:
        values = self.validate(unit)
        require(
            values.get("ActiveState") in {"inactive", "failed"} and values.get("MainPID") == "0",
            Code.CLEANUP,
        )
        result = self.records(unit)
        self.empty_cgroup(unit)
        if expected_rejection:
            self.require_guard(
                unit,
                not result,
                GuardStage.EXPECTED_REJECTION,
                GuardPredicate.EXPECTED_REJECTION_MISMATCH,
                expected_count=0,
                observed_count=len(result),
            )
            if values.get("ExecMainStatus") == "0":
                self.rejected_before_main(unit, closeout=True)
            else:
                self.require_guard(
                    unit,
                    unit.prestart_rejection is None and values.get("ExecMainStatus") in {"2", "4"},
                    GuardStage.EXPECTED_REJECTION,
                    GuardPredicate.EXPECTED_REJECTION_MISMATCH,
                )
                self.rejected_invocation_conflict(unit, closeout=True)
            return []
        self.require_guard(
            unit,
            {r.invocation_id for r in result} == set(unit.invocations),
            GuardStage.TERMINAL,
            GuardPredicate.INVOCATION_SET_MISMATCH,
            expected_count=len(unit.invocations),
            observed_count=len(result),
        )
        logged = self.journal_invocations(unit)
        self.require_guard(
            unit,
            set(logged) <= {r.invocation_id for r in result},
            GuardStage.JOURNAL,
            GuardPredicate.JOURNAL_INVOCATION_MISMATCH,
            expected_count=len(result),
            observed_count=len(logged),
        )
        for record in result:
            self.require_guard(
                unit,
                record.calls.zero(),
                GuardStage.TERMINAL,
                GuardPredicate.GUARD_NONZERO,
                code=Code.GUARD,
            )
            self.require_guard(
                unit,
                record.pid in logged.get(record.invocation_id, set()),
                GuardStage.JOURNAL,
                GuardPredicate.JOURNAL_PID_MISMATCH,
                expected_count=1,
                observed_count=int(record.pid in logged.get(record.invocation_id, set())),
            )
            if record.stage == "FINISHED":
                self.require_guard(
                    unit,
                    record.invocation_id not in unit.killed,
                    GuardStage.TERMINAL,
                    GuardPredicate.SIGKILL_EVIDENCE_MISMATCH,
                )
                self.require_guard(
                    unit,
                    record.exit_code is not None and record.finished_monotonic_us is not None,
                    GuardStage.TERMINAL,
                    GuardPredicate.FINISHED_INCOMPLETE,
                )
            else:
                # SIGKILL cannot run finally. A previously armed durable tripwire plus a
                # witnessed owned kill and an empty terminal cgroup closes this interval.
                self.require_guard(
                    unit,
                    record.stage == "ARMED"
                    and record.invocation_id in unit.killed
                    and unit.invocations.get(record.invocation_id, (0, 0))[0] == record.pid,
                    GuardStage.TERMINAL,
                    GuardPredicate.SIGKILL_EVIDENCE_MISMATCH,
                )
                self.require_guard(
                    unit,
                    type(unit.invocations[record.invocation_id][1]) is int
                    and unit.invocations[record.invocation_id][1] > 0
                    and type(unit.killed[record.invocation_id]) is int
                    and record.started_monotonic_us
                    <= unit.killed[record.invocation_id]
                    <= 2**63 - 1,
                    GuardStage.TERMINAL,
                    GuardPredicate.SIGKILL_EVIDENCE_MISMATCH,
                )
        return result

    def stop_all(self) -> None:
        self.owner()
        for unit in self.units.values():
            self.validate_identity(unit)
        for role in ("timer", "observer", "worker"):
            for unit in self.units.values():
                if unit.role == role:
                    # Cleanup is allowed after policy rejection, but only for
                    # the exact registered unit and pinned loaded fragment.
                    self.validate_identity(unit)
                    command(["systemctl", "stop", unit.name], timeout=70)
        for unit in self.units.values():
            values = self.validate_identity(unit)
            require(values.get("ActiveState") in {"inactive", "failed"}, Code.CLEANUP)
            self.empty_cgroup(unit)

    def policy_evidence(self) -> tuple[UnitPolicy, ...]:
        values = []
        for unit in sorted(self.units.values(), key=lambda u: u.name):
            actual = self.validate(unit)
            # Only static allowlisted properties enter this digest, never environment/logs.
            policy = {
                k: actual.get(k, "")
                for k in (
                    "User",
                    "Group",
                    "Type",
                    "WorkingDirectory",
                    "Restart",
                    "KillMode",
                    "ProtectSystem",
                    "ProtectHome",
                    "NoNewPrivileges",
                    "ReadOnlyPaths",
                    "ReadWritePaths",
                    "ExecStart",
                    "ExecStartPre",
                    "SuccessExitStatus",
                    "Persistent",
                    "RandomizedDelayUSec",
                )
            }
            values.append(
                UnitPolicy(
                    name=unit.name,
                    role=unit.role,
                    rendered_sha256=unit.sha256,
                    effective_sha256=digest(canonical(policy)),
                    fragment_sha256=unit.sha256,
                    profile_sha256=digest(canonical(unit.profile)),
                    policy_verified=unit.verified,
                    cgroup_verified=unit.empty_verified,
                )
            )
        return tuple(values)

    def remove(self) -> None:
        """Call only after stop_all and the independently owned DB cleanup."""
        self.owner()
        for unit in self.units.values():
            values = self.validate_identity(unit)
            require(values.get("ActiveState") in {"inactive", "failed"}, Code.CLEANUP)
            require(unit.empty_verified, Code.CLEANUP)
            self.empty_cgroup(unit)
        if self.root_cap is not None:
            self.validate_path(self.root_cap)
        if self.account is not None:
            self.validate_account()
        for unit in self.units.values():
            # A targeted reset permits unloading the exact owned failed oneshot unit.
            values = self.validate_identity(unit)
            if values.get("ActiveState") == "failed":
                command(["systemctl", "reset-failed", unit.name])
            self.validate_path(unit.fragment)
            unit.fragment.path.unlink()
        if self.root_cap is not None:
            self.validate_path(self.root_cap)
            require(shutil.rmtree.avoids_symlink_attacks, Code.CLEANUP)
            shutil.rmtree(self.root)  # Pinned, exclusively created root; never follows symlinks.
            require(not self.root.exists(), Code.CLEANUP)
        if self.account is not None:
            account = self.validate_account()
            command(["userdel", "richman-worker"])
            import grp
            import pwd

            try:
                pwd.getpwnam("richman-worker")
            except KeyError:
                pass
            else:
                raise ManagedError(Code.CLEANUP)
            try:
                group = grp.getgrnam("richman-worker")
            except KeyError:
                pass
            else:
                require(group.gr_gid == account.gid and not group.gr_mem, Code.OWNERSHIP)
                command(["groupdel", "richman-worker"])
        self.reload()
        for unit in self.units.values():
            require(self.show_name(unit.name).get("LoadState") == "not-found", Code.CLEANUP)


def wait_until[T](check: Callable[[], T | None], *, timeout: float = 30) -> T:
    deadline = time.monotonic() + timeout
    last = time.monotonic()
    while True:
        now = time.monotonic()
        require(now >= last, Code.CLOCK)
        last = now
        try:
            value = check()
        except ManagedError as exc:
            if (
                exc.code != Code.GUARD_MISSING
                or exc.guard_attribution is None
                or exc.guard_attribution.predicate != GuardPredicate.GUARD_PUBLICATION_INCOMPLETE
            ):
                raise
            # Atomic guard publication is unfinished: wait, never infer a zero counter.
            value = None
        finished = time.monotonic()
        require(finished >= now, Code.CLOCK)
        last = finished
        if value:
            require(finished <= deadline, Code.TIMEOUT)
            return value
        require(finished < deadline, Code.TIMEOUT)
        time.sleep(0.05)
