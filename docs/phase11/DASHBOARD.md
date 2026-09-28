# Phase 11A Dashboard shell and read API foundation

Phase 11A introduces the first product surface: a Dashboard home and a System page backed by a bounded SQLAlchemy read model. This package does not complete Phase 11. Research, Backtest, Portfolio, and Orders detail views remain deferred.

## Scope and security boundary

- Product APIs are `NO_AUTH_LOCAL_ONLY`. They accept requests only when `APP_ENV` is `LOCAL` or `DEVELOPMENT` and the direct peer address is loopback. Other environments and remote peers receive a sanitized 404.
- Next.js development and production-start commands bind explicitly to `127.0.0.1`. This surface is for local use only; public hosting or remote private-data access is not safe until application authentication and authorization exist.
- `API_BASE_URL` is read only by Next.js server components and the web read client accepts loopback URLs only. Browser code never calls FastAPI or PostgreSQL.
- PostgreSQL dashboard sessions begin with `SET TRANSACTION READ ONLY`. Queries are SQLAlchemy `SELECT` statements; no migration is added.
- The dashboard exposes no write controls, order actions, account values, balances, holdings, fills, factors, or child collections. It makes no KIS requests and does not read broker credentials.
- `REMOTE_DASHBOARD_SECURITY_GATE=CLOSED` until application authentication and authorization are designed and implemented.

## API contracts

### `GET /api/v1/system/status`

Returns the allowlisted API application name/version, API Git SHA, environment, trading mode, database status, and fixed readiness gates. Database status is `connected`, `not_configured`, or `unavailable`. The route returns 503 when the database is not ready while retaining the safe runtime metadata in the response body. It never returns a database URL, credentials, account identifiers, tokens, or broker headers.

Readiness is a code-level conservative model, not a runtime interpretation of project documents:

```text
PIT_DATASET_READY=NO
BACKTEST_GRADE_READY=NO
PAPER_READY=NO
LIVE_READY=NO
REAL_KIS_CONNECTIVITY_VERIFIED=NO
```

### `GET /api/v1/dashboard/summary`

Returns seven ordered publication metadata cards: Universe, Factors, Ranking, Sector / Regime, Backtest, Portfolio, and Trading Core. A card status is `AVAILABLE`, `NO_DATA`, `RESTRICTED`, or `AMBIGUOUS`. Available cards may include `as_of_date`, `published_at`, `recorded_at` where publication time does not apply, exact SHA-256, result grade, and logical ID/version. Domain queries select only those fields and use explicit orderings and tie-breaks.

The read model rechecks persisted source policy lineage through the accepted `RightsPolicy` / `evaluate_rights` authority. It resolves the currently mutable policy row referenced by the capture/run-pinned exact `(source_key, policy_version)` pair, then evaluates its current values using canonical `evaluate_rights`. It does not select a highest version, infer a globally latest policy, or claim external account entitlements. A missing, unknown, expired, revoked, or otherwise ineligible linked policy returns `RESTRICTED` without protected metadata or policy details. Database errors return a safe 503 error code and request ID. Unexpected failures return a sanitized 500 with request ID.

All timestamps remain distinct from `as_of_date`. Labels say “Recent publication” and “Latest published metadata”; they do not imply current state. Portfolio metadata is shown only when one published terminal lineage branch is unambiguous. Multiple terminal branches or an invalid terminal graph return `AMBIGUOUS` without selecting one snapshot.

## Web shell and responsive behavior

The `/` Dashboard and `/system` System page share an AppShell. Desktop uses a left sidebar, compact context header, and bounded main content. At tablet and mobile widths, the sidebar gives way to a compact header and native accessible dialog drawer. The drawer has a visible focus style, a close control, native Escape handling, and Dashboard/System links only. Cards stack on narrow screens; SHA values wrap without hiding the full text.

The light-first layout uses local CSS tokens and no component library, charts, or table package. Empty, restricted, ambiguous, API-unavailable, invalid-response, and database-unavailable states keep the shell available and never fabricate production data.

Result grades remain visible beside available metadata, including `BOUNDED_SYNTHETIC_BACKTEST`, `BOUNDED_RESEARCH_PORTFOLIO`, `BOUNDED_TRADING_CORE_SIMULATION`, and `BOUNDED_KIS_PAPER_ADAPTER_SIMULATION`. These labels describe bounded results and do not imply production readiness. KIS connectivity is worded `NOT VERIFIED` / `연결 미검증`.

## Deferred work

- 11B: Research and Ranking detail
- 11C: Backtest detail and charts
- 11D: Portfolio detail
- 11E: Orders / OMS detail
- Application authentication, remote private-data access, PAPER/LIVE controls, order actions, WebSocket, PWA, native mobile, and AI UI

The Dashboard package does no