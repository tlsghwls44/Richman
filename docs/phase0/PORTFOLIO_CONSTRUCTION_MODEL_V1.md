# Portfolio Construction Model V1

기준일: 2026-09-12 · 상태: 제약 기반 Equal Weight 가설

Ranking과 실제 weight는 분리한다. Score를 주문 수량으로 직접 변환하지 않는다. Target, 실행 가능 목표, 실제 보유를 각각 저장한다.

## 초기 제약 후보

| Constraint | 실험값 | 의미 |
|---|---|---|
| max_number_of_positions | 20 | 현물 long-only |
| max_position_weight | 8% | 개별 종목 상한 |
| max_sector_weight | 25% | 업종 합계 상한 |
| max_total_exposure | 80% | Regime cap과 더 작은 값 |
| min_cash_ratio | 20% | 실제 이용 가능 현금 별도 |
| max_turnover | 설정 필수, 초기 연구에서 선택 | 매수+매도 절대금액/NAV |
| Leverage / short | 0 / 금지 | 신용·차입·공매도 없음 |

80%를 20종목에 균등 배분하면 종목당 4%다. 8%는 목표가 아니라 상한이다. 후보 부족·업종 제약으로 목표 노출이 불가능하면 남는 현금을 보유한다. 수익 목표 때문에 제약을 완화하지 않는다.

## 결정 순서

1. 유효 Ranking, Regime, Event context와 현재 Position을 확인한다.
2. 순위대로 후보를 선택하되 업종·개별 상한을 넘으면 다음 후보를 검토한다.
3. 동일 기준의 Equal Weight를 계산하고 제약 위반 없이 잔여 현금을 남긴다.
4. 현재 보유와 미체결 주문·예약 현금을 포함하여 drift를 계산한다.
5. Turnover budget과 거래비용·정수 주식·tick 규칙을 적용한다.
6. Rounding 후 exposure, cash, sector, 주문 금액을 다시 검증한다.
7. Target과 실행 계획, 선택/제외/잔여 현금 사유를 저장하고 Risk에 전달한다.

알고리즘의 tie-break, 업종 cap 충돌 처리, 기존 보유 청산 우선순위는 deterministic 설정으로 고정한다. 미분류 업종은 별도 UNKNOWN 범주와 보수적인 한도를 쓰거나 신규 편입을 차단한다. 정책을 명시하지 않은 채 분산된 것으로 간주하지 않는다.

## 현금·Turnover·Event

매도 예정 금액은 체결 전 가용 현금이 아니다. Broker의 실제 주문 가능 금액과 결제 상태를 검증한다. 매수는 수수료·slippage 여유를 포함한 예약 금액을 사용한다. 부분 체결 이후 남은 주문 예약도 유지한다.

Gross turnover는 최초 편입까지 포함한다. 제한 때문에 초기 투자에 여러 세션이 필요할 수 있다. 위험 축소를 turnover 제한보다 우선하는 예외는 별도 승인된 정책으로 기록하며 Risk 우회를 의미하지 않는다.

Earnings T-1 신규 진입 제한/size 감소, 배당, 기업행위, 정지, 주요 공시, macro 발표, index rebalance를 strategy별 EventRiskPolicy로 검토한다. 예정일·실제일·수정 시점이 확인되지 않은 일정을 확정 event로 쓰지 않는다.

## 비교 후보

Score-weighted, volatility-weighted, risk parity, optimization은 Equal Weight 대비 추가 가치·불안정성·비용을 검증한 뒤 도입한다. Phase 1에는 어떤 Portfolio 알고리즘도 구현하지 않는다.

[Risk](RISK_MODEL.md), [Domain](TRADING_DOMAIN_MODEL.md), [Selection](STOCK_SELECTION_MODEL_V1.md).
