# Phase 1 Acceptance

검증일: 2026-09-12  
PHASE_1_STATUS = CONDITIONAL_PASS

Core Foundation은 통과했다. Vercel Preview와 Supabase non-production 연결은 사용자 조치가 남아 있어 전체 PASS로 표시하지 않는다. Phase 2 구현을 시작하지 않는다.

## Baseline / Evidence

- Phase 0 PR #1은 사용자 승인에 따라 merge commit 0764f33626e4db8dd11bf7c6d5ed87d24d2bdde5로 병합했다. 기존 commit history는 유지했다.
- Phase 1 branch: feature/phase1-foundation. Phase 1 PR merge는 별도 review 대상이다.
- 실행 코드 검증 commit: 915fcc1a850b44473d5ea613875028bff55bdaee
- 실제 CI: [Foundation CI 34675532383](https://github.com/tlsghwls44/Richman/actions/runs/34675532383)
- 이 기록을 추가하는 문서 commit의 최종 결과는 [branch의 최신 CI](https://github.com/tlsghwls44/Richman/actions/workflows/ci.yml?query=branch%3Afeature%2Fphase1-foundation)와 PR Checks에서 확인한다.
- 로컬 실행기가 없는 Work 세션이므로 clean install/build/runtime 검증은 GitHub-hosted Ubuntu 24.04, Python 3.12, Node 24, PostgreSQL 17에서 수행했다. Windows/macOS에서 직접 실행한 증거로 표시하지 않는다.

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
| VERCEL_PREVIEW | USER_ACTION_REQUIRED | 연결된 Richman 프로젝트·Preview URL 없음 |
| SUPABASE_NONPROD | USER_ACTION_REQUIRED | 지정된 비운영 프로젝트 접속 미구성 |

추가 Frontend unit tests: 15 passed. API에 health/live, health/ready, version 외 금융 endpoint는 없다. 주문/Worker/Factor/Ranking/Risk/OMS/Reconciliation은 구현하지 않았다.

## Dependency / Security Review

초기 Frontend audit에서 발견한 Vitest 개발 의존성의 중간 등급 취약점은 공식 수정 버전 4.1.11과 새 npm lock으로 해결했다. patch 후 Frontend tests/build/server/audit를 다시 검증했고 npm audit는 0 vulnerabilities를 보고했다. Python pip-audit도 known vulnerability 없음으로 완료됐다. 결과는 조회 시점 advisory database 기준이다.

근거: [Vitest 공식 보안 공지](https://github.com/vitest-dev/vitest/security/advisories/GHSA-82fw-gwwq-j7x9).

Repository guard는 추적된 env/credential 파일, 빈 template와 일반 token 패턴을 검사한다. 수동 diff review와 함께 적용했으며 모든 형태의 Secret을 탐지하는 전문 scanner 또는 보안 감사 완료를 주장하지 않는다. 실제 Broker/DB/cloud credential을 조회하거나 저장하지 않았다. CI PostgreSQL 비밀번호는 runner 내부에서만 사용하는 공개 disposable fixture다.

Config는 frozen typed model이며 LIVE mode, 두 trading enable flag의 true/모호한 값, 잘못된 SHA·PostgreSQL DSN을 거부한다. PAPER/PRODUCTION metadata에는 실제 SHA가 필요하다. Deployment는 주문 기능이 없어 주문을 유발할 수 없다.

## Known Limitations / Technical Debt

- Vercel team 접근은 확인했지만 프로젝트가 없고, Supabase의 기존 비활성 프로젝트는 용도 미지정이라 변경하지 않았다.
- Backend pytest에서 httpx TestClient 및 AnyIO BlockingPortal 관련 upstream deprecation 경고 2건을 관측했다. 시험은 통과했고 경고를 숨기지 않았다.
- Python 3.13/3.14와 Windows/macOS 실행은 이번 CI의 검증 범위 밖이다.
- Readiness는 DB 연결 확인이며 migration revision, Broker 또는 trading readiness는 아니다.
- JSON logging은 명시적인 safe event만 내보내고 자유형 메시지·예외 원문은 redaction한다. 향후 필요한 진단 context는 Secret 검토와 함께 확장한다.
- DB에는 Alembic version table만 있다. 실제 데이터·Trading schema가 준비됐다는 뜻이 아니다.
- Branch protection/required review의 강제 적용, Preview의 CI gate와 실제 외부 인프라는 구성 완료로 표시하지 않는다.
- BACKTEST/PAPER 값은 설정 계약이다. 어떤 Mode에서도 Broker/자동매매 기능이 존재하지 않는다.

## User Action Required

USER_ACTION_REQUIRED: Supabase non-production project connection  
USER_ACTION_REQUIRED: Vercel Richman project / GitHub Preview connection

자세한 연결 범위와 안전한 설정은 [EXTERNAL_SETUP.md](EXTERNAL_SETUP.md)를 따른다. 자격증명을 대화에 보내거나 Repository에 넣지 않는다. Phase 1 PR review/merge 여부도 별도 사용자 결정이다.

## Recommended Next Gate

**DATA SOURCE DEEP AUDIT / MARKET DATA GATE**

다음을 확정한 뒤 Phase 2 Market Data Foundation을 별도 승인한다.

- KOSPI/KOSDAQ historical universe와 delisted symbols, survivorship-bias control.
- OHLCV source, corporate actions, trading calendar, sector/industry mapping.
- 재무 공시 point-in-time availability와 revision/restatement 처리.
- Historical valuation availability.
- 데이터 license·재배포·retention/storage 정책.

Phase 1의 조건부 수용은 위 데이터 Gate의 통과, Factor 구현 또는 거래 승인으로 확대하지 않는다.

[실행 방법](../../README.md) · [Scope](FOUNDATION_SCOPE.md) · [ADR](../decisions/README.md)
