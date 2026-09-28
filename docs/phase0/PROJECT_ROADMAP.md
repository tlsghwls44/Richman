# Project Roadmap

As of 2026-09-28 | Status: Phase 1 accepted / Phase 2 bounded implementation complete / Phases 3–9 accepted / Phase 10 fake adapter, Stage A read-only transport code, and read-only connectivity harness accepted. Actual KIS connectivity/account setup and PAPER/LIVE gates remain closed

각 Phase는 Requirements → Research → Architecture → Implementation → Testing → Review → Acceptance를 따른다. 완료 보고에는 Status, Completed, Artifacts, Test Results, Known Issues, Risks, Technical Debt, Recommendation, Recommended Next Phase Scope를 포함한다. 사용자 승인 없이 대규모 다음 Phase로 확장하지 않는다.

| Phase | 범위 | 진입·완료 Gate |
|---|---|---|
| 0 | Research/Architecture, 문서·ADR·초기화 PR | 문서 정합성, 미결 명시, 사용자 PR review |
| 1 | Project Foundation | 별도 구현 승인, runnable skeleton/CI/health |
| 2 | Market data | 이용권한·이력 coverage·calendar·validation |
| 3 | Universe | 포함/제외 이유·시점 재현성 |
| 4 | Factors | Version·계산·입력 provenance |
| 5 | Ranking | 정규화·결측·기여도 설명; exact FactorSnapshot pin과 immutable publication |
| 6 | Backtesting | Cost/fill/PIT/bias/OOS 재현성 |
| 7 | Sector / Regime | 과거 구성·threshold·exposure 검증 |
| 8 | Portfolio | 제약·정수 수량·turnover·cash; exact Ranking/Sector pin, immutable bounded result |
| 9 | Trading Core | Risk/OMS/state/reconciliation critical tests |
| 10 | KIS PAPER | 현재 공식 명세·계정 계약·timeout/partial 시험 |
| 11 | Dashboard | 실제 데이터 기반 운영/연구 화면 |
| 12 | Operations | VM PAPER CD, heartbeat, alert, rollback, restore |
| 13 | Long PAPER validation | 장기 운영 + 장애 주입·복구 evidence |
| 14 | Live readiness audit | 사용자 명시적 승인 여부 검토, 자동 enable 금지 |

Phase 6의 simulator에는 최소 Portfolio/Order 계약이 필요하다. Phase 8/9가 이를 확장하며 별도 전략/회계 로직을 중복 구현하지 않는다.

## 예상 복잡도

단일 숙련 개발자의 계획용 추정은 데이터·연구·Backtest 120–220시간, Risk/Broker/복구 150–280시간, UI/운영 기반 60–120시간, 합계 약 330–620시간이다. 데이터 계약, 시행착오와 외부 승인에 따라 크게 달라지며 견적·일정 약속이 아니다. Phase 1 승인에 이 전체 구현 비용을 포함시키지 않는다.

PAPER 60영업일 및 마지막 중대한 변경 후 30영업일 안정성 관찰은 수용 계획 후보일 뿐 확정 기준이 아니다. 기간 충족만으로 Live gate를 통과하지 않는다.

## Live Readiness Evidence

Backtest, OOS, walk-forward 또는 동등 검증, 장기 PAPER, reconnect, worker crash/restart, duplicate, UNKNOWN, partial, reconciliation, kill, max loss, data disconnect, deploy safety, rollback, backup/restore, credential review, monitoring/alert evidence가 필요하다.

각 evidence에는 버전·환경·데이터·시각·시험 절차·관측 결과·실패·잔여 위험을 남긴다. 주입 시험과 실제 Broker 시험을 구분한다. Small LIVE/Production LIVE로의 이동은 별도 사용자 결정이다.

## 지금 만들지 않는 것

Full Backtest, KIS 주문, 자동매매, 최적화, AI agent, advanced UI, LIVE deploy, Kubernetes/복잡한 Event Bus, 유료 데이터 수집과 Valley scraping을 하지 않는다.

이번 초기화에는 실행 workflow를 만들지 않는다. Phase 1에서 실제 Backend/Frontend·lockfile·tests가 존재할 때 GitHub Actions를 추가한다. [CI 설계](CI_CD_ARCHITECTURE.md).

## Recommended Phase 1 Scope

[FOUNDATION_SCOPE.md](../phase1/FOUNDATION_SCOPE.md)가 다음 Work의 정확한 허용 범위를 정의한다. Phase 0 CONDITIONAL_PASS는 그 범위의 제안을 허용할 뿐 착수 승인이 아니다. Repository PR merge와 Phase 1 구현, 외부 Preview/DB 연결 권한도 각각 구분한다.

## Phase 2 bounded entry rebaseline — 2026-09-20

```text
PHASE_2_ENTRY=CONDITIONAL_READY
PHASE_2_BLOCKERS=NONE_FOR_BOUNDED_IMPLEMENTATION;BROAD_MARKET_BACKTEST_AND_PRODUCTION_DATA_APPROVAL_REMAIN_BLOCKED
MARKET_DATA_GATE=NO_GO
PHASE_2_IMPLEMENTATION=STARTED_BOUNDED
P2_00_PLAN=PASS
P2_01_IMPLEMENTATION=PASS
P2_02_METADATA_PERSISTENCE=PASS
P2_03_RAW_ARTIFACT_CAPTURE=PASS
P2_04_VALIDATION_QUARANTINE=PASS
P2_FOUNDATION_READY=PASS
P2_BOUNDED_INGEST_READY=NO
P2_PIT_DATASET_READY=NO
P2_RESEARCH_DATASET_READY=NO
PAPER_READY=NO
LIVE_READY=NO
```

Phase 0/1 이력은 유지한다. 이 재정립은 비운영 Research를 위한 bounded ingestion, deterministic normalization, immutable lineage, validation/quarantine, PIT-safe selection과 pinned dataset manifest 구현만 허용한다. Factor/Ranking/Portfolio, broad performance claim, PAPER/LIVE와 production data 승인은 포함하지 않는다.

Historical KRX exceptional-session completeness는 Class B guardrail이다. Verified session/open manifest 밖의 날짜는 fail closed하고, 범위 확대·contiguous full-history·PAPER/LIVE 전에 다시 연다.

See the [Phase 2 Bounded Plan](../phase2/BOUNDED_IMPLEMENTATION_PLAN.md) and [Phase 2 Acceptance](../phase2/ACCEPTANCE.md) for scope and acceptance evidence. P2-01 through P2-04 evidence remains in force. P2-05 was accepted in PR #29 after Foundation CI Run 77 / 228 tests, bounded to the documented success contract and synthetic fixtures/fake transport. The P2-04 and P2-05 closeouts record their then-current audit steps as historical state. P2-06 KRX normalization/session manifest was accepted in PR #31 on 2026-09-24 and passed Foundation CI Run 81 / 292 tests, including PostgreSQL integration. P2-06 is limited to synthetic/evidence fixtures, DB-authoritative P2-05 capture normalization and bounded session evidence; it did not use real KRX HTTP/API/payload. `P2_FOUNDATION_READY=PASS` remains scoped to the bounded Market Data Foundation and does not promote downstream readiness, Market Data Gate, PAPER or LIVE. At this 2026-09-20 rebaseline, P2-07 had not started and required separate approval; it was subsequently accepted as recorded below.

## P2-05 KRX bounded adapter acceptance · 2026-09-23

```text
P2_05_KRX_BOUNDED_ADAPTER=PASS
PR #29=MERGED
IMPLEMENTATION_HEAD=af139456344722f5f6735c5206478ec3cc41dd75
MERGE_SHA=b9ff8ef0752e5039874bdfce2423d5622897662f
FOUNDATION_CI=PASS_RUN_77
PYTEST=PASS_228_TESTS
P2_BOUNDED_INGEST_READY=NO
P2_PIT_DATASET_READY=NO
P2_RESEARCH_DATASET_READY=NO
MARKET_DATA_GATE=NO_GO
PAPER_READY=NO
LIVE_READY=NO
P2_06_STATUS_AT_P2_05_CLOSEOUT=NOT_STARTED
```

The accepted P2-05 scope is limited to synthetic fixtures and a fake/injected transport. No real KRX HTTP transport, KRX API call, real KRX payload, or source-specific live payload was used. Licensed and durable raw storage remain unapproved; encryption-at-rest implementation is deferred. The bounded-ingest and downstream dataset gates remain closed. At the P2-05 closeout, P2-06 was not started; P2-06 was subsequently accepted as recorded below.

## P2-06 KRX normalization/session manifest acceptance - 2026-09-24

```text
P2_06_KRX_NORMALIZATION_SESSION=PASS
PR #31=MERGED
IMPLEMENTATION_HEAD=65939a51db2a99a4ec88b4aa612ae29de185eede
MERGE_SHA=d4f91ad19de5e0fb0c27a0eda090a70987cf1dfd
FOUNDATION_CI=PASS_RUN_81
PYTEST=PASS_292_TESTS
POSTGRESQL_INTEGRATION=PASS
P2_FOUNDATION_READY=PASS
P2_BOUNDED_INGEST_READY=NO
P2_PIT_DATASET_READY=NO
P2_RESEARCH_DATASET_READY=NO
MARKET_DATA_GATE=NO_GO
PAPER_READY=NO
LIVE_READY=NO
P2_07_STATUS=NOT_STARTED
NEXT_WORK=P2_07_READ_ONLY_IMPLEMENTATION_AUDIT
```

