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

- Current Phase: Phase 10 — bounded KIS PAPER fake adapter, Stage A read-only transport, and read-only connectivity harness accepted; real connectivity/account binding remain unverified and PAPER/LIVE gates remain closed
- Current accepted packages: P2-00 through P2-10; Phase 3 Universe; Phase 4 raw factors; Phase 5 Ranking; Phase 6 Backtesting; Phase 7 Sector / Regime; Phase 8 Portfolio; Phase 9 bounded Trading Core; Phase 10 fake KIS PAPER adapter, default-disabled read-only transport code, and offline-first connectivity harness
- Phase 9 Trading Core: `PASS` — PR #46, Foundation CI Run #137. The accepted bounded core replays exact Portfolio authority with current-rights checks, derives and risk-gates intents, and persists internal OMS events and reconciliation. Result grade is `BOUNDED_TRADING_CORE_SIMULATION`; there is no broker transport, KIS call, PAPER execution, or LIVE enablement. See [Phase 9 Trading Core](docs/phase9/TRADING_CORE.md).
- P2-09: `PASS` (P2-09A contracts and P2-09B runtime)
- P2-10: `PASS` (bounded exact-pin research fixture acceptance)
- Phase 2 bounded implementation: `COMPLETE`
- Phase 3 Universe: `PASS`
- Phase 4 Factors: `PASS` — exact-pinned raw-factor snapshots
- Phase 5 Ranking: `PASS` — exact-pinned deterministic raw-factor ranking
- Phase 6 Backtesting: `PASS` — `BOUNDED_SYNTHETIC_BACKTEST` only; backtest-grade readiness remains `NO`
- Phase 7 Sector / Regime: `PASS` — `BOUNDED_SECTOR_REGIME_RESEARCH` only; descriptive evidence, not portfolio exposure or a timing signal
- Phase 8 Portfolio: `PASS` — `BOUNDED_RESEARCH_PORTFOLIO`; portfolio construction only, with no broker or execution authority
- Phase 8 implementation: `PASS` — PR #45, Foundation CI Run #131
- Phase 10 KIS PAPER fake adapter: `PASS` — PR #47, Foundation CI Run #144 passed 649 tests with 0 skips. Fake-only submission and reconciliation; no actual KIS call or PAPER execution.
- Phase 10 Stage A real read-only transport code: `PASS` — PR #48, Foundation CI Run #147 passed 679 tests, 0 skipped, 3 warnings, with disposable PostgreSQL. Backend and Frontend passed; migration 0012 is unchanged. Transport tests use `httpx.MockTransport`; no KIS authentication, credentials, connectivity, account binding, or PAPER execution was used. `PAPER_READY=NO`, `LIVE_READY=NO`, and `REAL_PAPER_CALL_ALLOWED=NO`. See [Phase 10 KIS PAPER Adapter](docs/phase10/KIS_PAPER_ADAPTER.md).
- Phase 10 read-only connectivity harness: `PASS` — PR #49, Foundation CI Run #154 passed on implementation head `b0d8ca5405ec9ff5e3352ffab6a38f2e7c375db8`: 709 passed, 0 skipped, 3 warnings with disposable PostgreSQL 17. Backend, Frontend, migration/Alembic, build, installed-wheel smoke, and dependency audits passed. No KIS call or credential use occurred; `PAPER_READY=NO`, `LIVE_READY=NO`, and `REAL_PAPER_CALL_ALLOWED=NO`. See [KIS PAPER read-only connectivity](docs/phase10/KIS_PAPER_READONLY_CONNECTIVITY.md).
- Next work: `PHASE_10_KIS_PAPER_READONLY_FIRST_CONNECTIVITY_PREP`.

PR #39 accepted P2-09B authoritative replay/publication and P2-10 exact-pinned fixture acceptance. Foundation CI Run #100 passed on HEAD `b05092a7e30124d10d024e57342be9aad1a42d7a`: 496 tests passed with PostgreSQL integration; migration, Alembic check, package build, wheel smoke and dependency audits passed. At that Phase 2 closeout, neither a separately accepted PIT dataset nor a ResearchRun-bound research dataset was ready. Phase 3 PR #40 now satisfies the bounded ResearchRun-pinning condition described below; `P2_RESEARCH_DATASET_READY=YES` is restricted to the accepted synthetic/evidence fixture and does not mean `BACKTEST_GRADE`. `P2_PIT_DATASET_READY=NO`; real provider transport/storage remains unapproved and Market Data, PAPER and LIVE gates remain closed.

### Overall Lifecycle

