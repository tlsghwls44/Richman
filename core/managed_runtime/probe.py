"""Bounded pre-start kernel checks inside the managed service sandbox."""

from __future__ import annotations

import argparse
import errno
import os
import re
import signal
import socket
from collections.abc import Callable
from pathlib import Path
from typing import Never

import psycopg
from sqlalchemy.engine import make_url

from core.managed_runtime.cli import validate_environment, validate_identity
from core.managed_runtime.contracts import ProbeRecord, canonical, digest, require
from core.managed_runtime.ownership import load_profile
from core.observability.files import SecureDirectory


def denied(action: Callable[[], object]) -> bool:
    try:
        action()
    except OSError as exc:
        return exc.errno == errno.EPERM
    return False


def bind_denied(family: socket.AddressFamily, address: tuple[str, int]) -> bool:
    with socket.socket(family, socket.SOCK_STREAM) as connection:
        return denied(lambda: connection.bind(address))


def listen_denied() -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as connection:
        return denied(lambda: connection.listen(1))


def postgres_connected(database_url: str) -> bool:
    try:
        url = make_url(database_url)
        with psycopg.connect(
            host=url.host,
            port=url.port,
            dbname=url.database,
            user=url.username,
            password=url.password,
            connect_timeout=3,
        ):
            return True
    except Exception:
        return False


def unix_ipc_succeeded() -> bool:
    try:
        left, right = socket.socketpair(socket.AF_UNIX, socket.SOCK_STREAM)
        with left, right:
            left.settimeout(2)
            right.settimeout(2)
            left.sendall(b"P")
            return right.recv(1) == b"P"
    except OSError:
        return False


def main() -> int:
    class SafeParser(argparse.ArgumentParser):
        def error(self, message: str) -> Never:
            raise ValueError("PROBE_ARGUMENT")

    try:
        if hasattr(signal, "alarm"):
            signal.alarm(10)
        parser = SafeParser(add_help=False, allow_abbrev=False, exit_on_error=False)
        parser.add_argument("--profile", type=Path, required=True)
        args = parser.parse_args()
        profile = load_profile(args.profile)
        validate_environment(profile, os.environ)
        validate_identity(profile)
        invocation = os.environ["INVOCATION_ID"]
        require(bool(re.fullmatch(r"[0-9a-f]{32}", invocation)))
        record = ProbeRecord(
            invocation_id=invocation,
            profile_sha256=digest(canonical(profile)),
            ipv4_bind_denied=bind_denied(socket.AF_INET, ("127.0.0.1", 0)),
            ipv6_bind_denied=bind_denied(socket.AF_INET6, ("::1", 0)),
            listen_denied=listen_denied(),
            postgres_connected=postgres_connected(os.environ["DATABASE_URL"]),
            unix_ipc_succeeded=unix_ipc_succeeded(),
        )
        require(
            all(
                (
                    record.ipv4_bind_denied,
                    record.ipv6_bind_denied,
                    record.listen_denied,
                    record.postgres_connected,
                    record.unix_ipc_succeeded,
                )
            )
        )
        with SecureDirectory(Path(profile.state), 0o700) as directory:
            directory.publish("sandbox-" + invocation + ".json", canonical(record), 1024, 0o600)
        print("SANDBOX_PROBE=PASS")
        return 0
    except BaseException:
        print("SANDBOX_PROBE=FAIL")
        return 2
    finally:
        if hasattr(signal, "alarm"):
            signal.alarm(0)


if __name__ == "__main__":
    raise SystemExit(main())
