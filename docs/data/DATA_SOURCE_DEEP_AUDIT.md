# Data Source Deep Audit / Market Data Gate

> Subsequent evidence (2026-09-14): an authenticated bounded KRX sample was reviewed in [KRX_SAMPLE_AUDIT_RESULT](KRX_SAMPLE_AUDIT_RESULT.md). It changes `COVERAGE_GATE` from `NOT_TESTED` to `CONDITIONAL_PASS` and establishes `KRX_MARKET_CORE_GATE=CONDITIONAL_PASS`; it does not replace this full-audit baseline or change `MARKET_DATA_GATE=NO_GO`.

## Decision and scope

`MARKET_DATA_GATE=NO_GO` — 공급 후보와 설계는 정리되었지만, 한국 주식 전체 역사 연구용 수집을 승인할 증거는 아직 부족하다. NO_GO는 데이터 취득 불가능의 단정이 아니라 **필수 이력·권리 검증 전 구현 진입 보류**다. 문서 PR 승인은 데이터 사용계약 승인이나 Phase 2 구현 승인이 아니다.

- 조사 기준일: 2026-09-13. 공식 baseline: `b12c78b245ffea6f6d52f9c3a974f262ba184d68`와 main이 동일함을 확인했다.
- Phase 1은 PASS / CLOSED 상태로 유지한다. 이 데이터 Gate는 독립 판정이다.
- 대상: KOSPI/KOSDAQ 주식, Daily 우선, 최소 역사 검증 기준 2018-01-01. 더 이른 warmup 필요기간은 전략 정의 시 별도 지정한다.
- 공개 공식 문서·공식 API 명세·공급자 약관·공개 화면을 검토했다. 인증 API 데이터 표본, 2018년 전 종목 대조, 원문 정정 체인 다운로드는 수행하지 않았다. 데이터가 없다는 뜻과 이번 감사에서 검증되지 않았다는 뜻을 구분한다.
- 코드, dependency, lockfile, CI, DB, migration, deployment 변경 없음. API 신청·가입·결제·scraping·KIS API 호출 없음.
- 기존 [Phase 0 catalog](../phase0/DATA_SOURCE_CATALOG.md), [Backtest](../phase0/BACKTESTING_DESIGN.md), [DB 경계](../phase0/DATABASE_MODEL.md)를 구체화한다. Phase 1 acceptance의 PR #3 병합 전 표현은 과거 문서 잔여 문구이며, 이 감사에서는 승인된 main SHA를 기준으로 한다. 기존 문서는 재작성하지 않는다.

## Evidence standard

| 표기 | 의미 |
|---|---|
| VERIFIED_DOC | 공식 공개 문서 또는 실제 렌더링된 명세에서 확인; 데이터 전수 품질 검증과 다름 |
| OBSERVED_UI | 공개 화면의 기능·필드 확인; 역사 전체/자동수집 권한 증거가 아님 |
| PROPOSED_POLICY | Richman이 채택할 설계안; 공급자가 보장하는 내용이 아님 |
| UNKNOWN | 명확한 근거 또는 실행 증거 없음; PASS 금지 |
| PASS | 해당 범위의 필수 증거 충족. Storage PASS는 설계 검토에 한정 |
| CONDITIONAL | 후보는 있으나 명시한 확인/승인/표본 증거 필요; 사용 승인 아님 |
| FAIL | 특정 경로가 필수 요구와 충돌하거나 해당 범위에 사용 불가 |

종합 PASS에는 필수 가격·Universe·기업행위·calendar·권리 Gate가 모두 필요하다. CONDITIONAL_PASS는 남은 항목을 제외해도 성립하는 축소 scope가 **별도 승인**된 때만 가능하다. 이번에는 최소 가격 데이터셋 자체의 장기 보관권한과 폐지 포함 완전성이 미결이므로 NO_GO다. Sector/macro가 부가 기능이라는 이유로 필수 가격/권리 미결을 가리지 않는다.

## Recommended source stack

