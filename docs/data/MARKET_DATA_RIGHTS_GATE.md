# Market Data Access & Rights Verification Gate

Role: Quant Data Rights Rebaseline Auditor

재검토일: 2026-09-14. 기준 main: `c598a3aec13bff87a85e938ad2ca722e0b8bf314`.
`PHASE_1_STATUS=PASS`, `PHASE_1_CLOSED=PASS`, `MARKET_DATA_GATE=NO_GO` 유지.

## Decision

`KRX_ACTIVE_TERM_RIGHTS_GATE=PASS`, `MARKET_DATA_ACCESS_RIGHTS_GATE=CONDITIONAL_PASS`.

계정 접근, 인증키 신청 승인·발급과 공식 KRX 회신/계정 조건을 확인한 사용자 증거가 추가됐다. 유효한 계약을 끊김 없이 유지하는 동안 개인 비상업 연구·투자, 자동 수집, 본인 전용 Local/Cloud 저장, 변환·파생, 백업, 장기 연구와 반복 Backtest 요구는 충족한다. 다만 계약 종료 시 원천 및 해당 권리에 종속된 가공 데이터 삭제가 원칙이며, 종료 후 기존 데이터의 Backtest 재사용 권리는 없다.

따라서 active-term 권리는 PASS지만 영구 재사용권이 없으므로 전체 Access Rights Gate는 CONDITIONAL_PASS다. Historical universe, delisted coverage, corporate action, price semantics, completeness는 API로 시험하지 않았으므로 `COVERAGE_GATE=NOT_TESTED`, `MARKET_DATA_GATE=NO_GO`를 유지한다.

이번 결과는 기술 프로젝트의 이용권 수용 판단이며 법률 자문이 아니다. 원천별/사용목적별 허용범위와 실제 계정 승인을 구분한다. 기존 [Deep Audit](DATA_SOURCE_DEEP_AUDIT.md), [Decision Matrix](DATA_SOURCE_DECISION_MATRIX.md), [Storage](DATA_STORAGE_STRATEGY.md), [PIT](POINT_IN_TIME_POLICY.md)의 의미를 바꾸지 않고 아래 확인 근거를 추가한다.

## Evidence register

