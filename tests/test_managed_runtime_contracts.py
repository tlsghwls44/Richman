import argparse
import json
from pathlib import Path
from unittest.mock import patch
from uuid import uuid1

import pytest
from pydantic import ValidationError

from core.managed_runtime import cli
from core.managed_runtime.contracts import (
    Code,
    Header,
    ManagedError,
    Profile,
    canonical,
    decode,
    digest,
)
from core.release.contract import ReleaseError
from tests.managed_runtime_support import profile


@pytest.mark.parametrize("value", [0, -1, 61, 5.0, True, "5", None, float("nan"), float("inf")])
def test_interval_is_strict_and_bounded(value):
    with pytest.raises((ValidationError, ManagedError)):
        profile(interval_seconds=value)


@pytest.mark.parametrize("value", [1, 5, 60])
def test_interval_boundaries_roundtrip(value):
    p = profile(interval_seconds=value)
    assert decode(canonical(p), Profile) == p


@pytest.mark.parametrize(
    "update",
    [
        {"schema_version": True},
        {"schema_version": 2},
        {"extra": 1},
        {"uid": 1001.0},
        {"runtime_scope": str(uuid1())},
        {"release": "/tmp/release"},
        {"state": "/var/lib/richman-p12c-fixture/state/../control"},
        {"environment_file": "/var/lib/richman-p12c-fixture/control/evil\nExecStart=x"},
        {"unit_name": "postgresql.service"},
        {"candidate_sha": "unknown-local"},
    ],
)
def test_profile_rejects_unsafe_config(update):
    with pytest.raises((ValidationError, ManagedError)):
        profile(**update)


@pytest.mark.parametrize(
    "timestamp",
    [
        "2026-01-01T00:00:00+00:00",
        "2026-01-01T00:00:00.000000+09:00",
        "2026-02-30T00:00:00.000000Z",
        "2026-01-01T00:00:00Z",
    ],
)
def test_exact_utc_timestamp(timestamp):
    p = profile()
    with pytest.raises((ValidationError, ManagedError)):
        Header(run_id=p.run_id, candidate_sha=p.candidate_sha, created_at=timestamp)


def test_duplicate_keys_noncanonical_and_oversize_rejected():
    raw = canonical(profile())
    for corrupt in (
        raw.replace(b'"interval_seconds":5', b'"interval_seconds":5,"interval_seconds":5'),
        raw.rstrip(),
        json.dumps(json.loads(raw), indent=2).encode(),
        raw + b" " * 200000,
    ):
        with pytest.raises(ManagedError):
            decode(corrupt, Profile)


@pytest.mark.parametrize("key", ["schema_version", "test_gate", "metrics"])
def test_omitted_profile_fields_do_not_get_defaulted(key):
    raw = profile().model_dump(mode="json")
    del raw[key]
    with pytest.raises(ManagedError):
        decode(canonical(raw), Profile)


def test_missing_guard_counter_is_not_zero():
    from core.managed_runtime.contracts import Calls

    raw = Calls().model_dump()
    del raw["provider"]
    with pytest.raises(ManagedError):
        decode(canonical(raw), Calls)


@pytest.mark.parametrize(
    "mutation",
    [
        {"TRADING_ENABLED": "true"},
        {"LIVE_TRADING_ENABLED": "true"},
        {"AUTO_RESUBMIT": "ALLOW"},
        {"APP_ENV": "PAPER"},
        {"APP_ENV": "PRODUCTION"},
        {"KIS_APP_SECRET": "MANAGED_FAKE_KIS_SECRET_12C"},
        {"OPENDART_API_KEY": "fake"},
        {"PYTHONPATH": "/tmp"},
        {"LD_PRELOAD": "/tmp/x"},
        {"HTTP_PROXY": "http://invalid"},
        {"WORKER_DATABASE_NAME": "richman_test"},
        {"GIT_SHA": "0" * 40},
        {"DATABASE_URL": "postgresql+psycopg://richman:real-secret@127.0.0.1:5432/richman_test"},
    ],
)
def test_managed_environment_does_not_silently_disable_bad_input(mutation):
    p = profile()
    values = cli.expected_environment(
        p, f"postgresql+psycopg://richman:ci_disposable_only@127.0.0.1:5432/{p.database_name}"
    )
    values["INVOCATION_ID"] = "a" * 32
    cli.validate_environment(p, values)
    with pytest.raises(ManagedError):
        cli.validate_environment(p, {**values, **mutation})


