# Data Source Catalog

기준일: 2026-09-12 · 상태: 기존 조사 기반 후보 목록, 계약·운영 수용성 미승인

Official은 정확성·SLA·보관권한의 자동 보증이 아니다. 무료 API 접근, 로컬 영구 저장, 상업적 사용, 재배포, LLM 전송은 각각 다른 권한이다. 기본 파이프라인은 scraping에 의존하지 않는다. 수치·요금·quota는 조사 시점 자료이며 도입 직전에 재확인한다.

## Source 평가

| Source / 분류 | Data | Cost / License | API | Historical Availability | Update Frequency | PIT Availability | Reliability / Automation |
|---|---|---|---|---|---|---|---|
| KRX Open API / Official | 종목·주가·시총·거래·지수 | 승인·비상업 목적 등 이용조건 확인 | 공식 REST | 주요 주식·지수 서비스 2010년 이후; 폐지/상태 완전성 별도 | 주로 일별, 서비스별 | 과거 가격 가능; 과거 구성·행위는 별도 검증 | 1차 출처, 승인·갱신·quota 관리 필요 |
| KIS / Official broker API | Quote/OHLCV/master/주문/잔고 | 계정·약관·재사용 조건, 매매 비용 별도 | REST/WS | Endpoint별 제한, 일봉 100건/호출 sample | 실시간/조회 | 가격·주문 snapshot 가능, 완전 과거 master 보장 안 됨 | 운영 Broker 기준; 복구 조회·rate limit 필수 |
| 금융위원회 주식시세 / Public open data | 일별 주가·거래·시총 | 무료, 항목별 이용조건 확인 | data.go.kr REST | 실제 시작일·폐지 이력 확인 필요 | 다음 영업일 13시 이후 기준 | 공개 지연을 반영해야 함 | 보조 검증용, 다음날 pre-market 주 공급원 부적합 |
| OpenDART / Official free API | BS/IS/CF·공시·지분 | 무료 API key, 원문 이용조건 확인 | REST/XML | 주요 재무 API 2015년 이후 | 접수/서비스 갱신 | 원본 receipt와 정정 분리 시 조건부 | 재무 1차 출처, taxonomy·시각 처리 필요 |
| ECOS / Official free API | 금리·FX·물가·성장·유동성 | 무료 API, 통계별 권리 확인 | 공식 API | 통계표별 상이 | 일/월/분기 | 과거 vintage 완전성 미확인 | 거시 설명용 우선 |
| KOSIS / Official open data | 고용·물가·산업·성장 | 무료 API, 통계별 조건 | 공식 API | 통계표별 상이 | 월/분기 등 | 수정본·발표 시각 이력 미확인 | 발표 calendar·단위 정합성 필요 |
| FnSpace / Paid API | Consensus·forward EPS·revision 후보 | 유료; 공개 조건상 가입자 DB 구축 제한 | API | 상품별 과거/forecast 범위 | 상품별, 일별 후보 | Historical snapshot 계약 확인 | 별도 저장 허락 전 영속 파이프라인 제외 |
| DataGuide / Paid licensed | 재무·valuation·consensus·sector | 안내 기준 첫 계정 연 720만원, VAT 별도 | Excel Add-in 중심, 서버 API 별도 확인 | 상품 계약별 | 상품별 | PIT 추출·보관 범위 미확인 | unattended 서버 라이선스로 간주 금지 |
| SEIBRO / Official portal | 배당·권리·기업행위 일정 | 공개 열람과 자동 보관 권한 구분 | 해당 dataset의 공식 API 미확인 | 항목별 | 사건별 | 수정·효력 이력 검증 필요 | Portal scraping을 기본안으로 채택하지 않음 |
| Issuer IR / Official documents | Earnings·KPI·IR | 발행자별 문서 이용조건 | 통일 API 없음 | 기업별 | 발표별 | 원문 공개 증거 확보 시 조건부 | 선별 수동/허용 수집, 대량 crawling 금지 |
| Naver News Search / Free API | 뉴스 metadata·링크 | API quota/약관, 기사 본문 권리 별도 | 공식 API | 완전 역사 아카이브 아님 | 검색 시점 | 검색 결과를 과거 corpus로 가정 금지 | metadata 우선, 전문 저장·LLM 전송 별도 승인 |
| FRED / ALFRED / Public API | 해외 macro·vintage 보조 | Series별 제3자 권리 포함 | 공식 API | Series별 상이 | 일/월 등 | ALFRED real-time period 지원 | 한국 원천 통계 대체 아님 |

