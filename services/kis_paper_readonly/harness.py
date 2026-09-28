"""Offline preflight and serial, read-only KIS PAPER connectivity sequence."""

from __future__ import annotations

import inspect
import json
import math
import re
import subprocess
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from enum import IntEnum
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from pydantic import SecretStr

from core.brokers.kis_paper.auth import KISTokenContract
from core.brokers.kis_paper.contracts import KISExecutionContext
from core.brokers.kis_paper.mapping import KISProviderContractError
from core.brokers.kis_paper.read_contracts import (
    KISPaperBalanceQuery,
    KISPaperBuyAvailabilityQuery,
)
from core.brokers.kis_paper.real_read_transport import (
    KISPaperOutcome,
    KISPaperRateLimitProfile,
    KISPaperReadEvidence,
    KISPaperTransportError,
)
from core.brokers.kis_paper.reconciliation import (
    query_date_is_within_provider_window,
    read_all_order_query_rows,
)
from core.brokers.kis_paper.transport import KISPaperReadTransport
from core.config import AppEnvironment, Settings, TradingMode

_PROVIDER_CODE = re.compile(r"^[A-Za-z0-9_-]{1,32}$")
_UNSIGNED_DECIMAL = re.compile(r"^[0-9]+$")
_ALLOWED_EVIDENCE_FIELDS = (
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
)
_READ_METHODS = frozenset({"acquire_token", "balance", "buy_preflight", "query_orders_page"})
_ALLOWED_REAL_TRANSPORT_METHODS = _READ_METHODS | {"close"}
KST = ZoneInfo("Asia/Seoul")


class HarnessExitCode(IntEnum):
    """Stable process result codes for the operator CLI."""

    PASS = 0
    PREFLIGHT_BLOCKED = 2
    AUTH_FAILED = 3
    READ_FAILED = 4
    SECRET_LEAK = 5
    CONTRACT_MISMATCH = 6


class HarnessFailure(RuntimeError):
    """Safe, normalized failure information; never contains provider payloads."""

    def __init__(
        self,
        *,
        exit_code: HarnessExitCode,
        operation: str,
        category: str,
        safe_next_action: str,
        http_status: int | None = None,
        rt_cd: str | None = None,
        msg_cd: str | None = None,
        secret_scan_text: str = "",
    ) -> None:
        self.exit_code = exit_code
        self.operation = operation
        self.category = category
        self.safe_next_action = safe_next_action
        self.http_status = http_status
        self.rt_cd = rt_cd
        self.msg_cd = msg_cd
        self.secret_scan_text = secret_scan_text
        super().__init__(category)

    def render(self) -> str:
        """Render only the reviewed error allowlist."""

        fields = [f"operation={self.operation}", f"category={self.category}"]
        if self.http_status is not None:
            fields.append(f"HTTP_STATUS={self.http_status}")
        if self.rt_cd is not None:
            fields.append(f"rt_cd={self.rt_cd}")
        if self.msg_cd is not None:
            fields.append(f"msg_cd={self.msg_cd}")
        fields.append(f"safe_next_action={self.safe_next_action}")
        return "\n".join(fields)


@dataclass(frozen=True, slots=True)
class OperatorRateProfile:
    """Transport limits plus the operator's source and confirmation date."""

    profile: KISPaperRateLimitProfile
    source: str
    confirmed_date: date
    explicitly_configured: bool = False


@dataclass(frozen=True, slots=True)
class PreflightReport:
    """Validated offline inputs needed before an authenticated sequence."""

    repo_root: Path
    runtime_git_sha: str
    paper_account_scope_id: str
    evidence_path: Path
    rate_profile: OperatorRateProfile


@dataclass(frozen=True, slots=True)
class HarnessRunResult:
    """Sanitized process result; evidence rows remain in the evidence file."""

    exit_code: HarnessExitCode
    console_output: str
    operations_completed: tuple[str, ...] = ()
    evidence_written: bool = False


def generate_scope_id() -> str:
    """Return one lowercase, random UUIDv4 scope identifier."""

    from uuid import uuid4

    return str(uuid4())


def validate_scope_id(value: str) -> str:
    """Require a canonical lowercase UUIDv4, never an account-like value."""

    from uuid import UUID

    if not isinstance(value, str) or re.fullmatch(r"[0-9]{8}(?:[- ]?[0-9]{2})?", value):
        raise ValueError("paper_account_scope_id must be a canonical lowercase UUIDv4")
    try:
        parsed = UUID(value)
    except (TypeError, ValueError):
        raise ValueError("paper_account_scope_id must be a canonical lowercase UUIDv4") from None
    if parsed.version != 4 or str(parsed) != value:
        raise ValueError("paper_account_scope_id must be a canonical lowercase UUIDv4")
    return value