| 데이터 | 1순위 후보 | 보조/대체 | 이번 결정 |
|---|---|---|---|
| 현재/과거 종목과 Daily OHLCV | KRX Open API KOSPI/KOSDAQ 기본정보·일별매매 | KRX 허가된 역사 납품; KIND 사건 교차검증 | 조건부 선정, 취득 승인 아님 |
| 폐지·정지·시장 이전·종목 변경 | KRX 역사 master + KIND 공시 + OpenDART 거래소공시 | 해당 이력과 이용권한을 명시한 licensed vendor | 전 종목 완전성 미확정 |
| 기업행위 | KIND 효력 공지 + DART 접수 원문 | KSD/SEIBRO 또는 licensed action feed는 후속 계약 후보 | 사건과 가격조정 의미 검증 필요 |
| 거래일/세션 | KRX 공식 연도별 운영 공지와 예외 공지 | Broker 공식 전달 공지, 허가된 거래일 파일 | calendar 파일과 예외 원문 대조 전 미승인 |
| 업종 이력 | effective-date가 있는 KRX 분류 납품 후보 | 서면 보관권 있는 vendor | 현재 분류의 소급 사용 금지 |
| 재무 | OpenDART list + receipt별 document/XBRL | 공급자가 보장하는 as-reported PIT feed | 연도별 전체재무 API 단독 PIT 금지 |
| valuation | PIT 재무와 같은 시점의 원가격/주식수로 직접 계산 | 정의와 vintage가 있는 공급지표, 비교용 | PIT·주식수·회계범위 Gate 종속 |
| 거시 | ECOS + 작성기관 공표일정/발표 원문 | 작성기관 통계, vintage 계약 feed | revised series를 PIT라고 부르지 않음 |

금융위 주식시세는 독립 원천이 아니라 KRX 연계 데이터다. 원천이 같은 두 서비스가 일치해도 독립적 정확성 검증이 되지는 않는다. KIS는 브로커 조회 관점 보조 후보이며 완전 역사 DB 대체로 선정하지 않는다.

## KRX: history, fields and automation

서비스 목록은 유가증권·코스닥 일별매매 및 종목기본정보의 시작을 2010-01-04로 명시한다. 2018년은 공시된 제공 범위 안이지만, 이것만으로 당시 폐지 예정 종목·장기정지 종목의 누락 없는 재현을 보증하지 않는다. [S01]

유가증권 일별매매 공개 출력 명세에서 날짜, 종목, 시장, OHLC, 거래량·거래대금, 시총·상장주식수 필드를 확인했다. 기본정보는 표준/단축코드·상장일·시장·증권/주식종류를 제공한다. 필드의 가격조정 의미·상장폐지일·과거 상태변경 체인은 별도 계약/데이터 확인이 필요하다. [S02][S03]

| Daily 필드 | 공식 출력명 | 검증 요구 |
|---|---|---|
| Date / identifier | BAS_DD / ISU_CD | 기본정보의 동명 코드와 의미·길이 대조, 문자열 유지 |
| Open / High / Low / Close | TDD_OPNPRC / TDD_HGPRC / TDD_LWPRC / TDD_CLSPRC | 원가격 여부, 정지 시 0/공백 표현 확인 |
| Volume / trading value | ACC_TRDVOL / ACC_TRDVAL | 주/원 단위, venue/session 합산 범위 확인 |
| Market cap / listed shares | MKTCAP / LIST_SHRS | 보통주/우선주 범위, 자기주식, 기준시각 확인 |
| Market / board segment | MKT_NM / SECT_TP_NM | 소속부는 산업 sector와 다름 |

코스닥 서비스 존재와 시작일은 [S01]로 확인했다. 위 필드표는 실제 확인한 **유가증권** 명세다. 코스닥 필드 parity는 인증 표본 및 해당 명세와 대조하는 수용 조건으로 남긴다. 최초 공개 시각, 당일 확정 여부, 재수정 cutoff, bulk archive와 폐지 가격 완전성은 UNKNOWN이다. Daily이므로 임의로 당일 16시 확정이라고 가정하지 않는다.

2018-01-01은 신정 비거래일이다. 질문은 그 날짜의 주가 행을 찾는 것이 아니라, 직전 유효 상태와 그 사이 효력 사건으로 그날 존재한 증권 집합을 복원하는 것이다. 상장 증권 집합과 주문 가능 집합을 분리한다. 연도별 calendar 증거를 확보하기 전 첫/마지막 세션 시각은 확정하지 않는다. 상세 복원 규칙은 [Survivorship](SURVIVORSHIP_POLICY.md).

