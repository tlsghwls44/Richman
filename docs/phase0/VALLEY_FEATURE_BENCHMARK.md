# Valley Feature Benchmark

기준일: 2026-09-12 · 상태: 공개 기능 설명의 투자 개념 매핑

Valley는 벤치마크이지 데이터 공급자가 아니다. 공개 소개에서 확인되는 기능 범주를 정리했고, 아래 알고리즘은 독립 구현 후보다. Valley 내부 수식·점수·정확도·한국시장 지원 범위가 확인됐다는 의미가 아니다. 로그인, scraping/crawling, 대량 저장, proprietary score 복제와 역설계를 하지 않는다.

공개 기준 자료: [제품](https://www.valley.town/), [Screener](https://www.valley.town/features/screener), [Technical Analysis](https://www.valley.town/features/technical-analysis), [Financials](https://www.valley.town/features/financials), [Backtesting](https://www.valley.town/features/backtesting), [Portfolio Analysis](https://www.valley.town/features/portfolio-analysis), [Valuation](https://www.valley.town/features/valuation).

표의 확인 수준은 공개 소개의 범주 수준이다. Growth와 Sector Performance의 독립 메뉴 여부, 세부 계산 규칙·데이터 권한은 미확인이다. 공개되지 않은 전체 유료 기능을 완전 검증했다고 주장하지 않는다.

A = 초기 연구/MVP 후보, B = 데이터 검증 후, C = 후속. A도 Phase 1 구현 대상은 아니다. Automation/Backtest는 당사 독립 모델의 가능성이며 제품의 기능 보증이 아니다.

| Feature | Investment Purpose | Input Data | Possible Factor / Algorithm | Our Module | Automation Potential | Backtest Potential | Possible Data Source | MVP Priority | Limitations |
|---|---|---|---|---|---|---|---|---|---|
| Quant Screener | 투자 가능 후보 압축 | 종목·시총·유동성·상태 | Eligibility predicates | universe | 높음 | 높음 | KRX/KIS/DART | A | 과거 상태 PIT 필요 |
| Technical Analysis | 가격 추세 해석 | OHLCV | 수익률·MA·변동성 | factors | 높음 | 높음 | KRX/KIS | A | 수정가격·기업행위 |
| Technical Ranking | 상대 강도 비교 | 종목별 가격 | Percentile momentum | ranking | 높음 | 높음 | KRX/KIS | A | Valley 점수 복제 아님 |
| Fundamental Analysis | 재무 건전성 비교 | 공시 재무 | Quality/Growth/Value | factors | 조건부 | 조건부 | DART | B | 최초/정정 공시 구분 |
| Financial Statements | 회계 구조 파악 | BS/IS/CF | 계정 표준화·TTM | market_data | 조건부 | 높음 | DART | B | CFS/OFS·누적 분기 |
| KPI | 사업 성과 파악 | 기업 IR 지표 | 기업별 KPI 변화 | research | 낮음 | 제한 | Issuer IR | C | 단위·정의 비표준 |
| Growth | 성장 비교 | 매출·이익·EPS | YoY growth | factors | 높음 | 조건부 | DART | B | 음수 기저·메뉴 독립성 미확인 |
| Valuation | 가격 대비 가치 | 가격·주식수·재무 | E/P·B/P·FCF yield | factors | 높음 | 조건부 | KRX/DART | B | 적자·음의 자본 |
| Earnings | 실적 변화 | 공시·실제 실적 | 업데이트·실적 추세 | event_risk | 조건부 | 조건부 | DART | B | 실제 공개 시각 |
| Analyst Estimates / Consensus | 기대 변화 | Forecast vintage | Revision/surprise | factors | 계약 필요 | 계약 필요 | Licensed provider | C | 과거 snapshot·저장 권한 |
| Sector Heatmap | 업종 분포 시각화 | 업종·가격 | 업종 수익률 | sector / web | 높음 | 조건부 | Licensed/KRX | B | 과거 업종 분류 |
| Sector Performance | 업종 순환 비교 | 업종 지수/구성 | 1/5/20/60D·RS | sector | 높음 | 조건부 | KRX/자체 집계 | B | 독립 메뉴 미확인 |
| Market Performance | 시장 상대 비교 | 지수·종목 | Breadth·benchmark | regime | 높음 | 높음 | KRX/KIS | A | Price/TR index 구분 |
| Economic Analysis | 거시 환경 해석 | 성장·물가·금리 | 변화율·설명 score | macro / research | 조건부 | 조건부 | ECOS/KOSIS | B | 통계 수정·지연 |
| Macro Dashboard | 거시 상태 확인 | 시계열·발표일 | 관측/발표 시계열 | web / regime | 높음 | 조건부 | ECOS/KOSIS | B | 기간 말일 != 발표일 |
| Earnings Calendar | 실적 event risk | 예정/확정 발표 | T-1 entry 제한 가설 | event_risk | 조건부 | 조건부 | DART/IR/Licensed | B | 일정 변경 이력 |
| Economic Calendar | 발표 risk | 공식 일정 | Event window | event_risk | 조건부 | 조건부 | 공식 통계기관 | B | 시장 예상치는 별도 권리 |
| Portfolio Analysis | 보유·목표 비교 | 원장·가격 | Drift·비용·기여도 | portfolio | 높음 | 높음 | Broker/internal | A | 외부 입출금 분리 |
| Portfolio Risk | 집중·손실 통제 | Position·공분산 | Exposure·DD | risk | 높음 | 높음 | Internal/market | A | 손실 한도 보장 불가 |
| Backtesting | 가설 반증 | PIT 데이터·비용 | Event simulation | backtest | 높음 | 해당 | 허가된 이력 | A | 편향·체결 가정 |
| Stock Narrative | 근거 설명 | 공시·factor 결과 | 출처 포함 요약 | ai_research | 조건부 | 제한 | DART/IR | C | 주문 권한 없음 |
| News / Research | 사건 탐지 | 기사 metadata | 분류·연결·요약 | research | 계약 필요 | 제한 | Naver/licensed | C | 본문·LLM 이용권한 |
| Insider / Ownership | 소유 구조 변화 | 지분 공시 | 공개 후 변화 | research / factors | 조건부 | 조건부 | DART | C | 공시 지연 |
| DCF | 현금흐름 시나리오 | FCF·할인율 | 할인 현금흐름 | valuation | 조건부 | 제한 | DART/가정 | C | 가정 민감도 |
| Reverse DCF | 가격 내재 기대 | 시가·FCF | 내재 성장률 역산 | valuation | 조건부 | 제한 | KRX/DART | C | 해의 비유일성 |
| RIM | 잔여이익 평가 | 자본·ROE·요구수익 | Residual income | valuation | 조건부 | 제한 | DART | C | 업종별 적합성 |
| DDM | 배당 평가 | 배당·성장·할인율 | Dividend discount | valuation | 조건부 | 제한 | DART/KSD | C | 무배당 기업 부적합 |
| IR / Research Library | 원문 추적 | IR 문서 | Evidence index | research | 권한 범위 | 낮음 | Issuer IR | B | 보관·재배포 권한 |
| Guru / Holdings | 공개 포지션 참고 | 지연 보고 | 공개 후 변화 분석 | research | 조건부 | 제한 | 공식 공시 | C | 한국 MVP 핵심 아님 |
| Industry / Value Chain | 관계 이해 | 공개 사업 관계 | 검증된 관계 그래프 | research | 낮음 | 제한 | 공시/IR | C | 사실 관계 검증 |
| Cycle / Asset Valuation | 국면 해석 | 시장·거시 | Explainable regime | regime | 조건부 | 조건부 | ECOS/KRX | B | Alpha 증거 없음 |

## 변환 원칙

| Valley Feature | Investment Concept | Quant Feature | Measurable Factor | Backtestable Hypothesis |
|---|---|---|---|---|
| Technical ranking | 상대 추세 | 동일 Universe momentum | MOM_60D_V1 percentile | 비용 후 상위군이 단순 기준선과 다른가 |
| Fundamental analysis | 수익성 | PIT quality | ROE·영업이익률 | Momentum에 추가할 때 OOS 개선이 있는가 |
| Portfolio risk | 집중 위험 | Sector constraint | 업종 25% 상한 후보 | 비용·DD·분산에 어떤 영향이 있는가 |
| Economic analysis | 위험 국면 | Trend/breadth | 3-state regime | 고정 exposure 대비 위험·성과 차이가 있는가 |
| Valuation | 가격 대비 이익 | Earnings yield | TTM 이익/시총 | 결측·적자 정책에 결과가 얼마나 민감한가 |

독립 계산식은 [Factor Catalog](FACTOR_CATALOG.md), 데이터 권한은 [Data Source Catalog](DATA_SOURCE_CATALOG.md)를 따른다. 웹 기능의 존재만으로 과거 데이터 접근이나 백테스트 권한을 추론하지 않는다.
