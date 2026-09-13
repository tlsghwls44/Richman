# Phase 1 External Setup

확인일: 2026-09-13

## Supabase

SUPABASE_NONPROD = PASS  
SUPABASE_RLS = PASS

- Project: `richman-dev`
- Region / status: `ap-northeast-2` / `ACTIVE_HEALTHY`
- PostgreSQL: 17.6
- Connectivity: 원격 `postgres` database의 `SELECT` 검증 통과
- Alembic current: `0002_alembic_version_rls (head)`
- Public base tables: `alembic_version` 1개
- RLS / policies: enabled / 0
- Application·Trading table: 없음
- Production 변경: 없음

Migration source는 [PR #3](https://github.com/tlsghwls44/Richman/pull/3)의 Alembic revision으로 관리한다. 사용자가 credential을 공개하지 않고 승인된 non-production DSN으로 `alembic upgrade head`를 실행했으며, Work 세션이 원격 catalog를 독립 재검증했다. Supabase 별도 migration path는 사용하지 않았다.

Security Advisor의 유일한 결과는 `rls_enabled_no_policy` INFO다. 이 테이블은 Data API의 anon/authenticated 접근을 허용하지 않는 migration metadata이므로 policy 0은 의도된 default-deny 상태다. 이 INFO를 없애기 위한 policy를 만들지 않는다. Critical/Warning security finding은 0건이다.

## Vercel Preview

VERCEL_PREVIEW = PASS

- Repository / project: `tlsghwls44/Richman` / `richman`
- Root / framework: `apps/web` / Next.js
- Preview environment: `APP_ENV=DEVELOPMENT`, `TRADING_MODE=PAPER`
- Trading flags: `TRADING_ENABLED=false`, `LIVE_TRADING_ENABLED=false`
- Preview deployment: READY
- Production: `live=false`; Production deployment 없음
- Broker/Database credentials: 주입하지 않음

`VERCEL_ENV=production` build guard를 유지한다. Preview의 Backend API 연결은 아직 구성하지 않았으며 이는 Phase 1 Foundation acceptance의 blocker가 아니다.

## 판정

외부 설정과 RLS hardening gate가 통과했다. PR #3이 병합되면 Phase 1 PASS가 main의 공식 기준선이 된다. Phase 2와 거래 기능은 별도 승인 없이는 시작하지 않는다.