## KIND / DART 사건 coverage

KIND 공개 관리종목 화면에서 지정일·지정사유와 거래정지·상장폐지현황 메뉴를 확인했다. 현재 화면 목록을 전체 과거 지정/해제 이벤트의 원장으로 취급할 수 없다. 상장법인 목록도 증권별 역사 Universe의 대체가 아니다. 포털 Excel 버튼은 unattended bulk download 허가가 아니다. [S05]

OpenDART 검색은 거래소공시와 시장조치/안내 유형도 다룬다. 하지만 KIND 전 사건과 완전히 일치한다는 보장은 확인하지 못했다. receipt별 원문으로 사건 내용을 교차 확인하되 제공경로 간 중복을 제거하고, 공시일·효력일을 분리한다. [S06][S08]

## Financials and corrections

전체재무 API는 2015년 이후, 사업연도·보고서 코드·CFS/OFS로 요청한다. 응답의 receipt ID는 provenance에 유용하나 요청에 vintage selector가 없으므로 과거 최초값 복원 기능으로 인정하지 않는다. 검색의 전체 제출본 옵션과 receipt별 원문/XBRL을 결합하는 경로가 후보이다. [S06][S07][S08][S09]

PIT 정책의 핵심은 기간말이 아니라 실제 이용 가능 시각이다. 접수일만 확인되면 다음 확인된 KRX 세션부터 허용하는 보수적 규칙을 사용한다. 날짜 지연만으로 이미 수정된 값을 최초값으로 되돌릴 수는 없다. receipt별 과거 원문이 검증되지 않으면 historical PIT로 사용하지 않는다. [POINT_IN_TIME_POLICY](POINT_IN_TIME_POLICY.md)에 정정·철회·동일일 순서·현시점 수정된 과거 비교열의 처리까지 정의한다.

## KIS as a supplementary source, not historical authority

공식 일별 차트 sample은 호출당 최대 100건, 원/수정주가 옵션, KRX/NXT/통합 시장 선택을 명시한다. 최대 100건은 전체 history 길이가 아니다. 조회 시작일·폐지 종목·조정 사건과 anchor·재작성·역사 거래대금/시총 범위는 확인되지 않았다. [S11]

종목정보파일은 조회/매매 가능한 종목을 안내하는 운영용 목록이다. 버전 아카이브 보증이 없어 현재 master로 2018년을 구성하지 않는다. 포털에 2026-09-09 KRX/NXT 제도 변경 공지가 있어 venue/session 정의를 효력일별 확인해야 한다. 제목만으로 변경된 거래시간을 추정하지 않는다. KIS quota/가격/보관·재배포 계약은 해당 계정과 최신 공식 문서 확인 전 UNKNOWN; 과거 숫자를 확정값으로 재사용하지 않는다. [S12][S13]

## Macro and sector limitations

Calendar의 구체 보조 증거로 삼성증권 공식 운영 안내는 2025-12-31 휴장과 2026-01-02 KRX 정규장 10:00–15:30을 안내한다. 이는 weekday/고정 개장시각으로는 부족하다는 사례이며, 거래소 원장이나 2018년 이후 전체 세션 검증을 대신하지 않는다. [S20] KRX 대표 홈페이지는 열람 시 2026-09-12 09:00부터 09-13 20:00까지 웹 서비스 점검을 안내했다. 이 접근 제한을 우회하지 않았으며, 연도별 거래소 공지 원문 대조는 미완으로 남긴다. [S21]

ECOS 공개 개발명세는 통계표·항목·조회·metadata 기능을 제공한다. 작성기관과 통계표/항목/주기별 수록기간을 확정해야 하며 전체 ECOS에 단일 시작연도는 없다. 현행 조회를 과거 vintage 서비스로 승인할 근거는 확인하지 못했다. [S14][S15]

