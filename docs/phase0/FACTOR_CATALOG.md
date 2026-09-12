# Factor Catalog

기준일: 2026-09-12 · 상태: 독립 계산 가설, 구현·Alpha 검증 전

P*는 조정 정책이 명시된 가격이다. 수익률·분할 조정·배당 포함 여부를 구분하고 Portfolio ledger의 배당을 중복 반영하지 않는다. t는 유효 거래일, TTM은 공개된 분기 자료로 재구성한 최근 12개월이다. 유동성에는 실제 거래대금을 쓴다.

| Name / Version | Formula / Input | 좋은 방향 | 결측·해석 정책 |
|---|---|---|---|
| MOM_20D_V1 / 60D / 120D | P*[t]/P*[t-k]-1 | 높음 | k개 lookback 미달 제외 |
| MOM_6M_V1 | 126 거래일 수익률 | 높음 | 6 calendar month와 구분 |
| MOM_12_1M_V1 | P*[t-21]/P*[t-252]-1 | 높음 | 최근 1개월 제외 |
| MOM_RS_60D_V1 | 종목 60D 수익률 - benchmark | 높음 | 동일 calendar·TR 정의 |
| TREND_52W_HIGH_V1 | P*/max(P*,252)-1 | 높음 | 극단 corporate action 검증 |
| TREND_MA20/60/120_V1 | P*/MA[k]-1 | 높음 | min observations 명시 |
| TREND_STRENGTH_V1 | log-price slope와 fit quality | 높음 | 회귀 창·결합식 별도 버전 |
| QUALITY_ROE_V1 | TTM 귀속순이익 / 평균 대응 자본 | 높음 | 음의 자본 invalid |
| QUALITY_ROA_V1 | TTM 순이익 / 평균 자산 | 높음 | 분자·연결 범위 일치 |
| QUALITY_ROIC_V1 | NOPAT / 평균 invested capital | 높음 | 세율·투하자본 정의 검증 후 |
| QUALITY_OP_MARGIN_V1 | TTM 영업이익 / 매출 | 높음 | 매출 0 invalid |
| QUALITY_NET_MARGIN_V1 | TTM 순이익 / 매출 | 높음 | 회계 범위 일치 |
| QUALITY_FCF_V1 | CFO - CAPEX | 높음 | CAPEX 부호/정의 고정, scale 보정 |
| QUALITY_DEBT_RATIO_V1 | 부채 / 자산 | 낮음 | 부채/자본 버전과 구분 |
| QUALITY_INTEREST_COVER_V1 | 영업이익 / 이자비용 | 높음 | 이자 0의 무한대 처리 금지 |
| QUALITY_EARN_STABILITY_V1 | 고정 분기창 수익성 변동 | 낮음 | 최소 관측수·정정 통제 |
| GROWTH_REVENUE_YOY_V1 | TTM 매출 / 전년 TTM 매출 -1 | 높음 | 전년 매출 양수 필요 |
| GROWTH_OP/NI/EPS_YOY_V1 | 해당 TTM 지표의 YoY | 높음 | 음수/0 기저 별도 flag, 무리한 비율 금지 |
| GROWTH_FORWARD_EPS_V1 | 시점별 forecast 성장 | 높음 | 라이선스·vintage 전제 |
| GROWTH_REVISION_V1 | 동일 전망 기간 EPS revision | 높음 | 제공기관/coverage 변화 통제 |
| VALUE_EARNINGS_YIELD_V1 | TTM 이익 / 시점 일치 시총 | 높음 | 적자는 음수로 하위 평가 |
| VALUE_BOOK_YIELD_V1 | 대응 자본 / 시총 | 높음 | 음의 자본 invalid |
| VALUE_SALES_YIELD_V1 | TTM 매출 / 시총 | 높음 | 금융업 해석 주의 |
| VALUE_FCF_YIELD_V1 | TTM FCF / 시총 | 높음 | 음수 허용·CAPEX 정의 |
| VALUE_PER/PBR/PSR_V1 | 가격 또는 시총 / 대응 지표 | 낮음 | 음수 배수를 싸다고 해석 금지 |
| VALUE_FORWARD_PER_V1 | 시가 / forward 이익 | 낮음 | Forecast 저장권 필요 |
| VALUE_EV_EBITDA/EBIT_V1 | EV / TTM EBITDA 또는 EBIT | 낮음 | EV·부채·현금 PIT, 금융업 별도 |
| RISK_VOL_60D_V1 | std(daily return, ddof=1) * sqrt(252) | 낮음 | 최소 60 수익률, frequency 고정 |
| RISK_DOWNSIDE_60D_V1 | sqrt(mean(min(r-MAR,0)^2))*sqrt(252) | 낮음 | 전체 관측일 denominator |
| RISK_MDD_120D_V1 | 고점 대비 최대 하락의 양수 크기 | 낮음 | 부호를 metadata로 고정 |
| RISK_BETA_252D_V1 | cov(stock,benchmark)/var(benchmark) | 정책별 | Beta 최소가 항상 최선 아님 |
| RISK_GAP_V1 | overnight 하위 tail 손실 | 낮음 | 원가격·action gap 분리 |
| LIQ_ADV20_V1 | mean(실제 거래대금,20) | 높음 | 가격*volume 대체 여부 기록 |
| LIQ_TURNOVER_V1 | 거래량 / 유통 또는 상장 주식수 | 정책별 | 분모 정의·PIT |
| LIQ_VOLUME_STABILITY_V1 | 고정 창 거래량 변동계수 | 낮음 | 평균 0 invalid |
| SECTOR_MOM/RS/BREADTH/VOL_V1 | 업종 집계 수익률·폭·변동성 | 지표별 | 구성·가중·재분류 version |

## 회계·결측 정책

CFS/OFS를 임의 혼합하지 않는다. 누적 CF를 분기별로 단순 합산하지 않는다. EPS 분할·발행주식수 변화를 통제한다. 같은 지표라도 금융업에 제조업 ROIC 정의를 강제하지 않는다. stale 한도와 max_age를 지표별 설정하고 무기한 forward fill을 금지한다.

Raw factor를 단위가 다른 채로 합산하지 않는다. [모델](STOCK_SELECTION_MODEL_V1.md)의 percentile이 기본 후보이며 winsorized z-score, robust z-score, sector-neutral은 별도 실험이다.

## 필수 Metadata

factor_name, factor_version, symbol/instrument_id, as_of_date, decision_at, lookback, raw_value, normalized_value, data_source, calculation_version, missing_value_policy, input_record_ids, available_at, adjustment_policy, quality_flags, research_run_id를 기록한다. 같은 이름으로 계산식을 변경하지 않는다.

입력 근거와 권한은 [Data Catalog](DATA_SOURCE_CATALOG.md), 시점 통제는 [Quant Architecture](QUANT_RESEARCH_ARCHITECTURE.md)를 따른다. 위 공식은 공개 금융 개념에 기반한 당사 가설이며 특정 제품 알고리즘을 복제한 것이 아니다.