@pytest.mark.parametrize(
    "url_template",
    [
        "postgresql+psycopg://richman:ci_disposable_only@localhost:5432/{database}",
        "postgresql+psycopg://richman:ci_disposable_only@127.0.0.1:5433/{database}",
        "postgresql+psycopg://other:ci_disposable_only@127.0.0.1:5432/{database}",
        "postgresql+psycopg://richman:wrong@127.0.0.1:5432/{database}",
        "postgresql+psycopg://richman:ci_disposable_only@127.0.0.1:5432/unowned_db",
        "postgresql+psycopg://richman:ci_disposable_only@127.0.0.1:5432/{database}?sslmode=disable",
        "postgresql://richman:ci_disposable_only@127.0.0.1:5432/{database}",
    ],
)
def test_managed_database_url_exact_semantics(url_template):
    p = profile()
    url = f"postgresql+psycopg://richman:ci_disposable_only@127.0.0.1:5432/{p.database_name}"
    values = {**cli.expected_environment(p, url), "INVOCATION_ID": "a" * 32}
    cli.validate_environment(p, values)
    with pytest.raises(ManagedError, match=Code.CONFIG_DATABASE_URL.value):
        cli.validate_environment(
            p, {**values, "DATABASE_URL": url_template.format(database=p.database_name)}
        )


@pytest.mark.parametrize(
    "key",
    [
        "UNKNOWN_ENV",
        "KIS_APP_SECRET",
        "KIS_ACCESS_TOKEN",
        "OPENDART_API_KEY",
        "HTTP_PROXY",
        "HTTPS_PROXY",
        "LD_PRELOAD",
        "PYTHONPATH",
        "PGHOST",
        "PGOPTIONS",
        "SGX_AESM_ADDR",
    ],
)
def test_managed_environment_rejects_extra_keys(key):
    p = profile()
    url = f"postgresql+psycopg://richman:ci_disposable_only@127.0.0.1:5432/{p.database_name}"
    values = {**cli.expected_environment(p, url), "INVOCATION_ID": "a" * 32}
    with pytest.raises(ManagedError, match=Code.CONFIG_ENV_KEYS.value) as rejected:
        cli.validate_environment(p, {**values, key: "injected"})
    assert rejected.value.unexpected_keys == (key,)


def test_sgx_aesm_addr_is_not_system_environment():
    assert "SGX_AESM_ADDR" not in cli.SYSTEM_ENV


def test_managed_database_url_parse_and_missing_are_attributed():
    p = profile()
    url = f"postgresql+psycopg://richman:ci_disposable_only@127.0.0.1:5432/{p.database_name}"
    values = {**cli.expected_environment(p, url), "INVOCATION_ID": "a" * 32}
    for broken in ("not a URL", "postgresql+psycopg://richman:wrong@127.0.0.1:bad/db"):
        with pytest.raises(ManagedError, match=Code.CONFIG_DATABASE_URL.value):
            cli.validate_environment(p, {**values, "DATABASE_URL": broken})
    del values["DATABASE_URL"]
    with pytest.raises(ManagedError, match=Code.CONFIG_DATABASE_URL.value):
        cli.validate_environment(p, values)


@pytest.mark.parametrize("invocation", [None, "", "bad", "A" * 32])
def test_managed_invocation_id_rejection(invocation):
    p = profile()
    url = f"postgresql+psycopg://richman:ci_disposable_only@127.0.0.1:5432/{p.database_name}"
    values = cli.expected_environment(p, url)
    if invocation is not None:
        values["INVOCATION_ID"] = invocation
    with pytest.raises(ManagedError, match=Code.CONFIG_INVOCATION_ID.value):
        cli.validate_environment(p, values)


@pytest.mark.parametrize("mutation", [{"TRADING_ENABLED": "true"}, {"GIT_SHA": "0" * 40}])
def test_managed_expected_value_mismatch(mutation):
    p = profile()
    url = f"postgresql+psycopg://richman:ci_disposable_only@127.0.0.1:5432/{p.database_name}"
    values = {**cli.expected_environment(p, url), "INVOCATION_ID": "a" * 32}
    cli.validate_environment(p, values)
    with pytest.raises(ManagedError, match=Code.CONFIG_ENV_VALUE.value):
        cli.validate_environment(p, {**values, **mutation})


def test_installed_identity_requires_receipt_and_exact_all_digests(monkeypatch):
    data = b"receipt"
    p = profile(receipt_sha256=digest(data))
    monkeypatch.setattr(cli.sys, "prefix", str(Path(p.release) / "venv"))
    monkeypatch.setattr(cli, "embedded", lambda: {"source_git_sha": p.candidate_sha})
    accepted = dict(
        source_git_sha=p.candidate_sha,
        bundle_digest=p.bundle_sha256,
        manifest_digest=p.manifest_sha256,
        wheel_digest=p.wheel_sha256,
    )
    monkeypatch.setattr(cli, "receipt", lambda _: accepted)
    monkeypatch.setattr(cli, "read_checked", lambda *a, **kw: data)
    cli.validate_identity(p)
    for field in ("source_git_sha", "bundle_digest", "manifest_digest", "wheel_digest"):
        bad = {**accepted, field: "0" * len(accepted[field])}
        monkeypatch.setattr(cli, "receipt", lambda _, value=bad: value)
        with pytest.raises(ManagedError, match=Code.IDENTITY.value):
            cli.validate_identity(p)
    monkeypatch.setattr(cli, "receipt", lambda _: None)
    with pytest.raises(ManagedError):
        cli.validate_identity(p)
    monkeypatch.setattr(cli, "embedded", lambda: None)
    with pytest.raises(ManagedError):
        cli.validate_identity(p)


