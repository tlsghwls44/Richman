# Phase 11 Dashboard and Web v1

## Web v1 Figma implementation

Web v1 is COMPLETE: PR #54 is merged and post-merge Foundation CI Run #181 passed. The frozen implementation authority is [Figma file `wgH4mlz54FfU6TqZ2zGAkn`](https://www.figma.com/design/wgH4mlz54FfU6TqZ2zGAkn); the file is not edited. Foundations `23:2`, handoff `23:131`, and 28 canonical Landing, shell, Dashboard, Research, Universe, Factors, Ranking, Sector / Regime, Backtest history/detail, and System frames defined Web v1. Its original implementation base was PR #53's merge. Phase 11D starts from exact `origin/main@abf731f1d8dd520a6b2bf1ab0aff8e278046c306` and reuses this design without reopening Figma. `UI_REDESIGN_DEBT=OPEN`; `UI_REDESIGN_BLOCKS_PHASE_11D=NO`.

| Route | Web v1 surface |
| --- | --- |
| `/` | Landing; Open Demo Workspace links to `/dashboard` |
| `/dashboard` | Research workspace summary and readiness |
| `/research` | Published four-stage research, with secondary recent history |
| `/research/universes/[sha]`, `/research/factors/[sha]`, `/research/rankings/[sha]`, `/research/sector-regime/[sha]` | Exact immutable detail using existing DTOs and URL filters/cursors |
| `/backtests`, `/backtests/[sha]` | Published history and bounded synthetic result detail |
| `/portfolio`, `/portfolio/[sha]` | Phase 11D publication history and exact immutable research targets |
| `/system` | Secondary runtime identity, API/database status and readiness |

Portfolio and Orders / OMS are active read-only destinations. `/orders`, `/orders/batches/[sha]`, and `/orders/[sha]` expose bounded Trading Core simulation authority; reconciliation uses `/orders?view=reconciliation&run_sha256=...`. There are no write or trading controls.

### Synthetic Preview and private API boundary

Server-side activation is exactly: `RICHMAN_DEMO_MODE=synthetic` OR `VERCEL_ENV=preview`. Preview therefore defaults ON, even when the explicit variable is blank. Normal local/API mode defaults OFF. Production defaults OFF; the production configuration guard rejects builds unless frontend-only synthetic mode is explicitly selected. No production deployment or promotion is part of this package.

`lib/demo-fixtures.ts` supplies static invented DTO-shaped records before any API URL or transport is used; the existing DTO validators still validate every response. Deterministic fixtures cover all screens, ties `1 / 1 / 3`, an integer larger than `2^53`, exact fractions including signed negative Backtest returns, opaque source-sector labels, and positive/mixed/negative bounded source breadth. Fixtures are presentation examples, not backend publication artifacts or evidence of financial readiness. Demo mode calls no FastAPI, PostgreSQL, KIS, market provider, or broker and reads no private records. System reports API/database as not connected rather than fabricating a connection.

Landing and every demo workspace screen show `DEMO · SYNTHETIC DATA`, `No real market or broker data`, and `READ ONLY`. Server environment and private connection configuration never enter browser bundles. In normal API mode the accepted URL allowlist, request/rights checks, protected 404s, safe unavailable/restricted states and read-only transactions remain authoritative. `NO_AUTH_LOCAL_ONLY=YES`, `WEB_SERVER_BINDING=LOOPBACK_ONLY`, `REMOTE_DASHBOARD_SECURITY_GATE=CLOSED`; public synthetic Preview does not open remote private-data access. Web v1 changed no backend source or API contract. Phase 11D adds the read APIs documented below without changing successful existing API payloads. Phase 11 itself added no migrations; its migration head was `0012_phase10_kis_paper_adapter`. Phase 12A advances the current repository head to `0013_phase12a_worker_operations` as documented below.

### Design system and acceptance evidence

The shell uses a 232px sidebar and 32px main padding at widths >=1024px; 640–1023px uses a compact header and native dialog drawer; below 640px main padding is 16px and data cards replace wide tables. Cards use white surfaces, 8px radii, subtle borders and no shadows. Tokens retain canvas `#F4F6F8`, subtle `#EAF1F5`, ink `#172B3A`, muted `#526776`, navy `#24475E`, and border `#DCE3E8`. IBM Plex Sans KR handles body/UI text, with IBM Plex Mono reserved for identifiers, exact values and technical provenance. Runtime Google Fonts CSS uses `display=swap` and system fallbacks, without build-time font downloading or committed font binaries. Frozen Landing SVG assets are served locally; Backtest charts remain native SVG driven by the accepted exact points.