| Phase | Workstream | Status |
|---|---|---|
| Phase 0 | Research / Architecture | ✅ ACCEPTED |
| Phase 1 | Project Foundation | ✅ ACCEPTED |
| Phase 2 | Market Data | ✅ BOUNDED IMPLEMENTATION COMPLETE / DATA GATES CLOSED |
| Phase 3 | Universe | ✅ PASS — BOUNDED POINT-IN-TIME UNIVERSE |
| Phase 4 | Factors | ✅ PASS — BOUNDED RAW FACTOR SNAPSHOTS |
| Phase 5 | Ranking | ✅ PASS — DETERMINISTIC EXACT-PINNED RANKING |
| Phase 6 | Backtesting | ✅ PASS — BOUNDED SYNTHETIC SIMULATOR |
| Phase 7 | Sector / Regime | ✅ PASS — BOUNDED DESCRIPTIVE RESEARCH SNAPSHOT |
| Phase 8 | Portfolio | ✅ PASS — BOUNDED RESEARCH PORTFOLIO; NO BROKER / EXECUTION AUTHORITY |
| Phase 9 | Trading Core | ✅ PASS — BOUNDED SIMULATION; NO BROKER AUTHORITY |
| Phase 10 | KIS PAPER | ✅ PASS — BOUNDED FAKE ADAPTER + DEFAULT-DISABLED READ-ONLY TRANSPORT CODE; CONNECTIVITY UNVERIFIED; PAPER READINESS CLOSED |
| Phase 11 | Dashboard | ⬜ NOT_STARTED |
| Phase 12 | Operations | ⬜ NOT_STARTED |
| Phase 13 | Long PAPER Validation | ⬜ NOT_STARTED |
| Phase 14 | Live Readiness Audit | ⬜ NOT_STARTED |

### Phase 2 Package Board

| Package | Workstream | Status |
|---|---|---|
| P2-00 | Bounded Plan | ✅ PASS |
| P2-01 | Manifest / Lineage Contracts | ✅ PASS |
| P2-02 | Metadata Persistence | ✅ PASS |
| P2-03 | Raw Artifact Capture | ✅ PASS |
| P2-04 | Validation / Quarantine | ✅ PASS |
| P2-05 | KRX Bounded Adapter | ✅ PASS |
| P2-06 | KRX Normalization / Session Manifest | ✅ PASS |
| P2-07 | OpenDART Receipt / Content Provenance | ✅ PASS |
| P2-08 | Financial PIT | ✅ PASS |
| P2-09 | Dataset Publication / Replay | ✅ PASS — P2-09A CONTRACTS + P2-09B RUNTIME |
| P2-10 | Research Fixture Acceptance | ✅ PASS — BOUNDED EXACT-PIN FIXTURE |

At the Phase 2 closeout, P2-09B and P2-10 passed Foundation CI Run #100, including disposable PostgreSQL integration (496 tests passed). Phase 3 subsequently added and accepted exact ResearchRun pinning for the bounded research fixture. Provider ingestion, PIT dataset readiness, Market Data, PAPER and LIVE remain closed; no source API or real provider payload was used.

### Current Gates

