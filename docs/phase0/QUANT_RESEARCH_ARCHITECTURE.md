# Quant Research Architecture

기준일: 2026-09-12 · 상태: 연구 설계, 미구현

## 재현 가능한 실행 단위

ResearchRun에는 run_id, decision_at, dataset_version/hash, universe_version, factor_versions, normalization_version, strategy_version, config_hash, calendar_version, cost_model_version, git_sha, dependency_lock_hash를 남긴다. 같은 입력과 버전으로 같은 결과를 재현한다. 임의의 현재 API 응답으로 과거 Run을 덮어쓰지 않는다.

| 단계 | 산출물 | 실패 시 |
|---|---|---|
| Ingestion | 출처·수집 시각·권한 정책을 포함한 snapshot | 불완전/제한 초과 명시 |
| Validation | 가격·거래일·기업행위·정합성 결과 | 격리, trading-ready 아님 |
| Universe | 모든 후보의 포함/제외 사유 | 필수 상태 UNKNOWN은 통과 금지 |
| Factor | raw value와 입력 record ID | 결측 정책 적용, 임의 0 대체 금지 |
| Normalization | 동일 단위 score와 모집단 | 작은 표본·상수값 정책 기록 |
| Ranking | factor별 기여도와 tie-break | 재현 가능한 정렬 |
| Portfolio | 목표·제약·잔여 현금 사유 | 제약 완화 대신 현금 잔류 |
| Evaluation | 비용·편향·OOS 증거 | 성과만으로 자동 승인 금지 |

## Point-in-time 계약

데이터는 period_end, published_at, effective_at, ingested_at, available_at, revision_id를 구분한다.

- 실제 운영 available_at은 공개뿐 아니라 시스템이 관측·검증한 시점을 반영한다.
- 과거 PIT 재구성은 당시 원본 공시의 공개 증거와 보수적인 처리 지연 모델을 사용한다. 현재 수집 시각과 과거 공개 시각을 혼동하지 않는다.
- 최신 정정 재무 수치를 최초 공시 시점으로 소급하지 않는다.
- 공개 날짜만 있으면 당일 장중 사용을 가정하지 않고 다음 유효 거래 세션 등 보수적인 규칙을 버전 관리한다.
- 거시 통계는 관측 기간과 발표·수정 시점이 다르다. Vintage가 없으면 설명용과 투자 신호용을 분리한다.
- 거래 venue, 가격 조정 방식, 통화, 단위, calendar version이 다른 데이터의 자동 혼합을 금지한다.

## Universe V1 제안

아래 숫자는 Backtest 후보이며 승인된 매매 규칙이 아니다.

| Rule | 초기 실험값 | 주의 |
|---|---|---|
| Market / instrument | KOSPI/KOSDAQ 보통주 | 우선주·SPAC·ETF·ETN은 별도 연구 |
| min_market_cap | 1,000억 KRW | 시점 일치한 시총 |
| min_avg_daily_trading_value | 최근 20거래일 평균 10억 KRW | 실제 거래대금 사용 |
| min_listing_days | 252 거래일 | 달력일과 구분 |
| min_price | 원가격 1,000 KRW | 수정가격으로 호가 가능성 판단 금지 |
| min_trading_days | 선택 Factor의 최대 lookback 충족 | 부족 데이터 포함 금지 |
| max_missing_ratio | 실험 설정으로 명시 | 체결·필수 상태는 더 엄격하게 |
| Status | 정지·관리·위험 범주별 정책 | 미확인은 정상으로 간주하지 않음 |
| Corporate action | 유효 가격·주식수·권리 검증 | 조정 미확인 신규 진입 차단 |

이미 보유한 종목이 Universe에서 제외돼도 Position에서 삭제하지 않는다. 정지·상장폐지·데이터 결손에 대한 평가/청산 정책을 별도로 둔다. 모든 종목에 rule_id, observed_value, threshold, decision, reason, source_record_id를 남긴다.

## 연구 통제

가격 기반 V0와 재무 포함 V1은 다른 strategy_id를 사용한다. 데이터 부족 시 V1을 V0로 몰래 바꾸지 않는다. 실험 사전 등록, 비교 기준, validation/OOS 고정, 탐색 횟수 기록으로 과적합 위험을 관리한다.

[Factor Catalog](FACTOR_CATALOG.md), [Selection Model](STOCK_SELECTION_MODEL_V1.md), [Backtesting](BACKTESTING_DESIGN.md), [Data Sources](DATA_SOURCE_CATALOG.md).
