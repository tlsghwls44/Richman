# Phase 11 Dashboard and Web v1

## Web v1 Figma implementation

The frozen implementation authority is [Figma file `wgH4mlz54FfU6TqZ2zGAkn`](https://www.figma.com/design/wgH4mlz54FfU6TqZ2zGAkn); the file is not edited. Foundations `23:2`, handoff `23:131`, and 28 canonical Landing, shell, Dashboard, Research, Universe, Factors, Ranking, Sector / Regime, Backtest history/detail, and System frames define the implementation. The base is PR #53's merge at `origin/main@532a0b971a7a2fd58eea982178e4ec885e01b0d2`. This Web v1 package still requires exact-head CI acceptance and user review of its Preview.

| Route | Web v1 surface |
| --- | --- |
| `/` | Landing; Open Demo Workspace links to `/dashboard` |
| `/dashboard` | Research workspace summary and readiness |
| `/research` | Published four-stage research, with secondary recent history |
| `/research/universes/[sha]`, `/research/factors/[sha]`, `/research/rankings/[sha]`, `/research/sector-regime/[sha]` | Exact immutable detail using existing DTOs and URL filters/cursors |
| `/backtests`, `/backtests/[sha]` | Published history and bounded synthetic result detail |
| `/system` | Secondary runtime identity, API/database status and readiness |

There is no active `/portfolio` or `/orders` route. Their concepts remain future Phase 11D / 11E work, with no write or trading controls.

### Synthetic Preview and private API boundary

Server-side activation is exactly: `RICHMAN_DEMO_MODE=synthetic` OR `VERCEL_ENV=preview`. Preview therefore defaults ON, even when the explicit variable is blank. Normal local/API mode defaults OFF. Production defaults OFF; the production configuration guard rejects builds unless frontend-only synthetic mode is explicitly selected. No production deployment or promotion is part of this package.

`lib/demo-fixtures.ts` supplies static invented DTO-shaped records before any API URL or transport is used; the existing DTO validators still validate every response. Deterministic fixtures cover all screens, ties `1 / 1 / 3`, an integer larger than `2^53`, exact fractions including signed negative Backtest returns, opaque source-sector labels, and positive/mixed/negative bounded source breadth. Fixtures are presentation examples, not backend publication artifacts or evidence of financial readiness. Demo mode calls no FastAPI, PostgreSQL, KIS, market provider, or broker and reads no private records. System reports API/database as not connected rather than fabricating a connection.

Landing and every demo workspace screen show `DEMO · SYNTHETIC DATA`, `No real market or broker data`, and `READ ONLY`. Server environment and private connection configuration never enter browser bundles. In normal API mode the accepted URL allowlist, request/rights checks, protected 404s, safe unavailable/restricted states and read-only transactions remain authoritative. `NO_AUTH_LOCAL_ONLY=YES`, `WEB_SERVER_BINDING=LOOPBACK_ONLY`, `REMOTE_DASHBOARD_SECURITY_GATE=CLOSED`; public synthetic Preview does not open remote private-data access. No backend source, API contract, schema, or migration changes; migration head remains `0012_phase10_kis_paper_adapter`.

### Design system and acceptance evidence

The shell uses a 232px sidebar and 32px main padding at widths >=1024px; 640–1023px uses a compact header and native dialog drawer; below 640px main padding is 16px and data cards replace wide tables. Cards use white surfaces, 8px radii, subtle borders and no shadows. Tokens retain canvas `#F4F6F8`, subtle `#EAF1F5`, ink `#172B3A`, muted `#526776`, navy `#24475E`, and border `#DCE3E8`. IBM Plex Sans KR handles body/UI text, with IBM Plex Mono reserved for identifiers, exact values and technical provenance. Runtime Google Fonts CSS uses `display=swap` and system fallbacks, without build-time font downloading or committed font binaries. Frozen Landing SVG assets are served locally; Backtest charts remain native SVG driven by the accepted exact points.

Primary identities use short SHA text; disclosures expose full exact strings with clipboard copy. Long values wrap safely. Factor observations stay raw inputs; Ranking ties and separate raw/normalized/weight/contribution columns retain their meanings. Every desktop Ranking row can select its contribution table while preserving filters and cursor. Mobile cards retain each contribution disclosure. Backtest shows only the seven accepted metrics in Overall / IN_SAMPLE / OUT_OF_SAMPLE, with bounded synthetic split, next pinned Ranking date execution, and reproducible fixed-bps research assumptions. Charts retain the undated `1/1` start, exact persisted points, non-color split markers and accessible exact-data tables/mobile cards.

`npm run test:browser` runs both the retained local/API regression suite and Web v1 Preview acceptance. The new suite checks 10 routes at 1440x1000, 768x1024, 390x844 and 375x812, the primary CTA and exact-SHA navigation, drawer keyboard/focus behavior, secondary history tabs, exact copying, filters, selected fills/contributions, overflow, protected missing results, inactive future routes and zero API calls. CI checks all 13 required screenshots and uploads `richman-web-v1-browser-acceptance` from `apps/web/output/playwright/web-v1/`, alongside the existing Phase 11C artifact. Local output stays ignored. Backend pytest without `TEST_DATABASE_URL` skips PostgreSQL integration; remote CI with disposable PostgreSQL remains authoritative.

All readiness gates stay closed: `BACKTEST_GRADE_READY=NO`, `PIT_DATASET_READY=NO`, `P2_PIT_DATASET_READY=NO`, `P2_BOUNDED_INGEST_READY=NO`, `MARKET_DATA_GATE=NO_GO`, `PAPER_READY=NO`, `LIVE_READY=NO`, `REAL_KIS_CONNECTIVITY_VERIFIED=NO` (`NOT VERIFIED` / `연결 미검증`). Next work is `RICHMAN_WEB_V1_CI_ACCEPTANCE_AND_VERCEL_USER_REVIEW`.

Phase 11A introduced the Dashboard home and System page backed by a bounded SQLAlchemy read model. Phase 11B1 adds the Research landing, exact Universe membership, and exact Ranking entries with factor contributions. Phase 11B2 adds exact Factor and Sector / Regime detail. Phase 11B2 is accepted and merged through PR #52, with post-merge Foundation CI Run #172 PASS; Phase 11B is complete. Phase 11 is incomplete. Backtest exact-head Foundation CI Run #175 passed historically; PR #53 is merged. Web v1 CI acceptance and Preview user review remain pending. Portfolio and Orders detail are not implemented.

## Current Phase 11 lifecycle

| Phase 11 package | Current status |
| --- | --- |
| 11A Dashboard / System | COMPLETE (accepted) |
| 11B Research: Universe → Factors → Ranking → Sector / Regime | COMPLETE (11B1 and 11B2 accepted) |
| 11C Backtest | MERGED (PR #53; Web v1 acceptance is separate) |

`PHASE_11B2_ACCEPTANCE=PASS`, `PHASE_11B_COMPLETE=YES`, and `PHASE_11_COMPLETE=NO`.

## Phase 11B1 acceptance closeout

The statuses below record the historical PR #51 closeout. Phase 11B2 subsequently completed Phase 11B through merged PR #52 and successful post-merge Foundation CI Run #172.

```text
PHASE_11B1_ACCEPTANCE=PASS
PHASE_11B_COMPLETE_AT_PR_51=NO
PHASE_11_COMPLETE=NO
```

PR #51 passed Foundation CI Run #165 on head 33bd90ddb1d9718b8034ba6e4582c28d07cfc9c7: 744 backend tests passed with 0 skipped and 3 warnings. PostgreSQL integration exercised published Universe and Ranking history/detail plus filtered child paging, rights revocation, exact SHA handling, persisted competition ranks 1, 1, 3, large exact integers, and the actual FastAPI read-only session boundary. Browser visual/accessibility acceptance passed for Dashboard/System regression, Research landing, Universe detail, and Ranking detail at 1440x1000, 768x1024, 390x844, and 375x812.

The accepted 11B1 scope is local read-only Research. Factor detail and Sector / Regime detail were added in 11B2. At the PR #51 closeout, Phase 11B and Phase 11 remained incomplete. Phase 11B2 later completed Phase 11B; Phase 11 remains incomplete.

## Scope and security boundary

- Product APIs are `NO_AUTH_LOCAL_ONLY`. They accept requests only when `APP_ENV` is `LOCAL` or `DEVELOPMENT` and the direct peer address is loopback. Other environments and remote peers receive a sanitized 404.
- Next.js development and production-start commands bind explicitly to `127.0.0.1`. Private API mode is for local use only; remote private-data access remains closed until application authentication and authorization exist. The frontend-only synthetic Preview above is a separate public presentation mode.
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

The `/dashboard` Dashboard, `/system` System page, and `/research` surfaces share an AppShell. `/` is the separate Web v1 Landing page. Desktop uses a left sidebar, compact context header, and bounded main content. At tablet and mobile widths, the sidebar gives way to a compact header and native accessible dialog drawer. The drawer has a visible focus style, a close control, native Escape handling, and Dashboard/Research/Backtests/System links. Cards stack on narrow screens; SHA values wrap without hiding the full text.

The light-first layout uses local CSS tokens and no component library, charts, or table package. Empty, restricted, ambiguous, API-unavailable, invalid-response, and database-unavailable states keep the shell available and never fabricate production data.

Result grades remain visible beside available metadata, including `BOUNDED_SYNTHETIC_BACKTEST`, `BOUNDED_RESEARCH_PORTFOLIO`, `BOUNDED_TRADING_CORE_SIMULATION`, and `BOUNDED_KIS_PAPER_ADAPTER_SIMULATION`. These labels describe bounded results and do not imply production readiness. KIS connectivity is worded `NOT VERIFIED` / `연결 미검증`.

## Deferred work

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

This is a read-only local research interface. `WEB_SERVER_BINDING=LOOPBACK_ONLY`, `NO_AUTH_LOCAL_ONLY=YES`, and `REMOTE_DASHBOARD_SECURITY_GATE=CLOSED` remain in force. No broker credentials, KIS requests, PAPER execution, or LIVE operation are part of Phase 11B.


## Phase 11B2 Factors and Sector / Regime implementation

The Phase 11B Research flow is now `Universe -> Factors -> Ranking -> Sector / Regime`. `/research` links to each available exact SHA and lists recent Factor and Sector / Regime publications. The Factor detail route is `/research/factors/[sha]`; the exact Sector / Regime route is `/research/sector-regime/[sha]`. Each link follows persisted lineage only: Factor to Universe, Ranking to Universe and Factor, and Sector / Regime to Ranking. There is no separate Factor or Sector / Regime history route, and no forward relation is guessed from recency.

### Factor APIs and raw-value contract

- `GET /api/v1/research/factor-snapshots`: published history with `factor_set_id`, `factor_set_version`, `universe_sha256`, and `as_of_date` filters. History defaults to 25 and caps at 50, ordered by as-of date, publication time, then stable SHA.
- `GET /api/v1/research/factor-snapshots/{sha}`: exact lowercase 64-hex published snapshot, allowlisted metadata, dataset/manifest pin, bounded grade, and exact Universe parent. No latest fallback or canonical bytes.
- `GET /api/v1/research/factor-snapshots/{sha}/observations`: bounded `market`, `short_code`, and `factor_id` filters with server pagination. Pages default to 25 and cap at 100. The cursor binds its version, exact FactorSnapshot SHA, filters, and `(market, short_code, factor_id, factor_version)` key.

Observations return the exact persisted market/code, Factor ID/version, source metric, raw value, unit, and justified definition/observation hashes. Raw values are canonical non-negative integer strings and never pass through JavaScript `Number`. The accepted v1 set is `SIZE_MARKET_CAP_RAW` / KRW, `LIQUIDITY_TRADING_VALUE_RAW` / KRW, and `ACTIVITY_VOLUME_RAW` / SHARES. These are raw research inputs with no direction, preference, ranking meaning, alpha, or expected-return meaning. Company-name authority is unavailable.

### Sector / Regime APIs and exact contracts

- `GET /api/v1/research/sector-regime-snapshots`: published history with definition ID/version, exact Ranking SHA, and as-of-date filters. History defaults to 25 and caps at 50 with deterministic date/time/SHA order.
- `GET /api/v1/research/sector-regime-snapshots/{sha}`: exact snapshot metadata and verified persisted breadth summary. The required grade is `BOUNDED_SECTOR_REGIME_RESEARCH`.
- `GET /api/v1/research/sector-regime-snapshots/{sha}/assignments`: paginated market, short-code, persisted standard-code, untouched source-sector label, and Ranking-entry SHA values. Filters are market, short code, and exact source label.
- `GET /api/v1/research/sector-regime-snapshots/{sha}/exposures`: a separate paginated Ranking-composition collection with untouched source label, member count, unsigned exact member share, threshold, and threshold status.

Assignment and exposure pages default to 25 and cap at 100. Their cursors bind the exact Sector / Regime SHA, current filter set, and stable ordering key. Exposure shares remain unsigned and sum exactly to `1/1`. Source-sector labels are returned exactly as stored and are not trimmed, normalized, translated, fuzzy matched, or mapped to GICS/KSIC.

Breadth values are persisted and verified against exact Ranking membership and `previous_day_difference`: positive means advancing, zero unchanged, negative declining. Counts, net breadth, thresholds, and persisted classification must agree across the complete publication before any detail or child page is returned. The display uses a separate signed rational DTO for values such as `-1/3`; exact unsigned Ranking and composition rational contracts continue to reject negatives. Safe labels are "Positive source breadth," "Mixed source breadth," and "Negative source breadth." The page does not recompute classification and does not use bull/bear, risk-on/risk-off, buy/sell, or market-timing language.

### Presentation and completion gate

Desktop uses semantic tables; mobile uses stacked Factor observation, breadth, composition, and assignment cards. Filters and cursors are query parameters, and changed filters reset their own cursor. Tables, charts, and state libraries are not added. Exact lineage and complete child integrity are checked before responses; invalid filters/cursors return sanitized 422, missing/unpublished/restricted publications return generic 404, database unavailability returns 503, and integrity failures return sanitized 500 with request ID.

The APIs keep the existing loopback-only security gate, `get_read_session()`, PostgreSQL read-only transaction, and shared current display-rights evaluator. `MIGRATION_CHANGED=NO`. No publication builder, KIS/provider request, broker credential, external company-name lookup, order action, PAPER/LIVE control, or synthetic runtime finance data is used. Phase 11B2 is accepted and merged through PR #52, with post-merge Foundation CI Run #172 PASS. `PHASE_11B_COMPLETE=YES`. `PHASE_11_COMPLETE=NO`.

## Phase 11C Backtest implementation

Phase 11C adds `/backtests` for published history and `/backtests/[sha]` for one exact immutable result. Backtests is an active desktop and mobile destination. The Dashboard Backtest publication card links directly to its exact result SHA only when that publication is available. Research detail routes and the Dashboard, System, and Research destinations remain available.

### Read APIs and authority

- `GET /api/v1/backtests`: history defaults to 25 and caps at 50. It supports Backtest ID/version, accepted result grade, and publication date filters. Keyset order is `published_at DESC, backtest_result_sha256 ASC`; history is not ranked by return.
- `GET /api/v1/backtests/{sha}`: exact lowercase SHA only, with no latest fallback. It returns the verified Definition, ordered exact Ranking references, overall/IS/OOS metrics, grade, and publication identity.
- `GET /api/v1/backtests/{sha}/steps`: verified ordered steps, default 25/max 100, with split and signal-date filters.
- `GET /api/v1/backtests/{sha}/steps/{step_index}/fills`: verified simulated fills, default 25/max 100, with market and short-code filters.
- `GET /api/v1/backtests/{sha}/equity`: bounded start point plus verified execution-date step points; no interpolated dates.

History is lightweight and does not decode the canonical result merely to show performance. Exact detail and every step, fill, and equity request load the exact PUBLISHED record, enforce the 64 MiB canonical-result bound, decode and byte-round-trip the stored `BacktestResult`, verify its SHA, verify Definition and Ranking sequence hashes, verify overall/IS/OOS metric hashes, then compare every persisted ordered step and fill with canonical authority. The read model never reconstructs an alternate result from database child rows and never calls `build_backtest()`. It returns no canonical bytes.

The shared current-rights authority resolves every exact Ranking SHA/date in the pinned sequence. Each required Ranking, FactorSnapshot, Universe, and their source dataset keys must remain currently eligible. Execution dataset sources are also checked. Missing rights coverage, unknown, expired, revoked, unsupported, or over-bound rights fail closed. A missing, unpublished, or restricted exact result returns a generic 404. Integrity failures return sanitized 500 responses with request IDs. Invalid SHA/filter/cursor values return safe 422 responses; unavailable databases return 503.

Read-side bounds are 10,000 Backtest steps, 50,000 total fills, and 64 MiB per canonical artifact. Exceeding a limit produces no partial or empty-success response and does not return canonical data. These limits do not change Phase 6 publication semantics. History and child cursors bind their parent, normalized filters, and stable key. Filter forms are GET-based; changing filters omits the old cursor. Selected step state is URL-backed.

### Display contract

The only displayed metrics are stored `step_count`, `selected_count`, `fill_count`, `gross_return`, `cost_total`, `net_return`, and `max_drawdown` for OVERALL, IN_SAMPLE, and OUT_OF_SAMPLE. No Sharpe, CAGR, annualized volatility, alpha, beta, information ratio, statistical significance, expected return, or production performance estimate is calculated or shown. Signed return fractions use the signed exact rational DTO with reduced numerator and positive denominator. Prices are positive canonical integer strings; basis points are non-negative canonical integer strings. Optional percent text uses BigInt presentation arithmetic and always keeps its exact fraction visible.

The required grade warning is `BOUNDED_SYNTHETIC_BACKTEST`; `BACKTEST_GRADE_READY=NO`, `PIT_DATASET_READY=NO`, `P2_PIT_DATASET_READY=NO`, `P2_BOUNDED_INGEST_READY=NO`, `MARKET_DATA_GATE=NO_GO`, `PAPER_READY=NO`, and `LIVE_READY=NO` remain prominent. The stored split rule is `signal_date < oos_start_signal_date` for IN_SAMPLE and `signal_date >= oos_start_signal_date` for OUT_OF_SAMPLE. It is a bounded synthetic split, not independent external or walk-forward validation.

The fill policy is described as execution on the next Ranking date in the pinned sequence; it is not asserted to be the next KRX trading session. `FIXED_ENTRY_EXIT_BPS_V1` is a reproducible research assumption, not a verified exchange fee, Korean tax, or broker commission schedule. Fills are simulated research fills under `NEXT_PINNED_DATE_OPEN_CLOSE_V1`; they are not broker execution, PAPER fills, LIVE fills, or actual trades. Securities use market plus short code because company-name authority is unavailable.

Equity and drawdown use responsive native SVG without a chart library. Coordinates are deterministically scaled from exact rational values with BigInt before bounded SVG coordinate conversion. Each chart has a caption, screen-reader description, non-color split markers, and an exact-data table alternative. Desktop and tablet history/step/fill tables switch to cards below 640px; charts and metrics stack on tablet. No chart, table, or global-state dependency is added. Sensitive provenance remains collapsed and canonical/provider bytes are never exposed.

Phase 11C preserves local-only unauthenticated access, loopback-only web/API binding, and the closed remote dashboard gate. `MIGRATION_CHANGED=NO`; repository migration head remains `0012_phase10_kis_paper_adapter`. Phase 11C implementation is merged through PR #53 as `532a0b971a7a2fd58eea982178e4ec885e01b0d2`. Historical CI evidence below is scoped to its recorded head; this Web v1 package requires its own CI acceptance.

Historical pre-docs evidence: `PRE_DOCS_ACCEPTANCE_HEAD=146be238c35577803640709c31230a00ce56f843`, `PRE_DOCS_ACCEPTANCE_RUN=175` (run ID `36708157157`), `PRE_DOCS_ACCEPTANCE=PASS`. Run #175 passed Backend and Frontend foundation with 779 backend tests passed, 0 skipped, and 3 warnings. Run #175 predates the merge and this Web v1 package; it is not acceptance evidence for the current feature head.

`PHASE_11_COMPLETE=NO`. Current work is `RICHMAN_WEB_V1_CI_ACCEPTANCE_AND_VERCEL_USER_REVIEW`. Portfolio read-only UI remains deferred to a separate Phase 11D package.