P2-06 accepts bounded Daily/Master normalization and a date-only session verification boundary over authoritative P2-05 captures. It does not implement real KRX transport, licensed/durable provider storage, financial `available_at`, full historical session/calendar coverage or durable dataset publication. At the P2-06 closeout, P2-07/OpenDART remained `NOT_STARTED` and its read-only implementation audit was next; PR #33 subsequently accepted P2-07 below. See the Phase 2 acceptance record for the complete P2-06 contract and deferred scope.

## P2-07 OpenDART receipt/content provenance acceptance closeout — 2026-09-24

```text
P2_07_OPENDART_PROVENANCE=PASS
PR #33=MERGED
IMPLEMENTATION_HEAD=2f0921fc27a2c689e75510ddc4c6d9e474e91adb
MERGE_SHA=77ef3b7c0164bb1f3b7fb6a700ab86b6b9345717
FOUNDATION_CI=PASS_RUN_85
PYTEST=PASS_352_TESTS
POSTGRESQL_INTEGRATION=PASS
ALEMBIC_CHECK=PASS_NO_NEW_UPGRADE_OPERATIONS
P2_FOUNDATION_READY=PASS
P2_BOUNDED_INGEST_READY=NO
P2_PIT_DATASET_READY=NO
P2_RESEARCH_DATASET_READY=NO
FINANCIAL_PIT_GATE=CONDITIONAL_PASS
WITHDRAWAL_CHAIN=NOT_PROVEN
WITHDRAWAL_EVIDENCE_DEBT=OPEN
MARKET_DATA_GATE=NO_GO
PAPER_READY=NO
LIVE_READY=NO
P2_08_STATUS=NOT_STARTED
NEXT_WORK=P2_08_READ_ONLY_IMPLEMENTATION_AUDIT
NEXT_ENVIRONMENT=WORK
```

Source of Truth: `main`<br>
Accepted implementation baseline: `main@77ef3b7c0164bb1f3b7fb6a700ab86b6b9345717`

PR #33 accepted synthetic/evidence-fixture-only OpenDART provenance using fake transport. It passed Foundation CI Run 85 / 352 tests, including PostgreSQL integration; no real OpenDART API call or payload was used. OpenDART wire-spec and withdrawal evidence debts remain open. The bounded discovery contract does not support pagination or fetch-all history, and `P2_BOUNDED_INGEST_READY=NO` remains while real KRX/OpenDART transport and licensed/durable storage are unapproved. At the P2-07 closeout, `P2_08_READ_ONLY_IMPLEMENTATION_AUDIT` was next; P2-08 was subsequently accepted in PR #35. P2-09A was later accepted as recorded below. See the [P2-07 acceptance closeout](../phase2/ACCEPTANCE.md#p2-07-opendart-provenance-closeout).

## P2-08 Financial PIT acceptance closeout - 2026-09-24

```text
P2_08_FINANCIAL_PIT=PASS
P2_08_STATUS=PASS
PR #35=MERGED
IMPLEMENTATION_HEAD=34dd9d7dcf23f4143929d2bb37ca49bf5e1ba681
MERGE_SHA=62172332897e9331f82adee25f7752bb9fb2cf9c
FOUNDATION_CI=PASS_RUN_90
CI_HEAD=34dd9d7dcf23f4143929d2bb37ca49bf5e1ba681
PYTEST=PASS_460_TESTS
POSTGRESQL_INTEGRATION=PASS
ALEMBIC_CHECK=PASS_NO_NEW_UPGRADE_OPERATIONS
WHEEL_SDIST_BUILD=PASS
BUILT_WHEEL_SMOKE=PASS
DEPENDENCY_AUDIT=PASS
MIGRATION_CHANGED=false
DEPENDENCY_CHANGED=false
CONFIG_CHANGED=false
P2_FOUNDATION_READY=PASS
P2_BOUNDED_INGEST_READY=NO
P2_PIT_DATASET_READY=NO
P2_RESEARCH_DATASET_READY=NO
FINANCIAL_PIT_GATE=CONDITIONAL_PASS
WITHDRAWAL_CHAIN=NOT_PROVEN
WITHDRAWAL_EVIDENCE_DEBT=OPEN
MARKET_DATA_GATE=NO_GO
PAPER_READY=NO
LIVE_READY=NO
P2_09_STATUS=NOT_STARTED
P2_10_STATUS=NOT_STARTED
NEXT_WORK=P2_09_READ_ONLY_IMPLEMENTATION_AUDIT
NEXT_ENVIRONMENT=WORK
```

Accepted implementation baseline at the P2-08 historical closeout: `main@62172332897e9331f82adee25f7752bb9fb2cf9c`. P2-08 remains bounded to synthetic/evidence fixtures and in-memory Financial PIT normalization over authoritative P2-07 captures. At that closeout P2-09 had not started; P2-09A was subsequently implemented and accepted as recorded below. After P2-09A acceptance, `P2_09B_READ_ONLY_IMPLEMENTATION_AUDIT` became the next review; PR #39 later accepted P2-09B and P2-10 in the closeout below. See the [P2-08 acceptance closeout](../phase2/ACCEPTANCE.md#p2-08-financial-pit-acceptance-closeout).

## P2-09A Dataset Publication / Replay Contracts acceptance closeout

Closeout date: 2026-09-25

```text
P2_09A_DATASET_PUBLICATION_REPLAY_CONTRACTS=PASS
P2_09A_STATUS=PASS
P2_09A_ACCEPTANCE=PASS_WITH_FOLLOWUP
P2_09_STATUS=IN_PROGRESS
P2_09_OVERALL_COMPLETE=NO
PR #37=MERGED
IMPLEMENTATION_HEAD=2247ec18921d1f89f03075ac079a6449dd40cfbd
MERGE_SHA=8c8261c4a1318f89f3ecbe9efbf65a352017f1cf
FOUNDATION_CI_PR=PASS_RUN_96
FOUNDATION_CI_POST_MERGE=PASS_RUN_97
PYTEST=PASS_492_TESTS
POSTGRESQL_INTEGRATION=PASS
ALEMBIC_CHECK=PASS
WHEEL_SDIST_BUILD=PASS
BUILT_WHEEL_SMOKE=PASS
DEPENDENCY_AUDIT=PASS
MIGRATION_CHANGED=false
DEPENDENCY_CHANGED=false
CONFIG_CHANGED=false
P2_FOUNDATION_READY=PASS
P2_BOUNDED_INGEST_READY=NO
P2_PIT_DATASET_READY=NO
P2_RESEARCH_DATASET_READY=NO
MARKET_DATA_GATE=NO_GO
PAPER_READY=NO
LIVE_READY=NO
P2_10_STATUS=NOT_STARTED
NEXT_WORK=P2_09B_READ_ONLY_IMPLEMENTATION_AUDIT
NEXT_ENVIRONMENT=WORK
```

P2-09A accepts the deterministic replay/publication contract layer only. At that closeout, replay execution, runtime publication authority and a database publication registry were deferred. No real provider payload or shared Supabase mutation was part of that closeout.

## P2-09B publication runtime and P2-10 fixture implementation candidate (historical submission snapshot)

Implementation branch: `feat/p2-09b-p2-10-phase2-completion`

Expected source baseline: `main@fe131421959667704208abd2730abffceb238eb0`

At submission, Foundation CI and acceptance were pending; the final acceptance evidence is recorded in the closeout below.

```text
P2_09B_IMPLEMENTATION=PASS_LOCAL_CANDIDATE
P2_09B_STATUS=IN_PROGRESS_PENDING_FOUNDATION_CI_AND_ACCEPTANCE
P2_09_STATUS=IN_PROGRESS
P2_09_OVERALL_COMPLETE=NO
P2_10_IMPLEMENTATION=PASS_LOCAL_CANDIDATE
P2_10_STATUS=IN_PROGRESS_PENDING_FOUNDATION_CI_AND_ACCEPTANCE
POSTGRESQL_INTEGRATION=NOT_RUN_NO_DISPOSABLE_DATABASE
P2_BOUNDED_INGEST_READY=NO
P2_PIT_DATASET_READY=NO
P2_RESEARCH_DATASET_READY=NO
MARKET_DATA_GATE=NO_GO
PAPER_READY=NO
LIVE_READY=NO
NEXT_WORK=P2_09B_P2_10_FOUNDATION_CI_AND_ACCEPTANCE
```

