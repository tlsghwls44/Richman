from __future__ import annotations

import argparse
import ast
import json
import socket
import subprocess
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import httpx
import pytest
from pydantic import SecretStr

from core.brokers.kis_paper.auth import KISTokenContract
from core.brokers.kis_paper.real_read_transport import (
    BALANCE_PATH,
    BUY_AVAILABILITY_PATH,
    DAILY_ORDER_HISTORY_PATH,
    TOKEN_ENDPOINT,
    KISPaperReadEvidence,
    RealKISPaperReadOnlyTransport,
)
from core.config import AppEnvironment, Settings, TradingMode
import services.kis_paper_readonly.cli as cli
from services.kis_paper_readonly.cli import _build_parser, main
from services.kis_paper_readonly.harness import (
    HarnessExitCode,
    HarnessFailure,
    OperatorRateProfile,
    build_rate_profile,
    generate_scope_id,
    offline_preflight,
    run_read_sequence,
    scan_secret_leaks,
    validate_scope_id,
)

SYNTHETIC_APP_KEY = "SYNTHETIC_PAPER_APP_KEY_001"
SYNTHETIC_APP_SECRET = "SYNTHETIC_PAPER_APP_SECRET_001"
SYNTHETIC_CANO = "98765432"
SYNTHETIC_PRODUCT_CODE = "98"
SYNTHETIC_TOKEN = "SYNTHETIC_ACCESS_TOKEN_001"
SCOPE_ID = "00000000-0000-4000-8000-000000000042"
KST = ZoneInfo("Asia/Seoul")


