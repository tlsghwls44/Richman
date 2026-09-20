# Phase 1 External Setup

확인일: 2026-09-20

## Supabase

SUPABASE_NONPROD = PASS  
SUPABASE_RLS = PASS

- Project: `richman-dev`
- Region / status: `ap-northeast-2` / `ACTIVE_HEALTHY`
- PostgreSQL: 17.6
- Connectivity: 원격 `postgres` database의 `SELECT` 검증 통과
- Alembic current: `0003_market_data_metadata (head)`
- Public base tables: `alembic_version` 1개
- Public `alembic_version`: RLS enabled / FORCE RLS false / policies 0
- Private application schema: `market_data` / metadata tables 7개
- Market Data RLS: 7/7 enabled / FORCE RLS 0/7 / policies 0
- `market_data` schema USAGE: anon false / authenticated false / service_role false
- Application·source·market·financial rows: 0
- Production 변경: 없음 (richman-dev non-production만 적용)

Migration source는 [PR #23](https://github.com/tlsghwls44/Richman/pull/23)의 Alembic revision `0003_market_data_metadata`로 관리한다. 사용자가 credential을 공개하지 않고 승인된 non-production DSN으로 `alembic upgrade head`를 실행했으며, Work 세션이 원격 catalog를 독립 재검증했다. Supabase Dashboard/SQL Editor 수동 DDL은 사용하지 않았다.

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

외부 설정과 RLS hardening gate가 통과했다. P2-02 metadata persistence의 richman-dev non-production migration acceptance가 완료되었고, Phase 2는 bounded 상태로 진행된다. P2_FOUNDATION_READY는 아직 달성되지 않았으며 P2-03는 별도 read-only audit과 승인 후에만 시작한다.