P2-09B resolves recipe capture and finding identities from the authoritative repositories, locks those rows and current rights policies, and calls the accepted P2-06 KRX and P2-08 Financial PIT paths on the publication transaction's connection. It calculates replay counts and the P2-09 materialization SHA, checks any supplied manifest against those results, rejects repeated capture/finding/logical-observation identities, and publishes the canonical manifest, recipe and lineage into the existing `dataset_versions` registry. Migration `0004_p2_09_runtime` adds the recipe/materialization/published-identity fields and finding lineage table, preserves P2-01 rows, and guards published versions and their authority/lineage from mutation. Exact same-version retries reuse an identical publication after rights revalidation; conflicts fail closed.

P2-10 replays only an exact `PinnedDatasetRef` with its manifest digest and returns the explicit `BOUNDED_RESEARCH` grade. Required restrictions and known gaps remain present in the manifest and acceptance result. The implementation uses synthetic/evidence fixtures and a temporary raw-artifact store; it does not establish PIT/research readiness, real-provider ingest, Market Data GO, PAPER or LIVE readiness. The disposable PostgreSQL integration test was added but could not be run locally because no `TEST_DATABASE_URL` or local PostgreSQL service was available. Foundation CI and acceptance are the next step.


## P2-09B / P2-10 Phase 2 bounded implementation acceptance closeout — 2026-09-25

```text
P2_09B_IMPLEMENTATION=PASS
P2_09B_ACCEPTANCE=PASS
P2_09B_STATUS=PASS
P2_09_STATUS=PASS
P2_09_OVERALL_COMPLETE=YES
P2_10_IMPLEMENTATION=PASS
P2_10_ACCEPTANCE=PASS
P2_10_STATUS=PASS
PHASE_2_IMPLEMENTATION_COMPLETE=YES
PR #39=ACCEPTANCE_PASS
IMPLEMENTATION_HEAD=b05092a7e30124d10d024e57342be9aad1a42d7a
FOUNDATION_CI=PASS_RUN_100
BACKEND_FOUNDATION=PASS
FRONTEND_FOUNDATION=PASS
PYTEST=PASS_496_TESTS
POSTGRESQL_PUBLICATION_INTEGRATION=PASS
MIGRATION_0004=PASS
ALEMBIC_UPGRADE_HEAD=PASS
ALEMBIC_CHECK=PASS_NO_NEW_OPERATIONS
WHEEL_SDIST_BUILD=PASS
BUILT_WHEEL_SMOKE=PASS
DEPENDENCY_AUDIT=PASS
P2_FOUNDATION_READY=PASS
P2_BOUNDED_INGEST_READY=NO
P2_PIT_DATASET_READY=NO
P2_RESEARCH_DATASET_READY=NO
FINANCIAL_PIT_GATE=CONDITIONAL_PASS
WITHDRAWAL_CHAIN=NOT_PROVEN
WITHDRAWAL_EVIDENCE_DEBT=OPEN
MARKET_DATA_GATE=NO_GO
PAPER_READY=NO
LIVE_READY=NO
NEXT_WORK=PHASE_3_UNIVERSE_READ_ONLY_IMPLEMENTATION_AUDIT
NEXT_ENVIRONMENT=WORK
```

P2-09B now resolves capture, ingestion-run, policy and validation-finding authority from PostgreSQL, rechecks current rights, replays accepted P2-06/P2-08 paths, recomputes counts and the exact materialization digest, and publishes immutable registry metadata and lineage in one transaction. Exact retries are idempotent; conflicting retries fail closed. Migration 0004 preserves P2-01 rows and adds append-only P2-09 registry/lineage guards. Run 100 used disposable PostgreSQL; the integration test verified exact pin/replay, rights revocation, idempotent/conflicting retry, rollback of replay-generated finding writes on failed manifest verification, and mutation rejection for published records and their capture/finding/run lineage.

P2-10 accepts only exact dataset-version plus manifest-digest pins, replays the bounded synthetic/evidence fixture, preserves required restrictions and known gaps, and labels the result `BOUNDED_RESEARCH`. At this P2-09B/P2-10 closeout, the PIT and ResearchRun-bound research readiness gates were `NO`; Phase 3 was then `NOT_STARTED`. The Phase 3 Universe closeout below subsequently accepts the ResearchRun pin for the bounded research fixture and sets `P2_RESEARCH_DATASET_READY=YES`, while PIT remains `NO`. Real KRX/OpenDART transport and licensed/durable provider storage remain unapproved. No real provider payload or shared Supabase write was used. Phase 2 bounded implementation completion is distinct from `MARKET_DATA_GATE=NO_GO`, and does not enable PAPER or LIVE.

## Phase 3 Universe acceptance closeout — 2026-09-25

```text
PHASE_3_UNIVERSE_IMPLEMENTATION=PASS
PHASE_3_UNIVERSE_ACCEPTANCE=PASS
PHASE_3_UNIVERSE_STATUS=PASS
PHASE_3_STATUS=PASS
PHASE_3_IMPLEMENTATION_COMPLETE=YES
PR #40=ACCEPTANCE_PASS
ACCEPTANCE_BASELINE=main@4db6dd5090cfb3d2ff998e2a201a48112dcf4932
IMPLEMENTATION_HEAD=e77e135df096c5c833b284474bcc0f3d78a69b06
FOUNDATION_CI=PASS_RUN_105
BACKEND_FOUNDATION=PASS
FRONTEND_FOUNDATION=PASS
PYTEST=PASS_508_TESTS
POSTGRESQL_UNIVERSE_INTEGRATION=PASS
MIGRATION_0005=PASS
ALEMBIC_CHECK=PASS
WHEEL_SDIST_BUILD=PASS
BUILT_WHEEL_SMOKE=PASS
DEPENDENCY_AUDIT=PASS
P2_RESEARCH_DATASET_READY=YES
P2_RESEARCH_DATASET_SCOPE=BOUNDED_RESEARCH_FIXTURE_WITH_RESTRICTIONS_AND_KNOWN_GAPS
P2_PIT_DATASET_READY=NO
P2_BOUNDED_INGEST_READY=NO
MARKET_DATA_GATE=NO_GO
PAPER_READY=NO
LIVE_READY=NO
NEXT_WORK=PHASE_4_FACTORS_BOUNDED_IMPLEMENTATION
NEXT_ENVIRONMENT=WORK
```

PR #40 accepts a point-in-time `BOUNDED_RESEARCH_UNIVERSE` built only from the exact P2-09/P2-10 published dataset and manifest pin and exact-as-of P2-06 KRX Daily/Master evidence. Every observed security receives an included or excluded decision with structured reasons and bounded evidence. Future listings are excluded; future snapshots cannot change past membership; current-universe lists are not an input. Universe identity is deterministic over the exact dataset pin, manifest/materialization identity, as-of date, markets, rule/configuration and sorted decisions. Current rights are rechecked during authoritative replay and ResearchRun pinning.

Foundation CI Run #105 ran on `e77e135df096c5c833b284474bcc0f3d78a69b06`. The disposable PostgreSQL suite reported 508 passed with no skipped database tests. Migration 0005 upgrade, Alembic check, wheel/sdist build, installed-wheel smoke and dependency audit passed. The earlier local run had 394 passed and 114 PostgreSQL-gated skips; CI supplied the required database evidence.

Migration `0005_phase3_universe` persists immutable Universe snapshots, membership decisions and ResearchRun input pins. Exact retries are idempotent; semantic conflicts fail closed. PostgreSQL integration verified exact pinned replay, membership decisions, ResearchRun pin creation/retry/conflict, current-rights revocation and immutability guards. The ResearchRun pin binds exact dataset/version/manifest, Universe/date/hash, code SHA and research config version/hash.

`P2_RESEARCH_DATASET_READY=YES` is limited to the accepted synthetic/evidence-backed `BOUNDED_RESEARCH` fixture, exact manifest pin, deterministic replay and ResearchRun input pin with restrictions and known gaps explicit. It does not mean `BACKTEST_GRADE`. `P2_PIT_DATASET_READY=NO` remains because no separately accepted complete PIT dataset asset is established and withdrawal-chain evidence remains unresolved. `P2_BOUNDED_INGEST_READY=NO` because real provider transport/storage remains unapproved. `MARKET_DATA_GATE=NO_GO`, `PAPER_READY=NO`, and `LIVE_READY=NO` remain.

At the Phase 3 acceptance point, the next bounded work was `PHASE_4_FACTORS_BOUNDED_IMPLEMENTATION`. Phase 3 did not implement Factors, Ranking, Backtesting, strategy logic, broker connectivity, PAPER/LIVE or real provider transport/payload. No shared Supabase resource was mutated; its acceptance did not authorize backtest-grade claims or open any market/trading gate.

## Phase 5 Ranking final acceptance — 2026-09-25

