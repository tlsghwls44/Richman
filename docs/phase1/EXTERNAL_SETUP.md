# Phase 1 External Setup

확인일: 2026-09-12

## Supabase

SUPABASE_NONPROD = USER_ACTION_REQUIRED

연결된 계정에서 비활성 프로젝트 하나를 확인했지만 Richman 전용 non-production으로 지정된 프로젝트는 없었다. 기존 프로젝트 복구·생성·DDL·Secret 조회를 수행하지 않았다. 실제 DB 검증은 GitHub CI의 disposable PostgreSQL 17로 수행한다.

USER_ACTION_REQUIRED: Supabase non-production project connection

사용자가 비운영 프로젝트를 지정하고 필요한 접속을 비밀 환경 설정에 구성하면 연결을 검증할 수 있다. 자격증명을 대화·Git·Frontend에 넣지 않는다. Provider의 direct/session pooler와 TLS 요구를 확인하며 alembic.ini에 DSN을 저장하지 않는다. Production schema는 대상이 아니다.

## Vercel Preview

VERCEL_PREVIEW = USER_ACTION_REQUIRED

Vercel team 접근은 확인했으나 연결된 프로젝트는 없었다. Richman Git integration/Preview URL은 아직 없고 Production을 생성·배포하지 않았다. 기능적인 로컬 production build와 서버 smoke는 GitHub CI에서 수행한다.

USER_ACTION_REQUIRED: Vercel Richman project / GitHub Preview connection

연결 시 필요한 설정:

| 항목 | 값 / 조건 |
|---|---|
| Repository | tlsghwls44/Richman |
| Root Directory | apps/web |
| Framework | Next.js |
| Node | 24 |
| Install / Build | npm ci / npm run build |
| 환경 | Preview 전용, APP_ENV=DEVELOPMENT |
| 거래 설정 | TRADING_MODE=PAPER, 두 enable=false |
| Git SHA | VERCEL_GIT_COMMIT_SHA 시스템 값 사용; 가짜 GIT_SHA 금지 |
| API | 승인된 비운영 HTTPS API가 있을 때만 API_BASE_URL |
| Secret | Broker/Database credential 주입 금지 |

Native Git Preview가 GitHub CI와 병렬로 시작할 수 있다. 이것을 CI → Preview gate 완료로 표시하지 않는다. 연결 시 CI 성공한 exact commit만 Preview에 배포되는 실제 정책을 확인해야 한다. 현재 자동 Preview workflow나 Vercel token은 없다.

Phase 1의 Next config는 VERCEL_ENV=production build를 거부한다. 프로젝트 import 과정의 기본 production deployment를 허용했다는 뜻이 아니다. 사용자가 Preview 전용 연결 절차를 확인한 뒤 진행한다.

## 판정

외부 두 항목의 미완료만으로 Core Foundation이 NO_GO가 되지는 않는다. 실제 Backend/Frontend/DB/migration/CI가 모두 통과하면 CONDITIONAL_PASS를 적용한다. 외부 연결 성공이나 Preview URL을 추정해서 기록하지 않는다.