```text
P2_FOUNDATION_READY=PASS
P2_08_FINANCIAL_PIT=PASS
P2_08_STATUS=PASS
P2_09A_DATASET_PUBLICATION_REPLAY_CONTRACTS=PASS
P2_09A_STATUS=PASS
P2_09A_ACCEPTANCE=PASS_WITH_FOLLOWUP
P2_09A_FOLLOWUP=RESOLVED_BY_P2_09B
P2_09B_IMPLEMENTATION=PASS
P2_09B_ACCEPTANCE=PASS
P2_09B_STATUS=PASS
P2_09_STATUS=PASS
P2_09_OVERALL_COMPLETE=YES
P2_10_IMPLEMENTATION=PASS
P2_10_ACCEPTANCE=PASS
P2_10_STATUS=PASS
PHASE_2_IMPLEMENTATION_COMPLETE=YES
P2_BOUNDED_INGEST_READY=NO
P2_PIT_DATASET_READY=NO
P2_RESEARCH_DATASET_READY=YES
RESEARCH_DATASET_SCOPE=EXACT_PINNED_SYNTHETIC_EVIDENCE_BOUNDED_RESEARCH
BACKTEST_GRADE=NO
FINANCIAL_PIT_GATE=CONDITIONAL_PASS
WITHDRAWAL_CHAIN=NOT_PROVEN
MARKET_DATA_GATE=NO_GO
PAPER_READY=NO
LIVE_READY=NO
PHASE_3_UNIVERSE_IMPLEMENTATION=PASS
PHASE_3_UNIVERSE_ACCEPTANCE=PASS
PHASE_3_UNIVERSE_STATUS=PASS
PHASE_3_STATUS=PASS
PHASE_3_IMPLEMENTATION_COMPLETE=YES
RESEARCH_RUN_PINNING=PASS
PHASE_4_FACTORS_IMPLEMENTATION=PASS
PHASE_4_FACTORS_ACCEPTANCE=PASS
PHASE_4_FACTORS_STATUS=PASS
PHASE_4_STATUS=PASS
PHASE_4_IMPLEMENTATION_COMPLETE=YES
FACTOR_SET_VALIDATION_BLOCKER=RESOLVED
PHASE_4_FOUNDATION_CI=PASS_RUN_112
PHASE_5_RANKING_IMPLEMENTATION=PASS
PHASE_5_RANKING_ACCEPTANCE=PASS
PHASE_5_RANKING_STATUS=PASS
PHASE_5_STATUS=PASS
PHASE_5_IMPLEMENTATION_COMPLETE=YES
PHASE_5_FOUNDATION_CI=PASS_RUN_117
PHASE_6_BACKTESTING_IMPLEMENTATION=PASS
PHASE_6_BACKTESTING_ACCEPTANCE=PASS
PHASE_6_BACKTESTING_STATUS=PASS
PHASE_6_IMPLEMENTATION_COMPLETE=YES
PHASE_6_FOUNDATION_CI=PASS_RUN_123
BACKTEST_RESULT_GRADE=BOUNDED_SYNTHETIC_BACKTEST
BACKTEST_GRADE_READY=NO
PHASE_7_SECTOR_REGIME_IMPLEMENTATION=PASS
PHASE_7_SECTOR_REGIME_ACCEPTANCE=PASS
PHASE_7_SECTOR_REGIME_STATUS=PASS
PHASE_7_IMPLEMENTATION_COMPLETE=YES
PHASE_7_PR=44
PHASE_7_IMPLEMENTATION_HEAD=104637bb05a8c8b9f1433ee1436e98ba9609964d
PHASE_7_FOUNDATION_CI=PASS_RUN_126
PHASE_7_PYTEST=PASS_579_TESTS_3_WARNINGS
PHASE_7_POSTGRES_INTEGRATION=PASS
PHASE_7_MIGRATION_0009=PASS
PHASE_7_ALEMBIC_CHECK=PASS_NO_NEW_UPGRADE_OPERATIONS
SECTOR_REGIME_RESULT_GRADE=BOUNDED_SECTOR_REGIME_RESEARCH
P2_BOUNDED_INGEST_READY=NO
P2_PIT_DATASET_READY=NO
P2_RESEARCH_DATASET_READY=YES
BACKTEST_GRADE_READY=NO
MARKET_DATA_GATE=NO_GO
PAPER_READY=NO
LIVE_READY=NO
PHASE_8_PORTFOLIO_IMPLEMENTATION=PASS
PHASE_8_PORTFOLIO_ACCEPTANCE=PASS
PHASE_8_PORTFOLIO_STATUS=PASS
PHASE_8_STATUS=PASS
PHASE_8_IMPLEMENTATION_COMPLETE=YES
PHASE_8_PR=45
PHASE_8_IMPLEMENTATION_HEAD=55f09978dcbba176fc5a3a1e8ef824b5fb1a9400
PHASE_8_FOUNDATION_CI=PASS_RUN_131
PHASE_8_PYTEST=598_PASSED_0_SKIPPED_3_WARNINGS
PHASE_8_POSTGRES_INTEGRATION=PASS
PHASE_8_MIGRATION_0010=PASS_UNCHANGED
PHASE_8_ALEMBIC_CHECK=PASS_NO_NEW_UPGRADE_OPERATIONS
RESULT_GRADE=BOUNDED_RESEARCH_PORTFOLIO
PHASE_8_NEXT_WORK=PHASE_9_TRADING_CORE_BOUNDED_IMPLEMENTATION
NEXT_WORK=PHASE_9_TRADING_CORE_BOUNDED_IMPLEMENTATION
NEXT_ENVIRONMENT=WORK
```

### Phase 8 Portfolio acceptance closeout — 2026-09-26

PR #45 passed Foundation CI Run #131 on implementation head `55f09978dcbba176fc5a3a1e8ef824b5fb1a9400`. Backend and Frontend jobs passed; PostgreSQL-backed full pytest reported 598 passed, 0 skipped, and 3 warnings. The initial Run #130 failure was traced to decoding persisted canonical `$uuid` and `$date` tags with direct Pydantic JSON parsing. The rework now decodes through the canonical codec, validates the typed model, and requires exact canonical-byte round-trip before using persisted Portfolio or Sector/Regime authority.

The PostgreSQL integration verified genesis and successor publication. Successor deltas retained exact prior-snapshot lineage for removed and unchanged holdings; a newly added holding had no prior holding reference. Exact retry, conflict rejection, published-row immutability, incomplete-publication rejection, rollback without a partial parent, and current-rights revocation all passed. Migration `0010_phase8_portfolio` was unchanged; Alembic reported no new upgrade operations.

