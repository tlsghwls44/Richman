# Project Roadmap

Current package (2026-10-04): `PHASE_11_COMPLETE=YES`, `PHASE_12A=COMPLETE`, `PHASE_12B1=COMPLETE`, `PHASE_12B2=COMPLETE`. [PR #60](https://github.com/tlsghwls44/Richman/pull/60) merged as `ef7ac3e1fb2a7c12325d819771cde0814fff4730`; exact-merge [Foundation CI #205](https://github.com/tlsghwls44/Richman/actions/runs/37191143420) PASS; release artifact ID `11298813108`. Phase 12B3 implements the synthetic backup/restore/logical rollback foundation from that exact baseline and awaits authoritative acceptance. `PHASE_12B3=NOT_COMPLETE`, `PHASE_12C=NOT_STARTED`. No Web UI, broker execution or external runtime is added.

As of 2026-10-04 | Status: Phases 11A/B/C/D/E, Web v1, Phase 12A and Phase 12B1/B2 COMPLETE. Phase 12B3 implementation awaits acceptance; `PHASE_12B_COMPLETE=NO`, `PHASE_12_COMPLETE=NO`. Actual KIS connectivity/account setup, remote dashboard access and PAPER/LIVE gates remain closed.

| Phase 11 package | Current status |
| --- | --- |
| 11A Dashboard / System | COMPLETE (accepted) |
| 11B Research: Universe → Factors → Ranking → Sector / Regime | COMPLETE (11B1 and 11B2 accepted) |
| 11C Backtest | COMPLETE (accepted; PR #53 merged) |
| Web v1 | COMPLETE (PR #54 merged; post-merge Foundation CI #181 PASS) |
| 11D Portfolio | COMPLETE (PR #55 merged; post-merge Foundation CI #185 PASS) |
| 11E Orders / OMS | COMPLETE (PR #56 merged; post-merge Foundation CI #189 PASS) |

`PHASE_11B2_ACCEPTANCE=PASS`, `PHASE_11B_COMPLETE=YES`, and `PHASE_11_COMPLETE=YES`.

Phase 11B1 added the Research landing, exact Universe history and membership decisions, and exact Ranking history, lineage, entries, and factor contributions. Its read APIs reuse Phase 11A's local-only gate, shared current-rights authority, and read-only PostgreSQL transaction. Company names remain unavailable; exact rational and large integer values stay strings; stored competition ties are preserved. Phase 11B1 was accepted in PR #51 after Foundation CI Run #165 passed on head 33bd90ddb1d9718b8034ba6e4582c28d07cfc9c7: 744 tests passed with 0 skipped. PostgreSQL integration, read-only transaction and rights checks, and browser visual/accessibility acceptance passed. Screenshots are retained as the phase11b1-browser-acceptance artifact.

```text
PHASE_11B1_ACCEPTANCE=PASS
PHASE_11B2_ACCEPTANCE=PASS
PHASE_11B_COMPLETE=YES
PHASE_11_COMPLETE=YES
```

Phase 11B2 adds Factor and Sector / Regime detail and completes the Research lineage. PR #52 is merged as `fccfb102f43d615839ef8b2135d24af12cb9aed6`; post-merge Foundation CI Run #172 passed. Phase 11B/C and Web v1 are complete. At that historical checkpoint Phase 11 remained incomplete; Phase 11 subsequently completed through PR #56.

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

Historica


## Phase 11B2 Factors and Sector / Regime implementation

Phase 11B1 supplies exact Universe and Ranking detail. Phase 11B2 adds `/research/factors/[sha]` and `/research/sector-regime/[sha]`, completes the four-stage Research landing, and provides Factor and Sector / Regime publication history on `/research`.

The Factor read API consists of `GET /api/v1/research/factor-snapshots`, its exact `{sha}` detail route, and `{sha}/observations`. The Sector / Regime read API consists of `GET /api/v1/research/sector-regime-snapshots`, its exact `{sha}` detail route, and separately paginated `{sha}/assignments` and `{sha}/exposures`. History is bounded to 50 rows; child pages are bounded to 100 rows. Filter and cursor state stays in the URL, and each cursor is bound to its exact parent publication and filter set.

The three accepted v1 Factor IDs remain raw research inputs with exact non-negative integer values serialized as decimal strings: market capitalization in KRW, trading value in KRW, and volume in SHARES. The client does not treat those values as an investment score, direction, alpha, or expected return. Sector / Regime displays verified persisted composition and bounded source breadth. Its signed canonical fraction type is separate from the existing unsigned Ranking and composition fraction type. Opaque `source_sector_label` text is returned as stored; it is not trimmed, translated, fuzzy matched, or mapped to GICS/KSIC.

Factor and Sector / Regime APIs reuse the Phase 11A loopback-only gate, `get_read_session()`, PostgreSQL read-only transactions, and the shared current-rights evaluator. Both pinned lineage and current display rights must pass; exact detail routes have no latest fallback and fail closed. No migration, write path, provider request, broker credential, company-name lookup, publication-builder execution, or fake runtime finance data is introduced.

Phase 11B2 is accepted and merged through PR #52, with post-merge Foundation CI Run #172 PASS. `PHASE_11B_COMPLETE=YES`. Phase 11C is COMPLETE through PR #53, and Web v1 is COMPLETE through PR #54 with post-merge Foundation CI #181 PASS. `PHASE_11_COMPLETE=YES`.

## Phase 11C Backtest read-only implementation

Phase 11C adds published Backtest history and exact immutable detail at `/backtests` and `/backtests/[sha]`. The read APIs expose history, verified detail, ordered steps, simulated fills, and equity points. Exact detail and all child endpoints verify canonical result bytes, definition and Ranking lineage hashes, allowed metric hashes, every persisted step and fill, and current display rights across the complete pinned Ranking sequence. No Backtest computation or migration is introduced.

The UI exposes only Phase 6 stored metrics: step, selection, and fill counts; gross return; cost total; net return; and max drawdown. IN_SAMPLE and OUT_OF_SAMPLE use the persisted signal-date boundary and are described as a bounded synthetic split, not independent external validation. Next pinned Ranking date and fixed entry/exit basis points retain their research-only limitations. Native SVG charts have exact rational table alternatives. Read-side limits are 10,000 steps, 50,000 total fills, and 64 MiB per canonical artifact.

Phase 11C implementation is merged through PR #53 as `532a0b971a7a2fd58eea982178e4ec885e01b0d2` and is COMPLETE. Web v1 subsequently completed through PR #54 and post-merge Foundation CI #181 PASS. Historical CI evidence below is scoped to its recorded head; Phase 11D was subsequently accepted through PR #55 and exact-head post-merge Foundation CI #185.

Historical pre-docs evidence: `PRE_DOCS_ACCEPTANCE_HEAD=146be238c35577803640709c31230a00ce56f843`, `PRE_DOCS_ACCEPTANCE_RUN=175` (run ID `36708157157`), `PRE_DOCS_ACCEPTANCE=PASS`. Run #175 passed Backend and Frontend foundation with 779 backend tests passed, 0 skipped, and 3 warnings. Run #175 predates the Phase 11C merge and Web v1; it is not acceptance evidence for Phase 11D.

`BACKTEST_GRADE_READY=NO`, `PIT_DATASET_READY=NO`, `P2_PIT_DATASET_READY=NO`, `P2_BOUNDED_INGEST_READY=NO`, `MARKET_DATA_GATE=NO_GO`, `PAPER_READY=NO`, `LIVE_READY=NO`, `REAL_KIS_CONNECTIVITY_VERIFIED=NO`, and `PHASE_11_COMPLETE=YES` remain in force. Current work is `PHASE_12B3_BACKUP_RESTORE_ROLLBACK_FOUNDATION`.

## Phase 11D Portfolio read-only implementation

`/portfolio` and `/portfolio/[sha]` present verified immutable `BOUNDED_RESEARCH_PORTFOLIO` publications, capital/cash construction values, holdings, target value sector composition, and target transitions. Canonical PUBLISHED Phase 8 snapshots remain authority; persisted holdings/deltas are verified copies. Reads verify exact Ranking/Sector and previous Portfolio lineage, arithmetic, source captures including removed securities, and current pinned shared display rights. History is bounded, publication-ordered, and emits only safe continuation cursors; child APIs use exact-parent pagination. Decimal strings and reduced exact fractions preserve precision.

Historical Phase 11D implementation checkpoint: that package added no migration, builder/replay read, broker/provider call, order action, new chart/table/state dependency or Phase 11E work. The normal synthetic Demo has one genesis/successor chain with positive/negative/zero transitions and exact large integers, and invokes no API. Portfolio browser acceptance covers four viewports, navigation, filtering/paging, exact copy, no overflow/trading controls, and `/orders` 404. CI retains eight non-empty screenshots in `phase11d-portfolio-browser-acceptance`. Local backend tests passed with PostgreSQL integration SKIPPED because `TEST_DATABASE_URL` is unavailable; disposable PostgreSQL CI remains authoritative. That historical implementation readiness did not claim CI acceptance or merge; PR #55 and exact-head post-merge CI #185 subsequently completed Phase 11D. No trading/readiness gate opened.

## Phase 11E Orders / OMS implementation

Phase 11E is COMPLETE: [PR #56](https://github.com/tlsghwls44/Richman/pull/56) merged as `dd1109563c0aa84a94d69b9a5a3f0de441e6a9b0`; post-merge [Foundation CI #189](https://github.com/tlsghwls44/Richman/actions/runs/37029705069) PASS on that exact SHA. `PHASE_11E=COMPLETE`, `PHASE_11_COMPLETE=YES`. Phase 11E supplies eight bounded GET APIs, exact Batch/Order views, complete event replay and historical reconciliation, plus deterministic frontend-only Demo. Its historical implementation contract is in [Phase 11 Dashboard](../phase11/DASHBOARD.md#phase-11e-orders--oms-read-only-implementation).

## Phase 12A disabled Worker runtime foundation

Status: `PHASE_12A=COMPLETE`. PR #57 merged as `9519bb5e3a3c872f3f6d8b8a3bd2f2d2b1e95282`; post-merge Foundation CI #193 PASS. Independent installed-wheel Worker, private additive operations schema, atomic lease generations, progress checkpoints, append-only audit, read-only full bounded recovery and local JSON status/version are implemented. Recovery reuses accepted authority limits and cannot resubmit UNKNOWN or mutate Trading/OMS. See [12A contract and runbook](../phase12/DISABLED_WORKER_RUNTIME.md). `PHASE_12_COMPLETE=NO`.

## Phase 12B1 release and delivery foundation

`PHASE_12B1=COMPLETE`: [PR #59](https://github.com/tlsghwls44/Richman/pull/59) merged as `dcc694e63f9d4a9fffb09f2f5339de36321886b0`; exact-merge [Foundation CI #202](https://github.com/tlsghwls44/Richman/actions/runs/37181222762) PASS; `phase12b1-release-bundle` artifact ID `11295311586`. Exact-source bundles, trusted offline verifier/installer/receipt, unchanged migration delivery, static systemd policy and the installed Worker drill are accepted. Historical CI #197/#199 failures are superseded by #202. See the [release/install runbook](../phase12/RELEASE_DELIVERY.md). No production deployment is claimed; `PHASE_12B_COMPLETE=NO`, `PHASE_12_COMPLETE=NO`.

## Phase 12B2 observability and alert foundation

`PHASE_12B2=COMPLETE` was accepted through PR #60 and exact-merge CI #205. It adds one read-only observation, 17 deterministic Prometheus Gauges, atomic local textfile publication, 14 tri-state alert rules, a locked journal and bounded local adapters. Installed `richman-observe once` uses one snapshot for metrics and alerts. See the [observer runbook](../phase12/OBSERVABILITY_ALERTS.md).

## Phase 12B3 backup restore rollback foundation

`PHASE_12B3=NOT_COMPLETE`; authoritative CI acceptance is pending. All 39 tables, catalog and referenced raw bytes are backed up/restored by a process-owned synthetic harness. Restored scope reuse is forbidden; N and N+1 run disabled on one forward DB, with pre/post logical activation failures and executable selection rollback. See [RECOVERY_DRILL.md](../phase12/RECOVERY_DRILL.md). No migration, DB downgrade, production backup, UI/API change or Phase 12C work is included. `PHASE_12B_COMPLETE=NO`, `PHASE_12_COMPLETE=NO`.
