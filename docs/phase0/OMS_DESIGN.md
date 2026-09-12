# Order Management System Design

기준일: 2026-09-12 · 상태: 설계, 실제 Broker 주문 시험 없음

## 주문 개념

OrderIntent는 무엇을 왜 거래할지, Order는 내부 상태, SubmissionAttempt는 한 번의 전송 시도, BrokerOrder는 외부 식별, Execution은 체결 사실이다. 이 개념을 하나의 mutable row로 뭉치지 않는다. Cancel/Amend command의 불확실성과 주문의 누적 체결량은 별도 관리한다.

## State Model

```mermaid
stateDiagram-v2
  [*] --> CREATED
  CREATED --> RISK_REJECTED: risk deny
  CREATED --> SUBMITTING: durable permit and reservation
  SUBMITTING --> SUBMITTED: accepted response
  SUBMITTING --> REJECTED: definitive reject
  SUBMITTING --> UNKNOWN: uncertain outcome
  SUBMITTED --> ACKNOWLEDGED: broker evidence
  SUBMITTED --> PARTIALLY_FILLED: fill before ack
  SUBMITTED --> FILLED: complete fill
  ACKNOWLEDGED --> PARTIALLY_FILLED
  ACKNOWLEDGED --> FILLED
  PARTIALLY_FILLED --> FILLED
  ACKNOWLEDGED --> CANCEL_PENDING
  PARTIALLY_FILLED --> CANCEL_PENDING
  CANCEL_PENDING --> CANCELLED: broker confirms remaining cancel
  CANCEL_PENDING --> FILLED: fill wins race
  UNKNOWN --> ACKNOWLEDGED: reconciled
  UNKNOWN --> PARTIALLY_FILLED: reconciled
  UNKNOWN --> FILLED: reconciled
  UNKNOWN --> REJECTED: definitive evidence
```

그림은 주 경로다. SUBMITTED 상태에서도 확인된 식별자로 취소 요청할 수 있다. Cancel reject는 누적 체결량에 맞는 이전 활성 상태로 복귀하며 취소 명령 결과를 따로 기록한다. 늦은 체결이 취소 전 발생했다면 CANCELLED 이후 수신돼도 원장에 반영한다. 늦은 ACK가 FILLED를 과거 상태로 되돌리지 않는다. UNKNOWN의 해소에는 취소 확정 등 다른 Broker 증거도 포함한다.

항상 0 <= filled_quantity <= original_quantity와 remaining_quantity의 의미를 유지한다. 부분 체결 후 CANCELLED가 되어도 체결 수량·비용·Position은 남는다. 통보 메시지를 체결로 간주하지 않는다.

## 전송과 Timeout

1. Intent, Risk 승인, reservation, SUBMITTING 상태를 먼저 commit한다.
2. 유효한 승인과 account sender ownership을 재확인한다.
3. Broker에 한 번 전송하고 응답/예외를 내구성 있게 기록한다.
4. Timeout·프로세스 crash 경계는 UNKNOWN으로 복구한다.
5. 미확정 주문·Broker open orders·체결·잔고를 전체 pagination으로 조회한다.
6. 명확한 증거로 상태를 연결하고, 모호하면 신규 주문을 차단한다.

Network timeout != order failure. DB commit과 Broker 수락을 분산 원자화할 수 없으므로 외부 exactly-once를 주장하지 않는다. 일반 at-least-once queue 소비자가 주문 POST를 무조건 재실행하는 구조는 금지한다.

## Idempotency / 단일 Writer

Intent key는 environment, account, strategy_version, target_id, rebalance business date/slot, instrument, side, leg/child를 포함한다. 새 run_id를 만들었다고 같은 리밸런싱을 다시 주문할 수 없어야 한다. 전략 간 계정 예산과 종목별 충돌도 통제한다.

Broker 식별자는 environment + account + business date + organization code + order number 등 실제 유일성 범위로 구성한다. Order number 하나의 전역 유일성을 가정하지 않는다. Execution dedup은 제공 식별자의 범위와 정정 체결 정책을 명시한다.

초기에는 계정당 한 VM의 한 활성 sender를 제안한다. DB lease/fencing token만으로 이미 Broker로 나간 이전 Worker의 요청을 차단할 수 없다. 이전 프로세스 종료가 확인되지 않으면 새 sender를 활성화하지 않는다. 자동 multi-host failover는 별도 egress fencing·운영 검증 전 도입하지 않는다.

## Reconciliation

| 비교 | 실패 의미 | 정책 |
|---|---|---|
| Internal orders vs Broker orders/fills | UNKNOWN, 외부 주문, 누락 이벤트 | 조회·원장 복구, 모호하면 halt |
| Internal positions vs Broker positions | unexpected holding / quantity mismatch | 중요 mismatch 신규 주문 차단 |
| Cash/reservations vs Broker buyable cash | 결제·수수료·예약 불일치 | 가용 금액 보수적 사용 |
| Snapshot completeness | page 누락·timeout·기간 미포함 | PASS 금지, EMPTY로 처리 금지 |

Broker의 한 번의 미조회는 미접수 증거가 아니다. 조회 지연과 matching ambiguity를 고려한다. 외부 수동 거래를 발견해도 근거 없이 기존 전략의 거래로 소급 귀속하지 않는다. Correction은 감사 가능한 ledger event로 남긴다.

Critical tests: timeout-after-accept, crash-before/after-commit, fill-before-ACK, duplicate execution, cancel/fill race, partial+cancel, incomplete pagination, unknown recovery, two workers, restart/rollback, unexpected manual order.

참고: [NautilusTrader execution concepts](https://nautilustrader.io/docs/latest/concepts/execution/). 세부 당사 정책은 독립 설계이며 upstream 기능을 구현 완료한 것으로 간주하지 않는다.