def build_rate_profile(
    *,
    rest_min_interval_seconds: float,
    token_min_interval_seconds: float,
    read_retry_delay_seconds: float,
    rate_limit_retry_delay_seconds: float,
    max_retry_after_seconds: float,
    source: str,
    confirmed_date: str,
    today_kst: date | None = None,
) -> OperatorRateProfile:
    """Construct the transport profile only from explicit operator values."""

    durations = (
        rest_min_interval_seconds,
        token_min_interval_seconds,
        read_retry_delay_seconds,
        rate_limit_retry_delay_seconds,
        max_retry_after_seconds,
    )
    if any(
        isinstance(value, bool)
        or not isinstance(value, (int, float))
        or (isinstance(value, float) and not math.isfinite(value))
        for value in durations
    ):
        raise _blocked(
            "rate_profile",
            "RATE_PROFILE_INVALID",
            "Provide finite, positive seconds within the supported duration bounds.",
        )
    if any(value <= 0 for value in durations):
        raise _blocked(
            "rate_profile",
            "RATE_PROFILE_INVALID",
            "Provide finite, positive seconds within the supported duration bounds.",
        )
    if not isinstance(source, str) or not source.strip() or len(source.strip()) > 128:
        raise _blocked(
            "rate_profile", "RATE_PROFILE_INVALID", "Provide a non-secret profile source."
        )
    if not isinstance(confirmed_date, str):
        raise _blocked(
            "rate_profile", "RATE_PROFILE_INVALID", "Provide a YYYY-MM-DD confirmation date."
        )
    try:
        parsed_date = date.fromisoformat(confirmed_date)
    except ValueError:
        raise _blocked(
            "rate_profile", "RATE_PROFILE_INVALID", "Provide a YYYY-MM-DD confirmation date."
        ) from None
    if parsed_date.isoformat() != confirmed_date or parsed_date > (
        today_kst or datetime.now(KST).date()
    ):
        raise _blocked(
            "rate_profile", "RATE_PROFILE_INVALID", "Use a valid, non-future confirmation date."
        )
    try:
        rate_limit_retry_delay = timedelta(seconds=rate_limit_retry_delay_seconds)
        profile = KISPaperRateLimitProfile(
            rest_min_interval=timedelta(seconds=rest_min_interval_seconds),
            token_min_interval=timedelta(seconds=token_min_interval_seconds),
            read_retry_delay=timedelta(seconds=read_retry_delay_seconds),
            rate_limit_retry_delay=rate_limit_retry_delay,
            max_retry_after=timedelta(seconds=max_retry_after_seconds),
        )
    except (OverflowError, TypeError, ValueError):
        raise _blocked(
            "rate_profile", "RATE_PROFILE_INVALID", "Review all rate-profile durations."
        ) from None
    if any(
        duration <= timedelta(0)
        for duration in (
            profile.rest_min_interval,
            profile.token_min_interval,
            profile.read_retry_delay,
            rate_limit_retry_delay,
            profile.max_retry_after,
        )
    ):
        # timedelta rounds sub-microsecond positive values down to zero.
        raise _blocked(
            "rate_profile",
            "RATE_PROFILE_INVALID",
            "Provide positive durations representable by the transport.",
        )
    return OperatorRateProfile(
        profile=profile,
        source=source.strip(),
        confirmed_date=parsed_date,
        explicitly_configured=True,
    )