```text
PHASE_5_RANKING_IMPLEMENTATION=PASS
PHASE_5_RANKING_ACCEPTANCE=PASS
PHASE_5_RANKING_STATUS=PASS
PHASE_5_STATUS=PASS
PHASE_5_IMPLEMENTATION_COMPLETE=YES
PR #42=ACCEPTED
ACCEPTANCE_BASELINE=main@abfbf51c1034075fe42587b217de3552213e41cd
IMPLEMENTATION_HEAD=3d741086b000028de8e0d0f916933f1889ba212e
FOUNDATION_CI=PASS_RUN_117
CI_HEAD=3d741086b000028de8e0d0f916933f1889ba212e
BACKEND_FOUNDATION=PASS
FRONTEND_FOUNDATION=PASS
PYTEST=PASS_535_TESTS_NO_SKIPS
POSTGRES_RANKING_INTEGRATION=PASS
MIGRATION_0007=PASS
ALEMBIC_CHECK=PASS_NO_NEW_UPGRADE_OPERATIONS
WHEEL_SDIST_BUILD=PASS
BUILT_WHEEL_SMOKE=PASS
DEPENDENCY_AUDIT=PASS
P2_RESEARCH_DATASET_READY=YES
RESEARCH_DATASET_SCOPE=EXACT_PINNED_SYNTHETIC_EVIDENCE_BOUNDED_RESEARCH
P2_PIT_DATASET_READY=NO
P2_BOUNDED_INGEST_READY=NO
MARKET_DATA_GATE=NO_GO
PAPER_READY=NO
LIVE_READY=NO
NEXT_WORK=PHASE_6_BACKTESTING_BOUNDED_IMPLEMENTATION
NEXT_ENVIRONMENT=WORK
```

Phase 5 v1 ranks only the exact Phase 4 raw market-cap, trading-value, and volume factors. `PERCENTILE_MIDRANK_V1` uses `(2 × strictly_lower + tied_count) / (2 × N)`, with exact reduced rational arithmetic; equal raw values receive equal scores and the singleton policy assigns `1/2`. The accepted default definition uses `HIGHER_IS_BETTER` and integer weight `1` for each factor. Missing coverage fails the full build. Every contribution records raw value, normalized score, direction, weight, exact product, and source FactorObservation SHA; the composite is their exact sum. `COMPETITION_RANK_V1` gives equal scores equal ranks with gaps after ties.

The public builder resolves the persisted ResearchRun input pin and published exact FactorSnapshot, replays accepted authority paths with a current-rights check, reconstructs the exact Universe and raw factors, and verifies persisted Phase 4 records. Migration `0007_phase5_ranking` adds exact FactorSnapshot binding, immutable canonical entry/contribution persistence, one-transaction publication, idempotent exact retries, conflict rejection, and published-record mutation guards. CI Run #117's PostgreSQL suite executed Ranking publication integration and passed migration 0007 and Alembic validation. Phase 5 is a deterministic raw-factor ranking layer only: it makes no empirical alpha or return-prediction claim and does not implement portfolios, backtests, strategy signals, broker connectivity, PAPER, or LIVE. See [Phase 5 Ranking](../phase5/RANKING.md).

The local run had 419 passed and 116 database-gated skips; Foundation CI used disposable PostgreSQL and passed all 535 tests with no skips. The current accepted research fixture remains `EXACT_PINNED_SYNTHETIC_EVIDENCE_BOUNDED_RESEARCH`; PIT/provider ingestion and Market Data, PAPER, and LIVE gates remain closed.

## Phase 4 Factors pre-CI implementation candidate — 2026-09-25 (historical submission snapshot)

```text
PHASE_4_FACTORS_IMPLEMENTATION=PASS
INITIAL_PHASE_STATUS=IN_PROGRESS_PENDING_CI
BRANCH=feat/phase4-factors
BASELINE_MAIN_SHA=6bd905d5252c69427226b42dded7cb1f40ae3a26
MIGRATION_0006=ADDED
POSTGRESQL_INTEGRATION=SKIPPED_LOCAL_NO_TEST_DATABASE_URL
P2_RESEARCH_DATASET_READY=YES
RESEARCH_DATASET_SCOPE=EXACT_PINNED_SYNTHETIC_EVIDENCE_BOUNDED_RESEARCH
P2_PIT_DATASET_READY=NO
P2_BOUNDED_INGEST_READY=NO
MARKET_DATA_GATE=NO_GO
PAPER_READY=NO
LIVE_READY=NO
INITIAL_NEXT_WORK=PHASE_4_FOUNDATION_CI_AND_ACCEPTANCE
```

Phase 4 v1 persists `SIZE_MARKET_CAP_RAW`, `LIQUIDITY_TRADING_VALUE_RAW`, and `ACTIVITY_VOLUME_RAW` from exact included Universe decision evidence. The builder accepts a ResearchRun ID and a factor-set contract, resolves the immutable ResearchRun pin from PostgreSQL, replays its exact dataset through the accepted P2-09 path to recheck current rights, reconstructs and verifies the exact published Universe, then computes and atomically publishes observations. Observation and snapshot identities are deterministic; raw integers are stored as canonical decimal text to preserve values beyond PostgreSQL signed 64-bit range. Published snapshots and observations are protected by PostgreSQL mutation guards, and exact retries reuse the same identity while semantic conflicts fail closed.

Momentum is deferred until adjusted-price and corporate-action evidence exists. Value and Quality are deferred until an authoritative KRX security-to-OpenDART corporation mapping exists. Phase 4 does not add normalization, ranking, backtesting, weighting, portfolio construction, provider ingestion, PAPER, or LIVE. Local contract tests and static checks are separate from Foundation CI; no local PostgreSQL DSN was configured, so the migration/runtime integration remains pending CI. See [Phase 4 Factors](../phase4/FACTORS.md).


## Phase 4 Factors initial CI review and rework finding — 2026-09-25 (historical; resolved below)

```text
INITIAL_REVIEW_IMPLEMENTATION=REWORK_REQUIRED
INITIAL_REVIEW_ACCEPTANCE=FAIL
INITIAL_REVIEW_STATUS=IN_PROGRESS
INITIAL_PHASE_STATUS=IN_PROGRESS
INITIAL_IMPLEMENTATION_COMPLETE=NO
INITIAL_PR_STATE=OPEN_REWORK_REQUIRED
ACCEPTANCE_BASELINE=main@6bd905d5252c69427226b42dded7cb1f40ae3a26
INITIAL_IMPLEMENTATION_HEAD=a7437530874f546bd343c6cadf1e37cd9b158665
INITIAL_FOUNDATION_CI=PASS_RUN_109
INITIAL_BACKEND_FOUNDATION=PASS
INITIAL_FRONTEND_FOUNDATION=PASS
INITIAL_PYTEST=PASS_518_TESTS_NO_SKIPS
INITIAL_POSTGRES_FACTOR_INTEGRATION=PASS
INITIAL_MIGRATION_0006=PASS
INITIAL_ALEMBIC_CHECK=PASS_NO_NEW_OPERATIONS
INITIAL_WHEEL_SDIST_BUILD=PASS
INITIAL_BUILT_WHEEL_SMOKE=PASS
INITIAL_DEPENDENCY_AUDIT=PASS
MIGRATION_CHANGED=true
DEPENDENCY_CHANGED=false
CONFIG_CHANGED=false
P2_RESEARCH_DATASET_READY=YES
RESEARCH_DATASET_SCOPE=EXACT_PINNED_SYNTHETIC_EVIDENCE_BOUNDED_RESEARCH
P2_PIT_DATASET_READY=NO
P2_BOUNDED_INGEST_READY=NO
MARKET_DATA_GATE=NO_GO
PAPER_READY=NO
LIVE_READY=NO
INITIAL_NEXT_WORK=PHASE_4_REWORK
```

Initial acceptance review found that `FactorSetDefinition.model_copy(update=...)` bypasses Pydantic validation and could allow a copied incomplete set to reach publication. That finding was resolved by revalidating the supplied FactorSet at the public builder boundary; the final evidence and acceptance state are recorded below. Run #109 remains historical CI evidence, and Run #108's unrelated fixture-ID collision was fixed separately. No real provider payload or shared Supabase resource was used.


## Phase 4 Factors final acceptance — 2026-09-25

```text
PHASE_4_FACTORS_IMPLEMENTATION=PASS
PHASE_4_FACTORS_ACCEPTANCE=PASS
PHASE_4_FACTORS_STATUS=PASS
PHASE_4_STATUS=PASS
PHASE_4_IMPLEMENTATION_COMPLETE=YES
FACTOR_SET_VALIDATION_BLOCKER=RESOLVED
PR #41=ACCEPTED
ACCEPTANCE_BASELINE=main@6bd905d5252c69427226b42dded7cb1f40ae3a26
IMPLEMENTATION_HEAD=c3877a02e3eb120382cff6289a8a986c598dd1c2
FOUNDATION_CI=PASS_RUN_112
CI_HEAD=c3877a02e3eb120382cff6289a8a986c598dd1c2
BACKEND_FOUNDATION=PASS
FRONTEND_FOUNDATION=PASS
PYTEST=PASS_522_TESTS_NO_SKIPS
POSTGRES_FACTOR_INTEGRATION=PASS
MIGRATION_0006=PASS
ALEMBIC_CHECK=PASS_NO_NEW_OPERATIONS
WHEEL_SDIST_BUILD=PASS
BUILT_WHEEL_SMOKE=PASS
DEPENDENCY_AUDIT=PASS
RUFF_CHECK=PASS
RUFF_FORMAT=PASS
MYPY=PASS
REPOSITORY_GUARD=PASS
MIGRATION_CHANGED=true
DEPENDENCY_CHANGED=false
CONFIG_CHANGED=false
P2_RESEARCH_DATASET_READY=YES
RESEARCH_DATASET_SCOPE=EXACT_PINNED_SYNTHETIC_EVIDENCE_BOUNDED_RESEARCH
P2_PIT_DATASET_READY=NO
P2_BOUNDED_INGEST_READY=NO
MARKET_DATA_GATE=NO_GO
PAPER_READY=NO
LIVE_READY=NO
MOMENTUM_STATUS=DEFERRED_CORPORATE_ACTION_AND_ADJUSTED_PRICE_EVIDENCE
VALUE_FACTOR_STATUS=DEFERRED_CANONICAL_ISSUER_MAPPING
QUALITY_FACTOR_STATUS=DEFERRED_CANONICAL_ISSUER_MAPPING
NEXT_WORK=PHASE_5_RANKING_BOUNDED_IMPLEMENTATION
NEXT_ENVIRONMENT=WORK
```

