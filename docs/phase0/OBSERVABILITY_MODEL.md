# Observability Model

기준일: 2026-09-12 · 상태: 운영 검증 설계, 모니터링 설치 전

## Health의 의미

| 상태 | 검증 | 의미하지 않는 것 |
|---|---|---|
| Liveness | 프로세스 응답 | DB/Broker 정상 아님 |
| Service readiness | 필수 dependency/config | 매매 가능 아님 |
| Data readiness | freshness·completeness·calendar | Broker 정합성 아님 |
| Trading readiness | Risk·Broker·reconciliation·single writer | 주문 활성화 아님 |
| Enabled | 별도 승인된 운영 상태 | 손실 없음 보장 아님 |

Health endpoint가 Secret, 원문 계좌번호 또는 내부 connection string을 노출하지 않도록 한다. Version/Git SHA는 안전한 배포 metadata로 제공한다.

## Event / Metrics

Structured log는 timestamp, level, service, environment, correlation_id, event_type, application_version/git_sha와 필요한 decision/order ID를 포함한다. Factor input → Target → Risk → Order → Fill → Position → 배포 버전을 연결한다.

Worker/scheduler heartbeat, broker latency/error/rate budget, data age/gap, UNKNOWN age/count, reconciliation mismatch, DB latency, reservation, job lag, backup age, deployment version을 측정한다. order_id/symbol 무제한 조합을 metrics label로 사용하지 않고 상세 로그·trace로 분리한다.

## 장애 Matrix

| 시나리오 | 기본 동작 | 복구 증거 |
|---|---|---|
| Broker submit timeout | UNKNOWN, 자동 재주문 금지 | 전체 주문/체결 조회·매칭 |
| API reject / rate limit | 분류·Risk/audit, 제한된 조회 retry | 원인·quota·중복 없음 |
| WebSocket disconnect | stale 표시·신규 주문 제한 | 재구독+REST gap reconciliation |
| Market data stale/abnormal | quarantine/NO_TARGET | 새 검증 snapshot |
| DB unavailable | 새 주문 금지 | 복구 후 ledger/미확정 주문 점검 |
| Worker crash / VM restart | disabled/recovering 시작 | 이전 sender 종료·상태 복구 |
| API/Web restart | Worker와 독립 | health/auth/version 재확인 |
| Duplicate attempt | unique constraint 차단 | 동일 intent 한 번만 처리 |
| Partial fill / unknown | 누적 체결·reservation 유지 | 누락·중복 없는 원장 |
| Position mismatch / unexpected | 신규 주문 halt | Broker·내부 차이 설명·수정 event |
| Insufficient cash | Risk reject | 실제 buyable cash와 예약 일치 |
| Trading halt | 신규 체결 가정 금지 | 거래 재개 공식 상태 |
| Deployment during session | 정해진 maintenance/drain 정책 | in-flight/old sender 검증 |
| Clock / timezone error | 시점 신뢰 회복 전 halt | UTC/KST/calendar 검증 |
| Backup restore / rollback | Disabled 상태 | 실제 Broker와 전체 reconciliation |

DB 장애에서는 취소 명령의 durable 기록마저 불가능할 수 있다. Broker 앱/공식 경로를 통한 수동 비상 대응을 Runbook에 포함한다. “Halt”와 “미체결 주문 취소 완료”를 혼동하지 않는다.

## 알림·Report

NotificationAdapter를 두고 Telegram/Discord/Email/Slack 중 하나를 선택한다. 초기에는 연결을 생성하지 않는다. Kill, mismatch, disconnect, reject, large loss, crash, deployment failure는 심각도·dedup·cooldown·재시도 정책을 가진다. 알림 전달 실패 자체도 감시하고 중요한 사건의 대체 경로를 운영 승인 시 정한다.

Daily report는 데이터 coverage, Universe 제외, Factor/Ranking, Target vs actual, exposure, PnL·비용·benchmark, 주문/거부/UNKNOWN, reconciliation, 사건, 버전을 포함한다. 보고서 생성 실패가 주문 상태를 변경하지 않는다. LLM 설명은 deterministic 수치와 출처를 보조할 뿐이다.

## 운영 수용 시험

Disconnect, restart, timeout, duplicate, partial, mismatch, clock, deploy, rollback, backup/restore를 failure injection으로 시험한다. Simulator 주입 증거와 실제 Broker에서 관측된 증거를 분리한다. 장기간 정상 가동 일수만으로 장애 복구를 검증했다고 하지 않는다.

[Risk](RISK_MODEL.md), [OMS](OMS_DESIGN.md), [Roadmap](PROJECT_ROADMAP.md).