def offline_preflight(
    *,
    settings: Settings,
    paper_account_scope_id: str,
    evidence_path: str | Path,
    rate_profile: OperatorRateProfile | None,
    repo_root: str | Path | None = None,
    transport_type: type[Any] = KISPaperReadTransport,
) -> PreflightReport:
    """Check configuration and source state without creating a client or making requests."""

    if settings.app_env is not AppEnvironment.PAPER:
        raise _blocked(
            "preflight",
            "APP_ENV_MUST_BE_PAPER",
            "Set APP_ENV=PAPER in the ignored local environment file.",
        )
    if settings.trading_mode is not TradingMode.PAPER:
        raise _blocked("preflight", "TRADING_MODE_MUST_BE_PAPER", "Set TRADING_MODE=PAPER.")
    if settings.trading_enabled or settings.live_trading_enabled:
        raise _blocked(
            "preflight", "TRADING_GUARD_MUST_REMAIN_FALSE", "Keep all trading guards false."
        )
    if not settings.kis_paper_transport_enabled:
        raise _blocked(
            "preflight", "READ_TRANSPORT_DISABLED", "Set KIS_PAPER_TRANSPORT_ENABLED=true."
        )
    credentials = (
        settings.kis_paper_app_key,
        settings.kis_paper_app_secret,
        settings.kis_paper_account_number,
        settings.kis_paper_account_product_code,
    )
    if any(value is None or not value.get_secret_value().strip() for value in credentials):
        raise _blocked(
            "preflight", "PAPER_CREDENTIALS_MISSING", "Provide all four PAPER values locally."
        )
    try:
        checked_scope = validate_scope_id(paper_account_scope_id)
    except ValueError:
        raise _blocked(
            "preflight", "ACCOUNT_SCOPE_INVALID", "Generate and pass a lowercase UUIDv4 scope ID."
        ) from None
    if rate_profile is None:
        raise _blocked(
            "preflight", "RATE_PROFILE_MISSING", "Provide every explicit rate-profile input."
        )
    if not isinstance(rate_profile.profile, KISPaperRateLimitProfile):
        raise _blocked(
            "preflight", "RATE_PROFILE_INVALID", "Provide a valid explicit rate profile."
        )
    if not rate_profile.explicitly_configured:
        raise _blocked(
            "preflight", "RATE_PROFILE_INVALID", "Provide every explicit rate-profile duration."
        )
    rate_limit_retry_delay = rate_profile.profile.rate_limit_retry_delay
    if rate_limit_retry_delay is None:
        raise _blocked(
            "preflight", "RATE_PROFILE_INVALID", "Provide every explicit rate-profile duration."
        )
    durations = (
        rate_profile.profile.rest_min_interval,
        rate_profile.profile.token_min_interval,
        rate_profile.profile.read_retry_delay,
        rate_limit_retry_delay,
        rate_profile.profile.max_retry_after,
    )
    if any(
        not isinstance(duration, timedelta) or duration <= timedelta(0) for duration in durations
    ):
        raise _blocked(
            "preflight",
            "RATE_PROFILE_INVALID",
            "Provide finite, positive rate-profile durations within the supported bounds.",
        )
    if not rate_profile.source or not rate_profile.source.strip():
        raise _blocked("preflight", "RATE_PROFILE_INVALID", "Provide a non-secret profile source.")
    if not isinstance(rate_profile.confirmed_date, date) or isinstance(
        rate_profile.confirmed_date, datetime
    ):
        raise _blocked("preflight", "RATE_PROFILE_INVALID", "Provide a profile confirmation date.")
    if (
        not rate_profile.source.strip()
        or len(rate_profile.source.strip()) > 128
        or rate_profile.confirmed_date > datetime.now(KST).date()
    ):
        raise _blocked(
            "preflight", "RATE_PROFILE_INVALID", "Review the profile source and confirmation date."
        )
    if not _read_only_transport_type(transport_type):
        raise _blocked(
            "preflight",
            "READ_ONLY_CAPABILITY_CHECK_FAILED",
            "Review the read transport capability.",
        )

    root = (
        Path(repo_root).resolve() if repo_root is not None else Path(__file__).resolve().parents[2]
    )
    head = _git_value(root, "rev-parse", "--verify", "HEAD")
    if settings.git_sha == "unknown-local" or settings.git_sha != head:
        raise _blocked(
            "preflight", "RUNTIME_SHA_MISMATCH", "Set GIT_SHA to the reviewed checkout HEAD."
        )
    status = _git_value(root, "status", "--porcelain", "--untracked-files=all")
    if status:
        raise _blocked(
            "preflight", "SOURCE_CHECKOUT_DIRTY", "Commit or remove source changes before running."
        )
    _git_value(root, "check-ignore", "--quiet", "--", ".env")

    resolved_evidence_path = Path(evidence_path).expanduser().resolve()
    if resolved_evidence_path.suffix.casefold() != ".jsonl":
        raise _blocked(
            "preflight", "EVIDENCE_PATH_INVALID", "Choose an explicit .jsonl evidence path."
        )
    if resolved_evidence_path == root or resolved_evidence_path.is_relative_to(root):
        raise _blocked(
            "preflight",
            "EVIDENCE_PATH_IN_REPOSITORY",
            "Choose a JSONL path outside the repository.",
        )
    if resolved_evidence_path.exists():
        raise _blocked("preflight", "EVIDENCE_PATH_EXISTS", "Choose a new JSONL evidence path.")
    candidate_metadata = json.dumps(
        {
            "runtime_git_sha": head,
            "paper_account_scope_id": checked_scope,
            "rate_profile_source": rate_profile.source,
            "rate_profile_confirmed_date": rate_profile.confirmed_date.isoformat(),
        },
        ensure_ascii=True,
        separators=(",", ":"),
    )
    if scan_secret_leaks(
        console_summary="OFFLINE_PREFLIGHT=PASS",
        evidence_content=candidate_metadata,
        normalized_errors=(),
        secret_values=_runtime_secrets(settings),
    ):
        raise HarnessFailure(
            exit_code=HarnessExitCode.SECRET_LEAK,
            operation="secret_scan",
            category="SECRET_LEAK",
            safe_next_action=(
                "Remove secret values from operator metadata and review local configuration."
            ),
        )
    return PreflightReport(
        repo_root=root,
        runtime_git_sha=head,
        paper_account_scope_id=checked_scope,
        evidence_path=resolved_evidence_path,
        rate_profile=rate_profile,
    )