근거: [KRX 데이터 설명](https://openapi.krx.co.kr/contents/OPP/INFO/service/OPPINFO004.cmd), [KRX 이용 안내](https://openapi.krx.co.kr/contents/OPP/INFO/OPPINFO002.jsp), [금융위 주식시세](https://www.data.go.kr/data/15094808/openapi.do), [KIS 공식 Sample](https://github.com/koreainvestment/open-trading-api).

KRX 조사 기준 key당 일 10,000회 및 인증키 갱신 조건, 금융위 개발 quota 등은 현재 계정의 실제 한도로 재확인한다. 금융위 페이지의 포괄적인 실시간 표현보다 상세한 다음 영업일 13시 이후 갱신 설명을 운영 판단에 우선했다.

재무 근거: [DART 전체 재무제표](https://opendart.fss.or.kr/guide/detail.do?apiGrpCd=DS003&apiId=2019020), [DART 공시 검색](https://opendart.fss.or.kr/guide/detail.do?apiGrpCd=DS001&apiId=2019001). 검색의 last_reprt_at=N과 receipt ID로 정정 관계를 보존하되, 이것만으로 모든 과거 PIT가 완성되지는 않는다.

거시 근거: [ECOS](https://ecos.bok.or.kr/api/), [KOSIS](https://kosis.kr/openapi/), [ALFRED real-time period](https://fred.stlouisfed.org/docs/api/fred/realtime_period.html).

유료 데이터 근거: [FnSpace 상품·조건](https://fnspace2.fnguide.com/DataMart/MartList?c=C0013), [DataGuide 이용·요금](https://help-dataguide.fnguide.com/ko/articles/이용-및-요금-안내-48b18a4b). 별도 서면 허용 전 FnSpace를 개인 역사 DB 구축용으로 승인하지 않는다.

기타 근거: [SEIBRO](https://seibro.or.kr/websquare/control.jsp?menuNo=19&w2xPath=%2FIPORTAL%2Fuser%2Fcompany%2FBIP_CNTS01021V.xml), [Naver News API](https://developers.naver.com/docs/serviceapi/search/news/news.md).

## Data Gap 및 단계별 차단 조건

| 필요 데이터 | 권고 조합 | 미결 / 다음 검증 |
|---|---|---|
| Symbol·상장/폐지·거래정지·위험 상태 | KRX/KIS + 공식 공시 | 과거 상태·폐지 종목 포함 여부를 Phase 2에서 표본 검증 |
| OHLCV·거래대금·시총·지수 | KRX 역사 + KIS 운영, 금융위 보조 | 조정/원가격·시간·venue·입수 지연 |
| Trading calendar / limit 제약 | 공식 거래소·Broker 공지 | 휴장/임시 변경·종목별 tick/상한하한, current notice |
| Corporate action / dividend | DART/KSD/허가된 vendor | 권리락·주식수·현금·효력일·정정 이력 |
| Financial / valuation | DART + 시점 일치 시총 | CFS/OFS·TTM·계정 매핑·최초 공시 |
| Consensus / surprise | 명시적 라이선스 vendor | PIT snapshot과 영구 저장권, 무료 대체 가정 금지 |
| Sector / industry | 허가된 분류 또는 버전 있는 자체 매핑 | 과거 분류와 구성 변경 |
| Macro / foreign flow | ECOS/KOSIS/KRX | 세부 series·foreign flow API·vintage 확보 |
| News / ownership / calendar | DART·IR·허가된 news metadata | 원문 권리·일정 변경 시점·공시 지연 |

비공식 wrapper는 API 안정성이나 거래소 데이터 사용권을 부여하지 않는다. pykrx/yfinance류를 핵심 운영 의존성으로 확정하지 않는다.

## 저장 승인 체크리스트

공급자·endpoint·계약 버전·허용 목적·보관기간·재배포·LLM 전달·삭제 의무·quota·비용·지원 채널을 DataSourcePolicy로 기록한다. UNKNOWN 권한은 영구 수집 승인으로 취급하지 않는다. Phase 1은 접속 기반만 만들며 유료 계약·데이터 수집은 범위 밖이다.