| 후보 macro | 주기 설계 | 이용 시점 기준 | history / vintage 확인 과제 |
|---|---|---|---|
| 기준금리 | 결정 사건 + 일별 유효 값 | 결정 공개와 시행 시각 각각 | 시작일·변경 이력 대조 |
| 국채 금리 | 일별, 만기별 별도 series | 실제 게시/확정 후 | 원 작성기관, 만기·종가 정의 |
| CPI | 월별, 기준연도 고정 | 작성기관 발표 시각 | rebasing·원/계절조정·수정본 |
| FX | 일별 또는 월평균 분리 | 해당 fixing/게시 이후 | 통화쌍·단위·평균/종가 |
| GDP/성장 | 분기/연간 | 속보·잠정·확정별 공개 | revision과 기준년 개편 vintage |
| M2/유동성 | 월별, 평잔/말잔 분리 | 해당 공표 후 | 통계표 교체·개정 이력 |

정확한 series/item ID·최초/최종 제공일·발표시각 원문은 후속 evidence manifest에 반드시 기입해야 한다. 이 감사는 검증되지 않은 코드나 수록 시작일을 만들어 확정하지 않는다. macro PIT 미확인 지표는 descriptive research 전용이며 regime backtest input에서 제외한다.

KRX `SECT_TP_NM`은 소속부다. 이를 산업 업종코드로 사용하지 않는다. 산업분류 체계·변경 효력일·과거 회사별 mapping은 추가 근거가 필요하다. 과거 분류가 없으면 UNKNOWN bucket 또는 sector 기능 비활성화만 허용하며 현재 분류를 소급하지 않는다.

## License and operational rights

아래는 공개 문구에 대한 운영상 보수적 검토이지 법률 자문이 아니다. UNKNOWN은 무제한 허용도 전면 금지의 단정도 아니다. 서비스별 계약 문구와 권리자 확인이 우선한다.

| Source | API / download / rate / cost | 개인 연구·보관·가공 | 재배포·상업·자동화 경계 |
|---|---|---|---|
| KRX Open API | 승인 key, 1년 이용기간·갱신, key당 일 10,000 이하; 유료 역사 납품은 별도 | 비상업 이용; 로컬 snapshot·파생 연구지표·장기 보관의 구체 권한 확인 | 제3자 제공 및 계약 종료 뒤 이용 제한. 승인 API만, 우회/무단접근 금지. [S04] |
| KIND | 공개 포털; 자동화 quota·bulk 계약 UNKNOWN | 공개 열람과 개인 아카이브 권리 구분 | KRX Open API 허가를 KIND crawling 허가로 확장하지 않음. [S05] |
| OpenDART | 원칙 무료, key와 quota; 일반 제한 오류 기준 20,000 요청이나 계정별 차이 가능 | receipt 원문·다운로드 기능 확인; 장기 보관/원문 첨부 제3자 권리 별도 | 약관에 없는 권리는 관련 법률 적용, 무료는 무제한 재배포권 아님. [S07][S10] |
| ECOS | key 신청, 약관상 2년·갱신; 과호출 제한, 현재 수치 quota UNKNOWN | 가공 활용 취지; 장기 snapshot/작성기관별 제한 확인 | ECOS 출처 표시, 상업 제한 통계는 작성기관 승인 필요. [S14][S15] |
| 금융위 주식시세 | 무료; 개발 트래픽 10,000, 운영 증설 신청; 다음 영업일 13시 이후 갱신 | 공공누리 제4유형의 변경금지와 연구 가공의 허용범위 확인 필요 | 비상업·출처표시·변경금지, 무단 제3자 제공/재배포 제한. [S16] |
| KIS | 개인 API 계약 필요; quota/cost/retention 확인 미완 | 개인 연구 DB 구축·가공·long-term 권한 UNKNOWN | 코드 sample 라이선스로 시세 사용권을 대신하지 않음. [S11][S12] |
| FnSpace | 유료 상품과 라이선스별 호출량 | 공개 license에 가입자 DB 구축 제한 | 기본 구독으로 이 플랫폼의 persistent raw store 승인 불가; 별도 서면 계약 필요. [S17] |
| pykrx wrapper | 코드만 community OSS; 실제 원천 KRX/Naver | 데이터 권리는 원 공급자 | README가 scraping·차이 가능성을 명시. 핵심 pipeline 제외. [S18] |