def scan_secret_leaks(
    *,
    console_summary: str,
    evidence_content: str,
    normalized_errors: Sequence[str],
    secret_values: Sequence[str],
) -> bool:
    """Return whether a current secret appears in any content that could be emitted."""

    texts = (console_summary, evidence_content, *normalized_errors)
    for secret in secret_values:
        if not secret:
            continue
        for content in texts:
            if len(secret) >= 4 and secret in content:
                return True
            if len(secret) < 4 and _short_secret_is_exposed(secret, content):
                return True
    return False


def secret_leak_failure_output(secret_values: Sequence[str]) -> str:
    """Return a generic leak marker only if it cannot itself expose a secret."""

    marker = "SECRET_LEAK_SCAN=FAIL"
    if scan_secret_leaks(
        console_summary=marker,
        evidence_content="",
        normalized_errors=(),
        secret_values=secret_values,
    ):
        return ""
    return marker


def run_read_sequence(
    *,
    settings: Settings,
    transport: KISPaperReadTransport,
    paper_account_scope_id: str,
    evidence_path: str | Path,
    rate_profile: OperatorRateProfile | None,
    history_date: date,
    skip_buy_availability: bool,
    buy_pdno: str | None = None,
    buy_query_price_krw: int | None = None,
    repo_root: str | Path | None = None,
    transport_type: type[Any] = KISPaperReadTransport,
    now_utc: datetime | None = None,
) -> HarnessRunResult:
    """Run TOKEN → BALANCE → optional availability → all-page history, stopping on first failure."""

    error: HarnessFailure | None = None
    try:
        report = offline_preflight(
            settings=settings,
            paper_account_scope_id=paper_account_scope_id,
            evidence_path=evidence_path,
            rate_profile=rate_profile,
            repo_root=repo_root,
            transport_type=transport_type,
        )
    except HarnessFailure as exc:
        return _result_for_failure(exc, settings=settings)

    now = now_utc or datetime.now(UTC)
    if now.tzinfo is None or now.utcoffset() is None:
        return _result_for_failure(
            _blocked("preflight", "CLOCK_INVALID", "Use a timezone-aware system clock."),
            settings=settings,
        )
    if not isinstance(history_date, date) or isinstance(history_date, datetime):
        return _result_for_failure(
            _blocked("preflight", "HISTORY_DATE_INVALID", "Provide an explicit bounded KST date."),
            settings=settings,
        )
    if not query_date_is_within_provider_window(order_date=history_date, now=now):
        return _result_for_failure(
            _blocked(
                "preflight",
                "HISTORY_DATE_OUT_OF_RANGE",
                "Choose a date in the supported KST window.",
            ),
            settings=settings,
        )
    if skip_buy_availability:
        if buy_pdno is not None or buy_query_price_krw is not None:
            return _result_for_failure(
                _blocked(
                    "preflight",
                    "BUY_QUERY_OPTIONS_CONFLICT",
                    "Use the explicit skip or provide PDNO and price.",
                ),
                settings=settings,
            )
    elif (
        not isinstance(buy_pdno, str)
        or not buy_pdno.strip()
        or type(buy_query_price_krw) is not int
        or buy_query_price_krw <= 0
    ):
        return _result_for_failure(
            _blocked(
                "preflight",
                "BUY_QUERY_INPUT_REQUIRED",
                "Provide operator-selected PDNO and a positive query price.",
            ),
            settings=settings,
        )
    if not isinstance(transport, KISPaperReadTransport):
        return _result_for_failure(
            _blocked(
                "preflight", "READ_TRANSPORT_INVALID", "Use the reviewed KIS PAPER read transport."
            ),
            settings=settings,
        )

    secrets = _runtime_secrets(settings)
    evidence_lines: list[str] = []
    normalized_errors: list[str] = []
    operations: list[str] = []
    access_token: SecretStr | None = None

    try:
        token_contract = transport.acquire_token()
        if not isinstance(token_contract, KISTokenContract):
            raise _contract_failure("token")
        access_token = token_contract.access_token
        if not isinstance(access_token, SecretStr) or not access_token.get_secret_value().strip():
            raise _contract_failure("token")
        secrets = _runtime_secrets(settings, access_token.get_secret_value())
        _append_record(
            evidence_lines,
            _evidence_record(
                transport=transport,
                operation="TOKEN",
                outcome="SUCCESS",
                report=report,
            ),
            secrets=secrets,
            normalized_errors=normalized_errors,
        )
        operations.append("TOKEN")
    except Exception as exc:
        if isinstance(exc, HarnessFailure):
            error = exc
        else:
            error = _transport_failure("token", exc, transport)
        return _complete_run(
            report=report,
            settings=settings,
            transport=transport,
            operations=operations,
            evidence_lines=evidence_lines,
            normalized_errors=normalized_errors,
            error=error,
            secrets=secrets,
        )

    balance_query = KISPaperBalanceQuery(paper_account_scope_id=report.paper_account_scope_id)
    try:
        balance = transport.balance(balance_query, access_token)
        _validate_balance_response(balance)
        _append_record(
            evidence_lines,
            _evidence_record(
                transport=transport,
                operation="BALANCE",
                outcome="SUCCESS",
                report=report,
            ),
            secrets=secrets,
            normalized_errors=normalized_errors,
        )
        operations.append("BALANCE")
    except Exception as exc:
        error = (
            exc
            if isinstance(exc, HarnessFailure)
            else _normalized_read_failure("balance", exc, transport)
        )
        return _complete_run(
            report=report,
            settings=settings,
            transport=transport,
            operations=operations,
            evidence_lines=evidence_lines,
            normalized_errors=normalized_errors,
            error=error,
            secrets=secrets,
        )

    if not skip_buy_availability:
        assert buy_pdno is not None and buy_query_price_krw is not None
        buy_query = KISPaperBuyAvailabilityQuery(
            paper_account_scope_id=report.paper_account_scope_id,
            pdno=buy_pdno,
            query_price_krw=buy_query_price_krw,
            ord_dvsn="00",
        )
        try:
            availability = transport.buy_preflight(buy_query, access_token)
            _validate_buy_availability_response(availability)
            _append_record(
                evidence_lines,
                _evidence_record(
                    transport=transport,
                    operation="BUY_AVAILABILITY",
                    outcome="SUCCESS",
                    report=report,
                ),
                secrets=secrets,
                normalized_errors=normalized_errors,
            )
            operations.append("BUY_AVAILABILITY")
        except Exception as exc:
            error = (
                exc
                if isinstance(exc, HarnessFailure)
                else _normalized_read_failure("buy_availability", exc, transport)
            )
            return _complete_run(
                report=report,
                settings=settings,
                transport=transport,
                operations=operations,
                evidence_lines=evidence_lines,
                normalized_errors=normalized_errors,
                error=error,
                secrets=secrets,
            )

    context = KISExecutionContext(
        paper_account_scope_id=report.paper_account_scope_id,
        trading_date_kst=history_date,
    )
    try:
        rows, _page_count = read_all_order_query_rows(
            transport=transport,
            access_token=access_token,
            context=context,
        )
        # Normalized order rows are intentionally discarded before evidence is produced.
        del rows
        _append_record(
            evidence_lines,
            _evidence_record(
                transport=transport,
                operation="ORDER_HISTORY",
                outcome="SUCCESS",
                report=report,
            ),
            secrets=secrets,
            normalized_errors=normalized_errors,
        )
        operations.append("ORDER_HISTORY")
    except Exception as exc:
        error = _normalized_read_failure("order_history", exc, transport)
        return _complete_run(
            report=report,
            settings=settings,
            transport=transport,
            operations=operations,
            evidence_lines=evidence_lines,
            normalized_errors=normalized_errors,
            error=error,
            secrets=secrets,
        )

    return _complete_run(
        report=report,
        settings=settings,
        transport=transport,
        operations=operations,
        evidence_lines=evidence_lines,
        normalized_errors=normalized_errors,
        error=None,
        secrets=secrets,
    )


