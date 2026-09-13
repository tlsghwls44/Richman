# Phase 1 Acceptance

검증일: 2026-09-13  
PHASE_1_STATUS = PASS

Core Foundation, Vercel Preview, Supabase non-production 연결과 Alembic version table RLS hardening이 통과했다. PR #3이 병합되면 이 상태가 main의 공식 기준선이 된다. Phase 2 구현을 시작하지 않는다.

## Baseline / Evidence

- Phase 0 PR #1은 사용자 승인에 따라 merge commit 0764f33626e4db8dd11bf7c6d5ed87d24d2bdde5로 병합했다. 기존 commit history는 유지했다.
- Phase 1 PR #2는 merge commit 440f708206b4bce16fca06dee1120d192320db87로 main에 병합했다.
- RLS hardening은 [PR #3](https://github.com/tlsghwls44/Richman/pull/3)의 Alembic revision `0002_alembic_version_rls`로 관리한다.
- Core 실행 코드 검증 commit: 915fcc1a850b44473d5ea613875028bff55bdaee
- Core CI: [Foundation CI 34675532383](https://github.com/tlsghwls44/Richman/actions/runs/34675532383)
- RLS migration/test CI: [Foundation CI 34702054237](https://github.com/tlsghwls44/Richman/actions/runs/34702054237)
- 사용자가 credential을 공개하지 않고 `richman-dev`에 `alembic upgrade head`를 실행했으며 `alembic current`는 `0002_alembic_version_rls (head)`를 반환했다. Work 세션은 원격 catalog와 Advisor를 독립 재검증했다.
- Clean install/build/runtime와 migration 회귀검증은 GitHub-hosted Ubuntu 24.04, Python 3.12, Node 24, disposable PostgreSQL 17에서 수행했다.

## Acceptance Gates

| Gate | Result | Evidence |
|---|---|---|
| BACKEND_BUILD | PASS | wheel + sdist build, built wheel 설치 |
| BACKEND_IMPORT | PASS | import test, 별도 경로에서 설치 패키지 서버 기동 |
| BACKEND_TESTS | PASS | 33 passed, DB integration 실제 실행 |
| BACKEND_LINT | PASS | ruff check, formatting check |
| BACKEND_TYPECHECK | PASS | mypy strict, 7 source files |
| FRONTEND_INSTALL | PASS | npm ci |
| FRONTEND_LINT | PASS | ESLint, warnings 0 gate |
| FRONTEND_TYPECHECK | PASS | Next typegen + tsc |
| FRONTEND_BUILD | PASS | Next production build + production server smoke |
| DATABASE_FOUNDATION | PASS | 실제 PostgreSQL connection/session/SELECT 1 |
| MIGRATION_FOUNDATION | PASS | Alembic upgrade·재적용·revision 확인·check |
| HEALTH_LIVE | PASS | 실제 HTTP 200 / alive |
| HEALTH_READY | PASS | 실제 DB 연결 200; 미설정/오류 503 시험 |
| VERSION_ENDPOINT | PASS | 이름·버전·exact Git SHA·환경·disabled 값 |
| LIVE_DEFAULT_DISABLED | PASS | LIVE/enable 요청 거부, 주문 endpoint 없음 |
| SECRET_CHECK | PASS | tracked 파일·빈 예시·token pattern, client canary 격리 |
| GITHUB_CI | PASS | Backend/Frontend jobs 모두 success |
| VERCEL_PREVIEW | PASS | `tlsghwls44/Richman`, root `apps/web`, Next.js Preview READY; Production live=false |
| SUPABASE_NONPROD | PASS | `richman-dev`, ACTIVE_HEALTHY, PostgreSQL 17.6, 원격 connectivity 확인 |
| SUPABASE_RLS | PASS | revision `0002_alembic_version_rls`, RLS=true, policy=0 |
| SECURITY_ADVISOR | PASS | Critical/Warning 0; 의도된 `rls_enabled_no_policy` INFO 1건 |

추가 Frontend unit tests: 15 passed. API에 health/live, health/ready, version 외 금융 endpoint는 없다. 주문/Worker/Factor/Ranking/Risk/OMS/Reconciliation은 구현하지 않았다.

## Dependency / Security Review

초기 Frontend audit에서 발견한 Vitest 개발 의존성의 중간 등급 취약점은 공식 수정 버전 4.1.11과 새 npm lock으로 해결했다. patch 후 Frontend tests/build/server/audit를 다시 검증했고 npm audit는 0 vulnerabilities를 보고했다. Python pip-audit도 known vulnerability 없음으로 완료됐다. 결과는 조회 시점 advisory database 기준이다.

근거: [Vitest 공식 보안 공지](https://github.com/vitest-dev/vitest/security/advisories/GHSA-82fw-gwwq-j7x9).

Repository guard는 추적된 env/credential 파일, 빈 template와 일반 token 패턴을 검사한다. 수동 diff review와 함께 적용했으며 모든 형태의 Secret을 탐지하는 전문 scanner 또는 보안 감사 완료를 주장하지 않는다. 실제 Broker/DB/cloud credential을 조회하거나 저장하지 않았다. CI PostgreSQL 비밀번호는 runner 내부에서만 사용하는 공개 disposable fixture다.

Config는 frozen typed model이며 LIVE mode, 두 trading enable flag의 true/모호한 값, 잘못된 SHA·PostgreSQL DSN을 거부한다. PAPER/PRODUCTION metadata에는 실제 SHA가 필요하다. Deployment는 주문 기능이 없어 주문을 유발할 수 없다.

## Known Limitations / Technical Debt

- Vercel Preview는 인증 보호 상태이며 Backend API는 아직 연결하지 않았다.
- `public.alembic_version`의 `rls_enabled_no_policy` INFO는 API 역할에 접근을 허용하지 않는 의도된 default-deny 설계다. 이를 제거하기 위한 anon/authenticated policy를 만들지 않는다.
- Backend pytest에서 httpx TestClient 및 AnyIO BlockingPortal 관련 upstream deprecation 경고 2건을 관측했다. 시험은 통과했고 경고를 숨기지 않았다.
- Python 3.13/3.14와 Windows/macOS 실행은 이번 CI의 검증 범위 밖이다.
- Readiness는 DB 연결 확인이며 migration revision, Broker 또는 trading readiness는 아니다.
- JSON logging은 명시적인 safe event만 내보내고 자유형 메시지·예외 원문은 redaction한다. 향후 필요한 진단 context는 Secret 검토와 함께 확장한다.
- DB에는 Alembic version table만 있다. 실제 데이터·Trading schema가 준비됐다는 뜻이 아니다.
- Branch protection/required review의 강제 적용, Preview의 CI gate와 실제 외부 인프라는 구성 완료로 표시하지 않는다.
- BACKTEST/PAPER 값은 설정 계약이다. 어떤 Mode에서도 Broker/자동매매 기능이 존재하지 않는다.

## User Action Required

외부 설정 관련 사용자 조치는 없다. 자격증명을 대화나 Repository에 저장하지 않았다.

PR #3의 review/merge는 별도 승인 대상이며, 병합 전까지 main의 공식 migration head는 기존 기준선을 유지한다. 자세한 연결 증거와 안전 경계는 [EXTERNAL_SETUP.md](EXTERNAL_SETUP.md)를 따른다.

## Recommended Next Gate

**DATA SOURCE DEEP AUDIT / MARKET DATA GATE**

다음을 확정한 뒤 Phase 2 Market Data Foundation을 별도 승인한다.

- KOSPI/KOSDAQ historical universe와 delisted symbols, survivorship-bias control.
- OHLCV source, corporate actions, trading calendar, sector/industry mapping.
- 재무 공시 point-in-time availability와 revision/restatement 처리.
- Historical valuation availability.
- 데이터 license·재배포·retention/storage 정책.

Phase 1 PASS는 위 데이터 Gate의 통과, Factor 구현 또는 거래 승인으로 확대하지 않는다.

[실행 방법](../../README.md) · [Scope](FOUNDATION_SCOPE.md) · [ADR](../decisions/README.md)