개인 계정의 투자연구가 계약상 비상업 범위에 포함되는지는 권리자에게 구체 목적을 설명해 확인한다. 원문/시세를 private GitHub에 올리는 것도 외부 제공·보관 문제를 일으킬 수 있어 이 PR에는 공급 데이터가 없다. 클라우드 object storage·백업·LLM 전송은 각각 허용된 처리자/지역/목적인지 따로 승인한다.

## Required evidence before reopening the gate

| ID | 해소 과제 / 책임 | PASS 증거 |
|---|---|---|
| G01 | 사용자: KRX API·서비스 신청 및 권리 질의 | 자동조회, 비상업 개인 연구, 로컬/클라우드 보관, 파생지표, 백업, 계약 종료 후 재현 허용범위가 명시된 약관/회신 |
| G02 | 데이터 감사: historical master·폐지·정지 | 2018 기준일 및 이후 각 연도 경계의 전 종목 count/ID 대조, 모든 unmatched 분류와 미해결 0; 사건표본 통과 |
| G03 | 데이터 감사: OHLCV | 두 시장·폐지·정지·기업행위 표본의 전후 가격·거래량·금액·주식수와 venue/조정 정의 일치 |
| G04 | 데이터 감사: corporate action | 각 사건 유형 최소 1건, 당시 공지/효력/권리/주식수/현금 대조; 미지원 사건의 차단 정책 |
| G05 | 데이터 감사: calendar | 기간 전체 세션 목록 + 공식 연말/임시/특별세션 공지 매핑, 단순 weekday와 차이 대조 |
| G06 | 사용자/API 승인 후 재무 감사 | 두 시장·폐지기업·정정본·연결/별도·결산월 예외별 receipt 원문, 최초/정정 값과 공개 경계 재현 |
| G07 | 사용자/공급자: sector·macro vintage | 역사 분류/발표 vintage 확보, 또는 해당 기능을 제외하는 명시적 scope 승인 |
| G08 | 저장 설계 검증 | 동일 manifest checksum replay·권리 만료 차단·backup restore 계획 수용; 구현 후 실제 시험 필요 |

표본 통과만으로 전수 coverage를 보증하지 않는다. G02의 full membership 대조와 G03/G04의 분포·결측 감사를 함께 요구한다. 별도 read-only sample audit 승인을 받은 뒤 수행하며 이번에 loader를 구현하지 않는다.

## Gate verdict

| Gate | Verdict | 남은 핵심 증거 |
|---|---|---|
| HISTORICAL_UNIVERSE | CONDITIONAL | 2018 당시 membership와 모든 상태 이력 대조 |
| SURVIVORSHIP_CONTROL | CONDITIONAL | 폐지 master/OHLCV/terminal event 완전성 |
| OHLCV_SOURCE | CONDITIONAL | raw/venue/갱신·폐지 표본·이용권 |
| CORPORATE_ACTION | CONDITIONAL | 사건별 terms와 adjustment semantics |
| TRADING_CALENDAR | CONDITIONAL | 전체 기간 공식 session/예외 이력 |
| SECTOR_HISTORY | CONDITIONAL | effective-date가 있는 산업분류 |
| PIT_FINANCIALS | CONDITIONAL | receipt별 as-reported 원문과 이용가능시점 |
| RESTATEMENT_CONTROL | CONDITIONAL | 최초/정정/철회 원문 연결·순서 검증 |
| HISTORICAL_VALUATION | CONDITIONAL | PIT 재무·당시 주식수·회계범위 |
| MACRO_SOURCE | CONDITIONAL | series metadata와 release/vintage |
| LICENSE_REVIEW | CONDITIONAL | 장기 보관·가공·계약 종료·클라우드 권한 |
| STORAGE_STRATEGY | PASS | 설계 경계·manifest·권리 lifecycle 수립; 구현/복원 시험은 아님 |

`MARKET_DATA_GATE=NO_GO`. 기술 후보가 있다는 이유로 필수 미결을 CONDITIONAL_PASS로 바꾸지 않는다.

## User action required / paid service required