K01~E04는 공식 공개 자료다. U01/U02는 사용자가 공식 KRX 계정 흐름과 회신/계정 조건에서 확보해 비밀·개인식별정보를 제거하여 전달한 증거다. Work는 원문 계정에 로그인하거나 회신 원본을 저장하지 않았으며, 인증키·계정·이메일 주소는 문서화하지 않는다. 날짜 표시 없는 FAQ 답변은 최초 검토일 기준이다.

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
| U01 | ACCOUNT_FLOW | 사용자 제공 sanitized 상태 증거: KRX 계정 접근, Open API 인증키 신청 승인, 인증키 발급, 대상 API 접근 승인 완료. Credential·계정 식별정보 미수집 |
| U02 | OFFICIAL_WRITTEN_CONFIRMATION | 사용자 제공 sanitized 공식 KRX 회신/계정 조건: active-term 저장·백업·변환·파생·반복 Backtest 허용, 제3자 배포 금지, 연속 갱신 조건, 종료 시 삭제 및 종료 후 이용 금지 |
| D01 | EXPLICIT_TERMS | [OpenDART 이용약관](https://opendart.fss.or.kr/intro/terms.do), 시행 2020-01-21; 개인 신청·API 이용·요금·저작권·해지 |
| D02 | OFFICIAL_API_DOC | [접수 원문 ZIP](https://opendart.fss.or.kr/guide/detail.do?apiGrpCd=DS001&apiId=2019003) 및 [XBRL ZIP](https://opendart.fss.or.kr/guide/detail.do?apiGrpCd=DS003&apiId=2019019) 다운로드 명세 |
| D03 | OFFICIAL_API_DOC | [공시 검색](https://opendart.fss.or.kr/guide/detail.do?apiGrpCd=DS001&apiId=2019001), 전체 제출본/최종본 선택 |
| E01 | EXPLICIT_TERMS | [ECOS Open API](https://ecos.bok.or.kr/api/#/) footer의 경제통계 Open API 이용약관. 서두 2014-11-07, 부칙 2020-11-05 표시; 제2~8·12조 |
| E02 | EXPLICIT_TERMS | [ECOS](https://ecos.bok.or.kr/#/) footer의 통계정보이용지침 전체 공개 modal |
| E03 | OFFICIAL_FAQ | [이용지침 변경 공지](https://ecos.bok.or.kr/#/CustomerSupport/Notice/0000003136), 게시 2026-06-15 / 시행 2026-06-17 |
| E04 | OFFICIAL_API_DOC | [ECOS 개발명세](https://ecos.bok.or.kr/api/#/DevGuide/DevSpeciflcation), 요청·항목·통계 metadata |

KRX footer 법적고지 링크는 최초 검토 시 404였고 K10의 코스콤 최신 정책 URL도 열람하지 못했다. 따라서 K10을 무료 API에 자동 적용되는 계약으로 제시하지 않는다. U01/U02는 이 공개문서 공백을 사용자 계정에 적용되는 실제 상태와 공식 확인 범위로 보완하지만, 공개 계약상품 전체 또는 다른 이용자에게 일반화하지 않는다.

## KRX findings and contractual boundaries

K01은 승인·이용기간·호출량·비상업 목적·원천정보 외부 제공·종료 후 이용을 규율한다. 이용기간은 1년, 연장신청 가능이며 일일 key 한도는 10,000회다. 제6조의 왜곡/변조 금지와 제12조의 가공정보 면책을 함께 읽어야 한다. 면책을 포괄적 가공 허가로 해석하지 않는다.

제11조는 제3자 제공과 계약 종료 후 정보 이용을 제한한다. **이용 금지와 보관/삭제 의무는 같은 문구가 아니다.** 종료 후 재실행은 PROHIBITED이나, 비사용 보관·백업의 삭제 범위/기한은 확인이 필요하다. [K01](https://openapi.krx.co.kr/contents/OPP/INFO/OPPINFO002.jsp)

K02는 개인 연구·투자를 비상업적 목적에 포함한다. 광고·유료 기능 없는 가공 화면은 출처표시 조건으로 안내되지만 원천 공유는 허용하지 않는다. 무료 서비스이고 갱신은 자동이 아니다. [K02](https://openapi.krx.co.kr/contents/OPP/COMM/faq/OPPCOMM004.cmd)

공식 안내상 인증키 승인과 서비스별 활용 승인 두 단계가 필요하다. 공개 절차 근거 K03과 사용자 상태 증거 U01을 결합하여 현재 두 승인 상태를 PASS로 판정한다. [K03](https://openapi.krx.co.kr/contents/OPP/INFO/OPPINFO003.jsp)

U01로 계정 접근, 인증키 신청 승인·발급과 대상 API 접근 상태가 PASS로 재확인됐다. U02는 유효계약 중 본인 전용 저장·백업·가공·파생·반복 Backtest를 허용하고, 연속 갱신 시 과거 수집 데이터의 계속 이용이 가능하다고 확인한다. 반대로 원본/파생 데이터의 제3자 배포·판매·공유를 금지하고, 계약 종료 시 원천 및 가공 데이터 삭제와 기존 데이터 이용 중단을 요구한다. 이 범위를 active contract 밖으로 확장하지 않는다.

K09/K10은 계약상품과 실시간 비조회형 이용을 다룬다. 그 요금·신고·재분배 허용을 무료 Daily API에 자동 전용하지 않는다. 향후 자동 실거래·지수 생성의 적용범위는 질의 Q7 대상이며, 지금 유료 계약이 필수라는 근거로 쓰지 않는다.

## Supplement to prior coverage uncertainty

K02는 Open API 가격이 단순주가이며, 전일 자료를 익영업일 오전 8시에 갱신한다고 안내한다. 이는 기존 감사의 조정기준·갱신시각 UNKNOWN에 대한 **문서 근거 보완**이다. 실제 기업행위·정지·폐지 응답의 전수 품질 PASS는 아니다. 수정주가를 보기 위해 Marketplace 화면을 자동수집하지 않는다.

K04~K08의 네 서비스는 2010-01-04 이후 제공을 안내한다. 개별 서비스의 역사 조회 가능 설명과 전체 historical membership 완전성을 구분한다. 그 이후에도 삭제/정정·미수록 여부는 Sample Audit에서 검증할 사항이다.

## KRX acceptance

PASS는 active contract와 명시된 개인 전용 범위 안에서 증거를 충족한다는 뜻이다. FAIL은 계약 종료 후 요구와 명시적으로 충돌하는 범위다.

| Gate | Verdict | Evidence / reason |
|---|---|---|
| KRX_ACCOUNT_READY | PASS | U01; 계정 접근 완료 |
| KRX_API_APPLICATION_READY | PASS | U01; 인증키 신청 승인 완료 |
| KRX_API_ACCESS_APPROVED | PASS | U01; 인증키 발급 및 대상 API 접근 승인 완료 |
| KRX_PERSONAL_RESEARCH_RIGHT | PASS | K02·U02; 개인 비상업 연구·투자 |
| KRX_AUTOMATION_RIGHT | PASS | K01·K03~K08·U02; 승인 API·한도·active contract 범위 |
| KRX_LOCAL_STORAGE_RIGHT | PASS | U02; 본인 전용, active contract only |
| KRX_CLOUD_STORAGE_RIGHT | PASS | U02; 본인 전용 개인 Cloud, active contract only |
| KRX_LONG_TERM_RETENTION_RIGHT | PASS | U02; 계약 연속 유지 중 연구 목적 보관 |
| KRX_BACKUP_RIGHT | PASS | U02; 본인 전용 장애복구 목적, active contract only |
| KRX_TRANSFORMATION_RIGHT | PASS | U02; Parquet·normalization 등 개인 연구 가공 |
| KRX_DERIVED_DATA_RIGHT | PASS | U02; factor 등 파생 dataset 생성·보관, 제3자 배포 금지 |
| KRX_BACKTEST_RIGHT | PASS | U02; 장기·반복 Backtest, active contract only |
| KRX_POST_TERMINATION_RETENTION_RIGHT | FAIL | K01 제11조③·U02; 원천 및 권리 종속 가공 데이터 삭제 원칙 |
| KRX_POST_TERMINATION_BACKTEST_RIGHT | FAIL | K01 제11조③·U02; 종료 후 기존 데이터 이용 불가 |

상세 개별 판정과 Evidence Type은 [Data Rights Matrix](DATA_RIGHTS_MATRIX.md)에 있다.

```text
KRX_ACCOUNT_READY=PASS
KRX_API_APPLICATION_READY=PASS
KRX_API_ACCESS_APPROVED=PASS
KRX_PERSONAL_RESEARCH_RIGHT=PASS
KRX_AUTOMATION_RIGHT=PASS
KRX_LOCAL_STORAGE_RIGHT=PASS
KRX_CLOUD_STORAGE_RIGHT=PASS
KRX_LONG_TERM_RETENTION_RIGHT=PASS
KRX_BACKUP_RIGHT=PASS
KRX_TRANSFORMATION_RIGHT=PASS
KRX_DERIVED_DATA_RIGHT=PASS
KRX_BACKTEST_RIGHT=PASS
KRX_POST_TERMINATION_RETENTION_RIGHT=FAIL
KRX_POST_TERMINATION_BACKTEST_RIGHT=FAIL
KRX_ACTIVE_TERM_RIGHTS_GATE=PASS
STORAGE_RIGHTS=PASS_ACTIVE_TERM_ONLY
AUTOMATION_RIGHTS=PASS_ACTIVE_TERM_ONLY
TRANSFORMATION_RIGHTS=PASS_ACTIVE_TERM_ONLY
RETENTION_RIGHTS=PASS_ACTIVE_TERM_ONLY
POST_TERMINATION_RIGHTS=FAIL
OPENDART_READINESS=CONDITIONAL
ECOS_READINESS=CONDITIONAL
RIGHTS_GATE=CONDITIONAL_PASS
COVERAGE_GATE=NOT_TESTED
MARKET_DATA_ACCESS_RIGHTS_GATE=CONDITIONAL_PASS
MARKET_DATA_GATE=NO_GO
PAID_SERVICE_REQUIRED=NOT_YET_PROVEN
PHASE_1_STATUS=PASS
PHASE_1_CLOSED=PASS
PHASE_2_IMPLEMENTATION=NOT_STARTED
```

RIGHTS 요약값은 우선 대상 KRX 네 서비스의 Richman 사용 전체 경로다. PASS는 계약이 유효하고 동일 권리가 끊김 없이 연장되는 기간에만 성립한다. POST_TERMINATION FAIL은 원천과 해당 권리에 종속된 가공 데이터의 삭제 및 재사용 금지를 뜻한다. Coverage는 이번 작업에서 시험하지 않았다.

## KRX_LICENSE_CONTINUITY_POLICY

- API 계약 상태를 dataset lineage의 필수 metadata로 취급한다.
- 적용 계약/권리 evidence ID와 expiry date를 기록한다. Credential 값은 lineage에 넣지 않는다.
- 만료 전에 renewal을 완료하고, 갱신 승인과 다음 expiry date를 기록해야 한다.
- 계약 만료·해지 또는 권리 상태 UNKNOWN 발생 시 ingest를 즉시 중단한다.
- 종료된 계약에 종속된 원천·가공 데이터의 research/Backtest 접근을 차단한다.
- 원천 및 해당 권리에 종속된 normalized/adjusted/derived dataset과 backup을 식별하고 purge하는 감사 가능한 절차가 필요하다.
- 원천 또는 파생 dataset의 제3자 배포·판매·공유를 금지한다. 허용된 비복원 요약 결과의 범위도 별도 확인 전 공개하지 않는다.

Phase 2에서는 license status가 `ACTIVE`, 현재시각이 expiry 이전, 허용 purpose가 일치해야만 ingest/read가 가능한 fail-closed guard가 필요하다. 이 정책 정의는 구현 승인이 아니다.

## Secondary sources and application priority

| Source | Priority | 판단 |
|---|---|---|
| KRX | ACTIVE_TERM_READY | U01/U02로 active-term 접근·권리 확인. 만료 전 renewal과 lineage metadata가 필수 |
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

완료된 사용자 계정/승인 단계와 향후 renewal·expiry 관리 항목은 [KRX Access Checklist](KRX_ACCESS_CHECKLIST.md)에 있다. Credential과 개인식별정보는 수집·기록하지 않았다.

Active-term 권리 확인은 [Sample Audit Plan](SAMPLE_AUDIT_PLAN.md)의 권리 선행조건만 해소한다. expiry metadata와 실행 시점 계약 유효성을 확인하고 사용자가 별도로 승인하기 전까지 Sample Audit은 비활성이다. 계약 종료 후 영구 재사용 요구는 충족되지 않았으며, 이 제약을 숨기거나 우회하지 않는다.

코드·API client·loader·dependency·CI·DB·migration·deployment 변경, 인증 데이터 조회, 대량 다운로드, scraping, 신청/본인인증/동의/결제는 수행하지 않았다. 문서 PR까지만 작성하고 merge 승인을 기다린다.