Primary identities use short SHA text; disclosures expose full exact strings with clipboard copy. Long values wrap safely. Factor observations stay raw inputs; Ranking ties and separate raw/normalized/weight/contribution columns retain their meanings. Every desktop Ranking row can select its contribution table while preserving filters and cursor. Mobile cards retain each contribution disclosure. Backtest shows only the seven accepted metrics in Overall / IN_SAMPLE / OUT_OF_SAMPLE, with bounded synthetic split, next pinned Ranking date execution, and reproducible fixed-bps research assumptions. Charts retain the undated `1/1` start, exact persisted points, non-color split markers and accessible exact-data tables/mobile cards.

`npm run test:browser` runs both the retained local/API regression suite and Web v1 Preview acceptance. The retained Phase 11D Preview suite originally checked 12 routes at 1440x1000, 768x1024, 390x844 and 375x812, the primary CTA and exact-SHA navigation, drawer keyboard/focus behavior, secondary history tabs, exact copying, filters, selected fills/contributions, overflow, protected missing results, historical `/orders` 404 and zero API calls. Phase 11E updates the Orders assertion to active routes and adds its dedicated acceptance below. CI retains the 13 required Web v1 screenshots in `richman-web-v1-browser-acceptance`, alongside the existing Phase 11C artifact and the dedicated eight-image Phase 11D artifact below. Local output stays ignored. Backend pytest without `TEST_DATABASE_URL` skips PostgreSQL integration; remote CI with disposable PostgreSQL remains authoritative.

All readiness gates stay closed: `BACKTEST_GRADE_READY=NO`, `PIT_DATASET_READY=NO`, `P2_PIT_DATASET_READY=NO`, `P2_BOUNDED_INGEST_READY=NO`, `MARKET_DATA_GATE=NO_GO`, `PAPER_READY=NO`, `LIVE_READY=NO`, `REAL_KIS_CONNECTIVITY_VERIFIED=NO` (`NOT VERIFIED` / `연결 미검증`). Next work is `PHASE_12B1_RELEASE_DELIVERY_CI_ACCEPTANCE_AND_MERGE`.

Phase 11A introduced the Dashboard home and System page backed by a bounded SQLAlchemy read model. Phase 11B completes exact Universe, Factor, Ranking, and Sector / Regime Research. Phase 11A/B/C and Web v1 are COMPLETE. PR #53 merged Backtest; PR #54 merged Web v1 and post-merge Foundation CI #181 passed. Phase 11D is COMPLETE: PR #55 merged as `c3803b60af6de991a41477424235fb57bdc9c44a` and post-merge [Foundation CI #185](https://github.com/tlsghwls44/Richman/actions/runs/37016122327) passed on that exact SHA. Phase 11E is COMPLETE: [PR #56](https://github.com/tlsghwls44/Richman/pull/56) merged as `dd1109563c0aa84a94d69b9a5a3f0de441e6a9b0`; post-merge [Foundation CI #189](https://github.com/tlsghwls44/Richman/actions/runs/37029705069) PASS on that exact SHA. `PHASE_11E=COMPLETE`, `PHASE_11_COMPLETE=YES`.

## Current Phase 11 lifecycle