def _complete_run(
    *,
    report: PreflightReport,
    settings: Settings,
    transport: KISPaperReadTransport,
    operations: Sequence[str],
    evidence_lines: list[str],
    normalized_errors: list[str],
    error: HarnessFailure | None,
    secrets: Sequence[str],
) -> HarnessRunResult:
    if error is not None and error.exit_code is HarnessExitCode.SECRET_LEAK:
        return HarnessRunResult(
            exit_code=HarnessExitCode.SECRET_LEAK,
            console_output=secret_leak_failure_output(secrets),
            operations_completed=tuple(operations),
        )
    if error is not None:
        normalized_errors.append(error.render())
        if error.secret_scan_text:
            normalized_errors.append(error.secret_scan_text)
        if error.operation in {"token", "balance", "buy_availability", "order_history"}:
            operation_name = {
                "token": "TOKEN",
                "balance": "BALANCE",
                "buy_availability": "BUY_AVAILABILITY",
                "order_history": "ORDER_HISTORY",
            }[error.operation]
            evidence_lines.append(
                _serialize_record(
                    _evidence_record(
                        transport=transport,
                        operation=operation_name,
                        outcome=error.category,
                        report=report,
                        http_status=error.http_status,
                        rt_cd=error.rt_cd,
                        msg_cd=error.msg_cd,
                    )
                )
            )
    output = (
        "READONLY_CONNECTIVITY_HARNESS=PASS"
        if error is None
        else "READONLY_CONNECTIVITY_HARNESS=FAIL\n" + error.render()
    )
    output += "\nSECRET_LEAK_SCAN=PASS"
    evidence_lines = [_sanitize_evidence_line(line) for line in evidence_lines]
    evidence_content = "".join(f"{line}\n" for line in evidence_lines)
    if scan_secret_leaks(
        console_summary=output,
        evidence_content=evidence_content,
        normalized_errors=normalized_errors,
        secret_values=secrets,
    ):
        return HarnessRunResult(
            exit_code=HarnessExitCode.SECRET_LEAK,
            console_output=secret_leak_failure_output(secrets),
            operations_completed=tuple(operations),
        )
    try:
        report.evidence_path.parent.mkdir(parents=True, exist_ok=True)
        with report.evidence_path.open("x", encoding="utf-8", newline="\n") as stream:
            stream.write(evidence_content)
    except (OSError, FileExistsError):
        file_error = HarnessFailure(
            exit_code=HarnessExitCode.READ_FAILED,
            operation="evidence",
            category="EVIDENCE_WRITE_FAILED",
            safe_next_action="Choose a writable, unused JSONL path outside the repository.",
        )
        return _result_for_failure(file_error, settings=settings, operations=operations)
    return HarnessRunResult(
        exit_code=HarnessExitCode.PASS if error is None else error.exit_code,
        console_output=output,
        operations_completed=tuple(operations),
        evidence_written=bool(evidence_lines),
    )