1. KRX Open API 약관과 서비스별 신청을 직접 검토한다. G01 질문을 권리자에게 문의할지는 별도 승인한다. 이 감사에서는 메시지를 보내지 않았다.
2. OpenDART/ECOS를 채택할 경우 인증키를 직접 신청·약관 동의한다. credential은 대화나 Git에 공유하지 않는다. 기존 승인 여부를 이 감사에서 조회하지 않았다.
3. 위 권리가 확보된 뒤 제한된 read-only 데이터 표본 검증을 승인한다. API key 발급만으로 Gate가 PASS가 되지 않는다.
4. 무료 경로의 공백이 확인될 경우 KRX 역사 납품 또는 licensed PIT/actions/sector 계약의 견적·샘플을 검토한다. 가입·결제·요금 한도 승인은 별도다.

`PAID_SERVICE_REQUIRED=NOT_YET_PROVEN`. 무료가 불가능하다는 증거 없이 필수 구매를 주장하지 않는다. 다만 완전한 폐지/기업행위·과거 sector/vintage·계약 종료 후 재사용권은 유료/별도 라이선스가 필요할 수 있는 영역이다. FnSpace 일반 구독은 DB 구축 요구와 충돌하여 현재 경로는 FAIL이며, 돈을 지불하면 해결된다고 가정하지 않는다.

## Recommended Phase 2 Scope

현재 구현 승인 범위는 0이다. G01–G05 및 해당 데이터셋의 수용 증거로 Gate를 다시 판정하고 사용자 승인 후에만 다음 최소 범위를 검토한다.

- 승인된 한 공급자의 Daily 원가격·종목 master·calendar ingestion. 두 시장의 검증된 기간만 manifest에 명시.
- 계약 확인된 로컬 immutable raw, 정규화 Parquet, checksum/catalog manifest. PostgreSQL을 필수 시계열 저장소로 만들지 않는다.
- 증권 식별자/효력일 계약, 중복·결측·정지·조정 혼동 방지 검증, 재실행/부분실패/quarantine 테스트.
- 라이선스·coverage가 미해결이면 합성 fixture만 사용하는 저장/검증 기반의 축소 Phase 2를 **별도로** 승인받을 수 있다. 이는 full market-data Gate PASS의 대안 표기가 아니다.
- 재무/PIT·valuation·sector·macro ingestion은 각 하위 Gate 이전 제외. Factor, ranking, backtest, broker, DB trading schema, production은 제외.

## Sources

공급자 문서의 표시일을 아래에 기록했다. 표시일 없는 것은 2026-09-13 열람일 기준이다. 공개 명세 검토와 인증 데이터 품질검증을 혼동하지 않는다. 본문은 요약·설계이며 원문을 대량 복제하지 않는다.

