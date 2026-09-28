# Phase 11A Dashboard shell and read API foundation

Phase 11A introduced the Dashboard home and System page backed by a bounded SQLAlchemy read model. The Phase 11B1 implementation package adds the Research landing, exact Universe membership, and exact Ranking entries with factor contributions. It does not complete Phase 11B or Phase 11. Factor detail, Sector / Regime detail, Backtest, Portfolio, and Orders detail remain deferred.

## Phase 11B1 acceptance closeout

PHASE_11B1_ACCEPTANCE=PASS  
PHASE_11B_COMPLETE=NO  
PHASE_11_COMPLETE=NO

PR #51 passed Foundation CI Run #165 on head 33bd90ddb1d9718b8034ba6e4582c28d07cfc9c7: 744 backend tests passed with 0 skipped and 3 warnings. PostgreSQL acceptance exercised published Universe and Ranking history/detail plus filtered child paging, rights revocation, exact SHA handling, persisted competition ranks 1, 1, 3, large exact integers, and the actual FastAPI read-only session boundary. The existing read-only database write rejection also passed.

Browser visual/accessibility acceptance passed for Dashboard/System regression, Research landing, Universe detail, and Ranking detail at 1440x1000, 768x1024, 390x844, and 375x812. Filter/cursor behavior, tie ranks, contribution expansion, mobile drawer accessibility, responsive overflow, and client-secret isolation passed. Screenshot evidence is retained in the phase11b1-browser-acceptance artifact.

The accepted scope is local read-only Research only. Factor detail and Sector / Regime detail remain Phase 11B2 work; Phase 11B and Phase 11 remain incomplete.

## Scope and security boundary

- Product APIs are `NO_AUTH_LOCAL_ONLY`. They accept requests only when `APP_ENV` is `LOCAL` or `DEVELOPMENT` and the direct peer address is loopback. Other environments and remote peers receive a sanitized 404.
- Next.js development and production-start commands bind explicitly to `127.0.0.1`. This surface is for local use only; public hosting or remote private-data access is not safe until application authentication and authorization exist.
- `API_BASE_URL` is read only by Next.js server components and the web read client accepts loopback URLs only. Browser code never calls FastAPI or PostgreSQL.
- PostgreSQL dashboard sessions begin with `SET TRANSACTION READ ONLY`. Queries are SQLAlchemy `SELECT` statements; no migration is added.
- The dashboard and 11B1 research pages expose no write controls or order actions. They make no KIS requests and do not read broker credentials.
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

The `/` Dashboard, `/system` System page, and `/research` surfaces share an AppShell. Desktop uses a left sidebar, compact context header, and bounded main content. At tablet and mobile widths, the sidebar gives way to a compact header and native accessible dialog drawer. The drawer has a visible focus style, a close control, native Escape handling, and Dashboard/Research/System links. Cards stack on narrow screens; SHA values wrap without hiding the full text.

The light-first layout uses local CSS tokens and no component library, charts, or table package. Empty, restricted, ambiguous, API-unavailable, invalid-response, and database-unavailable states keep the shell available and never fabricate production data.

Result grades remain visible beside available metadata, including `BOUNDED_SYNTHETIC_BACKTEST`, `BOUNDED_RESEARCH_PORTFOLIO`, `BOUNDED_TRADING_CORE_SIMULATION`, and `BOUNDED_KIS_PAPER_ADAPTER_SIMULATION`. These labels describe bounded results and do not imply production readiness. KIS connectivity is worded `NOT VERIFIED` / `연결 미검증`.

## Deferred work

- 11B2: Factor detail and Sector / Regime detail
- 11C: Backtest detail and charts
- 11D: Portfolio detail
- 11E: Orders / OMS detail
- Application authentication, remote private-data access, PAPER/LIVE controls, order actions, WebSocket, PWA, native mobile, and AI UI

The Dashboard package does not run trading actions or enable remote access.

## Phase 11B1 Research implementation

### Routes and lineage

