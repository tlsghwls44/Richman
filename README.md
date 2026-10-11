# Richman

Personal Autonomous Quant Trading Platform — 한국 주식 Quant Platform의 안전한 개발 기반.

Source of Truth: `main`<br>
Acceptance base before Phase 3 PR #40: `main@4db6dd5090cfb3d2ff998e2a201a48112dcf4932`<br>
P2-09B/P2-10 implementation HEAD: `b05092a7e30124d10d024e57342be9aad1a42d7a` | PR #39<br>
Phase 3 implementation HEAD: `e77e135df096c5c833b284474bcc0f3d78a69b06` | PR #40<br>
Phase 4 acceptance baseline: `main@6bd905d5252c69427226b42dded7cb1f40ae3a26` | PR #41 implementation HEAD: `c3877a02e3eb120382cff6289a8a986c598dd1c2` | Foundation CI Run #112<br>
Phase 5 Ranking acceptance: PR #42 | CI Run #117 PASS on `3d741086b000028de8e0d0f916933f1889ba212e`

Phase 1 Foundation and P2-00 through P2-10 bounded implementation packages are accepted. P2-09B and P2-10 passed Foundation CI Run #100. Phase 2 bounded implementation is complete. Phase 3 now accepts a bounded ResearchRun-pinned research fixture; PIT readiness, provider ingestion, Market Data, PAPER and LIVE gates remain closed. No real KRX/OpenDART payload or shared Supabase write was used. Evidence and limitations are in the [Phase 2 Bounded Plan](docs/phase2/BOUNDED_IMPLEMENTATION_PLAN.md), [Phase 2 Acceptance](docs/phase2/ACCEPTANCE.md), and [Phase 3 Universe](docs/phase3/UNIVERSE.md).

Phase 3 point-in-time Universe was accepted with PR #40 on `e77e135df096c5c833b284474bcc0f3d78a69b06`. Foundation CI Run #105 passed: 508 tests, including disposable PostgreSQL Universe integration; migration 0005, Alembic check, wheel/sdist build, installed-wheel smoke, and dependency audit passed. This accepts only bounded exact-pin Universe and ResearchRun input-pin behavior. `P2_RESEARCH_DATASET_READY=YES` is limited to the `BOUNDED_RESEARCH` fixture with restrictions and known gaps; it is not backtest-grade. PIT/provider ingestion and Market Data, PAPER and LIVE gates remain closed. See [Phase 3 Universe](docs/phase3/UNIVERSE.md).

PR #41's initial acceptance review identified a FactorSet validation bypass caused by Pydantic `model_copy(update=...)`. Rework commit `c3877a02e3eb120382cff6289a8a986c598dd1c2` now reconstructs and revalidates the supplied set before database access; incomplete, duplicate, and nested-invalid copies are rejected. Foundation CI Run #112 passed on that head: 522 tests passed with no skips, including disposable PostgreSQL Factor integration and migration 0006. Phase 4 Factors is accepted within its raw-factor scope; see [Phase 4 Factors](docs/phase4/FACTORS.md).

Phase 5 Ranking is accepted for exact persisted FactorSnapshot inputs: exact percentile midranks, equal integer v1 weights, contribution explanations, competition ranks, and immutable PostgreSQL publication. Foundation CI Run #117 passed 535 tests with no skips, including Ranking integration and migration 0007. This is bounded research ranking only; it makes no empirical alpha or backtest-grade claim. See [Phase 5 Ranking](docs/phase5/RANKING.md).

Phase 6 bounded backtesting was accepted through PR #43 after Foundation CI Run #123 passed on implementation head `e03194dc08360896536beaf582c90ccc0a1ea098`: 560 tests passed with 3 warnings, including disposable PostgreSQL integration, migration 0008, and Alembic check. The Run #122 blockers (ORM/migration index parity, stale migration-head assertion, and sequence-type mismatch in a date assertion) were resolved without changing backtest semantics or migration 0008. The simulator uses exact persisted Ranking references, next pinned-date OPEN-to-CLOSE fills, and exact rational costs/returns. Results remain `BOUNDED_SYNTHETIC_BACKTEST`; `BACKTEST_GRADE_READY=NO`. PIT, adjusted-price, corporate-action, and full-session-calendar evidence are absent. See [Phase 6 Backtesting](docs/phase6/BACKTESTING.md).

