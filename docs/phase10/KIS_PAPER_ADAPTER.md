# Phase 10 KIS PAPER Adapter — bounded acceptance

Status: `PASS`
Result grade: `BOUNDED_KIS_PAPER_ADAPTER_SIMULATION`
`SPEC_AUTHORITY=OFFICIAL_KIS_EXCEL`
Provider authority: official [KIS Developers](https://apiportal.koreainvestment.com/) domestic-stock API Excel contract, confirmed for this package on **2026-09-27**. The provider workbook is not committed (`PROVIDER_SPEC_FILE_COMMITTED=NO`).

## Boundary

The order execution adapter remains **fake-only**. A separate Stage A `RealKISPaperReadOnlyTransport` now contains real HTTP code for token acquisition, balance, buy-availability, and daily order-history reads; it is default-disabled and has no order submission method. No KIS HTTP request has been made. Fake submission and reconciliation behavior remains unchanged. The existing `trading_enabled`, `live_trading_enabled`, and `TradingMode.LIVE` guards are unchanged. `TRADING_CORE_READY=NO`, `PAPER_READY=NO`, `LIVE_READY=NO`, and `REAL_PAPER_CALL_ALLOWED=NO` remain.

Phase 9 stays the order, rights, and OMS state authority. Before a new attempt, the adapter reconstructs the exact persisted Phase 9 batch and calls `build_trading_batch` with that exact Portfolio and definition. Phase 9 replays Portfolio and current rights; the adapter verifies the same exact OMS order is returned. KIS code is isolated under `core/brokers/kis_paper/`.

## Stage A real PAPER read transport

`KISPaperReadTransport` describes token and read operations. `KISPaperSubmissionTransport` adds the simulation submission capability. `FakeKISPaperTransport` implements both; `RealKISPaperReadOnlyTransport` implements only the read capability. `KISPaperExecutionService` continues to accept the exact fake transport class and rejects the real transport before any HTTP call. There is no order-cash endpoint, `submit_order`, modify, cancel, or WebSocket implementation in the real transport.

The real transport can only be constructed when `APP_ENV=PAPER`, `KIS_PAPER_TRANSPORT_ENABLED=true`, all four explicit PAPER values are present, and the caller supplies a `KISPaperRateLimitProfile`. The supported environment values are `KIS_PAPER_APP_KEY`, `KIS_PAPER_APP_SECRET`, `KIS_PAPER_ACCOUNT_NUMBER` (8 digits), and `KIS_PAPER_ACCOUNT_PRODUCT_CODE` (2 digits). Legacy `KIS_APP_*`, `KIS_ACCOUNT_NUMBER`, and `KIS_LIVE_*` names are ignored. Secrets use `SecretStr`; account identity stays within the config and transport boundary. Normal research, backtest, and local startup do not require broker config. Constructing a transport performs no request.

The production client is pinned to `https://openapivts.koreainvestment.com:29443`, uses TLS verification, disables redirects and environment proxies, and has bounded connect/write/read/pool timeouts and one connection. HTTPX is a runtime dependency. Tests inject only `httpx.MockTransport`; CI does not make authenticated requests or require KIS credentials. No `verify=False`, base-URL override, or LIVE host configuration is exposed.

Token responses stay in memory. A synchronized single-flight cache uses the earliest of provider expiry, `expires_in`, and a 24-hour bound, minus a safety margin. Token issuance has a separate limiter; account reads share a serialized limiter. Both intervals and the transient retry delay come from the required explicit rate profile because the provider/account-specific limits still need confirmation. Reads have at most one bounded transient retry; HTTP 429 follows a bounded `Retry-After` or configured profile delay, and HTTP 401 can trigger one token refresh and one read retry. Token issuance is never automatically retried.

Read operations use `VTTC8434R` balance (`AFHR_FLPR_YN=N`, KRX scope), `VTTC8908R` buy availability, and `VTTC0081R` daily order history. Order history passes KIS `CTX_AREA_FK100` / `CTX_AREA_NK100` continuation context and preserves the provider's 15-row PAPER page bound. Results stay raw for the existing normalization boundary. Evidence and structured logs allow only timestamp, operation, HTTP status, `rt_cd`, `msg_cd`, latency, normalized outcome, and opaque `paper_account_scope_id`; raw bodies, provider messages, headers, tokens, full account identity, and credentials are excluded.

```text
PHASE_10_REAL_PAPER_READONLY_TRANSPORT_IMPLEMENTATION=PASS
IMPLEMENTATION_RESULT=LOCAL_CODE_READINESS_ONLY
REAL_KIS_READONLY_TRANSPORT_IMPLEMENTED=YES
REAL_KIS_CONNECTIVITY_VERIFIED=NO
KIS_AUTHENTICATED_CALL=NO
PAPER_EXECUTION=NO
REAL_ORDER_SUBMISSION_CODE_PRESENT=NO
PAPER_READY=NO
REAL_PAPER_CALL_ALLOWED=NO
```

Provider request fields follow the official [KIS domestic-stock examples](https://github.com/koreainvestment/open-trading-api/tree/main/examples_llm/domestic_stock); actual credential/account binding and provider connectivity remain unverified. User configuration and provider-specific rate-profile confirmation are still pending.

## Read-only connectivity harness

The operator harness is under `services/kis_paper_readonly/`. It provides offline `preflight`, `generate-scope-id`, and explicit `run-read-sequence` commands. Plain invocation performs no network request. Preflight requires PAPER-only environment and mode, disabled trading guards, all four PAPER values present, exact runtime SHA, clean tracked/untracked source state, ignored local `.env`, a lowercase UUIDv4 scope, an explicit rate profile with source/date metadata, a reviewed read-only transport surface, and a new JSONL evidence path outside the repository.

The authenticated command uses only `KISPaperReadTransport` methods and runs token, balance, optional operator-parameterized availability (`PDNO`, positive price, `ORD_DVSN=00`), then explicitly dated KST order history. The existing all-page order parser validates rows; zero rows is valid. Any failure stops later calls, and the harness adds no retries of its own. Its in-process leak scan checks console summary, candidate JSONL, and normalized errors against runtime secret values before output. The exact evidence field allowlist is documented in [KIS PAPER read-only connectivity](KIS_PAPER_READONLY_CONNECTIVITY.md).

Harness implementation and tests use synthetic credentials and `httpx.MockTransport`; no KIS call has been made. It does not import the execution service or submission transport and has no order, cancel, or modify CLI option. Evidence is file-only; no persistence or migration was added. Migration head remains `0012_phase10_kis_paper_adapter`.

```text
READONLY_CONNECTIVITY_HARNESS_READY=YES
REAL_KIS_CONNECTIVITY_VERIFIED=NO
KIS_AUTHENTICATED_CALL=NO
BROKER_CREDENTIALS_USED=NO
PAPER_EXECUTION=NO
REAL_PAPER_CALL_ALLOWED=NO
PAPER_READY=NO
LIVE_READY=NO
CI_REAL_KIS_CALL=NO
CI_KIS_SECRET_REQUIRED=NO
```

## Bounded V1 contract

- PAPER domestic cash equities, KOSPI/KOSDAQ, long only, KRX regular-session scope, serial single-order workflow.
- Cash-order endpoint: `/uapi/domestic-stock/v1/trading/order-cash`; PAPER REST base `https://openapivts.koreainvestment.com:29443`.
- Token contract: `POST /oauth2/tokenP`; the fake transport returns a synthetic token. The in-memory cache expires at the earliest provider expiry, `expires_in`, or 24 hours, with a 30-second safety margin. Tokens are not logged or persisted.
- BUY uses `VTTC0012U`; SELL uses `VTTC0011U`; order query uses `VTTC0081R`; balance uses `VTTC8434R`; buy preflight uses `VTTC8908R`.
- Orders use `ORD_DVSN="00"`, `EXCG_ID_DVSN_CD="KRX"`, and a positive explicit integer `ORD_UNPR`. Market, NXT, SOR, after-hours, margin/credit, short selling, modify, cancel, and WebSocket handling are outside scope.
- Phase 9 `reference_close_krw` is not used as an order price. The caller supplies `limit_price_krw`; the adapter enforces `quantity * limit_price_krw <= reference_notional_krw` and never resizes quantity.
- BUY preflight accepts `nrcvb_buy_amt` as its only cash authority. `max_buy_amt`, `max_buy_qty`, and `nrcvb_buy_qty` are not authorities. SELL preflight requires one matching `PDNO`, `requested_quantity <= ord_psbl_qty`, and `hldg_qty >= requested_quantity`.

## Attempt, acknowledgement, and UNKNOWN

The adapter persists one immutable attempt per exact OMS order before any fake submission call. Migration `0012_phase10_kis_paper_adapter` enforces that rule with a unique OMS-order key and exact OMS foreign key. Canonical attempt/reference rows include only a random UUIDv4 `paper_account_scope_id`; they do not include full account values, credentials, or tokens. Database triggers reject update and delete.

An accepted result requires provider `rt_cd == "0"` and nonblank `KRX_FWDG_ORD_ORGNO`, `ODNO`, and `ORD_TMD`. It is only an acknowledgement candidate, not fill completion. A clear provider failure maps to `REJECTED`. Timeout, connection ambiguity, malformed response, and success without complete identifiers map to `UNKNOWN`.

`UNKNOWN` never means `NOT_SUBMITTED`. The unique persisted attempt blocks a second invocation across restart; the API has no retry or resubmit method. Only exact REST reconciliation can resolve an OMS `UNKNOWN`. A zero match, multiple matches, malformed row, or unsupported cancel/asynchronous-reject state remains unresolved.

## REST query and Phase 9 integration

The fake daily query models pages of at most 15 `output1` rows and continuation, and limits query dates to the provider's most recent three calendar months in KST. Reconciliation reads every page before evaluating zero, one, or multiple matches. A known broker reference requires exact compatible date, branch/organization, ODNO, security, side, quantity, limit price, time, and KRX exchange. An UNKNOWN attempt without response identifiers can be correlated only when exactly one row matches every request field known before submission and its KST order time is strictly after the persisted attempt and no more than five minutes later. A pre-attempt row, zero matches, multiple matches, or a late match remains unresolved. The official query example's blank `cncl_yn` is accepted as blank; it is not coerced to an affirmative cancellation value.

Output1 maps `ord_qty`, `tot_ccld_qty`, `tot_ccld_amt`, `rmn_qty`, `rjct_qty`, `cncl_cfrm_qty`, `cncl_yn`, `avg_prvs`, `ord_dt`, `ord_gno_brno`, `odno`, and `orgn_odno`. Output2 aggregates are never treated as an individual order. A coherent zero fill maps to `ACKNOWLEDGED`, an intermediate fill to `PARTIALLY_FILLED`, a complete fill to `FILLED`, and a proven terminal full rejection to `REJECTED`. Impossible totals, cancellation evidence, and unrepresentable asynchronous rejection stay unresolved.

The KIS adapter returns normalized evidence. The orchestration service delegates event append and persisted-order reconciliation to Phase 9; it does not write OMS state directly. No broker-side atomicity is claimed across orders. Phase 9 batch grouping remains internal risk grouping only.

## Readiness

```text
PHASE_10_KIS_PAPER_ADAPTER_ACCEPTANCE=PASS
PHASE_10_KIS_PAPER_ADAPTER_STATUS=PASS
PHASE_10_KIS_PAPER_ADAPTER_IMPLEMENTATION_COMPLETE=YES
BOUNDED_TRADING_CORE_READY=YES
BOUNDED_KIS_PAPER_ADAPTER_READY=YES
REAL_KIS_READONLY_TRANSPORT_IMPLEMENTED=YES
REAL_KIS_READONLY_TRANSPORT_CODE_READY=YES
REAL_KIS_CONNECTIVITY_VERIFIED=NO
KIS_AUTHENTICATED_CALL=NO
TRADING_CORE_READY=NO
PAPER_READY=NO
LIVE_READY=NO
REAL_PAPER_CALL_ALLOWED=NO
REAL_ORDER_ENDPOINT_IMPLEMENTED=NO
REAL_ORDER_SUBMISSION_ENABLED=NO
EXECUTION_TRANSPORT=FAKE_ONLY
READ_ONLY_TRANSPORT=DEFAULT_DISABLED
KIS_API_CALLED=NO
BROKER_CREDENTIALS_USED=NO
TRADING_ENABLE_GUARD_CHANGED=NO
LIVE_ENABLE_GUARD_CHANGED=NO
MODIFY_CANCEL_SUPPORTED=NO
MODIFY_CANCEL_DEFERRED=YES
WEBSOCKET_REQUIRED=NO
WEBSOCKET_IMPLEMENTED=NO
AUTO_RESUBMIT=FORBIDDEN
MIGRATION_CHANGED=NO
MIGRATION_HEAD=0012_phase10_kis_paper_adapter
RESULT_GRADE=BOUNDED_KIS_PAPER_ADAPTER_SIMULATION
NEXT_RECOMMENDED_WORK=PHASE_10_KIS_PAPER_READONLY_FIRST_CONNECTIVITY_PREP
```

## CI acceptance closeout — 2026-09-27

PR #47 passed Foundation CI Run #144 on source implementation head `5e647a3df1c9ac8f00b5210ef24c70d58514883f`. Backend and Frontend Foundation jobs passed. Full pytest reported 649 passed, 0 skipped, and 3 warnings with disposable PostgreSQL enabled. Migration `0012_phase10_kis_paper_adapter`, Alembic check, wheel/sdist build, installed-wheel smoke, dependency audit, and frontend client-secret isolation passed. PostgreSQL integration exercised attempt/reference foreign keys and binding, immutable triggers, one-attempt uniqueness, attempt-before-submit, restart recovery without resubmission, current-rights replay, and single-order reconciliation isolation.

The code history in this PR includes feature commit `1e703683ec1504f331da298cdf478f3c018e6990`, pre-PR scoped reconciliation correction `710f0f8e95cf5f97119a7076d4d25bb8a8cbf49a`, and a post-PR query-contract correction for blank `cncl_yn` and time-bounded UNKNOWN matching. This accepts only the fake bounded simulation. Actual KIS transport, credentials, account-specific limits, token lifecycle against KIS, kill/size and symbol allowlists, market-hours controls, evidence capture, and a first PAPER test procedure remain for the next strict read-only real transport readiness audit. No actual PAPER order is authorized.

## Stage A CI acceptance closeout — 2026-09-27

PR #48 passed Foundation CI Run #147 on implementation head `6fad21486b8805b79aa54117d2c1d1303a1e12cb`. Backend and Frontend passed; PostgreSQL-backed pytest reported 679 passed, 0 skipped, and 3 warnings. Ruff, format check, mypy, disposable PostgreSQL integration, `alembic check` (no new upgrade operations), wheel/sdist build, installed-wheel smoke, and dependency audits passed. Runtime `httpx>=0.28,<1` is included, and the built wheel/sdist passed CI.

The accepted scope is a separate, default-disabled read-only transport. It has four operations only: token acquisition, balance, buy availability, and paginated order history. The host is fixed at `https://openapivts.koreainvestment.com:29443`; TLS verification is on and redirects are off. Construction requires `APP_ENV=PAPER`, explicit `KIS_PAPER_TRANSPORT_ENABLED=true`, the four `KIS_PAPER_*` configuration values, and an explicit rate profile. The token request is `POST /oauth2/tokenP` with `grant_type=client_credentials`, `appkey`, and `appsecret`. The in-memory cache uses the earliest safe expiry, a 24-hour cap, a safety margin, and single-flight acquisition. Reads are serialized; retry, 401 refresh, 403 rejection, rate-limit, malformed-response, provider-code, evidence, and HTTP-library logging behavior passed MockTransport tests.

The real transport has no cash-order endpoint, order submission TR IDs, `submit_order`, modify, cancel, WebSocket, or LIVE capability. The existing execution service rejects the real class before a request. CI requires no KIS credentials and makes no KIS call; transport tests use synthetic fixtures and `httpx.MockTransport`. The run used disposable PostgreSQL only. The implementation did not perform an authenticated call, use broker credentials, read or bind an account, or execute a PAPER order. Existing fake submission/reconciliation, scoped Phase 9, and migration tests passed; the adapter/persistence logic and migration 0012 were unchanged.

```text
PHASE_10_REAL_PAPER_READONLY_TRANSPORT_ACCEPTANCE=PASS
IMPLEMENTATION_HEAD=6fad21486b8805b79aa54117d2c1d1303a1e12cb
FOUNDATION_CI=PASS_RUN_147
PYTEST_FULL=679_PASSED_0_SKIPPED_3_WARNINGS
POSTGRES_INTEGRATION=PASS
HTTPX_RUNTIME_DEPENDENCY=PASS
REAL_KIS_READONLY_TRANSPORT_IMPLEMENTED=YES
REAL_KIS_READONLY_TRANSPORT_CODE_READY=YES
REAL_KIS_CONNECTIVITY_VERIFIED=NO
REAL_PAPER_READ_GATE_COMPLETE=NO
KIS_AUTHENTICATED_CALL=NO
BROKER_CREDENTIALS_USED=NO
PAPER_EXECUTION=NO
REAL_ORDER_ENDPOINT_IMPLEMENTED=NO
REAL_ORDER_SUBMISSION_ENABLED=NO
MIGRATION_CHANGED=NO
MIGRATION_HEAD=0012_phase10_kis_paper_adapter
PAPER_READY=NO
TRADING_CORE_READY=NO
LIVE_READY=NO
REAL_PAPER_CALL_ALLOWED=NO
DOCS_FINALIZED=YES
SEPARATE_DOCS_PR_CREATED=NO
NEXT_RECOMMENDED_WORK=PHASE_10_KIS_PAPER_READONLY_FIRST_CONNECTIVITY_PREP
```

This acceptance establishes implementation and CI only. Provider authentication, credential provisioning, account binding, account-specific rate-profile confirmation, and connectivity remain unverified. The next step is `PHASE_10_KIS_PAPER_READONLY_FIRST_CONNECTIVITY_PREP`; consider a first authenticated READ only after its checks and separate explicit approval. No order call is permitted.


## Read-only connectivity harness acceptance closeout — 2026-09-28

PR #49 passed its implementation acceptance gate on Foundation CI Run #154 at `b0d8ca5405ec9ff5e3352ffab6a38f2e7c375db8`. Backend and Frontend jobs passed; the full pytest suite reported 709 passed, 0 skipped, and 3 warnings using disposable PostgreSQL 17. Ruff, formatting, mypy, PostgreSQL integration, Alembic upgrade/check (no new upgrade operations), wheel/sdist build, installed-wheel smoke, and dependency audits passed. The repository's CI used no KIS credentials and made no KIS calls; provider tests use synthetic fixtures and `httpx.MockTransport`.

The harness acceptance is limited to offline/operator readiness. The default CLI is offline; authenticated reads require the explicit `run-read-sequence` command after a clean-checkout SHA, lowercase UUIDv4 scope, PAPER-only settings, explicit positive rate durations and confirmation metadata, and an unused external JSONL path pass preflight. Evidence is allowlisted and scanned in-process for runtime-secret leaks. The harness has no order capability, and no authenticated KIS call, broker credential use, account binding, or PAPER execution occurred. Actual account setup and provider-specific rate confirmation remain pending. This acceptance/docs closeout stays in PR #49; the final PR head must pass Foundation CI before merge.

PR #49 adds the standalone harness, read-response contracts, synthetic end-to-end coverage, and this documentation closeout. The existing fake submission/reconciliation path remains covered; attempt-before-submit end-to-end debt remains deferred to the order gate. Migration 0012 and trading enablement guards are unchanged. The only next step is local connectivity preparation: verify KIS registration and PAPER-account status, confirm the account's current rate tier, configure ignored local values, establish the scope UUID and canonical Git SHA, choose an external evidence directory, and run offline preflight. This does not authorize an authenticated request.

```text
PHASE_10_KIS_PAPER_READONLY_CONNECTIVITY_HARNESS_ACCEPTANCE=PASS
PR_NUMBER=49
PR_IMPLEMENTATION_HEAD=b0d8ca5405ec9ff5e3352ffab6a38f2e7c375db8
FOUNDATION_CI=PASS_RUN_154
BACKEND_FOUNDATION=PASS
FRONTEND_FOUNDATION=PASS
PYTEST_FULL=709_PASSED_0_SKIPPED_3_WARNINGS
POSTGRES_INTEGRATION=PASS_POSTGRES_17
ALEMBIC_CHECK=PASS_NO_NEW_UPGRADE_OPERATIONS
DOCS_FINALIZED=YES
SEPARATE_DOCS_PR_CREATED=NO
READONLY_CONNECTIVITY_HARNESS_READY=YES
READONLY_CONNECTIVITY_ENABLEMENT_READY=NO
REAL_KIS_CONNECTIVITY_VERIFIED=NO
KIS_AUTHENTICATED_CALL=NO
BROKER_CREDENTIALS_USED=NO
PAPER_EXECUTION=NO
REAL_PAPER_CALL_ALLOWED=NO
PAPER_READY=NO
LIVE_READY=NO
MIGRATION_CHANGED=NO
MIGRATION_HEAD=0012_phase10_kis_paper_adapter
PERSIST_BEFORE_SUBMIT_E2E_DEBT=DEFER_TO_ORDER_GATE
NEXT_RECOMMENDED_WORK=PHASE_10_KIS_PAPER_READONLY_FIRST_CONNECTIVITY_PREP
```
