# CI/CD Architecture

기준일: 2026-09-12 · 상태: 설계만 반영, 현재 workflow 없음

## 현재 Repository 정책

지금은 문서·안전한 설정 예시만 존재한다. Backend/Frontend가 없는 상태에서 pytest/npm/build를 실행하는 CI를 만들지 않는다. 선택은 사용자 제안 A: Phase 1에서 실제 Skeleton과 lockfile, 테스트에 맞춰 workflow를 추가한다.

feature/* → PR → CI → Review → main을 목표로 한다. 이번 handoff는 PR까지만이며 merge/auto-merge/branch protection 설정 변경을 하지 않는다. Private repository의 실제 권한·요금제와 required checks 적용은 Phase 1에서 확인한다.

## 목표 파이프라인

```mermaid
flowchart TD
  D["Developer / ChatGPT Work"] --> F["Feature Branch"]
  F --> P["Pull Request"]
  P --> V["Vercel Preview"]
  P --> C["GitHub Actions"]
  C --> Q["Quality Gates"]
  Q --> R["Review"]
  V --> R
  R --> M["Merge to main"]
  M --> E["Exact main SHA Validation"]
  E --> A["Immutable Artifact"]
  A --> W["Frontend Production Gate"]
  A --> B["PAPER Deploy Gate"]
  A --> L["LIVE Manual Deploy Approval"]
  B --> X["Approved Compatible Migration"]
  X --> H["PAPER Health / Version / Recovery"]
  L --> Y["LIVE Start Disabled"]
  Y --> Z["DB / Broker / Data / Reconciliation"]
  Z --> N["Separate Explicit Trading Enable"]
```

Quality Gates는 Backend test/import/config/package, Frontend test/type/build, migration, security 검증을 포함한다. 도식의 PAPER enable도 검증된 복구 정책에 따른 별도 상태 전이이며 설치·재시작 자체의 부작용이 아니다.

## Phase 1 CI 범위

| 영역 | Gate |
|---|---|
| Backend | Python 3.12+ 호환 버전 설치·lock 검증, ruff lint/format, mypy 또는 pyright, pytest |
| API | import/startup, /health/live, readiness, config fail-closed, version/Git SHA |
| Package | build/install/import smoke |
| Frontend | npm ci, lint, TypeScript check, unit test, production build |
| Database | disposable PostgreSQL에 migration 적용, schema/revision 확인 |
| Security / Config | secret scan, dependency 검토, LIVE 기본 금지·client secret 노출 방지 |
| 이후 Phase | Risk/OMS/Execution/reconciliation integration과 회귀시험을 critical required checks로 승격 |

없는 테스트를 통과로 처리하거나 placeholder workflow를 실제 품질 게이트로 표시하지 않는다. 유일한 migration 경로는 기술 선택 승인 후 확정한다.

## Preview / Production 구분

Vercel Git integration은 Preview를 우선 구성한다. 자동 Git production 배포와 Actions 배포가 경쟁하지 않도록 production 배포 소유자를 하나로 정한다. 필수 CI 이전 자동 production 배포가 일어나지 않게 실제 통합 설정을 시험해야 한다. 단순 main push 연동만으로 이 조건이 만족됐다고 가정하지 않는다. [Vercel Git integration](https://vercel.com/docs/deployments/git/vercel-for-github).

Untrusted PR 코드에는 Broker/DB production Secret을 주지 않는다. Preview/Development/Production 변수를 분리하고 NEXT_PUBLIC_*에 Secret을 넣지 않는다.

## LIVE 수동 승인 제약

Private repo에서 GitHub Environment required reviewers가 현재 요금제로 지원되는지 확인한다. 기존 공식 자료의 Free/Pro/Team 환경 보호 기능에는 public/private 제한이 있으므로 “environment 이름을 LIVE로 지정”하거나 workflow_dispatch를 추가한 것만으로 독립 승인 gate를 주장하지 않는다. [GitHub deployment environments](https://docs.github.com/en/actions/reference/workflows-and-actions/deployments-and-environments).

지원되지 않으면 LIVE credential과 최종 enable 권한을 CI 밖의 수동 통제에 두거나 적절한 요금제/통제를 별도 승인한다. 사용자가 직접 승인하지 않은 LIVE 활성화는 금지다.

## 배포·Secret·Rollback

Artifact는 Git SHA/build ID/version/migration version으로 식별한다. main merge 후 exact SHA를 검증하고 approved image/package만 배포한다. Mutable latest만으로 버전을 추적하지 않는다.

지원이 확인된 OIDC 또는 제한된 배포 credential을 사용한다. SSH를 택하면 host key 고정, 전용 unprivileged 계정, 제한된 배포 명령, 최소 범위 권한을 설계한다. PR 코드 실행과 privileged token을 결합하지 않는다. [GitHub Actions security](https://docs.github.com/en/actions/security-for-github-actions/security-guides/security-hardening-for-github-actions).

PAPER도 미확정 주문과 잔고를 복구한 뒤 enable한다. LIVE는 승인된 maintenance window에 stop/drain, 이전 sender 종료 확인, disabled start, DB/Broker/data health, reconciliation, 별도 enable을 거친다. 배포 실패 시 N-1 호환 binary로 복귀하되 ledger/order 상태를 과거로 되돌리지 않는다. 파괴적 migration과 자동 DB downgrade는 금지한다.

이번 PR에서는 workflow, Environment 보호 규칙, Vercel 연결, Secret, VM, DB schema를 생성·변경하지 않는다.