The accepted v1 set contains exactly `SIZE_MARKET_CAP_RAW`, `LIQUIDITY_TRADING_VALUE_RAW`, and `ACTIVITY_VOLUME_RAW`; each INCLUDED Universe security receives exactly these three observations. The public builder reconstructs a fresh `FactorSetDefinition` from Python data and runs Pydantic validation before opening the database transaction. The revalidated value is used for lock identity, factor derivation, and persistence. Regression tests reject incomplete copies, duplicate copies, and nested-invalid `FactorDefinition` copies before database access; the PostgreSQL integration test confirms the valid v1 set still publishes and retries deterministically.

Run #112 used the disposable PostgreSQL 17 service and Python 3.12.14. The full suite passed 522 tests with no skips; Factor publication integration, migration 0006, Alembic check, wheel/sdist build and installed-wheel smoke, dependency audits, repository guard, and both Foundation jobs passed. No Factor semantics changed in the rework. The initial FactorSet finding is closed; Phase 4 accepts only the exact-pinned raw-factor layer. No real provider payload or shared Supabase resource was used. Research readiness remains limited to the accepted exact-pinned synthetic/evidence fixture and does not mean backtest-grade. PIT/provider ingestion and Market Data, PAPER, and LIVE gates remain closed.

## Phase 6 Backtesting acceptance — 2026-09-25

```text
PHASE_6_BACKTESTING_IMPLEMENTATION=PASS
PHASE_6_BACKTESTING_ACCEPTANCE=PASS
PHASE_6_BACKTESTING_STATUS=PASS
PHASE_6_IMPLEMENTATION_COMPLETE=YES
PR #43=ACCEPTED_PENDING_MERGE
BASELINE_MAIN_SHA=4197a4b7e341fe6cba648962b3c27954c1b7e0a0
IMPLEMENTATION_HEAD=e03194dc08360896536beaf582c90ccc0a1ea098
REWORK_BLOCKERS=RESOLVED
RUN_122=FAIL_RESOLVED
FOUNDATION_CI=PASS_RUN_123
CI_HEAD=e03194dc08360896536beaf582c90ccc0a1ea098
BACKEND_FOUNDATION=PASS
FRONTEND_FOUNDATION=PASS
PYTHON=3.12
PYTEST=PASS_560_TESTS_3_WARNINGS
POSTGRES_BACKTEST_INTEGRATION=PASS
MIGRATION_0008=PASS_UNCHANGED
ALEMBIC_CHECK=PASS_NO_NEW_UPGRADE_OPERATIONS
WHEEL_SDIST_BUILD=PASS
BUILT_WHEEL_SMOKE=PASS
DEPENDENCY_AUDIT=PASS
METADATA_INDEX_PARITY=PASS
MIGRATION_HEAD_EXPECTATION=PASS
EXECUTION_DATE_ASSERTION=PASS
IDEMPOTENCY=PASS
CONFLICT_REJECTION=PASS
INCOMPLETE_PUBLICATION_GUARD=PASS
IMMUTABILITY=PASS
ATOMICITY=PASS
RIGHTS_RECHECK=PASS
BACKTEST_RESULT_GRADE=BOUNDED_SYNTHETIC_BACKTEST
BACKTEST_GRADE_READY=NO
ADJUSTED_PRICE_AUTHORITY=NO
CORPORATE_ACTION_AUTHORITY=NO
FULL_SESSION_CALENDAR=NO
P2_RESEARCH_DATASET_READY=YES
RESEARCH_DATASET_SCOPE=EXACT_PINNED_SYNTHETIC_EVIDENCE_BOUNDED_RESEARCH
P2_PIT_DATASET_READY=NO
P2_BOUNDED_INGEST_READY=NO
MARKET_DATA_GATE=NO_GO
PAPER_READY=NO
LIVE_READY=NO
NEXT_WORK=PHASE_7_SECTOR_REGIME_BOUNDED_IMPLEMENTATION
NEXT_ENVIRONMENT=WORK
```

Run #122 identified three CI defects: SQLAlchemy metadata did not declare two indexes already present in migration 0008; a migration-head test still expected 0007; and an integration assertion compared a tuple with a list. Rework commit `e03194dc08360896536beaf582c90ccc0a1ea098` closed all three. It added the two metadata indexes and corrected the stale test expectations and date assertion; migration 0008 and Backtest business semantics did not change.

Foundation CI Run #123 used Python 3.12 and disposable PostgreSQL. Backend and Frontend foundation jobs passed. The full suite passed 560 tests with 3 warnings and no skips; the Backtest PostgreSQL integration ran through exact retry, semantic conflict rejection, run/step/fill immutability, incomplete-publication rejection, rollback without partial rows, and rights-revocation replay rejection. Migration 0008 upgraded successfully, Alembic reported no new upgrade operations, and package build, installed-wheel smoke, and dependency audit passed.

Phase 6 v1 accepts only an ordered sequence of exact persisted Ranking snapshot references. Each Ranking is reconstructed from its ResearchRun pin, exact dataset/Universe/Factor chain, and current-rights replay. A signal at date `T` selects `rank <= top_k` with every cutoff tie retained and exact equal fractional weights. Execution uses the next supplied Ranking's dataset at its exact `T2` date with `T2` Daily OPEN and CLOSE; `T2` is only the next pinned date, not a verified next market session, and its score never affects selection at `T`.

The versioned fill and cost assumptions use exact rational arithmetic. Definitions pin `NEXT_PINNED_DATE_OPEN_CLOSE_V1`, synthetic `FIXED_ENTRY_EXIT_BPS_V1` integer entry/exit costs, and an explicit OOS signal-date boundary. IS/OOS outputs retain exact gross/net returns, costs, equity, and drawdown. Migration `0008_phase6_backtesting` stores canonical runs, ordered steps, and fills with Ranking foreign keys, exact retry/conflict behavior, atomic publication, and database immutability/completeness guards.

This accepts simulator correctness and bounded PIT mechanics on synthetic/evidence fixtures only. It does not establish a complete PIT dataset, adjusted-price or corporate-action authority, or a full historical session calendar. There is no alpha or performance claim, no actual fee/tax claim, and no `BACKTEST_GRADE`. Sharpe, CAGR, optimizer, realistic order execution, PAPER, and LIVE remain outside this phase. The next bounded work is `PHASE_7_SECTOR_REGIME_BOUNDED_IMPLEMENTATION`.

## Phase 7 Sector Composition and Breadth Regime acceptance closeout — 2026-09-26

```text
PHASE_7_SECTOR_REGIME_IMPLEMENTATION=PASS
PHASE_7_SECTOR_REGIME_ACCEPTANCE=PASS
PHASE_7_SECTOR_REGIME_STATUS=PASS
PHASE_7_STATUS=PASS
PHASE_7_IMPLEMENTATION_COMPLETE=YES
PR_44=ACCEPTED
IMPLEMENTATION_HEAD=104637bb05a8c8b9f1433ee1436e98ba9609964d
FOUNDATION_CI=PASS_RUN_126
BACKEND_FOUNDATION=PASS
FRONTEND_FOUNDATION=PASS
PYTEST=PASS_579_TESTS_3_WARNINGS
POSTGRES_SECTOR_REGIME_INTEGRATION=PASS
MIGRATION_0009=PASS
ALEMBIC_CHECK=PASS_NO_NEW_UPGRADE_OPERATIONS
RANKING_AUTHORITY=PASS
POINT_IN_TIME_AUTHORITY=PASS
SECTOR_AUTHORITY=PASS
SECTOR_COVERAGE_EXACT=PASS
SECTOR_EXPOSURE_POLICY=PASS
SECTOR_THRESHOLD_POLICY=PASS
BREADTH_POLICY=PASS
BREADTH_COVERAGE_EXACT=PASS
REGIME_CLASSIFICATION=PASS
EXACT_RATIONAL_ARITHMETIC=PASS
HISTORICAL_REPRODUCIBILITY=PASS
ORDER_INVARIANCE=PASS
SECTOR_REGIME_IDENTITY=PASS
PUBLIC_BOUNDARY_REVALIDATION=PASS
IDEMPOTENCY=PASS
CONFLICT_REJECTION=PASS
IMMUTABILITY=PASS
ATOMICITY=PASS
RIGHTS_RECHECK=PASS
RESULT_GRADE=BOUNDED_SECTOR_REGIME_RESEARCH
P2_RESEARCH_DATASET_READY=YES
P2_PIT_DATASET_READY=NO
P2_BOUNDED_INGEST_READY=NO
MARKET_DATA_GATE=NO_GO
BACKTEST_GRADE_READY=NO
PAPER_READY=NO
LIVE_READY=NO
NEXT_WORK=PHASE_8_PORTFOLIO_BOUNDED_IMPLEMENTATION
NEXT_ENVIRONMENT=WORK
```

