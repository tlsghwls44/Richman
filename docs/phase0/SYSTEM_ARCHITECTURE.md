# System Architecture

기준일: 2026-09-12 · 상태: 설계 기준선, 미구현

## 서비스 경계

과도한 Microservice 대신 공통 도메인 패키지를 사용하는 Modular Monolith를 권고한다. API, 장시간 실행 Trading Worker, 자원 집약적인 Research 작업은 프로세스를 분리한다. Next.js는 UI이며 Broker Secret을 보유하지 않는다.

| 구성 | 책임 | 금지 |
|---|---|---|
| Web | 연구 결과·상태 조회, 권한 있는 운영 명령 요청 | Broker 직접 호출, Secret 포함 번들 |
| API | 인증·인가, 조회, typed control command | 임의 자연어를 주문으로 변환 |
| Worker | 계정별 단일 주문 송신, Risk/OMS/복구 | Strategy의 직접 Broker 접근 |
| Research job | 데이터 검증, Factor, 평가, 보고서 | 운영 주문 상태 임의 변경 |
| Core | 동일 Strategy/Portfolio/Risk/Order 계약 | Mode별 전략을 별도 복제 |

## 연구 파이프라인

```mermaid
flowchart TD
  subgraph Sources["허가된 데이터"]
    M["Market"]
    F["Financial"]
    X["Macro"]
    N["Disclosure / News"]
  end
  M --> I["Ingestion"]
  F --> I
  X --> I
  N --> I
  I --> Q["Validation / Quarantine"]
  Q --> D["Validated Data Store"]
  D --> U["Universe"]
  U --> A["Factor Engine"]
  U --> S["Sector Engine"]
  D --> G["Market Regime"]
  A --> R["Ranking"]
  S --> R
  R --> P["Portfolio Construction"]
  G --> P
  P --> T["Approved Strategy / Target"]
```

원자료는 이용권한이 허용하는 범위만 보관한다. 검증 실패 데이터는 격리한다. Portfolio Construction과 Strategy는 논리 계약으로 연결되며 별도 네트워크 서비스일 필요는 없다.

## 주문 및 복구 파이프라인

```mermaid
flowchart TD
  T["Approved Target"] --> R["Risk Engine"]
  R -->|Reject| A["Audit"]
  R -->|Permit| O["OMS"]
  O <--> D["Durable Database"]
  O --> E["Execution"]
  E --> B["Broker Adapter"]
  B --> K["Korea Investment API"]
  K --> M["Broker Account / Market"]
  M --> C["Position / Order Reconciliation"]
  C --> D
  C -->|Mismatch or uncertainty| H["Halt New Orders"]
  H --> R
  O --> A
```

Execution은 유효한 Risk 승인과 내구성 있는 주문 상태 없이는 전송하지 않는다. 승인 후 계정 상태가 변했으면 재평가한다. Broker의 외부 주문 효과와 DB commit은 하나의 원자적 트랜잭션이 아니므로 exactly-once 체결을 주장하지 않는다.

## Cross-cutting Layer

| Layer | 연결 대상·규칙 |
|---|---|
| Database | 운영 상태·원장·버전, 큰 이력은 별도 객체 저장 |
| Audit | Universe부터 배포까지 decision/event ID로 연결 |
| AI Research | 허가된 읽기·설명·보고서만, 금융 명령 권한 없음 |
| Monitoring / Notification | freshness, heartbeat, UNKNOWN, mismatch, 전달 실패 |
| Security | 사용자·서비스별 최소 권한, 환경·계정 격리 |
| Web Dashboard | 위 상태와 provenance를 조회, Secret에는 접근 불가 |
| CI/CD | 승인된 버전 배포, 주문 활성화와 분리 |

## Fail-closed 의미

NO_TARGET은 데이터 실패로 목표를 산출하지 못한 상태다. 유효한 현금 100% Target과 구분한다. 데이터 실패를 빈 Ranking으로 바꿔 전량 매도하지 않는다. 위험 감소 주문과 취소도 명시적 정책·권한·감사 절차를 따른다.

Worker가 재시작하면 DISABLED/RECOVERING에서 DB, Broker, 미확정 주문, Position을 검증한다. 이전 Worker가 살아 있거나 UNKNOWN이 남으면 신규 주문을 차단한다. API/UI 장애가 독립 Worker를 자동 재시작시키지 않는다.

관련: [Domain](TRADING_DOMAIN_MODEL.md), [Risk](RISK_MODEL.md), [OMS](OMS_DESIGN.md), [CI/CD](CI_CD_ARCHITECTURE.md).
