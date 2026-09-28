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

Market Data → Universe → Factor → Ranking → Portfolio → Strategy → Risk → OMS → Execution → Korea Investment API는 후속 목표다. 현재 실행되는 것은 상태 API와 최소 웹 화면이다.

## Project Progress

### Current Position

- Current Phase: Phase 11A Dashboard shell and read API accepted; Phase 11 remains in progress, with 11B–11E deferred
- Current accepted packages: P2-00 through P2-10; Phase 3 Universe; P