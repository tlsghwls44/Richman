import errno
import json
import socket
from pathlib import Path

import pytest

from core.managed_runtime import probe
from tests.managed_runtime_support import profile


class DeniedSocket:
    def __init__(self):
        self.action = None

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return None

    def bind(self, address):
        self.action = ("bind", address)
        raise OSError(errno.EPERM, "must never print this raw socket error")

    def listen(self, backlog):
        self.action = ("listen", backlog)
        raise OSError(errno.EPERM, "must never print this raw socket error")


@pytest.mark.parametrize(
    "family,address",
    [(socket.AF_INET, ("127.0.0.1", 0)), (socket.AF_INET6, ("::1", 0))],
)
def test_explicit_ip_bind_probe_requires_eperm(monkeypatch, family, address):
    created = []

    def socket_factory(observed_family, kind):
        assert (observed_family, kind) == (family, socket.SOCK_STREAM)
        result = DeniedSocket()
        created.append(result)
        return result

    monkeypatch.setattr(probe.socket, "socket", socket_factory)
    assert probe.bind_denied(family, address)
    assert created[0].action == ("bind", address)


def test_unbound_listen_probe_requires_eperm(monkeypatch):
    created = []

    def socket_factory(family, kind):
        assert (family, kind) == (socket.AF_INET, socket.SOCK_STREAM)
        result = DeniedSocket()
        created.append(result)
        return result

    monkeypatch.setattr(probe.socket, "socket", socket_factory)
    assert probe.listen_denied()
    assert created[0].action == ("listen", 1)


def test_denial_probe_rejects_other_errno_and_success():
    assert not probe.denied(lambda: None)

    def wrong_errno():
        raise OSError(errno.EACCES, "wrong errno")

    assert not probe.denied(wrong_errno)


def test_postgres_probe_uses_bounded_local_client_connection(monkeypatch):
    p = profile("worker")
    url = f"postgresql+psycopg://richman:ci_disposable_only@127.0.0.1:5432/{p.database_name}"
    captured = []

    class Connection:
        def __enter__(self):
            return self

        def __exit__(self, *_):
            return None

    def connect(**kwargs):
        captured.append(kwargs)
        return Connection()

    monkeypatch.setattr(probe.psycopg, "connect", connect)
    assert probe.postgres_connected(url)
    assert captured == [
        dict(
            host="127.0.0.1",
            port=5432,
            dbname=p.database_name,
            user="richman",
            password="ci_disposable_only",
            connect_timeout=3,
        )
    ]
    monkeypatch.setattr(
        probe.psycopg, "connect", lambda **_: (_ for _ in ()).throw(OSError("secret"))
    )
    assert not probe.postgres_connected(url)


@pytest.mark.skipif(not hasattr(socket, "AF_UNIX"), reason="actual AF_UNIX requires Linux")
def test_unix_socketpair_local_ipc():
    assert probe.unix_ipc_succeeded()


@pytest.mark.parametrize("failed_check", ["ipv4", "ipv6", "listen", "postgres", "unix"])
def test_probe_failure_prevents_application_start_and_emits_fixed_output(
    monkeypatch, capsys, failed_check
):
    p = profile("worker")
    monkeypatch.setattr(probe, "load_profile", lambda _: p)
    monkeypatch.setattr(probe, "validate_environment", lambda *_: None)
    monkeypatch.setattr(probe, "validate_identity", lambda *_: None)
    monkeypatch.setenv("INVOCATION_ID", "a" * 32)
    monkeypatch.setenv("DATABASE_URL", "secret-never-output")
    monkeypatch.setattr(
        probe,
        "bind_denied",
        lambda family, _: failed_check != ("ipv4" if family == socket.AF_INET else "ipv6"),
    )
    monkeypatch.setattr(probe, "listen_denied", lambda: failed_check != "listen")
    monkeypatch.setattr(probe, "postgres_connected", lambda _: failed_check != "postgres")
    monkeypatch.setattr(probe, "unix_ipc_succeeded", lambda: failed_check != "unix")
    monkeypatch.setattr(
        probe, "SecureDirectory", lambda *_: pytest.fail("must not publish failed probe")
    )
    monkeypatch.setattr(
        probe.os.sys, "argv", ["probe", "--profile", str(Path(p.control) / "profile")]
    )
    assert probe.main() == 2
    assert capsys.readouterr() == ("SANDBOX_PROBE=FAIL\n", "")


def test_probe_publishes_only_fixed_metadata(monkeypatch, capsys):
    p = profile("observer")
    monkeypatch.setattr(probe, "load_profile", lambda _: p)
    monkeypatch.setattr(probe, "validate_environment", lambda *_: None)
    monkeypatch.setattr(probe, "validate_identity", lambda *_: None)
    monkeypatch.setenv("INVOCATION_ID", "a" * 32)
    monkeypatch.setenv("DATABASE_URL", "secret-never-output")
    monkeypatch.setattr(probe, "bind_denied", lambda *_: True)
    monkeypatch.setattr(probe, "listen_denied", lambda: True)
    monkeypatch.setattr(probe, "postgres_connected", lambda _: True)
    monkeypatch.setattr(probe, "unix_ipc_succeeded", lambda: True)
    published = []

    class Directory:
        def __enter__(self):
            return self

        def __exit__(self, *_):
            return None

        def publish(self, *args):
            published.append(args)

    monkeypatch.setattr(probe, "SecureDirectory", lambda *_: Directory())
    monkeypatch.setattr(
        probe.os.sys, "argv", ["probe", "--profile", str(Path(p.control) / "profile")]
    )
    assert probe.main() == 0
    assert capsys.readouterr() == ("SANDBOX_PROBE=PASS\n", "")
    name, payload, bound, mode = published[0]
    assert name == "sandbox-" + "a" * 32 + ".json"
    assert (bound, mode) == (1024, 0o600)
    assert set(json.loads(payload)) == {
        "schema_version",
        "invocation_id",
        "profile_sha256",
        "ipv4_bind_denied",
        "ipv6_bind_denied",
        "listen_denied",
        "postgres_connected",
        "unix_ipc_succeeded",
    }
    assert b"secret-never-output" not in payload
