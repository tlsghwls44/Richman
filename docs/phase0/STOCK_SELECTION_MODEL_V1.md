# Stock Selection Model V1

기준일: 2026-09-12 · 상태: Explainable model 가설, 구현·수익성 검증 전

## 전략 버전 분리

| Strategy ID | Factor weights | 목적 |
|---|---|---|
| KMF_V0_PRICE | Momentum 60%, Risk 25%, Liquidity 15% | 가격 기반 재현성·비용 기준선 |
| KMF_V1_PIT | Momentum 25%, Growth 20%, Quality 20%, Value 15%, Liquidity 10%, Risk 10% | PIT 재무의 추가 효과 검증 |

V0는 V1 데이터 결손의 자동 fallback이 아니다. 별도 데이터 계약·실험·승인이 필요하다. V1 기본 가중치는 사용자 Master Prompt의 초기 가설을 유지하며 최적값으로 취급하지 않는다.

## V1 구성과 정규화

| Bucket | 기본 Raw 지표 | Bucket score |
|---|---|---|
| Momentum | 60D, 120D return | 두 percentile 평균 |
| Growth | TTM revenue YoY | percentile |
| Quality | ROE, operating margin | 두 percentile 평균 |
| Value | Earnings yield, book yield | 두 percentile 평균 |
| Liquidity | ADV20 | percentile |
| Risk | 60D historical volatility | 역방향 percentile |

정규화 모집단은 해당 decision_at의 검증된 Universe다. 평균 순위 rank를 사용하여 n > 1에서 score = 100 × (rank-1)/(n-1)로 계산한다. 동점은 평균 순위, 모든 값이 같으면 50, n < 2이면 유효한 횡단면 점수를 만들지 않는다. 낮을수록 좋은 위험 지표는 방향을 반전한다.

극단값은 데이터 오류인지 먼저 검증한다. 기본 percentile 자체는 유한한 순위만 반영한다. Z-score/winsorized z-score/median-MAD robust z-score는 clipping 경계·최소 표본·zero variance 처리·모집단을 별도로 버전 관리한다. Sector-neutral은 최소 업종 표본과 미분류 정책을 명시한 별도 비교 모델이다. 조용한 fallback을 허용하지 않는다.

## 결측·정렬·설명

필수 입력이 없는 V1 종목에는 Composite Score를 발급하지 않는다. 종목마다 남은 factor의 가중치를 재분배하면 다른 모델이 되므로 금지한다. 누락 비율·제외 종목·입력 age를 보고한다. 유효 종목 부족은 제약에 따른 현금 잔류 또는 NO_TARGET으로 구분한다.

Composite = sum(weight × normalized bucket score), 범위 0–100. 동점은 ADV20 내림차순 → stable instrument_id 오름차순이다. Sector score는 기본 V1 합산에서 제외하고 별도 실험으로 영향력을 평가한다.

출력: rank, symbol, name, composite_score, 각 bucket score, weighted contribution, sector_score, universe_status/reasons, dataset/strategy/factor/normalization versions, decision_at. Score는 기대수익률이나 매수 추천 확률이 아니다.

## 사전 등록할 비교 실험

단순 eligible equal-weight, V0, V1, bucket ablation, daily/weekly rebalance, normalization 변형, 비용·slippage stress를 비교한다. IS에서 탐색하고 Validation에서 선택한 뒤 OOS를 고정한다. OOS 결과를 보고 파라미터를 바꾸면 새로운 미사용 holdout이 필요하다.

성공은 비용 후 성과·DD·turnover·coverage·기간 안정성을 함께 검토하는 것이다. 유의미한 개선이 없으면 복잡한 V1을 채택하지 않는다. 모든 실험 시도와 실패도 기록한다.

관련: [Factor](FACTOR_CATALOG.md), [Portfolio](PORTFOLIO_CONSTRUCTION_MODEL_V1.md), [Backtest](BACKTESTING_DESIGN.md).