Foundation CI Run #126 passed on implementation head `104637bb05a8c8b9f1433ee1436e98ba9609964d`. Backend and Frontend Foundation jobs passed; the Python 3.12 backend suite reported 579 passed and 3 warnings with disposable PostgreSQL enabled. PostgreSQL exercised migration 0009, exact Ranking and RankingEntry binding, complete sector assignment/exposure/breadth publication, exact retry and semantic conflict, published-row immutability, incomplete-publication rejection, rollback without partial rows, and current-rights revocation. Alembic reported no new upgrade operations.

The accepted snapshot uses only exact-date persisted Ranking, KRX Master source-sector labels, and KRX Daily `previous_day_difference`. Every Ranking member receives one source-label assignment and one breadth observation. Equal `1/N` member composition shares, concentration thresholds, breadth counts, net breadth, and regime classification use exact rational arithmetic. Historical inputs and result identity are date-bound and deterministic under input ordering. Public definitions are reconstructed and validated before database access.

The result grade is `BOUNDED_SECTOR_REGIME_RESEARCH`. This is bounded descriptive research evidence; it is not canonical industry taxonomy, portfolio exposure, bull/bear or risk-on/risk-off prediction, market timing, alpha, or performance evidence. Phase 8 consumed the exact pinned descriptive snapshot in its separate bounded Portfolio implementation.

Readiness remains: `P2_RESEARCH_DATASET_READY=YES` only for `EXACT_PINNED_SYNTHETIC_EVIDENCE_BOUNDED_RESEARCH`; `P2_PIT_DATASET_READY=NO`; `P2_BOUNDED_INGEST_READY=NO`; `MARKET_DATA_GATE=NO_GO`; `BACKTEST_GRADE_READY=NO`; `PAPER_READY=NO`; `LIVE_READY=NO`. Next: `PHASE_8_PORTFOLIO_BOUNDED_IMPLEMENTATION`.

## Phase 8 Portfolio acceptance closeout — 2026-09-26