def _append_record(
    evidence_lines: list[str],
    record: dict[str, object],
    *,
    secrets: Sequence[str],
    normalized_errors: Sequence[str],
) -> None:
    line = _serialize_record(record)
    content = "".join(f"{item}\n" for item in (*evidence_lines, line))
    if scan_secret_leaks(
        console_summary="READONLY_CONNECTIVITY_HARNESS=RUNNING",
        evidence_content=content,
        normalized_errors=normalized_errors,
        secret_values=secrets,
    ):
        raise HarnessFailure(
            exit_code=HarnessExitCode.SECRET_LEAK,
            operation="secret_scan",
            category="SECRET_LEAK",
            safe_next_action=(
                "Remove the affected output and review the local secret configuration."
            ),
        )
    rt_cd = record["rt_cd"]
    msg_cd = record["msg_cd"]
    if (rt_cd is not None and not _PROVIDER_CODE.fullmatch(str(rt_cd))) or (
        msg_cd is not None and not _PROVIDER_CODE.fullmatch(str(msg_cd))
    ):
        raise _contract_failure(str(record["operation"]).casefold())
    evidence_lines.append(line)


def _evidence_record(
    *,
    transport: KISPaperReadTransport,
    operation: str,
    outcome: str,
    report: PreflightReport,
    http_status: int | None = None,
    rt_cd: str | None = None,
    msg_cd: str | None = None,
) -> dict[str, object]:
    evidence = getattr(transport, "last_evidence", None)
    timestamp = datetime.now(UTC)
    latency_ms: int | None = None
    if evidence is not None:
        if not isinstance(evidence, KISPaperReadEvidence):
            raise _contract_failure(operation.casefold())
        if evidence.timestamp.tzinfo is None or evidence.timestamp.utcoffset() is None:
            raise _contract_failure(operation.casefold())
        expected_operation = operation.casefold()
        if evidence.operation != expected_operation:
            raise _contract_failure(operation.casefold())
        if outcome == "SUCCESS" and evidence.outcome is not KISPaperOutcome.SUCCESS:
            raise _contract_failure(operation.casefold())
        if (
            operation != "TOKEN"
            and evidence.paper_account_scope_id != report.paper_account_scope_id
        ):
            raise _contract_failure(operation.casefold())
        timestamp = evidence.timestamp.astimezone(UTC)
        latency_ms = evidence.latency_ms
        if type(evidence.http_status) is int:
            http_status = evidence.http_status
        rt_cd = evidence.rt_cd
        msg_cd = evidence.msg_cd
    if http_status is not None and (type(http_status) is not int or not 100 <= http_status <= 599):
        raise _contract_failure(operation.casefold())
    if latency_ms is not None and (type(latency_ms) is not int or latency_ms < 0):
        raise _contract_failure(operation.casefold())
    return {
        "timestamp_utc": timestamp.isoformat().replace("+00:00", "Z"),
        "operation": operation,
        "runtime_git_sha": report.runtime_git_sha,
        "http_status": http_status,
        "rt_cd": rt_cd,
        "msg_cd": msg_cd,
        "latency_ms": latency_ms if latency_ms is not None else 0,
        "normalized_outcome": outcome,
        "paper_account_scope_id": report.paper_account_scope_id,
        "rate_profile_source": report.rate_profile.source,
        "rate_profile_confirmed_date": report.rate_profile.confirmed_date.isoformat(),
    }


