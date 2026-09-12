# Recommended Phase 1 Scope

상태: APPROVED FOR PHASE 1 / 구현·검증 결과는 ACCEPTANCE.md 참조  
전제: Phase 0 CONDITIONAL_PASS의 조건을 유지한다. 2026-09-12 사용자 지시로 아래 Foundation 구현과 지정 stack이 승인됐다.

## 목표

안전한 기본 설정으로 기동·검증·버전 추적이 되는 최소 Foundation을 만든다. 아직 시장 데이터 수집·전략·매매 엔진을 구현하지 않는다. GitHub Repository의 문서 기준선을 review하고, 승인된 기술 선택만 실행한다. 현재 허용 기술은 Python/FastAPI/Pydantic/SQLAlchemy/Alembic/PostgreSQL, Next.js/React/TypeScript, GitHub Actions와 Vercel Preview다.

## 정확한 구현 범위와 수용 기준

| Work item | 다음 Work에서 구현할 것 | Acceptance evidence |
|---|---|---|
| Repository foundation | 실제 필요한 apps/web, services/api, 공유 config 위치, tests, migrations, workflows만 추가 | 불필요한 placeholder 없음, 설치·실행 문서 |
| Python skeleton | Python 3.12+ 호환 버전·의존성 lock·package metadata | clean install, build, import |
| FastAPI skeleton | 최소 app factory/startup, typed config | API startup/import 시험 |
| Next.js skeleton | TypeScript 최소 화면과 테스트 | npm ci, lint, type, unit, production build |
| Configuration | 배포환경/Trading Mode 분리, 엄격한 env parsing | default PAPER 및 disabled, LIVE/enable 요청을 거부하는 시험 |
| Structured logging | JSON log, service/env/version/correlation | secret redaction·형식 시험 |
| Test framework | pytest, frontend unit, 통합시험 fixtures | 실제 실행되는 CI |
| DB connectivity | 비운영 PostgreSQL health·명시적 DSN·timeout | disposable DB 연결/장애 readiness 시험 |
| Migration foundation | 승인 시 Alembic 단일 경로·최소 bootstrap revision | clean DB upgrade, revision 확인, 무파괴 |
| GitHub Actions | Backend/Frontend/type/build/migration/security-config gate | exact commit의 green checks |
| Vercel Preview | 승인된 계정·프로젝트에 Preview만 연결 | PR Preview URL·빌드 확인, Secret 분리 |
| Health | /health/live, /health/ready 계약 | dependency down 시 ready 실패, live 별도 |
| Version / Git SHA | API /version과 최소 UI의 안전 metadata | artifact SHA와 응답 일치 |

Concrete path와 도구 버전은 기술 승인 후 결정한다. Trading Worker의 동작 코드·scheduler·Broker client는 이 Phase에 넣지 않는다. 별도 Worker라는 아키텍처 경계만 보존한다.

Phase 1의 config validation은 LIVE나 주문 enable 요청을 허용하지 않는다. 단순 .env toggle만으로 거래 가능성이 생기면 수용 실패다. BACKTEST/PAPER/LIVE라는 도메인 값의 정의와 실제 실행 권한은 구분한다.

DB readiness가 성공해도 Trading readiness 또는 Enabled를 의미하지 않는다. /version은 계정·Secret·connection string을 노출하지 않는다. 로컬 Git SHA unknown을 허용하더라도 release artifact에는 exact SHA가 필요하다.

## 기술·외부 작업 승인 경계

Python/FastAPI/Pydantic/SQLAlchemy/Alembic/PostgreSQL, Next.js/React/TypeScript, GitHub Actions, Vercel Preview는 사용자 승인됐다. Supabase는 non-production 후보이며 실제 프로젝트 선택·연결은 미완료다. 확정 ADR과 외부 연결 상태를 구분한다.

로컬/disposable PostgreSQL로 기반 시험은 가능하다. 실제 Supabase 연결, 프로젝트 생성, Vercel Git 연결/Preview, 유료 리소스·Secret 등록은 사용자가 지정·승인한 비운영 계정과 범위에서만 수행한다. 승인/계정이 없으면 해당 외부 항목을 Pending으로 보고하고 완료했다고 표시하지 않는다. Production schema나 Vercel Production을 임의 변경하지 않는다.

## 제외 범위

- Factor implementation, Stock ranking, Full Backtest, 데이터 대량 수집.
- KIS 실주문·PAPER 주문·Broker auth 통합, automated trading.
- Portfolio optimization, advanced dashboard, AI agent/LLM ordering.
- Trading Worker session/recovery 구현, LIVE deployment/enable.
- Production DB migration, VM 생성, 유료 계약, Valley scraping.
- Kubernetes, 복잡한 Event Bus, 불필요한 서비스 분리.

## Git / CI / Handoff

별도 feature branch → 의미 단위 commit → PR → 실제 CI → review를 따른다. 이번 bootstrap PR을 merge하는 것만으로 Phase 1 실행 승인을 추론하지 않는다. CI check와 branch protection의 실제 적용 여부를 구분하고 Private repo 지원 기능을 확인한다.

Phase 1 보고에는 파일/commit/PR, 실행 명령과 결과, health/version 증거, migration 검증, Preview URL 또는 미완료 사유, 위험·부채, 다음 Phase 제안을 포함한다. 보안·config·startup·type/build/migration 실패가 있으면 완료 판정하지 않는다. 사용자의 최신 Acceptance 정책에 따라 외부 Preview/Supabase만 미연결이고 Core Foundation Gate가 모두 통과하면 USER_ACTION_REQUIRED와 CONDITIONAL_PASS를 보고한다.

## Approval Record / Remaining Actions

1. 초기화 PR #1: 사용자 승인에 따라 merge commit 0764f33626e4db8dd11bf7c6d5ed87d24d2bdde5로 기준선을 확정했다. 기존 이력은 유지했다.
2. 제한된 Phase 1 구현 및 지정 stack: 승인됨. Phase 1 PR merge는 별도 review 대상이다.
3. 남은 사용자 조치: 비운영 Supabase project 지정·연결, Vercel Richman Git/Preview 연결. 자세한 상태는 [EXTERNAL_SETUP.md](EXTERNAL_SETUP.md)를 따른다.

LIVE 활성화, 유료 데이터, VM provider는 지금 결정할 필요가 없으며 관련 후속 Phase에서 별도 승인한다.

[Phase 0 Review](../phase0/PHASE_0_REVIEW.md) · [CI/CD Design](../phase0/CI_CD_ARCHITECTURE.md) · [ADR Index](../decisions/README.md)

구현의 실제 Gate 결과: [ACCEPTANCE.md](ACCEPTANCE.md). 다음은 DATA SOURCE DEEP AUDIT / MARKET DATA GATE이며 Phase 2 구현을 자동 시작하지 않는다.