Phase 7 Sector / Regime was accepted through PR #44 on 2026-09-26. Phase 8 Portfolio was accepted through PR #45 after canonical artifact decoding was fixed and Foundation CI Run #131 passed on head `55f09978dcbba176fc5a3a1e8ef824b5fb1a9400`: 598 tests passed, 0 skipped, and 3 warnings with disposable PostgreSQL. The Portfolio resolves exact persisted Ranking and Sector/Regime references, rechecks current rights, uses exact signal-date Daily CLOSE only as a valuation reference, preserves reserve cash, validates name/sector/turnover limits without optimization, and publishes immutable target deltas. It remains `BOUNDED_RESEARCH_PORTFOLIO`; it is not a broker order and does not promote backtest, PAPER, or LIVE readiness. See [Phase 8 Portfolio](docs/phase8/PORTFOLIO.md).

Broader Market Data, Strategy, Risk, OMS, Execution, and broker readiness remain separate gates. Accepted bounded research authority and local read surfaces do not open those gates.

## Project Progress

Web v1 is COMPLETE: PR #54 is merged and post-merge Foundation CI Run #181 passed. Its original accepted baseline was `origin/main@abf731f1d8dd520a6b2bf1ab0aff8e278046c306`; Phase 11E uses the later Phase 11D merge baseline below. `/` is Landing, `/dashboard` is Dashboard; `/research`, its four exact-SHA detail routes, `/backtests`, `/backtests/[sha]`, and `/system` retain the accepted read contracts. The frozen [Richman Figma source](https://www.figma.com/design/wgH4mlz54FfU6TqZ2zGAkn) and Web v1 design remain frozen.

