# Project Roadmap

기준일: 2026-09-23 · 상태: Phase 1 수용 / Phase 2 bounded implementation 진행 (P2-05 accepted; Foundation Ready)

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

상세 범위와 수용 기준은 [Phase 2 Bounded Plan](../phase2/BOUNDED_IMPLEMENTATION_PLAN.md)과 [Phase 2 Acceptance](../phase2/ACCEPTANCE.md)를 따른다. P2-01~P2-04의 기존 acceptance evidence는 유지한다. 2026-09-21 P2-04 closeout 시점에는 P2-05 read-only audit가 다음 단계였고 구현은 시작되지 않았다. 이후 P2-05 KRX bounded adapter는 PR #29로 수용되었으며, Foundation CI Run 77 및 228 tests를 통과했다. 이 구현은 문서화된 success contract와 synthetic fixture/fake transport에 한정되어 real KRX HTTP/API/payload를 사용하지 않았다. `P2_FOUNDATION_READY=PASS`는 bounded Market Data Foundation에만 해당하며 `P2_BOUNDED_INGEST_READY=NO`, `P2_PIT_DATASET_READY=NO`, `P2_RESEARCH_DATASET_READY=NO`, `MARKET_DATA_GATE=NO_GO`, `PAPER_READY=NO`, `LIVE_READY=NO`를 변경하지 않는다. 다음 engineering step은 `P2_06_READ_ONLY_IMPLEMENTATION_AUDIT`이며 P2-06 구현은 자동 승인되지 않았다.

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
P2_06_STATUS=NOT_STARTED
```

The accepted P2-05 scope is limited to synthetic fixtures and a fake/injected transport. No real KRX HTTP transport, KRX API call, real KRX payload, or source-specific live payload was used. Licensed and durable raw storage remain unapproved; encryption-at-rest implementation is deferred. The bounded-ingest and downstream dataset gates remain closed. The next engineering step is `P2_06_READ_ONLY_IMPLEMENTATION_AUDIT`; P2-06 implementation is not automatically approved.
