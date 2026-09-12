# Risk Model

기준일: 2026-09-12 · 상태: 최우선 안전 경계 설계, 미구현

Strategy는 Risk를 우회할 수 없다. 금융 판단의 승인과 Broker I/O 권한을 분리한다. API, AI, Research와 Strategy 객체에 Broker 주문 메서드를 제공하지 않는다.

## Rule 집합

| 범주 | Rule | 차단 / Evidence |
|---|---|---|
| Position | size, number of positions | 현재+미체결 예상 잔고로 검증 |
| Exposure | sector, total equity, cash | Target 및 round 후 실제 주문 재검증 |
| Order | max value/quantity, 정수 수량, tick, limit, 비정상 가격 | 허용 수량·가격 범위 기록 |
| Turnover / liquidity | 총 회전율, ADV participation | 기간별 누적 주문·체결 포함 |
| Loss | daily loss, drawdown | 평가 freshness와 고점 정의 필요 |
| Duplicate | intent/slot 중복 | durable unique constraint |
| Data | stale/disconnected/invalid/corporate action unknown | 신규 주문 중지 |
| Broker | disconnect, unknown submission, auth failure | 복구 조회 전 신규 주문 중지 |
| Reconciliation | incomplete snapshot, mismatch, unexpected position | 심각도 정책에 따른 계정 halt |
| Events | halt, earnings, disclosure, corporate action | strategy별 승인된 event rule |
| Kill | Daily / Global | 지속되는 상태·actor·reason·ack |

Daily loss 2%, drawdown 10% 같은 수치는 PAPER stress-test 후보일 뿐 승인된 LIVE 한도가 아니다. Gap, 거래정지, 유동성 부족 때문에 실제 손실이 한도를 넘을 수 있다.

## 승인 계약과 원자성

RiskDecision에는 risk_decision_id, order_payload_hash, policy_version, account_state_version, expires_at, allowed_quantity, status, reason_codes, evaluated_at, correlation_id를 기록한다. Execution은 payload 일치·유효기간·현재 계정 상태를 확인한다. 상태 변화 또는 지연 시 재평가한다.

주문 intent 중복 검사, 자금/수량 reservation, 승인과 SUBMITTING 기록은 DB 트랜잭션으로 보호한다. 프로세스 메모리에서만 예산을 차감하지 않는다. 부족 현금을 앞으로 체결될 매도 주문으로 메우지 않는다.

## Kill Switch 의미

| 명령 | 기본 효과 | 별도 고려 |
|---|---|---|
| Halt new orders | 신규 위험 증가 차단 | 기본 emergency 동작 |
| Cancel open orders | 취소 요청 | 취소 도중 체결·timeout 가능 |
| Reduce exposure | 승인된 위험 축소 주문 | Risk 우회 아님, 가격/현금/상태 검증 |
| Flatten | 전체 청산 시도 | 기본 동작 아님, 별도 승인·실행 가능성 필요 |

Global halt는 재시작 후 유지한다. Daily reset은 다음 business day에 조건 확인 후 수행하며 cron 시각만으로 자동 해제하지 않는다. 원인 해소·reconciliation·사용자/정책 권한을 검증한다.

DB 장애 시 새 주문을 전송하지 않는다. 내구성 있는 취소 기록도 불가능할 수 있으므로 Broker 앱/공식 채널을 통한 사용자 긴급 조치 Runbook이 필요하다. Halt는 이미 Broker에 있는 주문이 사라졌다는 의미가 아니다.

## Critical Tests

한도 경계·정수 반올림, pending cash, concurrent duplicate, expired permit, 변경된 payload, stale quote, unknown order, mismatch, crash 후 kill 유지, 권한 없는 해제, 위험 축소 예외의 감사 기록을 검증한다. Unit 성공만으로 장기 PAPER 운영을 통과한 것으로 보지 않는다.

관련: [OMS](OMS_DESIGN.md), [Security](SECURITY_MODEL.md), [Observability](OBSERVABILITY_MODEL.md).
