# Architecture Decision Records

기준일: 2026-09-12

정책 채택, 실제 구현, 외부 서비스 연결, 거래 활성화는 구분한다. 사용자가 Phase 1 stack과 구현을 승인했으며 외부 Supabase/Vercel 연결은 아직 미완료다.

| ID | Accepted decision | 현재 적용 상태 |
|---|---|---|
| [ADR-001](ADR-001-github-source-of-truth.md) | GitHub Source of Truth | Phase 0 PR merge, Phase 1 feature/PR |
| [ADR-002](ADR-002-python-fastapi.md) | Python/FastAPI/Pydantic | Backend foundation 구현 |
| [ADR-003](ADR-003-nextjs-frontend.md) | Next.js/React/TypeScript | 최소 상태 화면 구현 |
| [ADR-004](ADR-004-postgresql-foundation.md) | PostgreSQL/SQLAlchemy | CI 실제 PostgreSQL, Supabase 미연결 |
| [ADR-005](ADR-005-separate-trading-worker.md) | 별도 장기 Worker | 정책만, 구현은 후속 |
| [ADR-006](ADR-006-vercel-preview.md) | Vercel Preview only | 프로젝트 연결 USER_ACTION_REQUIRED |
| [ADR-007](ADR-007-paper-before-live.md) | PAPER before LIVE | LIVE/enable 거부, Broker 기능 없음 |
| [ADR-008](ADR-008-deterministic-trading-authority.md) | Deterministic authority boundary | 금지 경계 유지, trading pipeline은 후속 |
| [ADR-009](ADR-009-broker-adapter.md) | Broker Adapter pattern | 정책만, Broker 구현 없음 |
| [ADR-010](ADR-010-github-actions-ci.md) | GitHub Actions CI | 실제 Backend/Frontend 검증 |
| [ADR-011](ADR-011-alembic-migrations.md) | Alembic 단일 경로 | baseline revision·PostgreSQL 검증 |

아직 결정하지 않은 것은 Supabase 실제 프로젝트/요금제/region, Vercel 연결·CI gate 설정, VM provider, 데이터 계약·Factor/Risk 수치·LIVE readiness다. Phase 0의 기술 권고 중 위에 열거된 승인 범위만 현재 결정으로 채택한다.

추가 결정에는 context, authority, decision, alternatives, consequences, status/date와 supersedes를 기록한다. 정책을 소급 변경하지 않는다.

[Phase 1 Scope](../phase1/FOUNDATION_SCOPE.md) · [Phase 0 Review](../phase0/PHASE_0_REVIEW.md)