def _serialize_record(record: dict[str, object]) -> str:
    if tuple(record) != _ALLOWED_EVIDENCE_FIELDS:
        raise ValueError("evidence does not match the reviewed allowlist")
    return json.dumps(record, ensure_ascii=True, separators=(",", ":"))


def _sanitize_evidence_line(line: str) -> str:
    try:
        record = json.loads(line)
    except json.JSONDecodeError:
        raise _contract_failure("evidence") from None
    if not isinstance(record, dict) or tuple(record) != _ALLOWED_EVIDENCE_FIELDS:
        raise _contract_failure("evidence")
    for field in ("rt_cd", "msg_cd"):
        value = record[field]
        if value is not None and (
            not isinstance(value, str) or not _PROVIDER_CODE.fullmatch(value)
        ):
            record[field] = None
    return _serialize_record(record)


def _validate_success_envelope(value: object) -> Mapping[str, object]:
    if not isinstance(value, Mapping) or value.get("rt_cd") != "0":
        raise KISProviderContractError("provider success envelope is malformed")
    return value


def _validate_balance_response(value: object) -> None:
    body = _validate_success_envelope(value)
    rows = body.get("output1")
    summary = body.get("output2")
    if not isinstance(rows, list) or not isinstance(summary, Mapping):
        raise KISProviderContractError("balance response structure is malformed")
    for row in rows:
        if not isinstance(row, Mapping):
            raise KISProviderContractError("balance row is malformed")
        _provider_text(row.get("pdno"))
        _provider_uint(row.get("hldg_qty"))
        _provider_uint(row.get("ord_psbl_qty"))
    _provider_uint(summary.get("dnca_tot_amt"))
    _provider_uint(summary.get("tot_evlu_amt"))


def _validate_buy_availability_response(value: object) -> None:
    body = _validate_success_envelope(value)
    output = body.get("output")
    if isinstance(output, list):
        if len(output) != 1:
            raise KISProviderContractError("buy-availability output is malformed")
        output = output[0]
    if not isinstance(output, Mapping):
        raise KISProviderContractError("buy-availability output is malformed")
    _provider_uint(output.get("nrcvb_buy_amt"))


def _provider_text(value: object) -> None:
    if not isinstance(value, str) or not value.strip() or value != value.strip():
        raise KISProviderContractError("provider text field is malformed")


def _provider_uint(value: object) -> None:
    if not isinstance(value, str) or not _UNSIGNED_DECIMAL.fullmatch(value):
        raise KISProviderContractError("provider amount field is malformed")


def _normalized_read_failure(
    operation: str,
    error: Exception,
    transport: KISPaperReadTransport,
) -> HarnessFailure:
    if isinstance(error, HarnessFailure):
        return error
    if isinstance(error, KISPaperTransportError):
        category = error.category.value
        if error.category is KISPaperOutcome.MALFORMED_RESPONSE:
            category = "CONTRACT_MISMATCH"
            exit_code = HarnessExitCode.CONTRACT_MISMATCH
        else:
            exit_code = HarnessExitCode.READ_FAILED
        safe_action = "Review the sanitized provider status and retry only after operator review."
        return HarnessFailure(
            exit_code=exit_code,
            operation=operation,
            category=category,
            http_status=error.http_status,
            rt_cd=_safe_provider_code(error.rt_cd),
            msg_cd=_safe_provider_code(error.msg_cd),
            safe_next_action=safe_action,
            secret_scan_text=str(error),
        )
    evidence = getattr(transport, "last_evidence", None)
    status = evidence.http_status if isinstance(evidence, KISPaperReadEvidence) else None
    rt_cd = evidence.rt_cd if isinstance(evidence, KISPaperReadEvidence) else None
    msg_cd = evidence.msg_cd if isinstance(evidence, KISPaperReadEvidence) else None
    if isinstance(error, KISProviderContractError) or isinstance(error, (TypeError, ValueError)):
        return HarnessFailure(
            exit_code=HarnessExitCode.CONTRACT_MISMATCH,
            operation=operation,
            category="CONTRACT_MISMATCH",
            http_status=status,
            rt_cd=_safe_provider_code(rt_cd),
            msg_cd=_safe_provider_code(msg_cd),
            safe_next_action="Review the pinned provider response contract before another read.",
            secret_scan_text=str(error),
        )
    return HarnessFailure(
        exit_code=HarnessExitCode.READ_FAILED,
        operation=operation,
        category="READ_FAILED",
        http_status=status,
        rt_cd=_safe_provider_code(rt_cd),
        msg_cd=_safe_provider_code(msg_cd),
        safe_next_action="Review local connectivity and the sanitized status before retrying.",
        secret_scan_text=str(error),
    )


