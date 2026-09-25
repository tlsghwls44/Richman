# Project Roadmap

As of 2026-09-25 | Status: Phase 1 accepted / Phase 2 bounded implementation complete (P2-00 through P2-10 accepted; Foundation Ready; downstream data gates remain closed)

각 Phase는 Requirements → Research → Architecture → Implementation → Testing → Review → Acceptance를 따른다. 완료 보고에는 Status, Completed, Artifacts, Test Results, Known Issues, Risks, Technical Debt, Recommendation, Recommended Next Phase Scope를 포함한다. 사용자 승인 없이 대규모 다음 Phase로 확장하지 않는다.

| Phase | 범위 | 진입·완료 Gate |
|---|---|---|
| 0 | Research/Architecture, 문서·ADR·초기화 PR | 문서 정합성, 미결 명시, 사용자 PR review |
| 1 | Project Foundation | 별도 구현 승인, runnable skeleton/CI/health |
| 2 | Market data | 이용권한·이력 coverage·calendar·validation |
| 3 | Universe | 포함/제외 이유·시점 재현성 |
| 4 | Factors | Version·계산·입력 provenance |
| 5 | Ranking | 정규화·결측·기여도 설명 |
| 6 | Backtesting | Cost/fill/PIT/bias/OOS 재현성 |
| 7 | Sector / Regime | 과거 구성·threshold·exposure 검증 |
| 8 | Portfolio | 제약·정수 수량·turnover·cash |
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

Factor/Ranking/Full Backtest, KIS 주문, 자동매매, 최적화, AI agent, advanced UI, LIVE deploy, Kubernetes/복잡한 Event Bus, 유료 데이터 수집과 Valley scraping을 하지 않는다.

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

P2-10 accepts only exact dataset-version plus manifest-digest pins, replays the bounded synthetic/evidence fixture, preserves required restrictions and known gaps, and labels the result `BOUNDED_RESEARCH`. This package acceptance does not establish a ready PIT dataset or ResearchRun-bound research dataset; both readiness gates remain `NO`. Real KRX/OpenDART transport and licensed/durable provider storage remain unapproved. No real provider payload or shared Supabase write was used. Phase 2 bounded implementation completion is distinct from `MARKET_DATA_GATE=NO_GO`, and does not enable PAPER or LIVE. Phase 3 remains `NOT_STARTED`; the next candidate is a separate Phase 3 Universe read-only audit.

## Phase 3 Universe bounded implementation candidate - 2026-09-25

```text
PHASE_3_UNIVERSE_IMPLEMENTATION=PASS
PHASE_3_STATUS=IN_PROGRESS_PENDING_CI
RESEARCH_RUN_PINNING=PASS
LOCAL_PYTEST=394_PASSED_114_SKIPPED
POSTGRES_INTEGRATION=SKIPPED_LOCAL
P2_RESEARCH_DATASET_READY=NO
P2_PIT_DATASET_READY=NO
P2_BOUNDED_INGEST_READY=NO
MARKET_DATA_GATE=NO_GO
PAPER_READY=NO
LIVE_READY=NO
NEXT_WORK=PHASE_3_FOUNDATION_CI_AND_ACCEPTANCE
```

The local candidate is on `feat/phase3-universe`, based on the required `main@4db6dd5090cfb3d2ff998e2a201a48112dcf4932`. It builds a `BOUNDED_RESEARCH_UNIVERSE` only from P2-10 exact dataset/version/manifest replay and exact-as-of P2-06 KRX Daily/Master observations. Membership decisions preserve included and excluded outcomes, machine-readable reasons, and bounded source evidence. Exact source rights are rechecked in the same transaction that publishes the immutable Universe snapshot.

Migration `0005_phase3_universe` adds immutable Universe snapshot/decision persistence and a minimum ResearchRun input pin for exact dataset/manifest, Universe hash, code SHA, and config version/hash. The local suite reports 394 passed and 114 skipped. Ruff, formatting, mypy, diff checks, Alembic history, and offline SQL generation pass. PostgreSQL integration is written but skipped locally without `TEST_DATABASE_URL`; Foundation CI must run it before acceptance. ResearchRun pinning does not establish P2_RESEARCH_DATASET_READY because the existing dataset/rights/coverage acceptance evidence is still incomplete. Phase 3 does not add Factors, Ranking, backtesting, strategy or execution. See [Phase 3 Universe](../phase3/UNIVERSE.md).
