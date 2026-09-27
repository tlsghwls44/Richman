# Phase 10 KIS PAPER Adapter — bounded acceptance

Status: `PASS`
Result grade: `BOUNDED_KIS_PAPER_ADAPTER_SIMULATION`
`SPEC_AUTHORITY=OFFICIAL_KIS_EXCEL`
Provider authority: official [KIS Developers](https://apiportal.koreainvestment.com/) domestic-stock API Excel contract, confirmed for this package on **2026-09-27**. The provider workbook is not committed (`PROVIDER_SPEC_FILE_COMMITTED=NO`).

## Boundary

This package implements an immutable KIS request contract and a **fake transport only**. It makes no HTTPS request, does not issue a KIS token, does not inquire an account, and does not submit a real order. It does not accept AppKey, AppSecret, account number, or access-token configuration. The existing `trading_enabled`, `live_trading_enabled`, and `TradingMode.LIVE` guards are unchanged. `TRADING_CORE_READY=NO`, `PAPER_READY=NO`, `LIVE_READY=NO`, and `REAL_PAPER_CALL_ALLOWED=NO` remain.

Phase 9 stays the order, rights, and OMS state authority. Before a new attempt, the adapter reconstructs the exact persisted Phase 9 batch and calls `build_trading_batch` with that exact Portfolio and definition. Phase 9 replays Portfolio and current rights; the adapter verifies the same exact OMS order is returned. KIS code is isolated under `core/brokers/kis_paper/`.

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
TRADING_CORE_READY=NO
PAPER_READY=NO
LIVE_READY=NO
REAL_PAPER_CALL_ALLOWED=NO
REAL_KIS_NETWORK_TRANSPORT=NOT_IMPLEMENTED
BROKER_TRANSPORT=FAKE_ONLY
KIS_API_CALLED=NO
BROKER_CREDENTIALS_USED=NO
TRADING_ENABLE_GUARD_CHANGED=NO
LIVE_ENABLE_GUARD_CHANGED=NO
MODIFY_CANCEL_SUPPORTED=NO
MODIFY_CANCEL_DEFERRED=YES
WEBSOCKET_REQUIRED=NO
WEBSOCKET_IMPLEMENTED=NO
AUTO_RESUBMIT=FORBIDDEN
RESULT_GRADE=BOUNDED_KIS_PAPER_ADAPTER_SIMULATION
NEXT_RECOMMENDED_WORK=PHASE_10_REAL_PAPER_TRANSPORT_READINESS_AUDIT
```

## CI acceptance closeout — 2026-09-27

PR #47 passed Foundation CI Run #144 on source implementation head `5e647a3df1c9ac8f00b5210ef24c70d58514883f`. Backend and Frontend Foundation jobs passed. Full pytest reported 649 passed, 0 skipped, and 3 warnings with disposable PostgreSQL enabled. Migration `0012_phase10_kis_paper_adapter`, Alembic check, wheel/sdist build, installed-wheel smoke, dependency audit, and frontend client-secret isolation passed. PostgreSQL integration exercised attempt/reference foreign keys and binding, immutable triggers, one-attempt uniqueness, attempt-before-submit, restart recovery without resubmission, current-rights replay, and single-order reconciliation isolation.

The code history in this PR includes feature commit `1e703683ec1504f331da298cdf478f3c018e6990`, pre-PR scoped reconciliation correction `710f0f8e95cf5f97119a7076d4d25bb8a8cbf49a`, and a post-PR query-contract correction for blank `cncl_yn` and time-bounded UNKNOWN matching. This accepts only the fake bounded simulation. Actual KIS transport, credentials, account-specific limits, token lifecycle against KIS, kill/size and symbol allowlists, market-hours controls, evidence capture, and a first PAPER test procedure remain for the next strict read-only real transport readiness audit. No actual PAPER order is authorized.

