# Architecture Decision Records

기준일: 2026-09-12

Accepted는 명시된 프로젝트 정책의 채택을 뜻한다. 코드 구현·외부 배포·유료 서비스 구매·LIVE 승인과 다르다. 구현 여부와 검증 증거는 별도로 기록한다. Phase 0 권고를 임의로 확정하지 않는다.

## Accepted policy ADRs

| ID | Decision | 근거 |
|---|---|---|
| [ADR-001](ADR-001-github-source-of-truth.md) | GitHub as Source of Truth | 현재 사용자 지시 |
| [ADR-005](ADR-005-separate-trading-worker.md) | Separate long-running Trading Worker | Master Prompt의 명시적 실행 경계 |
| [ADR-007](ADR-007-paper-before-live.md) | PAPER before LIVE | 사용자 안전 정책 |
| [ADR-008](ADR-008-deterministic-trading-authority.md) | Deterministic trading authority boundary | 사용자 안전 정책 |
| [ADR-009](ADR-009-broker-adapter.md) | Broker Adapter pattern | 사용자 Strategy/Broker 분리 요구 |
| [ADR-010](ADR-010-github-actions-ci.md) | GitHub Actions CI 방향 | 사용자 지정 CI 방향, 구현은 Phase 1 |

제안된 번호를 유지하므로 번호가 연속하지 않는다. 이 문서 이관은 새로운 채택 권한을 주장하지 않는다.

## Pending choices — 아직 Accepted ADR 없음

| 후보 | 상태 / 이유 |
|---|---|
| ADR-002 Python/FastAPI | Phase 0 권고, Phase 1 기술·버전 승인 대기 |
| ADR-003 Next.js | Phase 0 권고, 호환 버전·scaffold 승인 대기 |
| ADR-004 Supabase PostgreSQL | DB provider·region·계정·비용 승인 대기 |
| ADR-006 Vercel frontend | Preview 연결·요금제·production gate 승인 대기 |
| Migration path | Alembic 권고, 하나의 공식 경로 선택 필요 |
| VM provider / budget | OCI 또는 대안, 생성·결제 승인 없음 |
| Risk/Factor weights | Backtest 가설, 채택된 투자 정책 아님 |

결정 추가 시 context, decision, alternatives, consequences, status/date, authority/evidence, supersedes 관계를 기록한다. 기존 Accepted 결정을 소급 수정하지 않고 대체 ADR로 추적한다.

[Tech Stack comparison](../phase0/TECH_STACK_DECISION.md) · [Phase 1 Scope](../phase1/FOUNDATION_SCOPE.md)