Phase 8 is accepted as `BOUNDED_RESEARCH_PORTFOLIO` only. Rebalance deltas describe target quantity transitions, not orders. The result does not establish PIT data readiness, adjusted-price or corporate-action authority, a full session calendar, backtest-grade readiness, or trading readiness.

```text
PHASE_8_PORTFOLIO_IMPLEMENTATION=PASS
PHASE_8_PORTFOLIO_ACCEPTANCE=PASS
PHASE_8_PORTFOLIO_STATUS=PASS
PHASE_8_STATUS=PASS
PHASE_8_IMPLEMENTATION_COMPLETE=YES
PHASE_8_CANONICAL_DECODE_BLOCKER=RESOLVED
PHASE_8_PR=45
PHASE_8_IMPLEMENTATION_HEAD=55f09978dcbba176fc5a3a1e8ef824b5fb1a9400
PHASE_8_FOUNDATION_CI=PASS_RUN_131
PHASE_8_PYTEST=598_PASSED_0_SKIPPED_3_WARNINGS
PHASE_8_POSTGRES_PORTFOLIO_INTEGRATION=PASS
PHASE_8_MIGRATION_0010=PASS_UNCHANGED
PHASE_8_ALEMBIC_CHECK=PASS_NO_NEW_UPGRADE_OPERATIONS
RESULT_GRADE=BOUNDED_RESEARCH_PORTFOLIO
P2_RESEARCH_DATASET_READY=YES
P2_PIT_DATASET_READY=NO
P2_BOUNDED_INGEST_READY=NO
MARKET_DATA_GATE=NO_GO
BACKTEST_GRADE_READY=NO
TRADING_CORE_READY=NO
PAPER_READY=NO
LIVE_READY=NO
NEXT_WORK=PHASE_9_TRADING_CORE_BOUNDED_IMPLEMENTATION
NEXT_ENVIRONMENT=WORK
```

### Phase 9 Trading Core acceptance closeout — 2026-09-27

PR #46 passed Foundation CI Run #137 on acceptance head `2d50af057905a6897c86cdcd33576b25cb110364`. Backend and Frontend passed; the disposable PostgreSQL run completed 625 tests with 3 warnings. Migration `0011_phase9_trading_core`, Alembic check, wheel/sdist build, installed-wheel smoke, and dependency audit passed.

Rework history is retained: Run #134 exposed child-row readback ordering and was addressed in `1a8097f6577a6204bb22142a55590706d2b4b0fb`; Run #135 exposed global TradingIntent persistence scope and was addressed in `917817ea1f672b1daf3f0c8b4a40e31ab422e822`. Run #136 exposed a stale test expectation before rights revocation. Commit `2d50af057905a6897c86cdcd33576b25cb110364` now checks exact retry reuse before revocation and checks Trading Core rejection immediately after actual source-rights revocation. Trading semantics and migration 0011 were unchanged by this acceptance-harness correction.

Phase 9 is accepted as `BOUNDED_TRADING_CORE_SIMULATION` only. No KIS API, broker credentials, broker transport, PAPER execution, or LIVE enablement was used. Trading and live enablement remain disabled.

```text
PHASE_9_TRADING_CORE_ACCEPTANCE=PASS
PHASE_9_TRADING_CORE_STATUS=PASS
PHASE_9_IMPLEMENTATION_COMPLETE=YES
PHASE_9_PR=46
PHASE_9_ACCEPTANCE_HEAD=2d50af057905a6897c86cdcd33576b25cb110364
FOUNDATION_CI=PASS_RUN_137
PYTEST=625_PASSED_3_WARNINGS
POSTGRES_TRADING_CORE_INTEGRATION=PASS
MIGRATION_0011=PASS
ALEMBIC_CHECK=PASS_NO_NEW_UPGRADE_OPERATIONS
BOUNDED_TRADING_CORE_READY=YES
P2_RESEARCH_DATASET_READY=YES
P2_PIT_DATASET_READY=NO
P2_BOUNDED_INGEST_READY=NO
MARKET_DATA_GATE=NO_GO
BACKTEST_GRADE_READY=NO
RESULT_GRADE=BOUNDED_TRADING_CORE_SIMULATION
TRADING_CORE_READY=NO
PAPER_READY=NO
LIVE_READY=NO
NEXT_WORK=PHASE_10_KIS_PAPER_READ_ONLY_IMPLEMENTATION_AUDIT
NEXT_ENVIRONMENT=WORK
```

### Phase 10 KIS PAPER read-only connectivity harness acceptance closeout — 2026-09-28

PR #49 passed its implementation acceptance gate on Foundation CI Run #154 at `b0d8ca5405ec9ff5e3352ffab6a38f2e7c375db8`. Backend and Frontend jobs passed; the full pytest suite reported 709 passed, 0 skipped, and 3 warnings using disposable PostgreSQL 17. Ruff, formatting, mypy, PostgreSQL integration, Alembic upgrade/check (no new upgrade operations), wheel/sdist build, installed-wheel smoke, and dependency audits passed. The repository's CI used no KIS credentials and made no KIS calls; provider tests use synthetic fixtures and `httpx.MockTransport`.