def test_cli_parser_does_not_render_arbitrary_argument(capsys):
    assert cli.main(["CANARY_RAW_SECRET", "--profile", "/missing"]) == 2
    captured = capsys.readouterr()
    assert "CANARY_RAW_SECRET" not in captured.out + captured.err
    assert json.loads(captured.out) == {
        "schema_version": 1,
        "result": Code.CONFIG_ARGUMENT.value,
        "exit_code": 2,
    }


def test_managed_cli_profile_role_mismatch(monkeypatch, capsys):
    monkeypatch.setattr(cli, "load_profile", lambda _: profile("observer"))
    assert cli.main(["worker", "--profile", "/owned/profile.json"]) == 2
    assert json.loads(capsys.readouterr().out) == {
        "schema_version": 1,
        "result": Code.CONFIG_PROFILE_ROLE.value,
        "exit_code": 2,
    }


def test_managed_cli_real_environment_rejection_is_config_only(monkeypatch, capsys):
    p = profile("worker")
    url = f"postgresql+psycopg://richman:ci_disposable_only@127.0.0.1:5432/{p.database_name}"
    values = {**cli.expected_environment(p, url), "INVOCATION_ID": "a" * 32}
    values["TRADING_ENABLED"] = "true"
    values["KIS_APP_SECRET"] = "NEVER_RENDER_THIS_SECRET"
    monkeypatch.setattr(cli, "load_profile", lambda _: p)
    with patch.dict(cli.os.environ, values, clear=True):
        assert cli.main(["worker", "--profile", "/owned/profile.json"]) == 2
    captured = capsys.readouterr()
    assert json.loads(captured.out) == {
        "schema_version": 1,
        "result": Code.CONFIG_ENV_KEYS.value,
        "exit_code": 2,
        "unexpected_keys": ["KIS_APP_SECRET"],
    }
    assert captured.err == ""
    assert "NEVER_RENDER_THIS_SECRET" not in captured.out


def test_managed_cli_reports_sorted_bounded_key_names_without_values(monkeypatch, capsys):
    p = profile("worker")
    url = f"postgresql+psycopg://richman:ci_disposable_only@127.0.0.1:5432/{p.database_name}"
    values = {**cli.expected_environment(p, url), "INVOCATION_ID": "a" * 32}
    values.update({f"EXTRA_{n:02}": "SECRET_ENV_VALUE" for n in range(20)})
    monkeypatch.setattr(cli, "load_profile", lambda _: p)
    with patch.dict(cli.os.environ, values, clear=True):
        assert cli.main(["worker", "--profile", "/owned/profile.json"]) == 2
    captured = capsys.readouterr()
    assert json.loads(captured.out) == {
        "schema_version": 1,
        "result": Code.CONFIG_ENV_KEYS.value,
        "exit_code": 2,
        "unexpected_keys": [f"EXTRA_{n:02}" for n in range(16)],
    }
    assert captured.err == ""
    assert "SECRET_ENV_VALUE" not in captured.out


def test_unprintable_or_value_like_environment_names_are_not_reported():
    p = profile()
    url = f"postgresql+psycopg://richman:ci_disposable_only@127.0.0.1:5432/{p.database_name}"
    values = {**cli.expected_environment(p, url), "INVOCATION_ID": "a" * 32}
    with pytest.raises(ManagedError, match=Code.CONFIG_ENV_KEYS.value) as rejected:
        cli.validate_environment(
            p,
            {**values, "BAD=SECRET_ENV_VALUE": "secret", "LC_CTYPE": "secret"},
        )
    assert rejected.value.unexpected_keys == ("LC_CTYPE",)


@pytest.mark.parametrize(
    ("boundary", "failure", "expected"),
    [
        ("dispatch", RuntimeError("SECRET_EXCEPTION_TEXT"), Code.COMMAND),
        ("dispatch", argparse.ArgumentError(None, "SECRET_PARSER_TEXT"), Code.COMMAND),
        ("validate_identity", ReleaseError("SECRET_RELEASE_TEXT"), Code.IDENTITY),
        ("dispatch", ManagedError(Code.OWNERSHIP), Code.OWNERSHIP),
    ],
)
def test_managed_cli_failure_boundaries_are_allowlisted(
    monkeypatch, capsys, boundary, failure, expected
):
    p = profile("worker")
    monkeypatch.setattr(cli, "load_profile", lambda _: p)
    monkeypatch.setattr(cli, "validate_environment", lambda *_: None)
    monkeypatch.setattr(cli, "validate_identity", lambda *_: None)
    monkeypatch.setattr(cli, "dispatch", lambda *_: 0)

    def fail(*_args):
        raise failure

    monkeypatch.setattr(cli, boundary, fail)
    assert cli.main(["worker", "--profile", "/owned/profile.json"]) == 2
    captured = capsys.readouterr()
    assert json.loads(captured.out) == {
        "schema_version": 1,
        "result": expected.value,
        "exit_code": 2,
    }
    assert captured.err == ""
    assert "SECRET_" not in captured.out + captured.err