def _git(root: Path, *args: str) -> str:
    result = subprocess.run(
        ["git", "-C", str(root), *args],
        check=True,
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    return result.stdout.strip()


@pytest.fixture
def setup(tmp_path: Path) -> tuple[Path, Path, Settings, OperatorRateProfile, date]:
    repo = tmp_path / "reviewed-repo"
    repo.mkdir()
    _git(tmp_path, "init", str(repo))
    (repo / ".gitignore").write_text(".env\n", encoding="utf-8")
    (repo / "reviewed.txt").write_text("reviewed source\n", encoding="utf-8")
    _git(repo, "config", "user.email", "synthetic@example.invalid")
    _git(repo, "config", "user.name", "Synthetic Test")
    _git(repo, "add", ".gitignore", "reviewed.txt")
    _git(repo, "commit", "-m", "synthetic reviewed source")
    head = _git(repo, "rev-parse", "HEAD")
    # An ignored local file must not affect the tracked checkout check.
    (repo / ".env").write_text("SYNTHETIC=ONLY\n", encoding="utf-8")
    settings = Settings(
        app_env=AppEnvironment.PAPER,
        trading_mode=TradingMode.PAPER,
        trading_enabled=False,
        live_trading_enabled=False,
        kis_paper_app_key=SecretStr(SYNTHETIC_APP_KEY),
        kis_paper_app_secret=SecretStr(SYNTHETIC_APP_SECRET),
        kis_paper_account_number=SecretStr(SYNTHETIC_CANO),
        kis_paper_account_product_code=SecretStr(SYNTHETIC_PRODUCT_CODE),
        kis_paper_transport_enabled=True,
        git_sha=head,
    )
    profile = build_rate_profile(
        rest_min_interval_seconds=0.000001,
        token_min_interval_seconds=0.000001,
        read_retry_delay_seconds=0.000001,
        rate_limit_retry_delay_seconds=0.000001,
        max_retry_after_seconds=0.000001,
        source="synthetic-reviewed-profile",
        confirmed_date=datetime.now(KST).date().isoformat(),
    )
    return repo, tmp_path / "evidence.jsonl", settings, profile, datetime.now(KST).date()


def _balance_payload(**patch: object) -> dict[str, object]:
    return {
        "rt_cd": "0",
        "msg_cd": "MCA00000",
        "output1": [],
        "output2": {"dnca_tot_amt": "100000", "tot_evlu_amt": "100000"},
        **patch,
    }


def _availability_payload(**patch: object) -> dict[str, object]:
    return {
        "rt_cd": "0",
        "msg_cd": "MCA00000",
        "output": {"nrcvb_buy_amt": "100000"},
        **patch,
    }


def _mock_transport(
    handler,
) -> RealKISPaperReadOnlyTransport:
    settings = handler.settings
    profile = handler.profile
    return RealKISPaperReadOnlyTransport(
        settings=settings,
        rate_profile=profile.profile,
        http_transport=httpx.MockTransport(handler),
        sleeper=lambda _seconds: None,
    )


def _handler_for(
    settings: Settings,
    profile: OperatorRateProfile,
    *,
    scenario: str = "success",
):
    calls: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        if request.url.path == TOKEN_ENDPOINT:
            if scenario == "token_fail":
                return httpx.Response(
                    401,
                    json={"rt_cd": "1", "msg_cd": "EGW00123", "msg1": "synthetic"},
                )
            expires = (datetime.now(KST) + timedelta(hours=2)).strftime("%Y-%m-%d %H:%M:%S")
            return httpx.Response(
                200,
                json={
                    "access_token": SYNTHETIC_TOKEN,
                    "token_type": "Bearer",
                    "expires_in": 3600,
                    "access_token_token_expired": expires,
                },
            )
        if request.url.path == BALANCE_PATH:
            if scenario == "balance_fail":
                return httpx.Response(
                    200,
                    json={"rt_cd": "1", "msg_cd": "MCA00099", "msg1": "synthetic"},
                )
            if scenario == "malformed_balance":
                return httpx.Response(200, json=_balance_payload(output1={"bad": "shape"}))
            return httpx.Response(200, json=_balance_payload())
        if request.url.path == BUY_AVAILABILITY_PATH:
            if scenario == "availability_singleton_list":
                return httpx.Response(
                    200,
                    json=_availability_payload(output=[{"nrcvb_buy_amt": "100000"}]),
                )
            if scenario == "availability_fail":
                return httpx.Response(
                    200,
                    json={"rt_cd": "0", "msg_cd": "MCA00000", "output": {}},
                )
            return httpx.Response(200, json=_availability_payload())
        if request.url.path == DAILY_ORDER_HISTORY_PATH:
            return httpx.Response(
                200,
                json={
                    "rt_cd": "0",
                    "msg_cd": "MCA00000",
                    "output1": [],
                    "ctx_area_fk100": "",
                    "ctx_area_nk100": "",
                },
            )
        raise AssertionError("unexpected mocked request path")

    handler.calls = calls
    handler.settings = settings
    handler.profile = profile
    return handler


def _run(
    repo: Path,
    evidence_path: Path,
    settings: Settings,
    profile: OperatorRateProfile | None,
    history_date: date,
    handler,
    *,
    skip: bool = False,
    pdno: str | None = "000001",
    price: int | None = 1000,
) -> tuple[object, list[httpx.Request]]:
    transport = _mock_transport(handler)
    try:
        result = run_read_sequence(
            settings=settings,
            transport=transport,
            paper_account_scope_id=SCOPE_ID,
            evidence_path=evidence_path,
            rate_profile=profile,
            history_date=history_date,
            skip_buy_availability=skip,
            buy_pdno=None if skip else pdno,
            buy_query_price_krw=None if skip else price,
            repo_root=repo,
            transport_type=RealKISPaperReadOnlyTransport,
            now_utc=datetime.now(UTC),
        )
        return result, handler.calls
    finally:
        transport.close()


def test_read_sequence_success_and_allowlisted_evidence(setup, monkeypatch) -> None:
    repo, evidence, settings, profile, query_date = setup

    def no_socket(*_args: object, **_kwargs: object) -> None:
        raise AssertionError("a socket was opened during a MockTransport test")

    monkeypatch.setattr(socket, "socket", no_socket)
    handler = _handler_for(settings, profile)
    result, calls = _run(repo, evidence, settings, profile, query_date, handler)

    assert result.exit_code is HarnessExitCode.PASS
    assert result.operations_completed == (
        "TOKEN",
        "BALANCE",
        "BUY_AVAILABILITY",
        "ORDER_HISTORY",
    )
    assert [request.url.path for request in calls] == [
        TOKEN_ENDPOINT,
        BALANCE_PATH,
        BUY_AVAILABILITY_PATH,
        DAILY_ORDER_HISTORY_PATH,
    ]
    assert "PDNO" not in calls[1].url.params
    assert calls[2].url.params["PDNO"] == "000001"
    assert calls[2].url.params["ORD_UNPR"] == "1000"
    assert calls[2].url.params["ORD_DVSN"] == "00"
    assert result.evidence_written is True
    rows = [json.loads(line) for line in evidence.read_text(encoding="utf-8").splitlines()]
    expected_fields = {
        "timestamp_utc",
        "operation",
        "runtime_git_sha",
        "http_status",
        "rt_cd",
        "msg_cd",
        "latency_ms",
        "normalized_outcome",
        "paper_account_scope_id",
        "rate_profile_source",
        "rate_profile_confirmed_date",
    }
    assert len(rows) == 4
    assert all(set(row) == expected_fields for row in rows)
    assert [row["operation"] for row in rows] == [
        "TOKEN",
        "BALANCE",
        "BUY_AVAILABILITY",
        "ORDER_HISTORY",
    ]
    assert all(row["normalized_outcome"] == "SUCCESS" for row in rows)
    evidence_text = evidence.read_text(encoding="utf-8")
    for secret in (SYNTHETIC_APP_KEY, SYNTHETIC_APP_SECRET, SYNTHETIC_CANO, SYNTHETIC_TOKEN):
        assert secret not in evidence_text


def test_token_failure_stops_before_all_reads(setup) -> None:
    repo, evidence, settings, profile, query_date = setup
    handler = _handler_for(settings, profile, scenario="token_fail")
    result, calls = _run(repo, evidence, settings, profile, query_date, handler)

    assert result.exit_code is HarnessExitCode.AUTH_FAILED
    assert [request.url.path for request in calls] == [TOKEN_ENDPOINT]
    assert result.operations_completed == ()
    assert "msg1" not in result.console_output
    assert "synthetic" not in result.console_output
    assert evidence.exists()


def test_balance_failure_stops_before_availability_and_history(setup) -> None:
    repo, evidence, settings, profile, query_date = setup
    handler = _handler_for(settings, profile, scenario="balance_fail")
    result, calls = _run(repo, evidence, settings, profile, query_date, handler)

    assert result.exit_code is HarnessExitCode.READ_FAILED
    assert [request.url.path for request in calls] == [TOKEN_ENDPOINT, BALANCE_PATH]
    assert result.operations_completed == ("TOKEN",)


def test_explicit_availability_skip_still_reads_history(setup) -> None:
    repo, evidence, settings, profile, query_date = setup
    handler = _handler_for(settings, profile)
    result, calls = _run(repo, evidence, settings, profile, query_date, handler, skip=True)

    assert result.exit_code is HarnessExitCode.PASS
    assert [request.url.path for request in calls] == [
        TOKEN_ENDPOINT,
        BALANCE_PATH,
        DAILY_ORDER_HISTORY_PATH,
    ]
    assert result.operations_completed == ("TOKEN", "BALANCE", "ORDER_HISTORY")


def test_availability_failure_stops_before_order_history(setup) -> None:
    repo, evidence, settings, profile, query_date = setup
    handler = _handler_for(settings, profile, scenario="availability_fail")
    result, calls = _run(repo, evidence, settings, profile, query_date, handler)

    assert result.exit_code is HarnessExitCode.CONTRACT_MISMATCH
    assert [request.url.path for request in calls] == [
        TOKEN_ENDPOINT,
        BALANCE_PATH,
        BUY_AVAILABILITY_PATH,
    ]
    assert result.operations_completed == ("TOKEN", "BALANCE")


def test_secret_injection_is_detected_without_printing_or_later_calls(setup) -> None:
    repo, evidence, settings, profile, query_date = setup
    # Rate-profile source is non-secret metadata, so this injection must be caught before output.
    unsafe_profile = replace(profile, source=SYNTHETIC_APP_SECRET)
    handler = _handler_for(settings, unsafe_profile)
    result, calls = _run(repo, evidence, settings, unsafe_profile, query_date, handler)

    assert result.exit_code is HarnessExitCode.SECRET_LEAK
    assert result.console_output == "SECRET_LEAK_SCAN=FAIL"
    assert SYNTHETIC_APP_SECRET not in result.console_output
    assert calls == []
    assert not evidence.exists()
    assert scan_secret_leaks(
        console_summary="safe",
        evidence_content="",
        normalized_errors=(SYNTHETIC_APP_SECRET,),
        secret_values=(SYNTHETIC_APP_SECRET,),
    )


def test_secret_in_normalized_error_is_not_printed_and_stops(setup) -> None:
    repo, evidence, settings, profile, query_date = setup
    handler = _handler_for(settings, profile)
    delegate = _mock_transport(handler)

    class ErrorTransport:
        def acquire_token(self) -> KISTokenContract:
            raise RuntimeError(SYNTHETIC_APP_SECRET)

        def balance(self, request, access_token):
            return delegate.balance(request, access_token)

        def buy_preflight(self, request, access_token):
            return delegate.buy_preflight(request, access_token)

        def query_orders_page(self, **kwargs):
            return delegate.query_orders_page(**kwargs)

        @property
        def last_evidence(self) -> KISPaperReadEvidence | None:
            return delegate.last_evidence

    try:
        result = run_read_sequence(
            settings=settings,
            transport=ErrorTransport(),
            paper_account_scope_id=SCOPE_ID,
            evidence_path=evidence,
            rate_profile=profile,
            history_date=query_date,
            skip_buy_availability=True,
            repo_root=repo,
            transport_type=RealKISPaperReadOnlyTransport,
            now_utc=datetime.now(UTC),
        )
    finally:
        delegate.close()
    assert result.exit_code is HarnessExitCode.SECRET_LEAK
    assert result.console_output == "SECRET_LEAK_SCAN=FAIL"
    assert SYNTHETIC_APP_SECRET not in result.console_output
    assert not evidence.exists()


def test_malformed_balance_response_stops_sequence(setup) -> None:
    repo, evidence, settings, profile, query_date = setup
    handler = _handler_for(settings, profile, scenario="malformed_balance")
    result, calls = _run(repo, evidence, settings, profile, query_date, handler)

    assert result.exit_code is HarnessExitCode.CONTRACT_MISMATCH
    assert [request.url.path for request in calls] == [TOKEN_ENDPOINT, BALANCE_PATH]
    assert result.operations_completed == ("TOKEN",)


def test_missing_or_invalid_rate_profile_blocks(setup) -> None:
    repo, evidence, settings, profile, _query_date = setup
    with pytest.raises(HarnessFailure) as missing:
        offline_preflight(
            settings=settings,
            paper_account_scope_id=SCOPE_ID,
            evidence_path=evidence,
            rate_profile=None,
            repo_root=repo,
        )
    assert missing.value.exit_code is HarnessExitCode.PREFLIGHT_BLOCKED

    manually_constructed = OperatorRateProfile(
        profile=profile.profile,
        source="synthetic-profile-without-loader",
        confirmed_date=profile.confirmed_date,
    )
    with pytest.raises(HarnessFailure, match="RATE_PROFILE_INVALID"):
        offline_preflight(
            settings=settings,
            paper_account_scope_id=SCOPE_ID,
            evidence_path=evidence,
            rate_profile=manually_constructed,
            repo_root=repo,
        )

    with pytest.raises(HarnessFailure) as invalid:
        build_rate_profile(
            rest_min_interval_seconds=-1,
            token_min_interval_seconds=0.000001,
            read_retry_delay_seconds=0.000001,
            rate_limit_retry_delay_seconds=0.000001,
            max_retry_after_seconds=0.000001,
            source="synthetic-profile",
            confirmed_date=profile.confirmed_date.isoformat(),
        )
    assert invalid.value.category == "RATE_PROFILE_INVALID"


@pytest.mark.parametrize(
    "duration_field",
    (
        "rest_min_interval",
        "token_min_interval",
        "read_retry_delay",
        "rate_limit_retry_delay",
        "max_retry_after",
    ),
    ids=("rest", "token", "read-retry", "rate-limit-retry", "max-retry-after"),
)
def test_zero_operator_rate_duration_blocks_preflight_and_run(setup, duration_field: str) -> None:
    repo, evidence, settings, profile, query_date = setup
    operator_values = {
        "rest_min_interval_seconds": 0.000001,
        "token_min_interval_seconds": 0.000001,
        "read_retry_delay_seconds": 0.000001,
        "rate_limit_retry_delay_seconds": 0.000001,
        "max_retry_after_seconds": 0.000001,
        "source": "synthetic-reviewed-profile",
        "confirmed_date": profile.confirmed_date.isoformat(),
    }
    argument_name = {
        "rest_min_interval": "rest_min_interval_seconds",
        "token_min_interval": "token_min_interval_seconds",
        "read_retry_delay": "read_retry_delay_seconds",
        "rate_limit_retry_delay": "rate_limit_retry_delay_seconds",
        "max_retry_after": "max_retry_after_seconds",
    }[duration_field]
    with pytest.raises(HarnessFailure) as build_error:
        build_rate_profile(**(operator_values | {argument_name: 0}))
    assert build_error.value.category == "RATE_PROFILE_INVALID"
    assert build_error.value.render().startswith(
        "operation=rate_profile\ncategory=RATE_PROFILE_INVALID\n"
    )

    # A low-level synthetic profile models a caller bypassing the CLI builder.
    zero_profile = replace(profile.profile, **{duration_field: timedelta(0)})
    operator_profile = replace(profile, profile=zero_profile)
    with pytest.raises(HarnessFailure) as preflight_error:
        offline_preflight(
            settings=settings,
            paper_account_scope_id=SCOPE_ID,
            evidence_path=evidence,
            rate_profile=operator_profile,
            repo_root=repo,
        )
    assert preflight_error.value.category == "RATE_PROFILE_INVALID"

    handler = _handler_for(settings, operator_profile)
    result, calls = _run(repo, evidence, settings, operator_profile, query_date, handler)
    assert result.exit_code is HarnessExitCode.PREFLIGHT_BLOCKED
    assert "category=RATE_PROFILE_INVALID" in result.console_output
    assert calls == []
    assert not evidence.exists()
    for secret in (
        SYNTHETIC_APP_KEY,
        SYNTHETIC_APP_SECRET,
        SYNTHETIC_CANO,
        SYNTHETIC_PRODUCT_CODE,
        SYNTHETIC_TOKEN,
    ):
        assert secret not in build_error.value.render()
        assert secret not in preflight_error.value.render()
        assert secret not in result.console_output




def test_settings_failure_emits_no_unscanned_console_text(capsys) -> None:
    failure = HarnessFailure(
        exit_code=HarnessExitCode.PREFLIGHT_BLOCKED,
        operation="preflight",
        category="SETTINGS_INVALID",
        safe_next_action="Review PAPER environment values locally without printing them.",
    )

    result = cli._failure_output(failure)

    assert result == HarnessExitCode.PREFLIGHT_BLOCKED
    assert capsys.readouterr().out == ""

def test_final_status_sentinel_is_scanned_before_console_output(setup, monkeypatch, capsys) -> None:
    _repo, evidence, settings, profile, _query_date = setup
    collision_secret = "SECRET_LEAK_SCAN=PASS"
    collision_settings = settings.model_copy(
        update={"kis_paper_app_secret": SecretStr(collision_secret)}
    )
    monkeypatch.setattr(cli, "offline_preflight", lambda **_kwargs: None)
    args = _build_parser().parse_args(
        [
            "preflight",
            "--paper-account-scope-id",
            SCOPE_ID,
            "--evidence-jsonl",
            str(evidence),
            "--rate-profile-source",
            "synthetic-reviewed-profile",
            "--rate-profile-confirmed-date",
            profile.confirmed_date.isoformat(),
            "--rest-min-interval-seconds",
            "0.000001",
            "--token-min-interval-seconds",
            "0.000001",
            "--read-retry-delay-seconds",
            "0.000001",
            "--rate-limit-retry-delay-seconds",
            "0.000001",
            "--max-retry-after-seconds",
            "0.000001",
        ]
    )

    result = cli._execute_preflight(args, settings=collision_settings)

    output = capsys.readouterr().out.strip()
    assert result == HarnessExitCode.SECRET_LEAK
    assert output == "SECRET_LEAK_SCAN=FAIL"
    assert collision_secret not in output


def test_cli_failure_path_scans_errors_against_loaded_runtime_secrets(
    setup, monkeypatch, capsys
) -> None:
    _repo, evidence, settings, profile, _query_date = setup
    error_secret = "safe_next_action=Provide a non-secret profile source."
    configured = settings.model_copy(update={"kis_paper_app_secret": SecretStr(error_secret)})
    monkeypatch.setattr(cli, "_settings_or_failure", lambda: configured)

    result = cli.main(
        [
            "preflight",
            "--paper-account-scope-id",
            SCOPE_ID,
            "--evidence-jsonl",
            str(evidence),
            "--rate-profile-source",
            "",
            "--rate-profile-confirmed-date",
            profile.confirmed_date.isoformat(),
            "--rest-min-interval-seconds",
            "0.000001",
            "--token-min-interval-seconds",
            "0.000001",
            "--read-retry-delay-seconds",
            "0.000001",
            "--rate-limit-retry-delay-seconds",
            "0.000001",
            "--max-retry-after-seconds",
            "0.000001",
        ]
    )

    output = capsys.readouterr().out.strip()
    assert result == HarnessExitCode.SECRET_LEAK
    assert output == "SECRET_LEAK_SCAN=FAIL"
    assert error_secret not in output


def test_sequence_scans_final_console_status_before_evidence_write(setup) -> None:
    repo, evidence, settings, profile, query_date = setup
    final_output_secret = "READONLY_CONNECTIVITY_HARNESS=PASS\nSECRET_LEAK_SCAN=PASS"
    configured = settings.model_copy(
        update={"kis_paper_app_secret": SecretStr(final_output_secret)}
    )
    handler = _handler_for(configured, profile)
    result, _calls = _run(repo, evidence, configured, profile, query_date, handler)

    assert result.exit_code is HarnessExitCode.SECRET_LEAK
    assert result.console_output == "SECRET_LEAK_SCAN=FAIL"
    assert final_output_secret not in result.console_output
    assert not evidence.exists()


def test_leak_failure_marker_is_suppressed_if_it_matches_a_runtime_secret(setup) -> None:
    repo, evidence, settings, profile, query_date = setup
    collision_secret = "SECRET_LEAK_SCAN=FAIL"
    configured = settings.model_copy(
        update={"kis_paper_app_secret": SecretStr(collision_secret)}
    )
    unsafe_profile = replace(profile, source=collision_secret)
    handler = _handler_for(configured, unsafe_profile)
    result, calls = _run(repo, evidence, configured, unsafe_profile, query_date, handler)

    assert result.exit_code is HarnessExitCode.SECRET_LEAK
    assert result.console_output == ""
    assert calls == []
    assert not evidence.exists()


def test_buy_availability_accepts_one_item_output_list(setup) -> None:
    repo, evidence, settings, profile, query_date = setup
    handler = _handler_for(settings, profile, scenario="availability_singleton_list")
    result, calls = _run(repo, evidence, settings, profile, query_date, handler)

    assert result.exit_code is HarnessExitCode.PASS
    assert [request.url.path for request in calls] == [
        TOKEN_ENDPOINT,
        BALANCE_PATH,
        BUY_AVAILABILITY_PATH,
        DAILY_ORDER_HISTORY_PATH,
    ]

def test_positive_operator_rate_profile_passes_preflight(setup) -> None:
    repo, evidence, settings, profile, _query_date = setup
    report = offline_preflight(
        settings=settings,
        paper_account_scope_id=SCOPE_ID,
        evidence_path=evidence,
        rate_profile=profile,
        repo_root=repo,
    )

    assert profile.explicitly_configured is True
    assert report.rate_profile == profile
    assert all(
        value > timedelta(0)
        for value in (
            profile.profile.rest_min_interval,
            profile.profile.token_min_interval,
            profile.profile.read_retry_delay,
            profile.profile.rate_limit_retry_delay,
            profile.profile.max_retry_after,
        )
    )


@pytest.mark.parametrize("rest_seconds", (1e-12, 10**400), ids=("rounded-to-zero", "too-large"))
def test_operator_durations_must_fit_transport_bounds(rest_seconds: int | float) -> None:
    with pytest.raises(HarnessFailure) as error:
        build_rate_profile(
            rest_min_interval_seconds=rest_seconds,
            token_min_interval_seconds=0.000001,
            read_retry_delay_seconds=0.000001,
            rate_limit_retry_delay_seconds=0.000001,
            max_retry_after_seconds=0.000001,
            source="synthetic-reviewed-profile",
            confirmed_date=datetime.now(KST).date().isoformat(),
        )

    assert error.value.category == "RATE_PROFILE_INVALID"


def test_cli_requires_explicit_values_for_every_rate_profile_input() -> None:
    parser = _build_parser()
    subparsers = next(
        action for action in parser._actions if isinstance(action, argparse._SubParsersAction)
    )
    rate_destinations = (
        "rate_profile_source",
        "rate_profile_confirmed_date",
        "rest_min_interval_seconds",
        "token_min_interval_seconds",
        "read_retry_delay_seconds",
        "rate_limit_retry_delay_seconds",
        "max_retry_after_seconds",
    )
    for command in ("preflight", "run-read-sequence"):
        actions = {action.dest: action for action in subparsers.choices[command]._actions}
        for destination in rate_destinations:
            assert actions[destination].required is True
            assert actions[destination].default is None


def test_scope_id_requires_lowercase_uuidv4() -> None:
    generated = generate_scope_id()
    assert generated == generated.lower()
    assert validate_scope_id(generated) == generated
    for invalid in (
        "not-a-uuid",
        "00000000-0000-1000-8000-000000000042",
        "98765432",
        "98765432-01",
        "abcdefab-1234-4abc-8abc-0123456789ab".upper(),
    ):
        with pytest.raises(ValueError):
            validate_scope_id(invalid)


def test_evidence_path_inside_repository_blocks_before_calls(setup) -> None:
    repo, _evidence, settings, profile, query_date = setup
    inside = repo / "inside.jsonl"
    handler = _handler_for(settings, profile)
    result, calls = _run(repo, inside, settings, profile, query_date, handler)
    assert result.exit_code is HarnessExitCode.PREFLIGHT_BLOCKED
    assert calls == []
    assert not inside.exists()


def test_history_date_must_be_explicit_and_in_the_kst_window(setup) -> None:
    repo, evidence, settings, profile, _query_date = setup
    handler = _handler_for(settings, profile)
    result, calls = _run(repo, evidence, settings, profile, date(2020, 1, 1), handler)
    assert result.exit_code is HarnessExitCode.PREFLIGHT_BLOCKED
    assert calls == []





def test_out_of_window_failure_scans_final_console_marker(setup) -> None:
    repo, evidence, settings, profile, _query_date = setup
    collision_secret = "SECRET_LEAK_SCAN=PASS"
    configured = settings.model_copy(
        update={"kis_paper_app_secret": SecretStr(collision_secret)}
    )
    handler = _handler_for(configured, profile)
    result, calls = _run(repo, evidence, configured, profile, date(2020, 1, 1), handler)

    assert result.exit_code is HarnessExitCode.SECRET_LEAK
    assert result.console_output == "SECRET_LEAK_SCAN=FAIL"
    assert collision_secret not in result.console_output
    assert calls == []
    assert not evidence.exists()


def test_runtime_sha_dirty_worktree_and_ignored_env_preflight(setup) -> None:
    repo, evidence, settings, profile, _query_date = setup
    report = offline_preflight(
        settings=settings,
        paper_account_scope_id=SCOPE_ID,
        evidence_path=evidence,
        rate_profile=profile,
        repo_root=repo,
    )
    assert report.runtime_git_sha == settings.git_sha
    assert _git(repo, "status", "--porcelain", "--untracked-files=all") == ""

    with pytest.raises(HarnessFailure, match="RUNTIME_SHA_MISMATCH"):
        offline_preflight(
            settings=settings.model_copy(update={"git_sha": "a" * 40}),
            paper_account_scope_id=SCOPE_ID,
            evidence_path=evidence,
            rate_profile=profile,
            repo_root=repo,
        )
    (repo / "reviewed.txt").write_text("dirty source\n", encoding="utf-8")
    with pytest.raises(HarnessFailure, match="SOURCE_CHECKOUT_DIRTY"):
        offline_preflight(
            settings=settings,
            paper_account_scope_id=SCOPE_ID,
            evidence_path=evidence,
            rate_profile=profile,
            repo_root=repo,
        )


def test_harness_has_no_order_capability_surface_and_plain_cli_is_offline(
    capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    source_paths = (
        Path(__file__).resolve().parents[1] / "services/kis_paper_readonly/harness.py",
        Path(__file__).resolve().parents[1] / "services/kis_paper_readonly/cli.py",
    )
    forbidden = ("submit_order", "/order-cash", "VTTC0011U", "VTTC0012U")
    for path in source_paths:
        source = path.read_text(encoding="utf-8")
        assert all(marker not in source for marker in forbidden)
        tree = ast.parse(source)
        imported_names = {
            alias.name
            for node in ast.walk(tree)
            if isinstance(node, (ast.Import, ast.ImportFrom))
            for alias in node.names
        }
        assert "KISPaperExecutionService" not in imported_names
        assert "KISPaperSubmissionTransport" not in imported_names

    public_methods = {
        name
        for name in dir(RealKISPaperReadOnlyTransport)
        if not name.startswith("_") and callable(getattr(RealKISPaperReadOnlyTransport, name))
    }
    assert public_methods <= {
        "acquire_token",
        "balance",
        "buy_preflight",
        "query_orders_page",
        "close",
    }

    def no_socket(*_args: object, **_kwargs: object) -> None:
        raise AssertionError("default CLI tried to open a socket")

    monkeypatch.setattr(socket, "socket", no_socket)
    with pytest.raises(SystemExit) as no_command:
        main([])
    assert no_command.value.code == 2
    capsys.readouterr()
    assert main(["generate-scope-id"]) == 0
    printed = capsys.readouterr().out.strip()
    assert validate_scope_id(printed) == printed
