# Market Regime Model V1

기준일: 2026-09-12 · 상태: Explainable 규칙 가설, 미구현

## Sector Engine

과거 시점의 업종 분류와 구성 종목을 사용한다. 업종별 1D/5D/20D/60D return, 시장 대비 relative strength, MA60 상회 breadth, 일별 수익률 volatility, momentum score를 계산한다. 업종 수익률의 equal/cap weighting 및 재분류 효력일은 버전 관리한다. 미분류·극소 업종을 임의 정상 업종으로 대체하지 않는다.

Sector score가 기업 factor를 지배하지 않도록 V1의 기본 Composite와 분리한다. 업종 정보가 부족하면 sector cap 검증도 불완전하다고 표시한다.

## Regime 입력

| Input | 규칙 후보 | 시간 통제 |
|---|---|---|
| Trend | KOSPI, KOSDAQ 각각 지수 > MA120 | decision_at 이전 종가 |
| Breadth | 기준 eligible Universe 중 MA60 상회 비율 | 당시 구성 종목 사용 |
| Volatility | 시장 60D volatility가 이전 3년 분포의 80th percentile 초과 | 현재/미래 자료를 threshold 학습에 섞지 않음 |
| Macro | 금리·FX·물가·성장·외국인 흐름 | Vintage 확인 전 설명 context만 |

초기 market volatility proxy는 선택한 대표 지수와 계산식을 설정에 고정한다. 여러 지수의 최대값/평균값으로 바꾸는 경우 모델 버전을 변경한다. 3년의 threshold history가 없으면 짧은 창으로 몰래 대체하지 않는다.

## 판정 우선순위

| 우선순위 | 조건 | 결과 / Equity exposure cap |
|---|---|---|
| 1 | 필수 데이터 stale/missing 또는 threshold 계산 불가 | UNKNOWN, 새 Target 발급 중단 |
| 2 | 두 지수 trend OFF 또는 breadth < 40% 또는 high volatility | RISK_OFF / 20% |
| 3 | 두 지수 trend ON, breadth >= 60%, high volatility 아님 | RISK_ON / 80% |
| 4 | 나머지 유효 상태 | NEUTRAL / 60% |

숫자는 Backtest 후보이지 승인된 risk tolerance가 아니다. UNKNOWN은 RISK_OFF나 현금 100% 목표와 다르다. 데이터 장애만으로 전량 매도하지 않는다.

위험 축소는 다음 유효 세션, 노출 증가는 주간 일정에 수행하는 비대칭 정책을 비교한다. 리밸런싱 추가 비용과 turnover를 포함한다. Hysteresis/연속 확인일수는 선택 실험이며 기본 규칙에 숨겨 넣지 않는다.

## Validation

고정 80% 노출과 동일 비용·Universe·기간의 regime overlay를 비교한다. 하락기 감소만이 아니라 상승기 기회비용, 상태 전환 횟수, 회복 지연, threshold sensitivity를 보고한다. Macro 변수를 추가할 경우 발표 시점·revision과 누락 정책을 먼저 증명한다.

[Backtesting](BACKTESTING_DESIGN.md), [Research data timing](QUANT_RESEARCH_ARCHITECTURE.md).