The harness acceptance is limited to offline/operator readiness. The default CLI is offline; authenticated reads require the explicit `run-read-sequence` command after a clean-checkout SHA, lowercase UUIDv4 scope, PAPER-only settings, explicit positive rate durations and confirmation metadata, and an unused external JSONL path pass preflight. Evidence is allowlisted and scanned in-process for runtime-secret leaks. The harness has no order capability, and no authenticated KIS call, broker credential use, account binding, or PAPER execution occurred. Actual account setup and provider-specific rate confirmation remain pending. This acceptance/docs closeout stays in PR #49; the final PR head must pass Foundation CI before merge.

The accepted contract includes explicit positive operator timing values with source/date metadata; offline default and preflight; serial token, balance, optional availability, and bounded order-history reads; strict allowlisted JSONL outside the repository; and an in-process secret leak scan. Availability remains an optional read using only an operator-selected symbol and positive query price. Order history remains explicitly date-bounded in KST. No order endpoint or execution-service capability is available to the harness.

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

### Source Documents

- [Project Roadmap](docs/phase0/PROJECT_ROADMAP.md)
- [Phase 2 Bounded Implementation Plan](docs/phase2/BOUNDED_IMPLEMENTATION_PLAN.md)
- [Phase 2 Acceptance](docs/phase2/ACCEPTANCE.md)
- [Phase 3 Universe](docs/phase3/UNIVERSE.md)
- [Phase 4 Factors](docs/phase4/FACTORS.md)
- [Phase 5 Ranking](docs/phase5/RANKING.md)
- [Phase 6 Backtesting](docs/phase6/BACKTESTING.md)
- [Phase 8 Portfolio](docs/phase8/PORTFOLIO.md)

README_PROGRESS_BOARD_POLICY=ACCEPTED_STATE_ONLY
PHASE_4_ACCEPTANCE=PASS

The board reflects accepted Source-of-Truth state, not an unmerged feature branch. A merged implementation PR does not promote a package to accepted when a separate closeout is required. Status-changing acceptance closeouts update this board; ordinary bugfix or review-fix commits that do not change project state need not. Detailed evidence remains in Phase docs.

## Safety

- LIVE 모드 또는 주문 enable 설정은 Backend와 Frontend에서 거부한다.
- Broker 인증·주문·Worker·Strategy·Risk/OMS 엔진은 아직 없다.
- AI에는 Broker 권한을 부여하지 않는다. 향후 Strategy도 Risk를 우회하지 않는다.
- 실제 .env와 자격증명은 Git에 저장하지 않는다. KIS 예시 키는 읽거나 사용하지 않는다.
- Production migration과 Vercel Production build는 Phase 1에서 거부한다.
- 배포·기동으로 주문이 발생하지 않는다. PAPER/LIVE credential은 향후 별도 provision한다.

## Prerequisites

Python 3.12, Node.js 24, Git, 선택적으로 승인된 비운영 PostgreSQL 17. CI는 이 버전으로 검증한다. Python의 선언 범위는 3.12–3.14지만 3.13/3.14 운영 검증 완료를 주장하지 않는다.

로컬 Docker/WSL은 필수가 아니다. PostgreSQL은 기존 비운영 인스턴스나 로컬 설치를 사용할 수 있다. CI만 일회성 PostgreSQL service container를 사용한다.

## Backend

Repository root에서 실행한다.

```sh
python -m venv .venv
```

가상환경 활성화: PowerShell은 .venv/Scripts/Activate.ps1, macOS/Linux는 source .venv/bin/activate.

```sh
python -m pip install --require-hashes -r requirements.lock
python -m pip install --no-deps --no-build-isolation .
```

Phase 1의 공식 로컬 경로는 CI와 동일한 non-editable install이다. Hatchling editable install은 별도 build dependency가 필요하므로 현재 잠금된 baseline에 포함하지 않는다.

.env.example을 .env로 복사한다. DATABASE_URL은 사용할 비운영 DB가 있을 때만 .env에서 설정한다. APP_ENV=development, TRADING_MODE=PAPER, 두 enable=false를 유지한다.

```sh
uvicorn services.api.main:app --host 127.0.0.1 --port 8000 --reload --no-access-log
```

| API | 의미 |
|---|---|
| GET /health/live | 프로세스 alive, 200 |
| GET /health/ready | PostgreSQL SELECT 1 성공이면 200, 미설정/장애이면 503 |
| GET /version | 이름·패키지 버전·Git SHA·환경·PAPER/BACKTEST·두 enable=false |