Phase 11D implements `/portfolio` and `/portfolio/[sha]`, active desktop/mobile Portfolio navigation, and an exact authorized Dashboard Portfolio link. Its status is `PHASE_11D=COMPLETE`: [PR #55](https://github.com/tlsghwls44/Richman/pull/55) merged as `c3803b60af6de991a41477424235fb57bdc9c44a`; post-merge [Foundation CI #185](https://github.com/tlsghwls44/Richman/actions/runs/37016122327) passed on that exact SHA. The five additive GET APIs verify PUBLISHED canonical Phase 8 Portfolio authority, persisted copies, arithmetic, exact Ranking/Sector lineage, previous Portfolio ancestry, and current shared display rights before returning bounded allowlisted DTOs. Research integer targets and rebalance deltas are display-only; they are not account positions, broker cash, orders, or executions. `SIGNAL_DATE_CLOSE_REFERENCE_V1` remains signal-date CLOSE valuation/construction authority. Exact integer strings and reduced rational strings retain precision through BigInt presentation. No builder/replay, migration, provider/broker call, or trading control is added. Orders / OMS is now active through Phase 11E. See the [Phase 11D implementation contract](docs/phase11/DASHBOARD.md#phase-11d-portfolio-read-only-implementation).

Vercel Preview defaults to a frontend-only synthetic provider. Explicit `RICHMAN_DEMO_MODE=synthetic` also enables it locally. Every demo screen shows `DEMO · SYNTHETIC DATA`, `No real market or broker data`, and `READ ONLY`. Fixtures contain invented identities and values; no FastAPI, PostgreSQL, KIS, broker, or market-provider call occurs. Production defaults to demo OFF and the production build guard rejects it unless synthetic mode is explicitly configured. Normal local/API mode retains the loopback-only private API gate. See the exact [Web v1 implementation and verification contract](docs/phase11/DASHBOARD.md#web-v1-figma-implementation).

Local demo: in `apps/web`, set `RICHMAN_DEMO_MODE=synthetic` and run `npm run dev`. The server binds to `127.0.0.1`; open `http://127.0.0.1:3000`. No private API or database configuration is needed.

| Phase 11 package | Current status |
| --- | --- |
| 11A Dashboard / System | COMPLETE (accepted) |
| 11B Research: Universe → Factors → Ranking → Sector / Regime | COMPLETE (11B1 and 11B2 accepted) |
| 11C Backtest | COMPLETE (accepted; PR #53 merged) |
| Web v1 | COMPLETE (PR #54 merged; post-merge Foundation CI #181 PASS) |
| 11D Portfolio | COMPLETE (PR #55 merged; post-merge Foundation CI #185 PASS) |
| 11E Orders / OMS | COMPLETE (PR #56 merged; post-merge Foundation CI #189 PASS) |

`PHASE_11B2_ACCEPTANCE=PASS`, `PHASE_11B_COMPLETE=YES`, and `PHASE_11_COMPLETE=YES`. `UI_REDESIGN_DEBT=OPEN`; `UI_REDESIGN_BLOCKS_PHASE_11D=NO`; `UI_REDESIGN_BLOCKS_PHASE_11E=NO`.

### Phase 11B1 Research Universe and Ranking (accepted)

The 11B1 package adds `/research`, `/research/universes/[sha]`, and `/research/rankings/[sha]`, with read-only APIs for published Universe history, exact Universe metadata and membership decisions, published Ranking history, exact Ranking lineage, and paginated entries with factor contributions. It reuses the Phase 11A local-only request gate, shared current-rights authority, loopback API client, and PostgreSQL read-only transaction dependency.

The research pages describe published, bounded-grade records. They do not imply a recommendation, alpha, live market state, or broker authority. Company-name authority is unavailable, so securities are identified by market and short code, with persisted standard code only where present. Membership and entry lists use bounded keyset pagination with URL filters and cursors. Exact rational values and large integers remain decimal strings; persisted competition ranks retain ties such as `1, 1, 3`.

The 11B1 package used desktop semantic tables and mobile Universe/Ranking cards without adding table, chart, or state libraries. It did not complete Phase 11B or Phase 11. Phase 11B2 subsequently supplied the remaining detail routes and was merged through PR #52 as `fccfb102f43d615839ef8b2135d24af12cb9aed6`; post-merge Foundation CI Run #172 passed. Phase 11B is complete; Phase 11 subsequently completed through PR #56 and post-merge Foundation CI #189.

Phase 11B1 was accepted in PR #51 after Foundation CI Run #165 passed on head 33bd90ddb1d9718b8034ba6e4582c28d07cfc9c7: 744 tests passed, 0 skipped, and 3 warnings. PostgreSQL route acceptance and browser visual/accessibility acceptance passed. Browser evidence covers 1440x1000, 768x1024, 390x844, and 375x812; Research, Universe, Ranking, competition ties, filter/cursor behavior, mobile navigation, responsive overflow, and client-secret isolation passed. Screenshots are retained in the phase11b1-browser-acceptance artifact.

```text
PHASE_11B1_ACCEPTANCE=PASS
PHASE_11B2_ACCEPTANCE=PASS
PHASE_11B_COMPLETE=YES
PHASE_11_COMPLETE=YES
NEXT_RECOMMENDED_WORK=NOT_YET_SCOPED
```

### Current Position

- Current Phase: Phase 11A/B/C/D/E, Web v1, Phase 12A, Phase 12B1/B2/B3 and Phase 12C are COMPLETE. `PHASE_12B_COMPLETE=YES`, `PHASE_12C_IMPLEMENTATION=COMPLETE`, `PHASE_12C_ACCEPTANCE=PASS`, and `PHASE_12_COMPLETE=NO`. The next implementation scope has not been selected.
- Accepted packages: P2-00 through P2-10; Phases 3-10; Phase 11A/B/C/D/E; Web v1; Phase 12A. PR #57 merged as `9519bb5e3a3c872f3f6d8b8a3bd2f2d2b1e95282`; exact-merge Foundation CI #193 PASS. Phase 12B1: `PHASE_12B1=COMPLETE`: [PR #59](https://github.com/tlsghwls44/Richman/pull/59) merged as `dcc694e63f9d4a9fffb09f2f5339de36321886b0`; exact-merge [Foundation CI #202](https://github.com/tlsghwls44/Richman/actions/runs/37181222762) PASS; `phase12b1-release-bundle` artifact ID `11295311586`. Phase 12B2 is COMPLETE via PR #60 / exact-merge CI #205. Phase 12B3 is COMPLETE via PR #61 / exact-merge CI #216.
- Phase 12C is accepted through [PR #63](https://github.com/tlsghwls44/Richman/pull/63), squash-merged as `c270084bdb2c223ff042ba814b1af149f85dc7a6`; exact-main [Foundation CI #245](https://github.com/tlsghwls44/Richman/actions/runs/38119284599) PASS. PAPER/LIVE remain disabled.


## Phase 11B2 Factors and Sector / Regime

Phase 11B2 completes the local Research implementation across `/research`, `/research/universes/[sha]`, `/research/factors/[sha]`, `/research/rankings/[sha]`, and `/research/sector-regime/[sha]`. Recent Factor and Sector / Regime history is shown on `/research`; there are no separate history routes. Detail navigation follows exact persisted lineage: Factor to Universe, Ranking to Universe and Factor, and Sector / Regime to Ranking.

Factor history, exact detail, and observations are served by `GET /api/v1/research/factor-snapshots`, `/{sha}`, and `/{sha}/observations`. Sector / Regime history, exact detail, assignments, and exposures are served by `GET /api/v1/research/sector-regime-snapshots`, `/{sha}`, `/{sha}/assignments`, and `/{sha}/exposures`. History defaults to 25 and caps at 50; child pages default to 25 and cap at 100. Cursors bind the exact parent SHA, filters, version, and stable key.

`SIZE_MARKET_CAP_RAW` v1 and `LIQUIDITY_TRADING_VALUE_RAW` v1 are raw KRW inputs; `ACTIVITY_VOLUME_RAW` v1 is a raw SHARES input. Raw values are canonical non-negative decimal strings and have no direction, preference, ranking, alpha, or expected-return meaning. Signed exact fractions are reserved for breadth values; Ranking and composition fractions remain unsigned. Persisted `source_sector_label` values are shown exactly as stored and are not normalized, translated, or mapped to taxonomy. Classification wording is bounded source breadth.

The APIs reuse loopback-only security, PostgreSQL read-only sessions, and shared current display rights. No migration, publication builder, provider request, broker credentials, company-name lookup, chart/table/state library, or trading action is added. Phase 11B2 is accepted and merged through PR #52; post-merge Foundation CI Run #172 passed. `PHASE_11B_COMPLETE=YES`; Phase 11 subsequently completed through PR #56 and post-merge Foundation CI #189.

### Phase 11C Backtest read surfaces (merged)

Phase 11C adds `/backtests` and `/backtests/[sha]`, plus GET-only history, exact detail, ordered step, simulated fill, and equity APIs. The detail read verifies canonical Definition and Ranking sequence authority, the exact canonical `BacktestResult`, metric hashes, all persisted steps and fills, and current rights for every exact Ranking and its pinned source datasets before returning DTOs. It does not run a Backtest builder or expose canonical bytes.

Only stored `step_count`, `selected_count`, `fill_count`, `gross_return`, `cost_total`, `net_return`, and `max_drawdown` are displayed for overall, in-sample, and out-of-sample results. Sharpe, CAGR, volatility, alpha, beta, information ratio, statistical significance, expected return, and production performance estimates are excluded. The split follows `signal_date < oos_start_signal_date` versus `signal_date >= oos_start_signal_date`; this is a bounded synthetic split, not independent external validation or walk-forward validation.

Execution means the next Ranking date in the pinned sequence, not necessarily the next KRX trading session. `FIXED_ENTRY_EXIT_BPS_V1` is a reproducible research assumption, not a verified exchange fee, Korean tax, or broker commission schedule. Fill rows are simulated research fills and are not broker, PAPER, LIVE, or actual trades. Native accessible SVG charts use fixed-point BigInt coordinate scaling and retain exact rational table alternatives. Read limits are 10,000 steps, 50,000 total fills, and 64 MiB per canonical artifact.

Phase 11C implementation is merged through PR #53 as `532a0b971a7a2fd58eea982178e4ec885e01b0d2` and is COMPLETE. Web v1 subsequently completed through PR #54 and post-merge Foundation CI Run #181 PASS. Historical CI evidence below is scoped to its recorded head; Phase 11D was subsequently accepted through PR #55 and exact-head post-merge Foundation CI #185.

Historical pre-docs evidence: `PRE_DOCS_ACCEPTANCE_HEAD=146be238c35577803640709c31230a00ce56f843`, `PRE_DOCS_ACCEPTANCE_RUN=175` (run ID `36708157157`), `PRE_DOCS_ACCEPTANCE=PASS`. Run #175 passed Backend and Frontend foundation with 779 backend tests passed, 0 skipped, and 3 warnings. Run #175 predates the Phase 11C merge and Web v1; it is not acceptance evidence for Phase 11D.

`BACKTEST_GRADE_READY=NO`, `PIT_DATASET_READY=NO`, `P2_PIT_DATASET_READY=NO`, `P2_BOUNDED_INGEST_READY=NO`, `MARKET_DATA_GATE=NO_GO`, `PAPER_READY=NO`, `LIVE_READY=NO`, and `PHASE_11_COMPLETE=YES` remain in force. See [Phase 11 Dashboard and Backtest implementation](docs/phase11/DASHBOARD.md).

## Phase 11E Orders / OMS read-only implementation

Phase 11E starts from exact `origin/main@c3803b60af6de991a41477424235fb57bdc9c44a`. Eight GET APIs expose verified Phase 9 `BOUNDED_TRADING_CORE_SIMULATION` Batches, joined Intent/Risk/optional Order items, complete OMS event replay, and historical reconciliation authority. `/orders`, `/orders/batches/[sha]`, `/orders/[sha]`, and `/orders?view=reconciliation&run_sha256=...` are active; desktop/mobile navigation and the authorized exact Dashboard Batch link share the frozen Web v1 shell.

READY means an internal OMS identity exists; it does not mean broker submission. UNKNOWN means an ambiguous submission outcome, with `AUTO_RESUBMIT=FORBIDDEN`. Reconciliation is historical comparison evidence, with complete declared event prefixes and exact resolution cross-links. Valid `KIS_PAPER_FAKE` events are replayed and labeled fake evidence. Decimal-string DTOs retain exact values through BigInt; synthetic external IDs begin `DEMO-EXT-`. Demo dispatch precedes transport and makes zero API/database/KIS/provider/broker calls. No write endpoint, trading control, credential, mutable projection or migration is added.

Status: `PHASE_11E=COMPLETE`, `PHASE_11_COMPLETE=YES`. PR #56 merged as `dd1109563c0aa84a94d69b9a5a3f0de441e6a9b0`; post-merge Foundation CI #189 PASS on that exact SHA. See the [Phase 11E contract](docs/phase11/DASHBOARD.md#phase-11e-orders--oms-read-only-implementation).

## Phase 12A disabled Worker foundation

Phase 11E is COMPLETE: [PR #56](https://github.com/tlsghwls44/Richman/pull/56) merged as `dd1109563c0aa84a94d69b9a5a3f0de441e6a9b0`; post-merge [Foundation CI #189](https://github.com/tlsghwls44/Richman/actions/runs/37029705069) PASS on that exact SHA. `PHASE_11E=COMPLETE`, `PHASE_11_COMPLETE=YES`.

`PHASE_12A=COMPLETE`: [PR #57](https://github.com/tlsghwls44/Richman/pull/57) merged as `9519bb5e3a3c872f3f6d8b8a3bd2f2d2b1e95282`; exact-merge [Foundation CI #193](https://github.com/tlsghwls44/Richman/actions/runs/37091628868) PASS. It adds an independently runnable installed-wheel `richman-worker run|status|version` CLI, private operations migration `0013_phase12a_worker_operations`, atomic DB-time leases without stale takeover, progress-driven heartbeats, append-only audit, structured allowlisted logs and complete bounded read-only recovery. Operational scope is `DISABLED_SYNTHETIC_FOUNDATION`; every state keeps trading disabled. Web/UI and API contracts are unchanged. Worker READY means only completed foundation checks. All PAPER/LIVE, market-data, PIT and remote dashboard gates remain closed. See the [12A contract and runbook](docs/phase12/DISABLED_WORKER_RUNTIME.md). `PHASE_12_COMPLETE=NO`.

## Phase 12B1 release and delivery foundation

`PHASE_12B1=COMPLETE`: [PR #59](https://github.com/tlsghwls44/Richman/pull/59) merged as `dcc694e63f9d4a9fffb09f2f5339de36321886b0`; exact-merge [Foundation CI #202](https://github.com/tlsghwls44/Richman/actions/runs/37181222762) PASS; `phase12b1-release-bundle` artifact ID `11295311586`. Exact-source Linux x86_64 / CPython 3.12 bundles include runtime hash locks/wheelhouse, verified identity/inventory, offline installation/receipt, unchanged migrations through 0013, static systemd policy and the installed Worker release drill. See the [release/install runbook](docs/phase12/RELEASE_DELIVERY.md). Historical CI #197/#199 failures remain documented separately from accepted CI #202. `PHASE_12B_COMPLETE=NO`, `PHASE_12_COMPLETE=NO`.

## Phase 12B2 observability and alert foundation

`PHASE_12B2=COMPLETE`: [PR #60](https://github.com/tlsghwls44/Richman/pull/60) merged as `ef7ac3e1fb2a7c12325d819771cde0814fff4730`; exact-merge [Foundation CI #205](https://github.com/tlsghwls44/Richman/actions/runs/37191143420) PASS; release artifact ID `11298813108`. It supplies one read-only observation, 17 deterministic Prometheus Gauges, atomic local textfile publication, 14 tri-state alert rules, a locked versioned journal and bounded local adapters. Installed `richman-observe once` uses one snapshot for metrics and alerts. See the [observer runbook](docs/phase12/OBSERVABILITY_ALERTS.md).

## Phase 12B3 backup restore rollback foundation

`PHASE_12B3=COMPLETE`: [PR #61](https://github.com/tlsghwls44/Richman/pull/61) merged as `d1aef4f7a98145ad726475861dcf6eb522f74994`; exact-merge [Foundation CI #216](https://github.com/tlsghwls44/Richman/actions/runs/37263783184) PASS. The source-only synthetic drill backs up all 39 tables, required catalog and every referenced raw object; restores into a new process-owned DB/root; quarantines every restored scope; and tests source-rebuilt N/candidate N+1 disabled recovery with logical executable rollback on the same forward DB. Recovery evidence artifact `phase12b3-recovery-drill-evidence` ID `11326080680` passed bounded verification and contains exactly the nine metadata files defined by the runbook. No production backup CLI, database downgrade, migration, release manifest change, Web/API change or trading activation is added. See the [recovery drill runbook](docs/phase12/RECOVERY_DRILL.md). `PHASE_12B_COMPLETE=YES`, `PHASE_12_COMPLETE=NO`.

## Phase 12C disabled managed runtime scheduling (accepted)

```text
PHASE_12C=COMPLETE
PHASE_12C_IMPLEMENTATION=COMPLETE
PHASE_12C_ACCEPTANCE=PASS
PHASE_12_COMPLETE=NO
```

[PR #63](https://github.com/tlsghwls44/Richman/pull/63) was squash-merged as [accepted main `c270084bdb2c223ff042ba814b1af149f85dc7a6`](https://github.com/tlsghwls44/Richman/commit/c270084bdb2c223ff042ba814b1af149f85dc7a6). Push [Foundation CI #243](https://github.com/tlsghwls44/Richman/actions/runs/38115394409) and PR [Foundation CI #244](https://github.com/tlsghwls44/Richman/actions/runs/38117791011) passed on approved implementation head `3da199118669a49fc10251d751f2b6a3039311a1`. Exact-main [Foundation CI #245](https://github.com/tlsghwls44/Richman/actions/runs/38119284599) (run ID `38119284599`) then passed on the accepted main SHA; its [managed runtime evidence artifact `11695735033`](https://github.com/tlsghwls44/Richman/actions/runs/38119284599/artifacts/11695735033) contains exactly eight canonical files.

Exact-main acceptance includes Linux Gates A/B/C PASS, systemd lifecycle 21/21 PASS, Guard records 23/23 PASS with zero forbidden calls, 39-table authority PASS, UNKNOWN preservation PASS, and cleanup 10/10 PASS. It accepts installed disabled Worker supervision and Observer timer/lock behavior in disposable CI. PAPER/LIVE remain disabled with `TRADING_ENABLED=false`, `LIVE_TRADING_ENABLED=false`, and `AUTO_RESUBMIT=FORBIDDEN`; Phase 12 remains incomplete. The [managed runtime runbook](docs/phase12/MANAGED_RUNTIME_SCHEDULING.md) records acceptance, the pre-start restart-count contract, and historical CI #235–#242 failures. The next implementation scope remains unselected.