```text
PHASE_8_PORTFOLIO_IMPLEMENTATION=PASS
PHASE_8_PORTFOLIO_ACCEPTANCE=PASS
PHASE_8_PORTFOLIO_STATUS=PASS
PHASE_8_STATUS=PASS
PHASE_8_IMPLEMENTATION_COMPLETE=YES
PHASE_8_CANONICAL_DECODE_BLOCKER=RESOLVED
PR=45
INITIAL_IMPLEMENTATION_HEAD=06ddd6598afa7e037014f3e81f297740c6f57196
IMPLEMENTATION_HEAD=55f09978dcbba176fc5a3a1e8ef824b5fb1a9400
INITIAL_FOUNDATION_CI=RUN_130_FAIL_RESOLVED
REWORK_COMMIT=55f09978dcbba176fc5a3a1e8ef824b5fb1a9400
FOUNDATION_CI=PASS_RUN_131
PYTEST=598_PASSED_0_SKIPPED_3_WARNINGS
POSTGRES_PORTFOLIO_INTEGRATION=PASS
MIGRATION_0010=PASS_UNCHANGED
ALEMBIC_CHECK=PASS_NO_NEW_UPGRADE_OPERATIONS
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

Run #130 exposed a canonical decoding mismatch: persisted model snapshots contain canonical `$uuid` / `$date` tags, so passing their bytes directly to Pydantic JSON validation failed during the first PostgreSQL genesis Portfolio build. Rework commit `55f09978dcbba176fc5a3a1e8ef824b5fb1a9400` routes those bytes through the canonical decoder, validates the reconstructed typed model, and checks exact canonical byte round-trip. Regression tests cover typed tag restoration, exact round-trip, malformed UUID rejection, and noncanonical byte rejection for Portfolio and Sector/Regime authority.

Foundation CI Run #131 passed on the exact rework head. Disposable PostgreSQL ran the complete suite: 598 passed, 0 skipped, 3 warnings. Migration 0010 upgraded successfully, Alembic reported no new operations, and migration semantics were unchanged. The integration verified genesis and successor Portfolio publication, removal/addition/unchanged holding deltas with exact prior-snapshot FK semantics, exact retry and conflict rejection, published-row immutability, incomplete-publication rejection, rollback without partial rows, and denial after source-rights revocation.

The accepted Portfolio retains exact Ranking and Sector/Regime authority and current-rights replay. It uses exact signal-date Daily CLOSE only as a valuation/reference input, floors equal selected notionals to integer quantities, preserves reserve cash, enforces name/opaque-sector/turnover caps without optimization, and publishes immutable target deltas. These deltas are desired quantity transitions, not broker orders. The result grade is `BOUNDED_RESEARCH_PORTFOLIO`; adjusted-price and corporate-action authority, full session-calendar evidence, PIT dataset readiness, backtest-grade readiness, Trading Core, PAPER and LIVE remain unapproved. See [Phase 8 Portfolio](../phase8/PORTFOLIO.md) for detailed contracts and limitations.

## Phase 9 Trading Core acceptance closeout — 2026-09-27

The implementation starts from `main@97ffeb05e515e24d42b501696a4974deb831cfc1` on `feat/phase9-trading-core`. Its public batch builder accepts an exact Portfolio SHA and a versioned Trading Core definition, resolves only a published Portfolio, checks canonical rows, replays current rights through Phase 8's authoritative Ranking and Sector/Regime path, reconstructs the exact Portfolio, and then derives `NONZERO_PORTFOLIO_DELTA_V1` intents. Caller supplied delta and risk-approved intent lists are not an authority input.

The bounded risk gate uses exact integer quantities and reference notionals. `ALL_OR_NOTHING_BATCH_RISK_V1` publishes either all approved OMS orders, a `RISK_BLOCKED` batch with zero orders, or a deterministic `NO_ACTION` batch with no intents, decisions, or orders. OMS state is reconstructed from immutable append-only events; source event IDs are order-scoped and exact duplicates reuse prior events while conflicts fail. Partial fills are cumulative and monotonic. `UNKNOWN` prohibits resubmission until an explicit normalized reconciliation resolves it. Reconciliation preserves matched, missing, orphan, mismatch, unresolved, and resolved findings without silently correcting non-UNKNOWN state.

Migration `0011_phase9_trading_core` adds exact Portfolio and delta lineage, batch-atomic publication, immutable identity rows, event-source persistence, and append-only reconciliation records. The result is `BOUNDED_TRADING_CORE_SIMULATION`; it is not broker execution evidence. `BROKER_TRANSPORT=NONE`; Phase 9 does not call KIS, use broker credentials, execute PAPER, or enable LIVE. Settings safety remains unchanged. Phase 10 owns official API research, authentication, PAPER account binding, adapter transport, real PAPER execution and broker/account reconciliation.

Run #134 failed on persisted child-row readback; commit `1a8097f6577a6204bb22142a55590706d2b4b0fb` corrected identity-keyed readback. Run #135 exposed global TradingIntent persistence scope; commit `917817ea1f672b1daf3f0c8b4a40e31ab422e822` made persistence identities batch-scoped. Run #136 then failed on a stale harness assertion placed before rights revocation. Commit `2d50af057905a6897c86cdcd33576b25cb110364` now proves the pre-revocation exact retry is reused and separately proves that the same batch request is rejected immediately after source rights are actually revoked. The harness correction changed no Trading Core semantics and did not alter migration 0011.

Foundation CI Run #137 passed on the exact acceptance head `2d50af057905a6897c86cdcd33576b25cb110364`: Backend and Frontend passed, and disposable PostgreSQL ran the full suite with 625 passed and 3 warnings. PostgreSQL applied migration 0011; the current-schema Alembic check reported no new upgrade operations. Wheel/sdist build, installed-wheel smoke, and dependency audit passed.

```text
PHASE_9_TRADING_CORE_IMPLEMENTATION=PASS
PHASE_9_TRADING_CORE_ACCEPTANCE=PASS
PHASE_9_TRADING_CORE_STATUS=PASS
PHASE_9_STATUS=PASS
PHASE_9_IMPLEMENTATION_COMPLETE=YES
PR_NUMBER=46
BASELINE_MAIN_SHA=97ffeb05e515e24d42b501696a4974deb831cfc1
PHASE_9_ACCEPTANCE_HEAD=2d50af057905a6897c86cdcd33576b25cb110364
FOUNDATION_CI=PASS_RUN_137
BACKEND_FOUNDATION=PASS
FRONTEND_FOUNDATION=PASS
PYTEST=625_PASSED_3_WARNINGS
POSTGRES_TRADING_CORE_INTEGRATION=PASS
MIGRATION_0011=PASS
ALEMBIC_CHECK=PASS_NO_NEW_UPGRADE_OPERATIONS
PORTFOLIO_AUTHORITY=PASS
CURRENT_RIGHTS_RECHECK=PASS
INTENT_POLICY=NONZERO_PORTFOLIO_DELTA_V1
NO_ACTION_POLICY=PASS
SIDE_MAPPING=PASS
NO_SHORT_GUARD=PASS
RISK_POLICY=PASS
ALL_OR_NOTHING_BATCH_RISK=PASS
RISK_BLOCKED_ZERO_OMS_ORDERS=PASS
READY_BATCH=PASS
OMS_ORDER_CONTRACT=PASS
OMS_STATE_MACHINE=PASS
CANCEL_FILL_RACE=PASS
PARTIAL_FILL_MODEL=PASS
OVERFILL_REJECTED=PASS
FILL_REGRESSION_REJECTED=PASS
EVENT_SOURCING=PASS
DUPLICATE_EVENT_IDEMPOTENCY=PASS
CONFLICTING_DUPLICATE_REJECTION=PASS
UNKNOWN_STATE_POLICY=PASS
AUTO_RESUBMIT=FORBIDDEN
UNKNOWN_RECONCILIATION=PASS
CRASH_RESTART_REPLAY=PASS
RECONCILIATION_CONTRACT=PASS
NON_UNKNOWN_SILENT_CORRECTION=FORBIDDEN
EXTERNAL_ORPHAN_HANDLING=PASS
RECONCILIATION_PERSISTENCE=PASS
IDEMPOTENCY=PASS
CONFLICT_REJECTION=PASS
IMMUTABILITY=PASS
ATOMICITY=PASS
PUBLIC_BOUNDARY_REVALIDATION=PASS
BROKER_TRANSPORT=NONE
KIS_API_CALLED=NO
BROKER_CREDENTIALS_USED=NO
TRADING_ENABLE_GUARD_CHANGED=NO
LIVE_ENABLE_GUARD_CHANGED=NO
RESULT_GRADE=BOUNDED_TRADING_CORE_SIMULATION
BOUNDED_TRADING_CORE_READY=YES
P2_RESEARCH_DATASET_READY=YES
P2_PIT_DATASET_READY=NO
P2_BOUNDED_INGEST_READY=NO
MARKET_DATA_GATE=NO_GO
BACKTEST_GRADE_READY=NO
TRADING_CORE_READY=NO
PAPER_READY=NO
LIVE_READY=NO
NEXT_WORK=PHASE_10_KIS_PAPER_READ_ONLY_IMPLEMENTATION_AUDIT
NEXT_ENVIRONMENT=WORK
```

Phase 9 bounded Trading Core acceptance is complete. This accepts synthetic internal OMS and reconciliation behavior only; it does not authorize KIS, broker transport, PAPER, LIVE, or operational trading. See [Phase 9 Trading Core](../phase9/TRADING_CORE.md).

## Phase 10 KIS PAPER bounded adapter implementation — 2026-09-27

The Phase 10 implementation is based on the official KIS Developers domestic-stock API Excel contract confirmed for this package on 2026-09-27. The provider workbook is intentionally not committed. The scope is PAPER request and response simulation using `FakeKISPaperTransport`; actual KIS network calls, account inquiries, credential use, token issuance, order submission, modify/cancel, and WebSocket are not implemented.

The adapter requires a caller supplied positive integer LIMIT price and enforces the Phase 9 approved reference-notional ceiling. It uses no-margin `nrcvb_buy_amt` for BUY preflight and exact `PDNO` balance quantities for SELL preflight. One immutable submission attempt per exact OMS order is persisted before submission; UNKNOWN blocks resubmission and can only be resolved by all-page REST-query normalization and Phase 9 reconciliation. The exact persisted Phase 9 batch is revalidated through its public batch builder, preserving current-rights replay.

## Phase 10 KIS PAPER bounded adapter acceptance — 2026-09-27

The bounded adapter is accepted as `BOUNDED_KIS_PAPER_ADAPTER_SIMULATION` after Foundation CI Run #144 passed on source implementation head `5e647a3df1c9ac8f00b5210ef24c70d58514883f`. PR #47 retains the Phase 10 feature commit `1e703683ec1504f331da298cdf478f3c018e6990` and the pre-PR single-order reconciliation correction `710f0f8e95cf5f97119a7076d4d25bb8a8cbf49a`. That correction ensures querying order A does not create false missing-order findings or alter events/projection for unqueried order B. A follow-up closes two query-contract gaps: accepts the official blank `cncl_yn` value and requires an UNKNOWN candidate's unique request fingerprint to have an order time strictly after the persisted attempt and within five minutes.

The provider contract authority is the official KIS Developers domestic-stock API Excel. The implementation is fake-only: no real HTTP/KIS network, credential use, token issuance, account inquiry, PAPER execution, LIVE path, modify/cancel, or WebSocket. It requires an explicit positive integer KRX LIMIT price and caps quantity × price at the Phase 9 approved reference notional. BUY preflight uses `nrcvb_buy_amt`; SELL requires one `PDNO` balance row and checks both `ord_psbl_qty` and `hldg_qty`. One immutable attempt is persisted before submission; a later invocation does not reacquire a token, repeat preflight, or resubmit. Phase 9 remains the rights and OMS state authority.

Foundation CI Run #144: backend and frontend passed; full pytest reported 649 passed, 0 skipped, 3 warnings. Disposable PostgreSQL integration, migration 0012, and Alembic check passed. Wheel/sdist build, installed-wheel smoke, dependency audit, and client-secret isolation also passed. The final documentation closeout is in this PR; merge remains gated on a green Foundation CI rerun for the docs-updated PR head.

```text
PHASE_10_KIS_PAPER_ADAPTER_ACCEPTANCE=PASS
PHASE_10_KIS_PAPER_ADAPTER_STATUS=PASS
PHASE_10_KIS_PAPER_ADAPTER_IMPLEMENTATION_COMPLETE=YES
PR_NUMBER=47
SOURCE_ACCEPTANCE_HEAD=5e647a3df1c9ac8f00b5210ef24c70d58514883f
FOUNDATION_CI=PASS_RUN_144
BACKEND_FOUNDATION=PASS
FRONTEND_FOUNDATION=PASS
PYTEST_FULL=649_PASSED_0_SKIPPED_3_WARNINGS
POSTGRES_KIS_PAPER_INTEGRATION=PASS
MIGRATION_0012=PASS
ALEMBIC_CHECK=PASS_NO_NEW_UPGRADE_OPERATIONS
CURRENT_RIGHTS_RECHECK=PASS
ORDER_PRICE_POLICY=EXPLICIT_LIMIT_PRICE_REQUIRED_V1
EXECUTION_NOTIONAL_CAP=PASS
ORDER_REQUEST_CONTRACT=PASS
BUY_PREFLIGHT=PASS
SELL_PREFLIGHT=PASS
PRE_SUBMIT_ATTEMPT_PERSISTENCE=PASS
ONE_ATTEMPT_PER_OMS_ORDER=PASS
RESTART_NO_RESUBMIT=PASS
SECOND_SUBMISSION_TRANSPORT_CALL=0
SUBMISSION_ACCEPTED_MAPPING=PASS
SUBMISSION_REJECTED_MAPPING=PASS
SUBMISSION_UNKNOWN_MAPPING=PASS
BROKER_ORDER_REFERENCE=PASS
SECRET_PERSISTENCE=NONE
QUERY_PAGINATION=PASS
QUERY_EXACT_CORRELATION=PASS
PARTIAL_FILL_MAPPING=PASS
UNKNOWN_ZERO_MATCH=PASS
UNKNOWN_AMBIGUOUS_MATCH=PASS
UNKNOWN_EXACT_MATCH_RECONCILIATION=PASS
AUTO_RESUBMIT=FORBIDDEN
SINGLE_ORDER_RECONCILIATION_SCOPE=PASS
UNQUERIED_ORDER_FALSE_MISSING=PASS
ZERO_MATCH_SCOPE_ISOLATION=PASS
NON_TARGET_EVENT_COUNT_UNCHANGED=PASS
NON_TARGET_PROJECTION_UNCHANGED=PASS
SCOPED_RECONCILIATION_IDENTITY=PASS
PHASE9_GLOBAL_RECONCILIATION_PRESERVED=PASS
PHASE9_STATE_AUTHORITY_PRESERVED=YES
CRASH_RESTART_NO_RESUBMIT=PASS
FK_INTEGRITY=PASS
IMMUTABILITY=PASS
ATOMICITY=PASS
SECRET_SAFETY=PASS
REAL_KIS_NETWORK_TRANSPORT=NOT_IMPLEMENTED
BROKER_TRANSPORT=FAKE_ONLY
KIS_API_CALLED=NO
BROKER_CREDENTIALS_USED=NO
MODIFY_CANCEL_SUPPORTED=NO
WEBSOCKET_IMPLEMENTED=NO
TRADING_ENABLE_GUARD_CHANGED=NO
LIVE_ENABLE_GUARD_CHANGED=NO
RESULT_GRADE=BOUNDED_KIS_PAPER_ADAPTER_SIMULATION
BOUNDED_TRADING_CORE_READY=YES
BOUNDED_KIS_PAPER_ADAPTER_READY=YES
PHASE_10_OVERALL_COMPLETE=NO
TRADING_CORE_READY=NO
PAPER_READY=NO
LIVE_READY=NO
REAL_PAPER_CALL_ALLOWED=NO
DOCS_FINALIZED=YES
SEPARATE_DOCS_PR_CREATED=NO
NEXT_RECOMMENDED_WORK=PHASE_10_REAL_PAPER_READONLY_TRANSPORT_CI_ACCEPTANCE_AND_MERGE
```

The fake adapter is bounded and accepted. Stage A now includes a separate default-disabled real read-only transport; no authenticated request, account binding, PAPER execution, or order submission has been performed. Next work is `PHASE_10_REAL_PAPER_READONLY_TRANSPORT_CI_ACCEPTANCE_AND_MERGE`. See [Phase 10 KIS PAPER Adapter](../phase10/KIS_PAPER_ADAPTER.md).

## Phase 10 Stage A real PAPER read-only transport implementation

The new transport is separated from the existing fake-only execution service. It supports only token acquisition, KRX balance inquiry, BUY availability inquiry, and paginated daily order-history inquiry. It pins the PAPER HTTPS endpoint, verifies TLS, disables redirects, keeps credentials and account identity inside the transport/config boundary, and accepts only an explicit operator-supplied rate profile. Runtime `httpx` is used as the single HTTP stack. Tests use `httpx.MockTransport`; CI requires no KIS secret and performs no authenticated KIS request.

```text
PHASE_10_REAL_PAPER_READONLY_TRANSPORT_IMPLEMENTATION=PASS
IMPLEMENTATION_RESULT=LOCAL_CODE_READINESS_ONLY
REAL_KIS_READONLY_TRANSPORT_IMPLEMENTED=YES
REAL_KIS_CONNECTIVITY_VERIFIED=NO
KIS_AUTHENTICATED_CALL=NO
BROKER_CREDENTIALS_USED=NO
PAPER_EXECUTION=NO
REAL_ORDER_SUBMISSION_CODE_PRESENT=NO
MIGRATION_CHANGED=NO
PAPER_READY=NO
LIVE_READY=NO
REAL_PAPER_CALL_ALLOWED=NO
NEXT_WORK=PHASE_10_REAL_PAPER_READONLY_TRANSPORT_CI_ACCEPTANCE_AND_MERGE
```

## Phase 10 Stage A real PAPER read-only transport acceptance — 2026-09-27

PR #48 passed Foundation CI Run #147 on implementation head `6fad21486b8805b79aa54117d2c1d1303a1e12cb`. Backend and Frontend passed. The full suite reported 679 passed, 0 skipped, and 3 warnings with disposable PostgreSQL; migration `0012_phase10_kis_paper_adapter` remained unchanged and `alembic check` reported no new upgrade operations. Ruff, formatting, mypy, wheel/sdist build, installed-wheel smoke, dependency audits, and frontend checks passed.

The transport is accepted as code for Stage A authenticated reads only. It pins the PAPER endpoint, verifies TLS, disables redirects, requires explicit PAPER-only credentials and a supplied rate profile, keeps tokens in memory with bounded lifetime and single-flight refresh, serializes reads, follows all order-history pages, bounds retries, and emits allowlisted evidence. CI exercises it only through `httpx.MockTransport`; no KIS credentials or authenticated KIS requests were used. No account was read or bound. The real transport has no order, modify, cancel, WebSocket, or LIVE capability, and the Phase 10 execution service remains fake-only. Existing fake adapter and scoped Phase 9 reconciliation behavior passed the full regression suite; adapter/service persistence code and migration 0012 are unchanged.

```text
PHASE_10_REAL_PAPER_READONLY_TRANSPORT_ACCEPTANCE=PASS
PR_NUMBER=48
IMPLEMENTATION_HEAD=6fad21486b8805b79aa54117d2c1d1303a1e12cb
FOUNDATION_CI=PASS_RUN_147
PYTEST=679_PASSED_0_SKIPPED_3_WARNINGS
POSTGRES_INTEGRATION=PASS
ALEMBIC_CHECK=PASS_NO_NEW_UPGRADE_OPERATIONS
HTTPX_RUNTIME_DEPENDENCY=PASS
REAL_KIS_READONLY_TRANSPORT_IMPLEMENTED=YES
REAL_KIS_READONLY_TRANSPORT_CODE_READY=YES
REAL_KIS_CONNECTIVITY_VERIFIED=NO
KIS_AUTHENTICATED_CALL=NO
BROKER_CREDENTIALS_USED=NO
PAPER_EXECUTION=NO
REAL_ORDER_ENDPOINT_IMPLEMENTED=NO
REAL_ORDER_SUBMISSION_ENABLED=NO
MODIFY_CANCEL_IMPLEMENTED=NO
WEBSOCKET_IMPLEMENTED=NO
MIGRATION_CHANGED=NO
MIGRATION_HEAD=0012_phase10_kis_paper_adapter
PAPER_READY=NO
TRADING_CORE_READY=NO
LIVE_READY=NO
REAL_PAPER_CALL_ALLOWED=NO
DOCS_FINALIZED=YES
SEPARATE_DOCS_PR_CREATED=NO
NEXT_RECOMMENDED_WORK=PHASE_10_KIS_PAPER_READONLY_CONNECTIVITY_ENABLEMENT_AUDIT
```

Connectivity verification and actual account/provider rate-profile confirmation remain for the next strict read-only gate. No actual PAPER order is authorized.

## Phase 10 read-only connectivity harness acceptance — 2026-09-28

PR #49 passed its implementation acceptance gate on Foundation CI Run #154 at `b0d8ca5405ec9ff5e3352ffab6a38f2e7c375db8`. Backend and Frontend jobs passed; the full pytest suite reported 709 passed, 0 skipped, and 3 warnings using disposable PostgreSQL 17. Ruff, formatting, mypy, PostgreSQL integration, Alembic upgrade/check (no new upgrade operations), wheel/sdist build, installed-wheel smoke, and dependency audits passed. The repository's CI used no KIS credentials and made no KIS calls; provider tests use synthetic fixtures and `httpx.MockTransport`.

The harness acceptance is limited to offline/operator readiness. The default CLI is offline; authenticated reads require the explicit `run-read-sequence` command after a clean-checkout SHA, lowercase UUIDv4 scope, PAPER-only settings, explicit positive rate durations and confirmation metadata, and an unused external JSONL path pass preflight. Evidence is allowlisted and scanned in-process for runtime-secret leaks. The harness has no order capability, and no authenticated KIS call, broker credential use, account binding, or PAPER execution occurred. Actual account setup and provider-specific rate confirmation remain pending. This acceptance/docs closeout stays in PR #49; the final PR head must pass Foundation CI before merge.

The accepted harness provides offline preflight and scope-ID generation plus an explicitly invoked serial read sequence. It validates a canonical UUIDv4 scope, runtime Git SHA, clean checkout, ignored local `.env`, PAPER-only settings, and a new external JSONL path. All five operator rate durations must be finite and positive; source and confirmation date are explicit. Evidence uses the fixed allowlist and is scanned against runtime secrets before output. No execution service or order capability is imported by the harness. CI exercised only synthetic responses and `httpx.MockTransport`; no KIS secret, authenticated call, account binding, or PAPER execution was used.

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

## Phase 11A Dashboard shell and read API foundation

Phase 11A is the first user-visible Richman product surface. The local implementation package adds a Dashboard home, a System page, and bounded metadata reads for Universe, Factors, Ranking, Sector / Regime, Backtest, Portfolio, and Trading Core. The API is GET-only for this surface, uses a dedicated read model and PostgreSQL read-only transactions, and rechecks current source rights before returning publication metadata.

The product routes are local-only: `APP_ENV` must be `LOCAL` or `DEVELOPMENT`, and the caller must be loopback. Remote private-data access remains closed pending application authentication and authorization. No migration, trading write control, broker call, PWA, or mobile app is part of 11A.

The Dashboard distinguishes recent publication metadata from current authority, reports Portfolio terminal-branch ambiguity, displays bounded result grades, and uses explicit no-data/restricted/error states. Readiness remains `PIT_DATASET_READY=NO`, `BACKTEST_GRADE_READY=NO`, `PAPER_READY=NO`, `LIVE_READY=NO`, and `REAL_KIS_CONNECTIVITY_VERIFIED=NO`. Phase 11 remains in progress; 11B–11E detail routes are deferred. See [Phase 11 Dashboard](../phase11/DASHBOARD.md).
