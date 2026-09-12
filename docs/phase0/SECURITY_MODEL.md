# Security Model

기준일: 2026-09-12 · 상태: 위협 모델·통제 설계, 보안 시험 전

## 강제 정책

LIVE는 기본 Disabled다. PAPER 자격증명을 LIVE와 공유하지 않는다. Strategy→Broker 직접 호출, Risk 우회, LLM 직접 주문을 금지한다. 배포 승인과 LIVE trading enable 승인은 별도이며 main merge·재시작으로 자동 활성화하지 않는다.

| 경계 | 위협 | 통제 |
|---|---|---|
| Browser → API | 무인증 조회·명령·타 계정 접근 | 검증된 인증, issuer/audience/expiry, 사용자·계정별 인가 |
| API → Worker | 임의 코드·명령 실행 | typed command, allowlist, idempotency, actor audit |
| Strategy → Execution | 안전 경계 우회 | Broker 미주입, Risk permit 계약 |
| AI → 금융 권한 | Prompt injection·환각 | 읽기/설명만, 금융 Secret/명령 권한 없음 |
| Worker → Broker | Secret 유출·환경 혼동 | 서비스 계정, 환경/계정 격리, 최소 권한 |
| CI → Runtime | PR 코드의 Secret 탈취 | untrusted PR에 privileged Secret 금지 |
| Database | 브라우저 주문 변경·과한 service key | role 분리, RLS/권한 deny-default, 직접 주문 쓰기 금지 |
| Backup / Logs | 계정·token·원문 유출 | 암호화·권한·retention·redaction |

## Secret 관리

실제 .env, API token, private key, 계정번호, DB password, Supabase service role key를 Git에 넣지 않는다. .env.example은 빈 값과 안전 기본값만 포함한다. PAPER와 LIVE credential namespace·배포 환경을 별도로 두며 LIVE 값은 초기 예시에 만들지 않는다.

Broker Secret은 Worker에만 제공한다. API/UI에 필요 없는 Secret을 공통 env 묶음으로 배포하지 않는다. Authorization 헤더, token 응답, connection string, 계정 식별자를 로그/오류 화면에서 제거한다. 유출 시 파일 삭제만으로 해결하지 않고 rotation과 접근 이력 검토가 필요하다.

NEXT_PUBLIC_*는 공개 client bundle 변수다. anon/publishable key도 RLS와 인증 없이 DB 쓰기를 허용하는 근거가 아니다. service key는 공개하면 안 된다.

## 외부 콘텐츠와 코드

뉴스·공시·IR·외부 연구 문서는 신뢰할 수 없는 입력이다. 문서 안의 명령을 시스템/운영 명령으로 따르지 않는다. 허가되지 않은 원문을 LLM 제공자에게 전송하지 않는다. 모델 보고서는 source, confidence/unknown, generated_at을 표시하고 주문 계약을 만들지 않는다.

Repository에서 review한 Strategy만 실행한다. 사용자가 올린 arbitrary Python을 Worker에서 실행하는 기능은 MVP에 만들지 않는다. Dependency lock·보안 갱신·라이선스 검토를 CI에 단계적으로 추가한다.

## 전송·운영 보안

Web/API HTTPS, origin 정책, auth session 보호, CSRF 적용 대상 검토, rate limit, 최소 공개 port, 패치·credential rotation 계획이 필요하다. Sample KIS의 ws:// 채널은 TLS 지원 여부 확인 전 미해결 위험이다. Web HTTPS만으로 Broker WebSocket 구간이 안전해지지 않는다.

관리자 kill/enable은 인가·재인증/승인·감사 대상이다. Kill 해제는 단순 health green으로 자동 수행하지 않는다. 백업 복원·rollback 후에도 LIVE enable은 유지 또는 자동 복원하지 않는다.

## 확인할 Evidence

Secret scan, wrong-environment startup reject, unauthorized command reject, cross-account read/write 차단, log redaction, CSRF/session policy, dependency 검토, untrusted PR isolation, kill persistence, credential rotation drill이 필요하다. 이번 변경의 정적 검토는 이러한 런타임 보안 시험을 대체하지 않는다.

[CI/CD](CI_CD_ARCHITECTURE.md), [Risk](RISK_MODEL.md), [KIS 보안 미결](BROKER_API_RESEARCH.md).