- S01. KRX, [서비스 목록](https://openapi.krx.co.kr/contents/OPP/INFO/service/OPPINFO004.cmd), 제공기간 설명.
- S02. KRX, [유가증권 일별매매정보](https://openapi.krx.co.kr/contents/OPP/USES/service/OPPUSES002_S2.cmd?BO_ID=JvJFzlAENzZlPBDNGAWC), 수정 2026-01-16, 렌더링 출력값 확인.
- S03. KRX, [유가증권 종목기본정보](https://openapi.krx.co.kr/contents/OPP/USES/service/OPPUSES002_S2.cmd?BO_ID=PiwgMdTwmsenXhmqqxuj), 수정 2026-01-16, 렌더링 출력값 확인.
- S04. KRX, [Open API 이용약관](https://openapi.krx.co.kr/contents/OPP/INFO/OPPINFO002.jsp), 시행 2025-12-26, 제5·6·8·10·11·12조. [이용방법](https://openapi.krx.co.kr/contents/OPP/INFO/OPPINFO003.jsp)도 참조.
- S05. KRX KIND, [관리종목·투자유의 메뉴](https://kind.krx.co.kr/investwarn/adminissue.do?method=searchAdminIssueList), [상장폐지현황](https://kind.krx.co.kr/investwarn/delcompany.do?method=searchDelCompanyMain), [거래정지](https://kind.krx.co.kr/investwarn/tradinghaltissue.do?method=searchTradingHaltIssueMain). 지정일/사유, 폐지 기간선택·Excel 기능 확인; 역사 전수·자동다운로드 권리 미검증.
- S06. 금융감독원, [공시검색](https://opendart.fss.or.kr/guide/detail.do?apiGrpCd=DS001&apiId=2019001), receipt/date·정정·철회 및 검색 계약.
- S07. 금융감독원, [단일회사 전체 재무제표](https://opendart.fss.or.kr/guide/detail.do?apiGrpCd=DS003&apiId=2019020), 2015년 이후와 회계 필드.
- S08. 금융감독원, [공시서류 원본파일](https://opendart.fss.or.kr/guide/detail.do?apiGrpCd=DS001&apiId=2019003), receipt별 ZIP.
- S09. 금융감독원, [재무제표 원본 XBRL](https://opendart.fss.or.kr/guide/detail.do?apiGrpCd=DS003&apiId=2019019), receipt/report 요청.
- S10. 금융감독원, [OpenDART 이용약관](https://opendart.fss.or.kr/intro/terms.do), 제10·11·16·19조. [재무정보 일괄다운로드](https://opendart.fss.or.kr/disclosureinfo/fnltt/dwld/main.do)는 기능 존재만 확인.
- S11. 한국투자증권, [공식 일별차트 sample](https://github.com/koreainvestment/open-trading-api/blob/main/examples_llm/domestic_stock/inquire_daily_itemchartprice/inquire_daily_itemchartprice.py), 열람 blob SHA `77f0eac28baba0c55a87ad05cc2aba67c12b73f6`; 실행하지 않음.
- S12. 한국투자증권, [개발자센터](https://apiportal.koreainvestment.com/intro), 2026-09-09 제도 변경 공지 제목; [FAQ](https://apiportal.koreainvestment.com/community/10000000-0000-0011-0000-000000000002) 동적 상세에서 현재 quota/계약 수치 미확보.
- S13. 한국투자증권, [종목정보파일](https://apiportal.koreainvestment.com/apiservice-category), 운영용 master 안내.
- S14. 한국은행, [ECOS Open API](https://ecos.bok.or.kr/api/#/), footer 경제통계 Open API 이용약관 modal 직접 열람. 서두 2014-11-07과 부칙 2020-11-05 병기; 부칙 및 현재 표시 문구 기준, 최신 계약 확인 필요.
- S15. 한국은행, [ECOS 개발 명세서](https://ecos.bok.or.kr/api/#/DevGuide/DevSpeciflcation), 공개 서비스/오류 계약; [통계공표일정](https://www.bok.or.kr/portal/stats/statsPublictSchdul/listCldr.do?menuNo=200775)을 발표 증거 탐색 출발점으로 확인. 역사별 발표 원문을 수집했다는 뜻이 아님.
- S16. 금융위원회, [주식시세정보](https://www.data.go.kr/data/15094808/openapi.do), 수정 2026-09-07, 지연 갱신과 공공누리 제4유형/재배포 제한.
- S17. FnGuide, [FnSpace Data Mart와 License 보기](https://fnspace2.fnguide.com/DataMart/MartList?c=C0013), 유료 상품 및 가입자 DB 구축 제한.
- S18. pykrx maintainers, [README](https://github.com/sharebook-kr/pykrx/blob/master/README.md), 열람 blob SHA `6faf97faa7867400f809575474061b167630d53e`; wrapper 자체의 설명이며 금융 원천은 아님.
- S19. Apache Software Foundation, [Parquet overview](https://parquet.apache.org/docs/overview/), 표시 수정 2025-11-12. 파일 형식 근거이며 데이터 권리 근거 아님.
- S20. 삼성증권, [2025년 연말·2026년 연초 시장운영 안내](https://www.samsungpop.com/ux/kor/customer/notice/notice/noticeViewContent.do?MenuSeqNo=23456), broker의 공식 고객 운영 안내. 거래소 원문과 구분하는 calendar 보조 증거.
- S21. KRX, [대표 홈페이지](https://www.krx.co.kr/), 열람 시 2026-09-12~13 점검 안내 표시. 미확인 역사 문서를 확인했다고 주장하지 않음.

관련 정책: [Decision matrix](DATA_SOURCE_DECISION_MATRIX.md) · [PIT](POINT_IN_TIME_POLICY.md) · [Survivorship](SURVIVORSHIP_POLICY.md) · [Corporate actions](CORPORATE_ACTION_POLICY.md) · [Storage](DATA_STORAGE_STRATEGY.md) · [Lineage](DATA_LINEAGE_POLICY.md).