Readiness는 거래 readiness나 migration revision 보증이 아니다. DB가 없으면 liveness/version은 사용할 수 있고 readiness는 not_configured다. 환경 검증 오류에는 입력값을 노출하지 않는다.

로컬 SHA는 unknown-local이다. 실제 full SHA를 확인하려면 git rev-parse HEAD를 사용하여 GIT_SHA에 설정한다. PAPER/PRODUCTION metadata에는 실제 SHA가 필수다. CI는 checkout한 commit SHA, Vercel Preview는 VERCEL_GIT_COMMIT_SHA를 사용한다.

## PostgreSQL / Alembic

Alembic만 공식 migration 경로다. .env의 DATABASE_URL에 postgresql:// 또는 postgresql+psycopg:// 형식의 비운영 DSN을 설정한다. 원격 TLS·pooler 설정은 승인된 공급자 안내에 맞춰 구성한다.

```sh
alembic upgrade head
alembic current
alembic check
```

0001_foundation은 Alembic version table만 만든다. Trading table은 만들지 않는다. APP_ENV=PRODUCTION에서는 migration을 거부한다. 앱을 시작할 때 migration을 자동 실행하지 않는다. DB 상태·사용 목적은 실제 대상 관리자가 확인해야 하며 환경 이름만으로 Production을 식별할 수는 없다.

Supabase 연결이 없어도 Foundation 검증은 진행할 수 있다. 승인되지 않은 기존 프로젝트를 복구·변경하지 않는다.

## Frontend

apps/web/.env.example을 apps/web/.env.local로 복사한다. 로컬 Backend에 연결할 때 API_BASE_URL=http://127.0.0.1:8000을 해당 파일에 설정한다. Broker/DB Secret은 넣지 않는다.

```sh
cd apps/web
npm ci
npm run dev
```

http://localhost:3000에서 환경·API/DB 상태·Web/API 버전·Git SHA·LIVE DISABLED를 확인한다. API 미연결은 Not connected, 프로세스만 살아 있고 DB가 준비되지 않으면 Not ready로 표시한다.

```sh
npm run lint
npm run typecheck
npm test
npm run build
npm start
```

Production build는 로컬 산출물 검증이며 Production 배포가 아니다. API_BASE_URL은 서버에서만 사용한다. Git SHA와 버전도 Web과 API를 별도 표시하여 서로 다른 배포를 혼동하지 않는다.

## Tests / Build

Repository root, 활성화된 Python 환경:

```sh
ruff check .
ruff format --check .
mypy
pytest
python -m build --no-isolation
python tools/check_repository.py
```

DB 통합시험은 TEST_DATABASE_URL에 전용 disposable DB의 DSN을 지정해야 한다. 미설정 시 해당 시험은 skip되며 DB 검증 PASS가 아니다. 통합시험은 Alembic version table 생성·연결·session·재실행·schema drift를 검증하므로 다른 업무 DB를 사용하지 않는다.

CI는 DB 통합시험을 실제 실행하고 built wheel을 설치한 뒤 별도 경로에서 서버를 기동하여 health/version을 확인한다. Frontend도 production server를 실제 기동한다.

Python 잠금 파일은 hash 검증 설치, Node는 npm ci를 사용한다. 의존성 변경 시 두 manifest와 해당 lockfile을 함께 review한다. Python lock 갱신 명령:

```sh
uv pip compile pyproject.toml --extra dev --universal --python-version 3.12 --generate-hashes --only-binary :all: --output-file requirements.lock
```

## Repository / Workflow

| 경로 | 내용 |
|---|---|
| core/ | Config, DB/session, JSON logging |
| services/api/ | FastAPI health/version |
| apps/web/ | Next.js 상태 화면·검증 |
| migrations/ | Alembic revision infrastructure |
| tests/, tools/ | 관련 테스트·서버 smoke·tracked-secret guard |
| .github/workflows/ci.yml | 실제 Backend/Frontend quality gates |
| docs/phase0/, docs/decisions/, docs/phase1/ | 설계·승인 결정·수용 기록 |
| docs/phase2/ | Bounded Market Data 구현 계획·수용 계약 |
| docs/phase3/ | Point-in-time Universe contract and acceptance boundaries |

GitHub Actions는 read-only token, 고정 action SHA, PR Secret 미사용으로 검증한다. 로컬 테스트와 CI 결과는 구분하며, branch protection은 실제 저장소 설정과 별도다. CI 자체는 배포하거나 주문을 활성화하지 않는다.

Vercel Preview 프로젝트 연결과 Supabase 비운영 연결은 [외부 설정](docs/phase1/EXTERNAL_SETUP.md)에 정리했다. 아직 Trading Worker 위치의 빈 폴더는 만들지 않는다.

## Next Work

