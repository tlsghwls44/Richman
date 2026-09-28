"""Command line entry points for the read-only KIS PAPER connectivity harness."""

from __future__ import annotations

import argparse
from collections.abc import Sequence
from datetime import date

from core.brokers.kis_paper.real_read_transport import RealKISPaperReadOnlyTransport
from core.config import Settings
from services.kis_paper_readonly.harness import (
    HarnessExitCode,
    HarnessFailure,
    OperatorRateProfile,
    build_rate_profile,
    generate_scope_id,
    offline_preflight,
    run_read_sequence,
    scan_secret_leaks,
    secret_leak_failure_output,
)


def _add_profile_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--rate-profile-source", required=True)
    parser.add_argument("--rate-profile-confirmed-date", required=True)
    parser.add_argument("--rest-min-interval-seconds", required=True)
    parser.add_argument("--token-min-interval-seconds", required=True)
    parser.add_argument("--read-retry-delay-seconds", required=True)
    parser.add_argument("--rate-limit-retry-delay-seconds", required=True)
    parser.add_argument("--max-retry-after-seconds", required=True)


def _add_preflight_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--paper-account-scope-id", required=True)
    parser.add_argument("--evidence-jsonl", required=True)
    _add_profile_arguments(parser)


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m services.kis_paper_readonly.cli",
        description="Offline preflight and explicitly requested read-only KIS PAPER checks.",
    )
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("generate-scope-id", help="print one lowercase random UUIDv4")

    preflight = commands.add_parser("preflight", help="run the offline readiness checks")
    _add_preflight_arguments(preflight)

    run = commands.add_parser("run-read-sequence", help="run token and bounded account reads")
    _add_preflight_arguments(run)
    run.add_argument("--history-date-kst", required=True)
    availability = run.add_mutually_exclusive_group(required=True)
    availability.add_argument("--skip-buy-availability", action="store_true")
    availability.add_argument("--check-buy-availability", action="store_true")
    run.add_argument("--pdno")
    run.add_argument("--query-price-krw")
    return parser


def _profile_from_args(args: argparse.Namespace) -> OperatorRateProfile:
    try:
        durations = {
            name: float(getattr(args, attribute))
            for name, attribute in (
                ("rest_min_interval_seconds", "rest_min_interval_seconds"),
                ("token_min_interval_seconds", "token_min_interval_seconds"),
                ("read_retry_delay_seconds", "read_retry_delay_seconds"),
                ("rate_limit_retry_delay_seconds", "rate_limit_retry_delay_seconds"),
                ("max_retry_after_seconds", "max_retry_after_seconds"),
            )
        }
    except (TypeError, ValueError, OverflowError):
        raise HarnessFailure(
            exit_code=HarnessExitCode.PREFLIGHT_BLOCKED,
            operation="rate_profile",
            category="RATE_PROFILE_INVALID",
            safe_next_action="Provide every rate duration as finite, positive seconds.",
        ) from None
    return build_rate_profile(
        rest_min_interval_seconds=durations["rest_min_interval_seconds"],
        token_min_interval_seconds=durations["token_min_interval_seconds"],
        read_retry_delay_seconds=durations["read_retry_delay_seconds"],
        rate_limit_retry_delay_seconds=durations["rate_limit_retry_delay_seconds"],
        max_retry_after_seconds=durations["max_retry_after_seconds"],
        source=args.rate_profile_source,
        confirmed_date=args.rate_profile_confirmed_date,
    )


def _settings_or_failure() -> Settings:
    try:
        return Settings()
    except Exception:
        raise HarnessFailure(
            exit_code=HarnessExitCode.PREFLIGHT_BLOCKED,
            operation="preflight",
            category="SETTINGS_INVALID",
            safe_next_action="Review PAPER environment values locally without printing them.",
        ) from None


def _date_or_failure(value: str) -> date:
    try:
        parsed = date.fromisoformat(value)
    except ValueError:
        raise HarnessFailure(
            exit_code=HarnessExitCode.PREFLIGHT_BLOCKED,
            operation="preflight",
            category="HISTORY_DATE_INVALID",
            safe_next_action="Provide an explicit YYYY-MM-DD date in the supported KST window.",
        ) from None
    if parsed.isoformat() != value:
        raise HarnessFailure(
            exit_code=HarnessExitCode.PREFLIGHT_BLOCKED,
            operation="preflight",
            category="HISTORY_DATE_INVALID",
            safe_next_action="Provide an explicit YYYY-MM-DD date in the supported KST window.",
        )
    return parsed


def _query_price_or_failure(value: str | None) -> int | None:
    if value is None:
        return None
    try:
        parsed = int(value)
    except ValueError:
        raise HarnessFailure(
            exit_code=HarnessExitCode.PREFLIGHT_BLOCKED,
            operation="preflight",
            category="BUY_QUERY_PRICE_INVALID",
            safe_next_action="Provide a positive whole-number query price in KRW.",
        ) from None
    if parsed <= 0 or str(parsed) != value:
        raise HarnessFailure(
            exit_code=HarnessExitCode.PREFLIGHT_BLOCKED,
            operation="preflight",
            category="BUY_QUERY_PRICE_INVALID",
            safe_next_action="Provide a positive whole-number query price in KRW.",
        )
    return parsed