- `/research` presents the persisted flow `Universe → Factors → Ranking → Sector / Regime`. It reuses `GET /api/v1/dashboard/summary` for high-level publication cards and links only to available exact Universe and Ranking SHA values. Factors and Sector / Regime show status metadata; their detail routes are not active in 11B1.
- `/research/universes/[sha]` shows the exact immutable Universe snapshot and paginated membership decisions.
- `/research/rankings/[sha]` shows the exact Ranking snapshot, its Universe and FactorSnapshot lineage, pinned dataset metadata, persisted entries, and factor contributions.

### Read APIs

All research APIs use the accepted Phase 11A local product scope and FastAPI PostgreSQL read-only session dependency. They issue SELECT queries, reuse the same shared `RightsPolicy` / `evaluate_rights` authority, and require valid historical lineage plus currently eligible display rights before returning protected metadata. Missing or unpublished exact snapshots return a safe 404. Invalid filters and cursors return a bounded 422 response; database unavailability remains a safe 503. No migration or publication builder runs.

- `GET /api/v1/research/universes`: bounded history ordered by `as_of_date` descending, `published_at` descending, then stable SHA. Supports persisted Universe ID/version, market, and as-of-date filters.
- `GET /api/v1/research/universes/{sha}`: exact lowercase 64-hex SHA only; no latest fallback. Returns allowlisted metadata, grade, counts, and safe dataset provenance.
- `GET /api/v1/research/universes/{sha}/memberships`: bounded market, short-code, and membership-status filters with keyset pagination.
- `GET /api/v1/research/ranking-snapshots`: bounded published history with supported logical ID/version and as-of-date filters.
- `GET /api/v1/research/ranking-snapshots/{sha}`: exact Ranking and parent lineage metadata, definition identity, dataset pins, manifest hashes, and bounded grade.
- `GET /api/v1/research/ranking-snapshots/{sha}/entries`: bounded market, short-code, and rank-range filters with exact persisted ranks and factor contributions.

Membership and entry pages default to 25 rows and cap at 100. Cursors encode a strict version, exact parent SHA, normalized filter binding, and last stable ordering key. Cursors from another parent or filter set, malformed cursors, and invalid values are rejected. Filter forms use GET and omit the cursor, so applying changed filters resets pagination. No offset pagination or issuer-name filter is supported.

### Safe data policy

Company-name authority is unavailable. The UI identifies securities with persisted market and short code, and shows standard code only when the persistence contract supplies it. It does not infer names or call external sources. Responses exclude raw provider data, captures, canonical evidence bytes, and rights-policy details.

Exact rational authority is returned as canonical decimal-string `numerator` and `denominator`; large raw integer values are also strings. The UI does not convert exact values through JavaScript `Number`. Persisted competition rank is shown unchanged, so ties remain `1, 1, 3`. Factor rows keep canonical IDs such as `SIZE_MARKET_CAP_RAW`, `LIQUIDITY_TRADING_VALUE_RAW`, and `ACTIVITY_VOLUME_RAW`, and distinguish raw value, normalized score, weight, contribution, and composite score. None is described as expected return, alpha, or a buy score.

### Responsive behavior and limits

Desktop uses semantic HTML tables with captions and scoped headers. Mobile and tablet use stacked membership and Ranking cards; Ranking contributions remain expandable and readable. Filters and pagination have labels, visible focus, and touch-sized controls. Long SHA values wrap safely. Empty state text is `게시된 연구 결과 없음` for empty publication history and `조건에 맞는 결과 없음` for an empty filtered child page. Restricted results use generic text without policy details. No table, chart, or state library is added.

This is a read-only local research interface. `WEB_SERVER_BINDING=LOOPBACK_ONLY`, `NO_AUTH_LOCAL_ONLY=YES`, and `REMOTE_DASHBOARD_SECURITY_GATE=CLOSED` remain in force. No broker credentials, KIS requests, PAPER execution, or LIVE operation are part of 11B1. This implementation package does not claim Phase 11B complete. Factor detail and Sector / Regime detail remain 11B2 scope.
