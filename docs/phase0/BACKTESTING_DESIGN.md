# Backtesting Design

기준일: 2026-09-12 · 상태: 구현·Backtest 실행 전

## 권고 엔진

공유 Strategy/Portfolio/Risk/Order domain을 사용하는 제한된 event-driven simulator를 권고한다. 대규모 범용 거래소 엔진을 처음부터 만들지 않는다. Vectorized 연구는 탐색 보조이며 운영 OMS의 대체가 아니다. 주요 프로젝트 비교는 [Tech Stack](TECH_STACK_DECISION.md)를 참고한다.

Market/Data event → 시점 검증 → Strategy Target → Portfolio/Rebalance → Risk → Simulated order/fill → Cash/Position ledger → Metrics 순서를 고정한다. Broker Adapter만 Simulated/PAPER/LIVE로 바뀌고 금융 판단 계약은 공유한다.

## Fill과 비용

| 항목 | 정책 |
|---|---|
| Decision / fill timing | t일 종가로 결정하면 t+1 유효 세션 이후 체결 |
| Daily fill proxy | 다음 open 기반의 명시적 모형; 장중 09:10 지정가 체결과 동등하다고 주장 금지 |
| Price crossing | 가격 접촉만으로 전량 체결 보장 금지 |
| Liquidity | 참여율·가능 거래량·부분 체결 가정 명시 |
| Halt / limit lock | 거래 불가 시 미체결 유지, 종목별 상하한·tick 정책 |
| Missing / delisting | 보유를 기록에서 삭제하지 않음; 평가·청산·회수 시나리오 명시 |
| Corporate action | 분할·합병·배당·권리와 주식수/현금 ledger 일치 |
| Commission | 실제 계정 요율 확인 전에는 실험 가정이라고 표시 |
| Slippage | 최소/기준/stress 시나리오, 수익성 보증 없음 |
| Tax | 시장·상품·매도/결제일·효력일별 버전 |

기존 조사 기준 2026 한국주식 세금 안내는 KOSPI 거래세 0.05% + 농특세 0.15%, KOSDAQ 거래세 0.20%를 제시한다. 역사 전체에 현재 요율을 적용하지 않는다. 시행 안내가 매도일과 결제일을 구분하므로 cost calendar를 구성해야 한다. 이 문서는 세무 판단이나 현재 계정의 확정 비용표가 아니다. [KIS 세금 안내](https://securities.koreainvestment.com/main/customer/guide/_static/TF04ae010000.jsp?tab=3), [2026 적용 공지](https://securities.koreainvestment.com/main/customer/notice/Notice.jsp?cmd=TF04ga000002&num=45935).

PIT가 불충분하면 해당 실험을 탐색용으로 제한한다. Trading-capable validation으로 승격하지 않는다.

## Bias 통제

| Risk | 통제 / 시험 계획 |
|---|---|
| Look-ahead | available_at <= decision_at, 미래 행 제거 시 과거 결과 불변 |
| Fundamental publication | 원본 공개·정정·처리 지연을 별도 모델링 |
| Survivorship | 당시 상장·폐지·정지 이력, 현재 살아 있는 종목만 사용 금지 |
| Corporate-action leakage | 당시 이용 가능 adjustment/action 정책과 체결 원가격 구분 |
| Benchmark mismatch | 동일 통화·기간·현금흐름 및 Price/TR 정의 |
| Optimization overfit | IS/Validation/OOS 고정, 모든 trial 기록, OOS 재사용 금지 |
| Calendar/timezone | UTC 이벤트와 Asia/Seoul business date, 휴장·settlement 분리 |
| Missing data | 에러를 무수익·빈 Position으로 대체하지 않음 |

Walk-forward는 각 창의 학습/선택 데이터를 이후 평가 구간과 분리한다. Lookback warmup 데이터는 지표 계산용이며 평가 기간 수익률에 포함하지 않는다. Label horizon이 겹치는 모델을 추가할 경우 purge/embargo를 설계한다.

## Metric 정의

| Metric | 정의·예외 |
|---|---|
| Total Return | 외부 현금흐름 조정 TWR 기준 |
| CAGR | (최종/초기 성장배수)^(365.25/경과일)-1 |
| Annualized Return | 일별 산술 평균 × 252; CAGR과 별도 표기 |
| Volatility | 일별 수익률 표준편차 × sqrt(252) |
| Maximum Drawdown | 누적 고점 대비 최대 하락률 |
| Sharpe | 주기 일치 무위험 초과수익 평균/표준편차 × sqrt(252) |
| Sortino | MAR 대비 평균 초과수익 / 전체 관측일 downside deviation |
| Calmar | CAGR / abs(MDD) |
| Win Rate | 비용 후 이익인 완료 round-trip / 완료 round-trip |
| Profit Factor | 완료 trade 이익 합 / abs(손실 합) |
| Trades / Average Win / Loss | 부분 체결을 trade 수로 중복 세지 않는 집계 정책 |
| Turnover | (매수 금액+매도 금액)/NAV, 집계 기간 명시 |
| Exposure | 실제 보유 평가액/NAV의 시간 평균·최대값 |
| Benchmark / Excess Return | 동일 기간 기준 benchmark 및 초과수익 |

분모 0, 비양수 NAV, 부족 표본은 N/A와 원인을 표시한다. 무한대 Sharpe/Calmar를 우수 성과로 표시하지 않는다. Open positions의 미실현 손익은 완료 trade 통계와 분리한다.

Equity/Drawdown curve, 월별/연도별 수익률, 거래 이력, sector contribution, factor exposure를 제공한다. Factor exposure를 인과적 alpha attribution이라고 부르지 않는다. Attribution은 현금·비용·잔차까지 합계가 맞는지 검증한다.

## 수용 증거

Unit fixtures, cash conservation, split/dividend regression, future-data truncation, 동일 manifest 재현성, fee/tax effective-date, OOS 분리, missing/halts/partials 테스트가 필요하다. 아직 실행 결과는 없다. PAPER 체결과 simulator의 차이는 따로 측정하며 Sample 성공과 실계좌 운영 안정성을 구분한다.

참고: [Freqtrade lookahead analysis](https://www.freqtrade.io/en/stable/lookahead-analysis/), [VectorBT portfolio](https://vectorbt.dev/api/portfolio/base/).
