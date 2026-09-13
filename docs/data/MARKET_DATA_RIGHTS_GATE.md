# Market Data Access & Rights Verification Gate

Role: Quant Data Licensing / Market Data Access Auditor

검토일: 2026-09-13. 기준 main: `a6e39b626541e25466ac05a866fc87830339a9e4`.
`PHASE_1_CLOSED=PASS`, `MARKET_DATA_GATE=NO_GO` 유지.

## Decision

`MARKET_DATA_ACCESS_RIGHTS_GATE=NO_GO`.

개인 연구·투자 목적의 허용 근거는 확보했다. 그러나 Richman이 요구하는 저장·가공·백업·장기 재현 전체 경로의 권리는 아직 확인되지 않았다. 특히 종료 후 원천정보를 이용하는 backtest는 현행 KRX 공개약관과 충돌한다. 인증키 발급만으로 이 문제가 해소되지 않는다.

이번 결과는 기술 프로젝트의 이용권 수용 판단이며 법률 자문이 아니다. 원천별/사용목적별 허용범위와 실제 계정 승인을 구분한다. 기존 [Deep Audit](DATA_SOURCE_DEEP_AUDIT.md), [Decision Matrix](DATA_SOURCE_DECISION_MATRIX.md), [Storage](DATA_STORAGE_STRATEGY.md), [PIT](POINT_IN_TIME_POLICY.md)의 의미를 바꾸지 않고 아래 확인 근거를 추가한다.

## Evidence register

모든 링크는 공식 자료다. 표시된 시행일/수정일과 이번 열람일을 구분한다. 공개 화면을 읽었으며 로그인 후 약관/승인 상태는 확인하지 않았다. `ACCOUNT_FLOW` 증거는 없다. 날짜 표시 없는 FAQ 답변은 열람일 기준이다.

