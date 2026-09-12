# Trading Domain Model

기준일: 2026-09-12 · 상태: 공통 계약 설계, 미구현

## 서로 다른 상태 축

| 축 | 값 | 불변 조건 |
|---|---|---|
| Broker Mode | BACKTEST / PAPER / LIVE | Adapter와 credential 격리 |
| Deployment Environment | LOCAL / DEVELOPMENT / PAPER / PRODUCTION | PRODUCTION이라고 LIVE 권한이 생기지 않음 |
| Trading State | DISABLED / RECOVERING / READY / ENABLED / HALTED | READY != ENABLED |
| Data Status | VALID / STALE / INCOMPLETE / QUARANTINED | 불완전 == 빈 데이터 아님 |
| Target Status | VALID / NO_TARGET / REJECTED | NO_TARGET != 현금 100% Target |

LIVE endpoint, account, Secret, DB/state namespace를 PAPER와 명확히 분리한다. UI 토글 하나로 PAPER 자격증명을 LIVE에 재사용하지 않는다.

## 주요 Entity / Value Object

| 영역 | 계약 |
|---|---|
| Market | Instrument, Listing, SymbolAlias, TradingSession, PriceBar, CorporateAction |
| Data | SourcePolicy, DatasetManifest, IngestionRun, ValidationResult, PublicationRevision |
| Research | UniverseDecision, FactorDefinition/Result, ResearchRun, RankingRun |
| Strategy | StrategyVersion, StrategyContext, Signal 또는 TargetPortfolio |
| Portfolio | TargetPosition, RebalanceRun, ExecutablePlan, PositionSnapshot |
| Risk | RiskPolicy, RiskDecision, Reservation, KillState |
| OMS | OrderIntent, Order, SubmissionAttempt, BrokerOrder, OrderEvent, Execution |
| Accounting | PositionLedgerEntry, CashLedgerEntry, CorporateActionLedgerEntry |
| Operations | BrokerSnapshot, ReconciliationRun, Mismatch, WorkerLease, Deployment, ApprovalRecord, AuditEvent |

Instrument ID는 stable 내부 ID다. 6자리 종목코드는 앞자리 0을 보존하는 문자열이며 issuer, listing, 거래 venue와 분리한다. 금액·가격은 Decimal 또는 정확한 DB numeric을 쓰고 이진 float로 주문 수량/현금을 계산하지 않는다. MVP는 정수 주식이다.

이벤트는 UTC timestamp와 Asia/Seoul business_date를 함께 기록한다. timeout duration은 monotonic clock을 사용한다. 주문일·거래일·결제일·공개일을 같은 date로 취급하지 않는다. 현금은 total/settled/buyable/reserved를 구분한다.

## Strategy Contract

initialize, prepare_data, generate_signals 또는 generate_target_portfolio, on_market_open, on_bar, on_market_close, on_order_update, on_position_update를 필요에 따라 정의한다. 모든 hook을 첫 구현에서 채울 필요는 없다.

StrategyContext는 승인된 config, clock/calendar, 시점 제한 dataset snapshot, 필요한 portfolio observation을 제공한다. Broker client·Secret·임의 네트워크 I/O를 제공하지 않는다. Side effect는 Target/Signal과 설명 가능한 Decision으로 제한한다.

Target에는 strategy_version, dataset_manifest_id, decision_at, valid_until, weights, regime_version, reasons, correlation_id가 필요하다. 재사용 만료 Target은 새 주문 근거가 될 수 없다.

## Audit Envelope

timestamp, environment, strategy_id/version, symbol/instrument_id, event_type, correlation_id, order_id, broker_order_id, quantity, price, reason, factor_version, application_version/git_sha를 상황에 따라 기록한다. 민감 계정번호는 원문 대신 내부 ID 또는 masking을 사용한다.

금융 상태와 application binary는 분리하여 재시작·rollback 시 상태를 지우지 않는다. [Database](DATABASE_MODEL.md), [OMS](OMS_DESIGN.md), [Risk](RISK_MODEL.md)를 함께 적용한다.