def _failure_output(error: HarnessFailure, settings: Settings | None = None) -> int:
    # Without validated Settings there is no complete runtime-secret set to scan.
    if settings is None:
        return int(error.exit_code)
    secret_values = (
        settings.kis_paper_app_key,
        settings.kis_paper_app_secret,
        settings.kis_paper_account_number,
        settings.kis_paper_account_product_code,
        settings.database_url,
    )
    secrets = tuple(value.get_secret_value() for value in secret_values if value is not None)
    if error.exit_code is HarnessExitCode.SECRET_LEAK:
        output = secret_leak_failure_output(secrets)
        if output:
            print(output)
        return int(HarnessExitCode.SECRET_LEAK)

    error_text = error.render()
    output = (
        "READONLY_CONNECTIVITY_HARNESS=FAIL\n"
        + error_text
        + "\nSECRET_LEAK_SCAN=PASS"
    )
    if scan_secret_leaks(
        console_summary=output,
        evidence_content="",
        normalized_errors=(error_text, error.secret_scan_text),
        secret_values=secrets,
    ):
        safe_output = secret_leak_failure_output(secrets)
        if safe_output:
            print(safe_output)
        return int(HarnessExitCode.SECRET_LEAK)
    print(output)
    return int(error.exit_code)

def _execute_preflight(args: argparse.Namespace, *, settings: Settings | None = None) -> int:
    settings = settings or _settings_or_failure()
    profile = _profile_from_args(args)
    offline_preflight(
        settings=settings,
        paper_account_scope_id=args.paper_account_scope_id,
        evidence_path=args.evidence_jsonl,
        rate_profile=profile,
        transport_type=RealKISPaperReadOnlyTransport,
    )
    output = "OFFLINE_PREFLIGHT=PASS\nSECRET_LEAK_SCAN=PASS"
    secrets = tuple(
        value.get_secret_value()
        for value in (
            settings.kis_paper_app_key,
            settings.kis_paper_app_secret,
            settings.kis_paper_account_number,
            settings.kis_paper_account_product_code,
            settings.database_url,
        )
        if value is not None
    )
    if scan_secret_leaks(
        console_summary=output,
        evidence_content="",
        normalized_errors=(),
        secret_values=secrets,
    ):
        safe_output = secret_leak_failure_output(secrets)
        if safe_output:
            print(safe_output)
        return int(HarnessExitCode.SECRET_LEAK)
    print(output)
    return int(HarnessExitCode.PASS)


def _execute_read_sequence(args: argparse.Namespace, *, settings: Settings | None = None) -> int:
    settings = settings or _settings_or_failure()
    profile = _profile_from_args(args)
    history_date = _date_or_failure(args.history_date_kst)
    buy_price = _query_price_or_failure(args.query_price_krw)
    if args.skip_buy_availability and (args.pdno is not None or buy_price is not None):
        raise HarnessFailure(
            exit_code=HarnessExitCode.PREFLIGHT_BLOCKED,
            operation="preflight",
            category="BUY_QUERY_OPTIONS_CONFLICT",
            safe_next_action="Use the explicit skip or provide both PDNO and query price.",
        )
    if args.check_buy_availability and (
        not args.pdno or not args.pdno.strip() or buy_price is None
    ):
        raise HarnessFailure(
            exit_code=HarnessExitCode.PREFLIGHT_BLOCKED,
            operation="preflight",
            category="BUY_QUERY_INPUT_REQUIRED",
            safe_next_action="Provide operator-selected PDNO and a positive query price.",
        )
    offline_preflight(
        settings=settings,
        paper_account_scope_id=args.paper_account_scope_id,
        evidence_path=args.evidence_jsonl,
        rate_profile=profile,
        transport_type=RealKISPaperReadOnlyTransport,
    )
    try:
        with RealKISPaperReadOnlyTransport(
            settings=settings, rate_profile=profile.profile
        ) as transport:
            result = run_read_sequence(
                settings=settings,
                transport=transport,
                paper_account_scope_id=args.paper_account_scope_id,
                evidence_path=args.evidence_jsonl,
                rate_profile=profile,
                history_date=history_date,
                skip_buy_availability=args.skip_buy_availability,
                buy_pdno=args.pdno if args.check_buy_availability else None,
                buy_query_price_krw=buy_price,
                transport_type=RealKISPaperReadOnlyTransport,
            )
    except Exception:
        error = HarnessFailure(
            exit_code=HarnessExitCode.READ_FAILED,
            operation="transport_init",
            category="READ_TRANSPORT_INIT_FAILED",
            safe_next_action="Review the local PAPER configuration and explicit rate profile.",
        )
        return _failure_output(error, settings)
    print(result.console_output)
    return int(result.exit_code)


def main(argv: Sequence[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)
    if args.command == "generate-scope-id":
        print(generate_scope_id())
        return int(HarnessExitCode.PASS)
    settings: Settings | None = None
    try:
        settings = _settings_or_failure()
        if args.command == "preflight":
            return _execute_preflight(args, settings=settings)
        if args.command == "run-read-sequence":
            return _execute_read_sequence(args, settings=settings)
    except HarnessFailure as exc:
        return _failure_output(exc, settings)
    return int(HarnessExitCode.PREFLIGHT_BLOCKED)

if __name__ == "__main__":
    raise SystemExit(main())