| Phase 11 package | Current status |
| --- | --- |
| 11A Dashboard / System | COMPLETE (accepted) |
| 11B Research: Universe → Factors → Ranking → Sector / Regime | COMPLETE (11B1 and 11B2 accepted) |
| 11C Backtest | COMPLETE (accepted; PR #53 merged) |
| Web v1 | COMPLETE (PR #54 merged; post-merge Foundation CI #181 PASS) |
| 11D Portfolio | COMPLETE (PR #55 merged; post-merge Foundation CI #185 PASS) |
| 11E Orders / OMS | COMPLETE (PR #56 merged; post-merge Foundation CI #189 PASS) |

`PHASE_11B2_ACCEPTANCE=PASS`, `PHASE_11B_COMPLETE=YES`, and `PHASE_11_COMPLETE=YES`.

## Phase 11B1 acceptance closeout

The statuses below record the historical PR #51 closeout. Phase 11B2 subsequently completed Phase 11B through merged PR #52 and successful post-merge Foundation CI Run #172.

```text
PHASE_11B1_ACCEPTANCE=PASS
PHASE_11B_COMPLETE_AT_PR_51=NO
PHASE_11_COMPLETE_AT_PR_51=NO
```

PR #51 passed Foundation CI Run #165 on head 33bd90ddb1d9718b8034ba6e4582c28d07cfc9c7: 744 backend tests passed with 0 skipped and 3 warnings. PostgreSQL integration exercised published Universe and Ranking history/detail plus filtered child paging, rights revocation, exact SHA handling, persisted competition ranks 1, 1, 3, large exact integers, and the actual FastAPI read-only session boundary. Browser visual/accessibility acceptance passed for Dashboard/System regression, Research landing, Universe detail, and Ranking detail at 1440x1000, 768x1024, 390x844, and 375x812.

The accepted 11B1 scope is local read-only Research. Factor detail and Sector / Regime detail were added in 11B2. At the PR #51 closeout, Phase 11B and Phase 11 remained incomplete. Phase 11B2 later completed Phase 11B; Phase 11 subsequently completed through PR #56 and post-merge Foundation CI #189.

## Scope and security boundary

- Product APIs are `NO_AUTH_LOCAL_ONLY`. They accept requests only when `APP_ENV` is `LOCAL` or `DEVELOPMENT` and the direct peer address is loopback. Other environments and remote peers receive a sanitized 404.
- Next.js development and production-start commands bind explicitly to `127.0.0.1`. Private API mode is for local use only; remote private-data access remains closed until application authentication and authorization exist. The frontend-only synthetic Preview above is a separate public presentation mode.
- `API_BASE_URL` is read only by Next.js server components and the web read client accepts loopback URLs only. Browser code never calls FastAPI or PostgreSQL.
- PostgreSQL product sessions begin with `SET TRANSACTION READ ONLY` and use `REPEATABLE READ` so preflight and verification share one database snapshot. Product queries are SQLAlchemy `SELECT` statements; no migration is added.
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

The `/dashboard` Dashboard, `/system` System page, and Research/Backtest/Portfolio surfaces share an AppShell. `/` is the separate Web v1 Landing page. Desktop uses a left sidebar, compact context header, and bounded main content. At tablet and mobile widths, the sidebar gives way to a compact header and native accessible dialog drawer. The drawer has a visible focus style, a close control, native Escape handling, and Dashboard/Research/Backtests/Portfolio/System links. Cards stack on narrow screens; SHA values wrap without hiding the full text.

The light-first layout uses local CSS tokens and no component library, charts, or table package. Empty, restricted, ambiguous, API-unavailable, invalid-response, and database-unavailable states keep the shell available and never fabricate production data.

Result grades remain visible beside available metadata, including `BOUNDED_SYNTHETIC_BACKTEST`, `BOUNDED_RESEARCH_PORTFOLIO`, `BOUNDED_TRADING_CORE_SIMULATION`, and `BOUNDED_KIS_PAPER_ADAPTER_SIMULATION`. These labels describe bounded results and do not imply production readiness. KIS connectivity is worded `NOT VERIFIED` / `연결 미검증`.

## Deferred work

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

The APIs keep the existing loopback-only security gate, `get_read_session()`, PostgreSQL read-only transaction, and shared current display-rights evaluator. `MIGRATION_CHANGED=NO`. No publication builder, KIS/provider request, broker credential, external company-name lookup, order action, PAPER/LIVE control, or synthetic runtime finance data is used. Phase 11B2 is accepted and merged through PR #52, with post-merge Foundation CI Run #172 PASS. `PHASE_11B_COMPLETE=YES`. `PHASE_11_COMPLETE=YES`.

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

Phase 11C preserves local-only unauthenticated access, loopback-only web/API binding, and the closed remote dashboard gate. `MIGRATION_CHANGED=NO`; repository migration head remains `0012_phase10_kis_paper_adapter`. Phase 11C implementation is merged through PR #53 as `532a0b971a7a2fd58eea982178e4ec885e01b0d2` and is COMPLETE. Web v1 subsequently completed through PR #54 and post-merge Foundation CI #181 PASS. Historical CI evidence below is scoped to its recorded head; Phase 11D was subsequently accepted through PR #55 and exact-head post-merge Foundation CI #185.

Historical pre-docs evidence: `PRE_DOCS_ACCEPTANCE_HEAD=146be238c35577803640709c31230a00ce56f843`, `PRE_DOCS_ACCEPTANCE_RUN=175` (run ID `36708157157`), `PRE_DOCS_ACCEPTANCE=PASS`. Run #175 passed Backend and Frontend foundation with 779 backend tests passed, 0 skipped, and 3 warnings. Run #175 predates the Phase 11C merge and Web v1; it is not acceptance evidence for Phase 11D.

`PHASE_11_COMPLETE=YES`. Current work is `PHASE_12B1_RELEASE_DELIVERY_CI_ACCEPTANCE_AND_MERGE`.

## Phase 11D Portfolio read-only implementation

Status: `PHASE_11D=COMPLETE`. Phase 11D is COMPLETE: PR #55 merged as `c3803b60af6de991a41477424235fb57bdc9c44a` and post-merge [Foundation CI #185](https://github.com/tlsghwls44/Richman/actions/runs/37016122327) passed on that exact SHA. The implementation-checkpoint evidence below is retained as historical evidence; the accepted current Orders / OMS scope is documented in Phase 11E below.

### Published authority and bounded verification

The sole Portfolio authority is the exact PUBLISHED Phase 8 `PortfolioSnapshot` canonical bytes with grade `BOUNDED_RESEARCH_PORTFOLIO`. `market_data.portfolio_holdings` and `market_data.portfolio_rebalance_deltas` are verified persisted copies; sector weights remain inside the canonical snapshot. GET paths call neither `build_portfolio_snapshot()` nor artifact-store replay. They restore `$date`/`$uuid` through the existing canonical codec, reconstruct the typed snapshot, require exact canonical byte roundtrip, and preserve the Phase 8 semantic self-hash rather than assuming SHA256 of the full stored bytes.

Before loading large authority content, SQL preflight bounds canonical/definition sizes, persisted child counts and byte totals, the complete previous Portfolio chain, and the exact Ranking/Factor/Universe/Sector source projections. Verification compares the Definition SHA, snapshot/holding/delta identities, every parent/child column, canonical child bytes, and complete persisted coverage. Existing model validators verify floor allocation, holding values, cash/equity conservation, investable budget, all weights, turnover, and constraint summaries. Explicit cross-record checks additionally require unique sector labels with exact holding coverage, matching holding/delta reference authority, exact rank <= top_k membership including cutoff ties, delta keys equal to previous/current holding union, previous cash and target quantities, exact quantity transitions, and compatible strictly increasing lineage dates. Cycles and dangling ancestry fail closed.

Every exact Ranking and Sector / Regime source is verified with accepted shared lineage helpers. The shared `datasets_displayable` authority checks current eligibility using capture/run-pinned policy versions across current and ancestor datasets, including reference captures for removed securities. Missing, expired, revoked, unknown, or unsupported rights fail closed. Shared rights joins preserve missing policy/source rows so they cannot disappear beside valid rows. No policy details, provider payload, canonical bytes, artifact path, SQL, or DSN is returned.

| Web read budget | Bound |
| --- | --- |
| History page | default 25, max 50 |
| History candidate scan | max 101 |
| Child page | default 25, max 100 |
| Holdings / sector weights / deltas per snapshot | 1,000 / 1,000 / 2,000 |
| Canonical snapshot | 8 MiB |
| Canonical decoded nodes / nesting depth | 100,000 / 64 |
| Persisted child canonical total | 16 MiB |
| Previous Portfolio lineage nodes | 512 |
| Authority binary bytes per request | 128 MiB |

These Web budgets do not alter Phase 8 business constraints. Shared source projections reserve a conservative byte bound for repeated reads. No authority is silently truncated; budget failure is sanitized `500 PORTFOLIO_READ_LIMIT_EXCEEDED`.

### Five additive GET APIs

| Route | Filters and response |
| --- | --- |
| `GET /api/v1/portfolio-snapshots` | portfolio_id, portfolio_version, as_of_date, allowed result_grade, inclusive UTC published_from/published_to; safe publication metadata only |
| `GET /api/v1/portfolio-snapshots/{sha}` | exact lowercase 64-hex SHA, PUBLISHED only; identity, capital/cash, turnover, constraints, counts, Definition/policies, exact lineage and safe provenance; no full children |
| `GET /api/v1/portfolio-snapshots/{sha}/holdings` | market/short_code; exact research targets, CLOSE reference, persisted standard code, Ranking/Sector identity and weights |
| `GET /api/v1/portfolio-snapshots/{sha}/sector-weights` | exact raw source_sector_label; target holding VALUE composition |
| `GET /api/v1/portfolio-snapshots/{sha}/rebalance-deltas` | market/short_code; previous/new target quantities, exact target change, reference CLOSE and absolute target-change notional |

History orders by `published_at DESC, portfolio_snapshot_sha256 ASC`, never performance or allocation values. Every returned publication passes canonical, lineage and rights verification. Canonical Base64URL cursors bind version, collection, normalized filters and stable ordering key. Continuation references the last safe returned publication; it contains no restricted SHA. If bounded scanning cannot produce a safe continuation, the API returns a read-limit failure instead of an empty collection. Child cursors bind exact parent and collection; security children order by market/short_code and sectors by raw deterministic source label. Sector labels are not trimmed, translated, fuzzy matched or mapped to GICS/KSIC.

Invalid SHA/filter/cursor returns `422 INVALID_REQUEST`. Missing, unpublished or restricted authority returns generic protected `404 NOT_FOUND`; an unconfigured database returns `503 DATABASE_NOT_CONFIGURED`, and database failure returns `503 DATABASE_UNAVAILABLE`. Canonical, arithmetic, identity or lineage failures return `500 INTEGRITY_FAILURE` with sanitized request ID. All responses preserve `Cache-Control: no-store`. The shared PostgreSQL dependency enforces READ ONLY and REPEATABLE READ; product queries remain SELECT-only. Disposable PostgreSQL acceptance asserts write attempts are rejected with SQLSTATE 25006.

### Portfolio presentation semantics

`/portfolio` shows publication history, URL filters/paging, and access to the most recent available publication in that filtered history. It does not invent a global current Portfolio. `/portfolio/[sha]` follows identity, scope warning, research capital/cash, holdings, target value sector composition, turnover/target deltas, Definition/constraints, exact Ranking/Sector/previous lineage, and expandable technical provenance. Desktop tables become stacked mobile cards; long integers, exact fractions, labels and SHAs wrap. Existing tokens, scope banners, badges, cards, copy actions and pagination are reused without a new chart/table/state dependency.

All amounts, quantities, ranks, top_k and counts use canonical decimal strings; signed changes reject leading zeros, `+` and `-0`. Fractions retain reduced numerator/denominator strings with positive denominator. Presentation uses BigInt and keeps the exact fraction; turnover/max_turnover are non-negative and may exceed one. Portfolio sector composition means target holding VALUE share, distinct from Phase 7 Ranking member-share exposure.

`SIGNAL_DATE_CLOSE_REFERENCE_V1` means signal date T CLOSE for deterministic research valuation/construction. It provides no fill, same-day execution, T+1 OPEN, or guaranteed next-session authority. Initial/previous cash, pretrade equity, reserve, investable budget, ideal target notional and ending cash are research construction values. `target_quantity` is an integer research allocation, and `current_quantity` is the previous Portfolio target. Genesis has no previous SHA/cash and zero current quantities; successors reprice previous targets at current T CLOSE and preserve previous ending cash. Multiple successors are permitted.

Delta rows say **Increase target**, **Decrease target**, or **Maintain target**. They represent research target transitions, not BUY/SELL, orders, TradingIntent, risk approval, broker/account positions, PAPER/LIVE execution, or execution controls. At the historical Phase 11D checkpoint, Portfolio was active in both shell navigation surfaces and Orders remained inactive/404. Phase 11E now activates Orders / OMS. Dashboard links `/portfolio/{sha}` only for AVAILABLE with an exact SHA. Existing bounded terminal-graph selection is unchanged: multiple terminals/invalid graphs are never guessed, and NO_DATA/RESTRICTED/AMBIGUOUS have no exact link. Historical/branch exact reads remain available when their own authority passes.

### Synthetic Demo and acceptance evidence

The normal frontend-only Demo contains an invented genesis/successor chain with valid exact Ranking/Sector/previous links, floor-allocated holdings, conserved capital/cash, reduced rational weights, an integer above Number.MAX_SAFE_INTEGER, and positive/negative/zero deltas including an added and removed security. Fixtures use deterministic BigInt arithmetic and are presentation fixtures, not canonical backend artifacts. Separate regression coverage retains AMBIGUOUS with no Portfolio link. Unit tests inject a throwing normal network fetcher into every synthetic Portfolio path and require zero calls; browser acceptance also configures a loopback API trap and requires zero server/API and private browser calls.

Historical Phase 11D local verification passed: pytest 746 passed / 124 skipped / 3 warnings; Ruff, formatting, mypy, strict pip-audit, npm ci, 54 frontend tests, ESLint, TypeScript, Next build, full browser acceptance, npm audit and git diff whitespace checks. PostgreSQL integration is **SKIPPED locally**, because TEST_DATABASE_URL is unavailable; disposable PostgreSQL CI remains authoritative. Dependency audits report no high/critical npm vulnerabilities and no pip vulnerabilities. Four-viewport history/detail acceptance checks exact Dashboard/history navigation, filters/pagination, exact copy, mobile navigation, no horizontal overflow, no trading controls, synthetic zero-network behavior and `/orders` 404.

CI requires non-empty images and uploads `phase11d-portfolio-browser-acceptance` from `apps/web/output/playwright/phase11d/`:

- `portfolio-desktop-1440x1000.png`
- `portfolio-tablet-768x1024.png`
- `portfolio-mobile-390x844.png`
- `portfolio-narrow-mobile-375x812.png`
- `portfolio-detail-desktop-1440x1000.png`
- `portfolio-detail-tablet-768x1024.png`
- `portfolio-detail-mobile-390x844.png`
- `portfolio-detail-narrow-mobile-375x812.png`

Screenshots are ignored local outputs and CI artifacts. Local results predate the single feature commit; CI reruns on the pushed feature SHA. The historical implementation checkpoint created no PR or merge and recorded `PHASE_11E_STARTED=NO`; PR #55 subsequently accepted and merged Phase 11D. `MIGRATION_CHANGED=NO` and migration head `0012_phase10_kis_paper_adapter` describe the historical Phase 11D package. Current `PHASE_11_COMPLETE=YES` follows PR #56; all local-only security/readiness gates remain in force.

## Phase 11E Orders / OMS read-only implementation

Phase 11E is COMPLETE: [PR #56](https://github.com/tlsghwls44/Richman/pull/56) merged as `dd1109563c0aa84a94d69b9a5a3f0de441e6a9b0`; post-merge [Foundation CI #189](https://github.com/tlsghwls44/Richman/actions/runs/37029705069) PASS on that exact SHA. `PHASE_11E=COMPLETE`, `PHASE_11_COMPLETE=YES`. Baseline is exact `origin/main@c3803b60af6de991a41477424235fb57bdc9c44a`, the Phase 11D merge through PR #55 with post-merge Foundation CI #185 PASS. UI redesign debt remains OPEN and does not block Phase 11E. Figma and Web v1 remain frozen.

### Accepted authority and security

Phase 11E reads the accepted Phase 9 `BOUNDED_TRADING_CORE_SIMULATION` contract: TradingCoreDefinition, TradingIntent, RiskDecision, TradingBatch, OMSOrder, normalized observations/external snapshots, OMSEvent, ReconciliationRun and ReconciliationFinding. The seven immutable/append-only tables from `0011_phase9_trading_core` remain storage authority. No new aggregate domain, migration, projection table, mutable current state, provider call, authenticated KIS call, account query or execution operation is introduced. At the Phase 11E checkpoint, migration head was `0012_phase10_kis_paper_adapter`.

Protected reads reuse the direct-peer/local product guard, PostgreSQL `SET TRANSACTION READ ONLY` and existing REPEATABLE READ isolation. The verifier preflights counts/canonical bytes, decodes with the existing canonical codec, requires byte-exact roundtrip and semantic hashes, compares every materialized column and complete child membership, and verifies exact Portfolio ancestry with accepted Phase 11D `verify_portfolio`. Source display rights use the shared current-rights evaluator. Intent and Decision identity relationships/caches remain scoped by Batch. Batch SHA excludes `oms_orders`; every Order must separately bind its exact Batch, approved Intent, Portfolio, security, side, quantity and reference values.

Intents bind exact nonzero Portfolio deltas under `NONZERO_PORTFOLIO_DELTA_V1`. Risk retains `BOUNDED_REFERENCE_NOTIONAL_RISK_V1` and `ALL_OR_NOTHING_BATCH_RISK_V1`, exact predicates and PASS/BLOCKED disposition. A RISK_BLOCKED Batch retains individual mixed PASS/BLOCKED decisions and has zero Orders. NO_ACTION has no Intents, Decisions or Orders. READY has one internal Order per approved Intent and does not mean submitted, broker accepted, PAPER active or LIVE active.

### OMS and reconciliation

Only `replay_oms_events(order, complete_verified_event_chain)` projects current state. Zero events means READY: an internal identity exists and no submission event is recorded. Event indexes are contiguous 1..N; duplicate identity is `(order_sha256, source_event_id)` independent of source system. Canonical semantics, normalized fields, hashes, monotonic fills/notionals, unchanged-quantity/unchanged-notional and no-overfill rules are checked. Pagination occurs after complete admitted-chain replay. State names remain READY, SUBMITTING, ACKNOWLEDGED, PARTIALLY_FILLED, FILLED, CANCEL_PENDING, CANCELLED, REJECTED and UNKNOWN. A partial fill while CANCEL_PENDING becomes PARTIALLY_FILLED under actual v1 behavior. Valid `KIS_PAPER_FAKE` events are included and labeled fake/synthetic evidence; no actual KIS activity is implied.

UNKNOWN means the submission outcome is ambiguous, never NOT_SUBMITTED or safe-to-retry evidence. `AUTO_RESUBMIT=FORBIDDEN`; no resend control exists. Resolution requires accepted explicit reconciliation evidence, matching correlation/requested quantity and normalized snapshot, with an immutable `RECONCILIATION_RESOLVED` event. The event is at historical prefix length + 1, source RECONCILIATION, source ID `resolve:<run SHA>`, and binds resolved membership/external snapshot. Ordinary ACK cannot resolve UNKNOWN.

Reconciliation verifies canonical_input/input SHA, canonical_run/run SHA/policy, complete findings, external snapshots and every exact historical event SHA prefix. Findings are recomputed against historical projections, not today's later state. Resolution cross-links and dependency cycles fail closed. Every local Order has authorized Batch/Portfolio/source ancestry; zero-local runs are protected 404. Orphans may be displayed only within an otherwise authorized run, and do not create/adopt local Orders. EXTERNAL_MISSING means no correlated snapshot occurred in that input, not account-wide absence. Exact finding enums are MATCHED, EXTERNAL_MISSING, EXTERNAL_ORPHAN, STATE_MISMATCH, QUANTITY_MISMATCH, FILL_MISMATCH, UNKNOWN_UNRESOLVED and UNKNOWN_RESOLVED.

### Eight GET APIs and pagination

| API | Contract |
| --- | --- |
| `/api/v1/trading-batches` | History; Portfolio/definition SHA, status, as_of_date, accepted grade, created_from/to filters; created_at DESC then batch SHA ASC |
| `/api/v1/trading-batches/{sha}` | Exact Batch metadata, Definition caps/policies, safe counts/notionals/provenance |
| `/api/v1/trading-batches/{sha}/items` | Complete verified Intent/Decision/optional Order join; market, exact short_code, side, risk disposition; market/short_code/Intent SHA ASC |
| `/api/v1/orders/{sha}` | Exact internal Order, parent lineage, complete replayed state, exact requested/filled/remaining values and authorized reconciliation references |
| `/api/v1/orders/{sha}/events` | Complete replay before event_type/resulting_state filtering and event_index ASC pagination |
| `/api/v1/reconciliation-runs` | Verified canonical local membership; optional Batch/Order SHA and finding type, created_from/to; created_at DESC then run SHA ASC |
| `/api/v1/reconciliation-runs/{sha}` | Exact historical input/run identity, policy, scope/counts and authorized resolved references |
| `/api/v1/reconciliation-runs/{sha}/findings` | Complete run before finding_type/optional local Order filter and finding_index ASC pagination |

There is no Intent/Risk/Order collection endpoint, OMS-state Batch filter or write endpoint. Exact SHA routes require lowercase 64-hex with no latest fallback. Canonical keyset cursors bind version, collection, exact parent, normalized filters, limit and stable order key. Anchor and current source rights are reauthorized. Restricted candidates may be skipped; integrity-invalid candidates cannot. A bounded scan unable to prove safe continuation fails read-limit rather than truncating authority or emitting protected SHA.

| Read policy | Limit |
| --- | --- |
| History | default 25, max 50, candidate scan 101 |
| Child pages | default 25, max 100 |
| Batch Intents / Decisions / Orders | 2000 each |
| Events per Order / distinct per request | 1024 / 4096 |
| Replayed Orders / run-local Orders | 256 / 256 |
| Run external snapshots / findings | 512 / 1024; finding count <= L + X + C |
| Distinct Batch / Run closures | 64 / 64 |
| Portfolio ancestry | existing 512 nodes |
| Batch / Run / input canonical | 8 MiB each |
| Intent / Decision / Order / Event / Finding canonical | 256 KiB each |
| Batch child / Order event / Run bundle canonical total | 16 MiB / 4 MiB / 16 MiB |
| Shared Portfolio + Trading authority per request | 128 MiB; budgets preserved across helper boundaries |
| Decode per blob | 100000 nodes; depth 64 |
| Allowlisted serialized DTO response | 8 MiB |

All authoritative integer quantities, money, indexes and exposed counts use canonical decimal strings; frontend validation and BigInt preserve precision. Enum names are unchanged. Reference CLOSE is construction authority, not average fill price; no fee/tax/slippage/PnL or invented event timestamp exists. Invalid input returns 422 INVALID_REQUEST; missing/restricted/unanchored authority returns protected 404 NOT_FOUND; database gates return safe 503 DATABASE_NOT_CONFIGURED/UNAVAILABLE; invalid authority returns 500 INTEGRITY_FAILURE; budget overflow returns 500 TRADING_CORE_READ_LIMIT_EXCEEDED. Responses include request ID and Cache-Control: no-store and omit SQL, DSN, rights internals, raw canonical payloads and stacks.

### Product and synthetic Demo

`/orders` defaults to Batch history. `/orders/batches/[sha]` presents status, exact Portfolio parent, Definition/risk policies, per-Intent decisions and optional internal Orders. `/orders/[sha]` shows complete replayed state, UNKNOWN warning, exact fills/remaining, event-index timeline, reconciliation references and parent provenance. `/orders?view=reconciliation&run_sha256=...` presents historical runs/findings without an action workflow. Orders / OMS is active in desktop sidebar/mobile drawer; Portfolio remains active. Dashboard retains created_at DESC/stable-SHA candidate selection, verifies that exact Batch before an AVAILABLE link, and shows RESTRICTED without older fallback when rights fail.

The deterministic frontend-only Demo dispatches before normal transport. Fixtures show all three Batch statuses, exact mixed Risk dispositions, all nine OMS states, unresolved and explicitly reconciliation-resolved UNKNOWN, partial cancellation and all eight findings. External identities start `DEMO-EXT-` and are labeled adapter/simulation references, not KIS order numbers. All Orders surfaces retain DEMO · SYNTHETIC DATA, No real market or broker data and READ ONLY. Throwing-transport tests and browser private-API counters prove zero FastAPI, PostgreSQL, KIS, broker and provider calls. There are no submit/cancel/replace/retry/resubmit/approve/reject/resolve/reconcile/sync/trade controls.

### Browser artifacts and acceptance boundary

Browser acceptance retains Research, Backtest and Portfolio regressions, updates historical Orders-404/absent-nav assertions and verifies exact links, event state, UNKNOWN warning, reconciliation selection, filters/pagination, copy/provenance, desktop/mobile navigation, long identities, no horizontal overflow, no trading controls and synthetic zero-network behavior.

CI requires all 16 nonempty screenshots in `phase11e-orders-oms-browser-acceptance` at `apps/web/output/playwright/phase11e/`:

- `orders-{desktop-1440x1000,tablet-768x1024,mobile-390x844,narrow-mobile-375x812}.png`
- `batch-detail-{desktop-1440x1000,tablet-768x1024,mobile-390x844,narrow-mobile-375x812}.png`
- `order-detail-{desktop-1440x1000,tablet-768x1024,mobile-390x844,narrow-mobile-375x812}.png`
- `reconciliation-{desktop-1440x1000,tablet-768x1024,mobile-390x844,narrow-mobile-375x812}.png`

Local screenshots remain ignored. Required checks are ruff, formatting, mypy, pytest, strict pip-audit, git diff checks, npm ci/test/lint/typecheck/build/browser, npm high/critical audit, client-secret isolation and production smoke. Without TEST_DATABASE_URL, local PostgreSQL integration is SKIPPED; pushed exact-head CI is authoritative for PostgreSQL. The historical implementation checkpoint had one feature commit and one push. PR #56 subsequently accepted and merged this package; post-merge Foundation CI #189 PASS.

`NO_AUTH_LOCAL_ONLY=YES`, `WEB_SERVER_BINDING=LOOPBACK_ONLY`, `REMOTE_DASHBOARD_SECURITY_GATE=CLOSED`, `BOUNDED_TRADING_CORE_READY=YES`, `TRADING_CORE_READY=NO`, `BACKTEST_GRADE_READY=NO`, `PIT_DATASET_READY=NO`, `P2_PIT_DATASET_READY=NO`, `P2_BOUNDED_INGEST_READY=NO`, `MARKET_DATA_GATE=NO_GO`, `PAPER_READY=NO`, `LIVE_READY=NO`, `REAL_KIS_CONNECTIVITY_VERIFIED=NO`, and `PHASE_11_COMPLETE=YES` remain in force.

### Phase 11E local closeout evidence

Local validation of the complete uncommitted feature package passed: pytest **1011 passed / 125 PostgreSQL skips / 3 warnings**, Ruff, formatting, mypy, strict pip-audit, Python wheel/sdist build, npm ci, **64 frontend tests**, ESLint, TypeScript, production Next build, client-secret isolation, production smoke and npm audit (**0 vulnerabilities; high=0, critical=0**). Complete browser acceptance passed the retained Research/Backtest/Portfolio regression and four-viewports Orders/Batch/Order/reconciliation flows with 16 nonempty screenshots, no horizontal overflow or trading controls, and zero synthetic private-API/provider calls. PostgreSQL integration is **SKIPPED locally**, because TEST_DATABASE_URL is unavailable. These local results precede the one final feature commit; later exact-head GitHub CI remains authoritative for PostgreSQL and acceptance.

## Phase 11E acceptance closeout and Phase 12A

Phase 11E is COMPLETE: [PR #56](https://github.com/tlsghwls44/Richman/pull/56) merged as `dd1109563c0aa84a94d69b9a5a3f0de441e6a9b0`; post-merge [Foundation CI #189](https://github.com/tlsghwls44/Richman/actions/runs/37029705069) PASS on that exact SHA. `PHASE_11E=COMPLETE`, `PHASE_11_COMPLETE=YES`. Phase 11A/B/C/D/E and Web v1 are accepted. Historical local verification above is retained as historical evidence.

Phase 12A is `PHASE_12A=COMPLETE`: [PR #57](https://github.com/tlsghwls44/Richman/pull/57) merged as `9519bb5e3a3c872f3f6d8b8a3bd2f2d2b1e95282`; exact-merge [Foundation CI #193](https://github.com/tlsghwls44/Richman/actions/runs/37091628868) PASS. `PHASE_12_COMPLETE=NO`. The disabled Worker is independent of the Web/API lifecycle and adds no dashboard UI, remote control API or trading control. Its additive operations migration advances the current repository head to `0013_phase12a_worker_operations`; the earlier migration references above describe the Phase 11 packages. The [12A contract and runbook](../phase12/DISABLED_WORKER_RUNTIME.md) defines operational READY, stale lease policy, full recovery and external evidence debt.

Phase 12B1 is `PHASE_12B1_IMPLEMENTATION_READY_FOR_ACCEPTANCE`: candidate release bundle, offline verification/install and identity, unchanged explicit migration delivery, systemd static template and disposable local release drill only. No Dashboard UI/API contract changes or remote operational surface are introduced. `PHASE_12B_COMPLETE=NO`, `PHASE_12_COMPLETE=NO`. See [release/install runbook](../phase12/RELEASE_DELIVERY.md). Next work: `PHASE_12B1_RELEASE_DELIVERY_CI_ACCEPTANCE_AND_MERGE`.