def _transport_failure(
    operation: str,
    error: Exception,
    transport: KISPaperReadTransport,
) -> HarnessFailure:
    if isinstance(error, KISPaperTransportError):
        malformed = error.category is KISPaperOutcome.MALFORMED_RESPONSE
        return HarnessFailure(
            exit_code=(
                HarnessExitCode.CONTRACT_MISMATCH if malformed else HarnessExitCode.AUTH_FAILED
            ),
            operation=operation,
            category="CONTRACT_MISMATCH" if malformed else error.category.value,
            http_status=error.http_status,
            rt_cd=_safe_provider_code(error.rt_cd),
            msg_cd=_safe_provider_code(error.msg_cd),
            safe_next_action=(
                "Review PAPER authentication configuration and the sanitized provider status."
            ),
            secret_scan_text=str(error),
        )
    return _normalized_read_failure(operation, error, transport)


def _contract_failure(operation: str) -> HarnessFailure:
    return HarnessFailure(
        exit_code=HarnessExitCode.CONTRACT_MISMATCH,
        operation=operation,
        category="CONTRACT_MISMATCH",
        safe_next_action="Review the pinned provider response contract before another read.",
    )


def _result_for_failure(
    error: HarnessFailure,
    *,
    settings: Settings,
    operations: Sequence[str] = (),
) -> HarnessRunResult:
    secrets = _runtime_secrets(settings)
    if error.exit_code is HarnessExitCode.SECRET_LEAK:
        return HarnessRunResult(
            exit_code=HarnessExitCode.SECRET_LEAK,
            console_output=secret_leak_failure_output(secrets),
            operations_completed=tuple(operations),
        )
    error_text = error.render()
    normalized_errors = [error_text]
    if error.secret_scan_text:
        normalized_errors.append(error.secret_scan_text)
    output = (
        "READONLY_CONNECTIVITY_HARNESS=FAIL\n"
        + error_text
        + "\nSECRET_LEAK_SCAN=PASS"
    )
    if scan_secret_leaks(
        console_summary=output,
        evidence_content="",
        normalized_errors=normalized_errors,
        secret_values=secrets,
    ):
        return HarnessRunResult(
            exit_code=HarnessExitCode.SECRET_LEAK,
            console_output=secret_leak_failure_output(secrets),
            operations_completed=tuple(operations),
        )
    return HarnessRunResult(
        exit_code=error.exit_code,
        console_output=output,
        operations_completed=tuple(operations),
    )

def _runtime_secrets(settings: Settings, access_token: str | None = None) -> tuple[str, ...]:
    values = (
        settings.kis_paper_app_key,
        settings.kis_paper_app_secret,
        settings.kis_paper_account_number,
        settings.kis_paper_account_product_code,
        settings.database_url,
    )
    secrets = [value.get_secret_value() for value in values if value is not None]
    if access_token:
        secrets.append(access_token)
    return tuple(secrets)


def _short_secret_is_exposed(secret: str, content: str) -> bool:
    """Check short values as complete fields to avoid date/hash substring collisions."""

    if not secret:
        return False
    lines = content.splitlines()
    for line in lines:
        if not line.startswith("{"):
            continue
        try:
            item = json.loads(line)
        except json.JSONDecodeError:
            continue
        if not isinstance(item, dict):
            continue
        for key, value in item.items():
            if key in {"timestamp_utc", "runtime_git_sha", "paper_account_scope_id"}:
                continue
            if isinstance(value, str) and secret in value:
                return True
    non_json_content = "\n".join(line for line in lines if not line.startswith("{"))
    return bool(re.search(rf"(?<![A-Za-z0-9]){re.escape(secret)}(?![A-Za-z0-9])", non_json_content))


def _safe_provider_code(value: object) -> str | None:
    return value if isinstance(value, str) and _PROVIDER_CODE.fullmatch(value) else None


def _read_only_transport_type(transport_type: object) -> bool:
    if not inspect.isclass(transport_type):
        return False
    methods = {
        name
        for name, member in inspect.getmembers(transport_type, predicate=callable)
        if not name.startswith("_")
    }
    return _READ_METHODS <= methods and methods <= _ALLOWED_REAL_TRANSPORT_METHODS


def _git_value(root: Path, *arguments: str) -> str:
    try:
        result = subprocess.run(
            ["git", "-C", str(root), *arguments],
            check=False,
            capture_output=True,
            text=True,
            encoding="utf-8",
        )
    except OSError:
        raise _blocked(
            "preflight", "GIT_CHECK_FAILED", "Run preflight from a reviewed Git checkout."
        ) from None
    if result.returncode != 0:
        raise _blocked(
            "preflight", "GIT_CHECK_FAILED", "Run preflight from a reviewed Git checkout."
        )
    return result.stdout.strip()


def _blocked(operation: str, category: str, next_action: str) -> HarnessFailure:
    return HarnessFailure(
        exit_code=HarnessExitCode.PREFLIGHT_BLOCKED,
        operation=operation,
        category=category,
        safe_next_action=next_action,
    )