PR #42 accepts Phase 5 Ranking at CI head `3d741086b000028de8e0d0f916933f1889ba212e`. Foundation CI Run #117 passed on Python 3.12: 535 tests passed with no skips, including disposable PostgreSQL Ranking integration; migration 0007, Alembic check, wheel/sdist build and installed-wheel smoke, dependency audits, Ruff, mypy, repository guard, and Frontend foundation passed. Phase 5 accepts exact FactorSnapshot authority, midrank normalization, exact rational contributions, competition ties, and immutable persistence. `P2_RESEARCH_DATASET_READY=YES` remains limited to `EXACT_PINNED_SYNTHETIC_EVIDENCE_BOUNDED_RESEARCH`; `P2_PIT_DATASET_READY=NO`, `P2_BOUNDED_INGEST_READY=NO`, `MARKET_DATA_GATE=NO_GO`, `PAPER_READY=NO`, and `LIVE_READY=NO`.

PR #43 accepts Phase 6 bounded backtesting. Foundation CI Run #123 passed on Python 3.12 with 560 tests and 3 warnings, including disposable PostgreSQL Backtest integration, migration 0008, Alembic check, build/wheel smoke, dependency audit, and both Foundation jobs. The prior Run #122 integration/schema assertion failures were fixed; migration 0008 and backtest business semantics are unchanged. The simulator uses persisted Ranking sequences, exact ResearchRun replay, `NEXT_PINNED_DATE_OPEN_CLOSE_V1`, exact rational costs and returns, and an explicit IS/OOS boundary. `BACKTEST_RESULT_GRADE=BOUNDED_SYNTHETIC_BACKTEST`; `BACKTEST_GRADE_READY=NO`. `P2_RESEARCH_DATASET_READY=YES` remains limited to `EXACT_PINNED_SYNTHETIC_EVIDENCE_BOUNDED_RESEARCH`; `P2_PIT_DATASET_READY=NO`, `P2_BOUNDED_INGEST_READY=NO`, `MARKET_DATA_GATE=NO_GO`, `PAPER_READY=NO`, and `LIVE_READY=NO`. Adjusted-price authority, corporate-action authority, and full session-calendar evidence remain unavailable. Next: `PHASE_7_SECTOR_REGIME_BOUNDED_IMPLEMENTATION`.

[Phase 0 Review](docs/phase0/PHASE_0_REVIEW.md) · [Phase 1 Scope](docs/phase1/FOUNDATION_SCOPE.md) · [ADR Index](docs/decisions/README.md)

## Phase 7 Sector Composition and Breadth Regime

Phase 7 adds exact-Ranking-bound point-in-time source-sector assignments, equal Ranking-member composition shares, a versioned concentration threshold, and a bounded breadth classification derived only from exact-date KRX `previous_day_difference`. Source sector text is preserved as opaque provider evidence. The restricted result grade is `BOUNDED_SECTOR_REGIME_RESEARCH`; it makes no taxonomy, portfolio-exposure, market-timing, return-forecast, or alpha claim. See [Phase 7 Sector Regime](docs/phase7/SECTOR_REGIME.md).

Migration `0009_phase7_sector_regime` persists immutable snapshots and evidence with exact Ranking/RankingEntry foreign keys and atomic publication guards. Foundation CI Run #126 passed on implementation head `104637bb05a8c8b9f1433ee1436e98ba9609964d`: 579 tests passed with 3 warnings and no skips, including disposable PostgreSQL integration, migration 0009, and Alembic check. Backend and Frontend Foundation jobs passed. Exact-date KRX Master source labels and Daily breadth inputs, complete Ranking-member coverage, exact rational arithmetic, deterministic identity, database completeness/immutability guards, retry/conflict handling, rollback, and current-rights recheck passed acceptance. PR #44 accepts Phase 7 as `BOUNDED_SECTOR_REGIME_RESEARCH`; it does not establish a canonical industry taxonomy, portfolio exposure, bull/bear or risk-on/risk-off prediction, market timing, alpha, or performance. `P2_RESEARCH_DATASET_READY=YES` remains limited to `EXACT_PINNED_SYNTHETIC_EVIDENCE_BOUNDED_RESEARCH`; `P2_PIT_DATASET_READY=NO`, `P2_BOUNDED_INGEST_READY=NO`, `MARKET_DATA_GATE=NO_GO`, `BACKTEST_GRADE_READY=NO`, `PAPER_READY=NO`, and `LIVE_READY=NO` remain unchanged. Next: `PHASE_8_PORTFOLIO_BOUNDED_IMPLEMENTATION`.


## Phase 10 KIS PAPER adapter acceptance — 2026-09-27

PR #47 passed Foundation CI Run #144 on source implementation head `5e647a3df1c9ac8f00b5210ef24c70d58514883f`. Backend and Frontend Foundation jobs passed; the full suite reported 649 passed, 0 skipped, and 3 warnings. Disposable PostgreSQL exercised the KIS PAPER integration, migration `0012_phase10_kis_paper_adapter`, and Alembic check; packaging, installed-wheel smoke, dependency audit, and frontend checks passed.