| ID | Type | Source / 검토 범위 |
|---|---|---|
| K01 | EXPLICIT_TERMS | [KRX 국문 약관](https://openapi.krx.co.kr/contents/OPP/INFO/OPPINFO002.jsp), 시행 2025-12-26; 제3~12조 |
| K02 | OFFICIAL_FAQ | [KRX FAQ](https://openapi.krx.co.kr/contents/OPP/COMM/faq/OPPCOMM004.cmd), 공개 UI의 목적·비용·갱신·429·갱신시각·수정주가 답변 열람 |
| K03 | OFFICIAL_FAQ | [서비스 이용방법](https://openapi.krx.co.kr/contents/OPP/INFO/OPPINFO003.jsp), 공개 절차 안내와 메뉴 |
| K04 | OFFICIAL_API_DOC | [서비스 목록](https://openapi.krx.co.kr/contents/OPP/INFO/service/OPPINFO004.cmd), 네 대상 서비스와 역사 조회 범위 |
| K05 | OFFICIAL_API_DOC | [유가증권 종목기본정보](https://openapi.krx.co.kr/contents/OPP/USES/service/OPPUSES002_S2.cmd?BO_ID=PiwgMdTwmsenXhmqqxuj), 수정 2026-01-16 |
| K06 | OFFICIAL_API_DOC | [코스닥 종목기본정보](https://openapi.krx.co.kr/contents/OPP/USES/service/OPPUSES002_S2.cmd?BO_ID=CifLHplnUFMgpHIMMPXs), 수정 2026-01-16 |
| K07 | OFFICIAL_API_DOC | [유가증권 일별매매정보](https://openapi.krx.co.kr/contents/OPP/USES/service/OPPUSES002_S2.cmd?BO_ID=JvJFzlAENzZlPBDNGAWC), 수정 2026-01-16 |
| K08 | OFFICIAL_API_DOC | [코스닥 일별매매정보](https://openapi.krx.co.kr/contents/OPP/USES/service/OPPUSES002_S2.cmd?BO_ID=hZjGpkllgCBCWqeTsYFj), 수정 2026-01-16 |
| K09 | OFFICIAL_FAQ | [데이터 라이센스 안내](https://openapi.krx.co.kr/contents/OPP/DATA/OPPDATA004.jsp), 정보상품 계약 종류. Open API 무료 이용권과 구분 |
| K10 | EXPLICIT_TERMS | [연결된 정보이용정책 PDF](https://data.krx.co.kr/inc/datasale/Market%20Data%20Usage%20Polices_ko.pdf), 문서일 2024-01-01; 코스콤 계약 범위와 비조회형 실시간정보 조항. Richman 적용 확정 아님 |
| K11 | OFFICIAL_FAQ | [공개 로그인 화면](https://openapi.krx.co.kr/contents/OPP/COMS/client/OPPCOMS001.cmd), 로그인·본인인증 필요 경계만 관찰 |
| D01 | EXPLICIT_TERMS | [OpenDART 이용약관](https://opendart.fss.or.kr/intro/terms.do), 시행 2020-01-21; 개인 신청·API 이용·요금·저작권·해지 |
| D02 | OFFICIAL_API_DOC | [접수 원문 ZIP](https://opendart.fss.or.kr/guide/detail.do?apiGrpCd=DS001&apiId=2019003) 및 [XBRL ZIP](https://opendart.fss.or.kr/guide/detail.do?apiGrpCd=DS003&apiId=2019019) 다운로드 명세 |
| D03 | OFFICIAL_API_DOC | [공시 검색](https://opendart.fss.or.kr/guide/detail.do?apiGrpCd=DS001&apiId=2019001), 전체 제출본/최종본 선택 |
| E01 | EXPLICIT_TERMS | [ECOS Open API](https://ecos.bok.or.kr/api/#/) footer의 경제통계 Open API 이용약관. 서두 2014-11-07, 부칙 2020-11-05 표시; 제2~8·12조 |
| E02 | EXPLICIT_TERMS | [ECOS](https://ecos.bok.or.kr/#/) footer의 통계정보이용지침 전체 공개 modal |
| E03 | OFFICIAL_FAQ | [이용지침 변경 공지](https://ecos.bok.or.kr/#/CustomerSupport/Notice/0000003136), 게시 2026-06-15 / 시행 2026-06-17 |
| E04 | OFFICIAL_API_DOC | [ECOS 개발명세](https://ecos.bok.or.kr/api/#/DevGuide/DevSpeciflcation), 요청·항목·통계 metadata |

KRX footer 법적고지 링크는 조회 시 404였다. K10이 안내하는 코스콤 최신 정책 URL도 열람에 실패했다. 따라서 K10을 최신 전체 정책 또는 무료 API에 자동 적용되는 계약으로 제시하지 않는다. 로그인 뒤 추가 조건, 비공개 회신, 별도 계약은 모두 미확보다.

## KRX findings and contractual boundaries

K01은 승인·이용기간·호출량·비상업 목적·원천정보 외부 제공·종료 후 이용을 규율한다. 이용기간은 1년, 연장신청 가능이며 일일 key 한도는 10,000회다. 제6조의 왜곡/변조 금지와 제12조의 가공정보 면책을 함께 읽어야 한다. 면책을 포괄적 가공 허가로 해석하지 않는다.

제11조는 제3자 제공과 계약 종료 후 정보 이용을 제한한다. **이용 금지와 보관/삭제 의무는 같은 문구가 아니다.** 종료 후 재실행은 PROHIBITED이나, 비사용 보관·백업의 삭제 범위/기한은 확인이 필요하다. [K01](https://openapi.krx.co.kr/contents/OPP/INFO/OPPINFO002.jsp)

K02는 개인 연구·투자를 비상업적 목적에 포함한다. 광고·유료 기능 없는 가공 화면은 출처표시 조건으로 안내되지만 원천 공유는 허용하지 않는다. 무료 서비스이고 갱신은 자동이 아니다. [K02](https://openapi.krx.co.kr/contents/OPP/COMM/faq/OPPCOMM004.cmd)

공식 안내상 인증키 승인과 서비스별 활용 승인 두 단계가 필요하다. 사용자 계정의 두 승인 상태는 UNKNOWN이다. [K03](https://openapi.krx.co.kr/contents/OPP/INFO/OPPINFO003.jsp)

K09/K10은 계약상품과 실시간 비조회형 이용을 다룬다. 그 요금·신고·재분배 허용을 무료 Daily API에 자동 전용하지 않는다. 향후 자동 실거래·지수 생성의 적용범위는 질의 Q7 대상이며, 지금 유료 계약이 필수라는 근거로 쓰지 않는다.

## Supplement to prior coverage uncertainty

K02는 Open API 가격이 단순주가이며, 전일 자료를 익영업일 오전 8시에 갱신한다고 안내한다. 이는 기존 감사의 조정기준·갱신시각 UNKNOWN에 대한 **문서 근거 보완**이다. 실제 기업행위·정지·폐지 응답의 전수 품질 PASS는 아니다. 수정주가를 보기 위해 Marketplace 화면을 자동수집하지 않는다.

K04~K08의 네 서비스는 2010-01-04 이후 제공을 안내한다. 개별 서비스의 역사 조회 가능 설명과 전체 historical membership 완전성을 구분한다. 그 이후에도 삭제/정정·미수록 여부는 Sample Audit에서 검증할 사항이다.

## KRX acceptance

PASS는 명시한 좁은 범위의 증거 충족, CONDITIONAL은 미결 해소 필요, FAIL은 현 요구와 명시적 충돌, UNKNOWN은 계정 등 증거 부재다. 아래 권리와 실제 접근 승인을 합쳐야 사용할 수 있다.

| Gate | Verdict | Evidence / reason |
|---|---|---|
| KRX_ACCOUNT_READY | UNKNOWN | K11; 로그인하지 않음 |
| KRX_API_APPLICATION_READY | CONDITIONAL | K03·K05~K08; 공개 절차 확인, 실제 신청 조건 미확인 |
| KRX_API_ACCESS_APPROVED | UNKNOWN | 인증키/네 API 승인 증거 없음 |
| KRX_PERSONAL_RESEARCH_RIGHT | PASS | K02; 목적 범위 한정, 저장·실행 승인 아님 |
| KRX_AUTOMATION_RIGHT | CONDITIONAL | Matrix A01~A05; API 기본 접근과 운영 수집 방식 분리 |
| KRX_LOCAL_STORAGE_RIGHT | CONDITIONAL | S01 / Q2 |
| KRX_CLOUD_STORAGE_RIGHT | CONDITIONAL | S02~S04 / Q3 |
| KRX_LONG_TERM_RETENTION_RIGHT | CONDITIONAL | R01·R05 / Q5 |
| KRX_BACKUP_RIGHT | CONDITIONAL | R02~R04 / Q4 |
| KRX_TRANSFORMATION_RIGHT | CONDITIONAL | T01~T06 / Q2 |
| KRX_DERIVED_DATA_RIGHT | CONDITIONAL | T03~T05 / Q2 |
| KRX_BACKTEST_RIGHT | CONDITIONAL | P04 / Q2·Q5; stored dataset 경로 전체 |
| KRX_POST_TERMINATION_RETENTION_RIGHT | CONDITIONAL | X01~X02·X04~X05 / Q6 |
| KRX_POST_TERMINATION_BACKTEST_RIGHT | FAIL | X03; K01 제11조③ |

상세 개별 판정과 Evidence Type은 [Data Rights Matrix](DATA_RIGHTS_MATRIX.md)에 있다.

```text
KRX_ACCESS_GATE=NO_GO
STORAGE_RIGHTS=CONDITIONAL
AUTOMATION_RIGHTS=CONDITIONAL
TRANSFORMATION_RIGHTS=CONDITIONAL
RETENTION_RIGHTS=CONDITIONAL
POST_TERMINATION_RIGHTS=FAIL
OPENDART_READINESS=CONDITIONAL
ECOS_READINESS=CONDITIONAL
RIGHTS_GATE=NO_GO
COVERAGE_GATE=NOT_TESTED
MARKET_DATA_ACCESS_RIGHTS_GATE=NO_GO
MARKET_DATA_GATE=NO_GO
PAID_SERVICE_REQUIRED=NOT_YET_PROVEN
```

RIGHTS 요약값은 우선 대상 KRX 네 서비스의 Richman 사용 전체 경로다. POST_TERMINATION FAIL은 모든 저장이 금지라는 뜻이 아니라 필요한 재실행 권리의 충돌 때문이다. COVERAGE_GATE는 이번 작업에서 시험하지 않았으며 기존 coverage 하위 CONDITIONAL을 유지한다.

## Secondary sources and application priority

| Source | Priority | 판단 |
|---|---|---|
| KRX | APPLY_NOW | 사용자 주도로 계정/신청 가능 여부와 권리 회신 확보 가치 있음. 이미 승인됐다면 재신청 대신 비민감 상태만 확인 |
| OpenDART | APPLY_LATER | 공개 계약/다운로드 경로 확인. KRX 우선 해소 후 재무 원문 권리 질의·신청 |
| ECOS | APPLY_LATER | 작성기관별 권리와 보존 조건 확인 후 신청 |
| KIS | APPLY_LATER | 이번 데이터 권리 Gate에는 불필요. 향후 Broker Gate에서 별도 승인 |

현재 DO_NOT_APPLY로 영구 배제하는 네 서비스는 없다. APPLY_NOW는 Work의 자동 신청·동의 권한이 아니다. 무료 권리 확인 전에 유료 서비스 추천/가입을 진행하지 않는다.

OpenDART는 개인 신청과 API 이용·원문 다운로드를 안내하지만, 모든 첨부의 장기 보존/재배포 권리가 포괄적으로 확정된 것은 아니다. ECOS는 한국은행 작성분의 이용·가공·재배포와 타 기관 작성분을 구분한다. 세부 판정은 [Secondary matrix](DATA_RIGHTS_MATRIX.md#secondary-sources)에 기록했다.

## Unresolved free-source gaps

| Gap | 이번 상태 | 무료 경로가 공식적으로 불충분하다고 확인될 때만 |
|---|---|---|
| Historical Universe | 전수 미검증 | PAID_DATA_CANDIDATE_REQUIRED |
| Delisted price history | 표본/coverage 미검증 | PAID_DATA_CANDIDATE_REQUIRED |
| Corporate Action history | 완전 feed·권리 미확정 | PAID_DATA_CANDIDATE_REQUIRED |
| Historical Sector | vintage 공급 미확정 | PAID_DATA_CANDIDATE_REQUIRED |
| PIT financials | 원문 vintage·보존권 미검증 | PAID_DATA_CANDIDATE_REQUIRED |
| Restatement chain | 최초/정정 연결 완전성 미검증 | PAID_DATA_CANDIDATE_REQUIRED |

오른쪽은 조건부 후속 분류 규칙이며 **현재 유료 필요 판정이 아니다**. 별도 계약도 해당 gap과 보존권을 실제 해결하는지 검토해야 한다.

## Required next action and stop

사용자 실행 순서·화면·비용·credential 생성 여부·회신 항목은 [KRX Access Checklist](KRX_ACCESS_CHECKLIST.md)에 있다. 이번에는 공개 로그인 경계에서 계정 작업을 멈췄고, 제공자에게 메시지를 보내지 않았다.

권리 회신을 받은 뒤에도 [Sample Audit Plan](SAMPLE_AUDIT_PLAN.md)은 별도 승인 전 비활성 상태다. 저장/장기보존/종료 후 권리 및 수집 제한을 해소하기 전 실행하지 않는다. 사용자에게 종료 후 재실행 요구를 포기하라고 전제하지 않으며, 이를 바꾸려면 명시적 요구사항 변경이 필요하다.

코드·API client·loader·dependency·CI·DB·migration·deployment 변경, 인증 데이터 조회, 대량 다운로드, scraping, 신청/본인인증/동의/결제는 수행하지 않았다. 문서 PR까지만 작성하고 merge 승인을 기다린다.