This accepts only `BOUNDED_KIS_PAPER_ADAPTER_SIMULATION`. Requests remain explicit KRX LIMIT only, capped by Phase 9 approved notional; BUY and SELL preflight, immutable one-attempt persistence, restart no-resubmit, full-page REST reconciliation, and single-order Phase 9 scope passed. The accepted KIS Excel sample's blank `cncl_yn` is handled, and UNKNOWN matching is time-bounded after the persisted attempt. No real transport, credentials, token issuance, account inquiry, modify/cancel, WebSocket, or PAPER order was used.

```text
PHASE_10_KIS_PAPER_ADAPTER_ACCEPTANCE=PASS
PHASE_10_KIS_PAPER_ADAPTER_STATUS=PASS
PHASE_10_KIS_PAPER_ADAPTER_IMPLEMENTATION_COMPLETE=YES
BOUNDED_KIS_PAPER_ADAPTER_READY=YES
PHASE_10_OVERALL_COMPLETE=NO
TRADING_CORE_READY=NO
PAPER_READY=NO
LIVE_READY=NO
REAL_PAPER_CALL_ALLOWED=NO
RESULT_GRADE=BOUNDED_KIS_PAPER_ADAPTER_SIMULATION
NEXT_WORK=PHASE_10_REAL_PAPER_READONLY_TRANSPORT_CI_ACCEPTANCE_AND_MERGE
```

## Phase 10 Stage A: real KIS PAPER read-only transport

PR #48 passed Foundation CI Run #147 on implementation head `6fad21486b8805b79aa54117d2c1d1303a1e12cb`: backend and frontend passed, with 679 tests passed, 0 skipped, and 3 warnings. Disposable PostgreSQL integration, Alembic check with no new operations, Ruff, mypy, wheel/sdist build, installed-wheel smoke, and dependency audits passed. The existing migration `0012_phase10_kis_paper_adapter` is unchanged.

The separate synchronous HTTP transport supports token acquisition, balance, buy-availability, and paginated daily order-history reads against the fixed PAPER endpoint `https://openapivts.koreainvestment.com:29443`. HTTPS verification is enabled and redirects are disabled. It is default-disabled, requires `APP_ENV=PAPER`, an explicit enable flag, all four PAPER-only credentials, and an operator-supplied rate profile. The token cache is in-memory only and bounded to the earliest safe expiry and 24 hours; token acquisition and reads are rate-limited and single-flight/serialized as appropriate. Reads have bounded retry and sanitized evidence. The real class has no order, modify, cancel, WebSocket, or LIVE method; the execution service remains fake-only. CI uses `httpx.MockTransport` and requires no KIS credentials. No authenticated KIS call, account binding, or PAPER execution was performed. `PAPER_READY=NO`, `LIVE_READY=NO`, and `REAL_PAPER_CALL_ALLOWED=NO`. The next work after harness acceptance is `PHASE_10_KIS_PAPER_READONLY_FIRST_CONNECTIVITY_PREP`. See [Phase 10 KIS PAPER Adapter](docs/phase10/KIS_PAPER_ADAPTER.md).

## Phase 10 read-only connectivity harness

`services.kis_paper_readonly.cli` provides an offline `preflight`, a UUIDv4 `generate-scope-id`, and an explicit `run-read-sequence` for the future token → balance → optional availability → bounded order-history check. Plain invocation has no network behavior. The harness requires an exact clean-checkout `GIT_SHA`, all PAPER configuration values, an explicit operator-confirmed rate profile, a stable account scope ID, and a new JSONL evidence path outside the repository. It exposes only the read transport protocol. Harness tests use synthetic credentials and `httpx.MockTransport`; no KIS request has been made, and readiness remains local-code only. See [KIS PAPER read-only connectivity](docs/phase10/KIS_PAPER_READONLY_CONNECTIVITY.md).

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

## Phase 11A Dashboard shell and read API

Phase 11A adds the first Richman product surface: `/` Dashboard and `/system`, with read-only publication metadata and explicit readiness gates. Product APIs are local-only, require a loopback caller in `LOCAL` or `DEVELOPMENT`, and use PostgreSQL read-only transactions. The Dashboard uses recent-publication wording and hides metadata when current source rights do not allow display. Portfolio terminal-branch ambiguity is surfaced without choosing a snapshot.

This package has no write controls or KIS calls. PIT, backtest-grade, PAPER, LIVE, and real KIS connectivity readiness remain `NO`; the remote dashboard security gate remains closed. Research/Ranking, Backtest, Portfolio, and Orders detail routes are deferred to 11B–11E. See [Phase 11 Dashboard](docs/phase11/DASHBOARD.md). Phase 11 is still in progress.
