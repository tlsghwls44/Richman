# Data Rights Matrix

재검토일 2026-09-14. 적용 baseline `c598a3aec13bff87a85e938ad2ca722e0b8bf314`.
Source ID는 [Evidence register](MARKET_DATA_RIGHTS_GATE.md#evidence-register)에 연결된다.

## Reading rules

ALLOWED는 해당 행의 좁은 범위와 명시한 계약 유효기간 안에서 근거가 있다는 뜻이다. KRX의 active-term ALLOWED는 U01/U02의 사용자 계정 상태·공식 확인 범위에 한정되며 다른 계정이나 종료 후로 확장하지 않는다. PROHIBITED는 확인된 조건의 금지다. REQUIRES_CONFIRMATION은 구체 범위의 회신이 더 필요하고 UNKNOWN은 근거가 없다.

Evidence enum: EXPLICIT_TERMS, OFFICIAL_FAQ, OFFICIAL_API_DOC, ACCOUNT_FLOW, OFFICIAL_WRITTEN_CONFIRMATION, WRITTEN_CONFIRMATION_REQUIRED, UNKNOWN. U01/U02는 [Evidence register](MARKET_DATA_RIGHTS_GATE.md#evidence-register)의 sanitized 사용자 증거이며 Credential·계정·이메일 식별정보를 포함하지 않는다.

기존 질의 Q1~Q6의 active-term 범위와 종료 조건은 U02로 재판정했다. Q7 중 실제 주문용 자동매매와 공개 결과의 세부 경계는 이번 Phase 2 이전 research access 판정과 분리한다.

## KRX dataset scope

네 dataset 모두 동일한 공개 공통약관 K01과 FAQ K02를 적용해 검토한다. U01은 대상 API 접근 승인 상태를 보완하지만, 한 서비스 승인이 향후 추가되는 다른 서비스로 자동 전파되지는 않는다.

| Dataset | API doc | Public history guidance | Actual account approval |
|---|---|---|---|
| KOSPI 기본정보 | [K05](https://openapi.krx.co.kr/contents/OPP/USES/service/OPPUSES002_S2.cmd?BO_ID=PiwgMdTwmsenXhmqqxuj) | 2010-01-04 이후 | PASS — U01, active term |
| KOSDAQ 기본정보 | [K06](https://openapi.krx.co.kr/contents/OPP/USES/service/OPPUSES002_S2.cmd?BO_ID=CifLHplnUFMgpHIMMPXs) | 2010-01-04 이후 | PASS — U01, active term |
| KOSPI 일별매매 | [K07](https://openapi.krx.co.kr/contents/OPP/USES/service/OPPUSES002_S2.cmd?BO_ID=JvJFzlAENzZlPBDNGAWC) | 2010-01-04 이후 | PASS — U01, active term |
| KOSDAQ 일별매매 | [K08](https://openapi.krx.co.kr/contents/OPP/USES/service/OPPUSES002_S2.cmd?BO_ID=hZjGpkllgCBCWqeTsYFj) | 2010-01-04 이후 | PASS — U01, active term |

### Purpose

| Right | Verdict | Evidence | Source | Notes |
|---|---|---|---|---|
| P01 개인 연구 | ALLOWED | OFFICIAL_FAQ | K02 | 개인용·비상업 목적 |
| P02 개인 투자 | ALLOWED | OFFICIAL_FAQ | K02 | 본인 투자 목적 |
| P03 비상업 Quant Research 목적 | ALLOWED | OFFICIAL_WRITTEN_CONFIRMATION | K02·U02 | active contract only |
| P04 자동매매 연구 Backtest 입력 전체 경로 | ALLOWED | OFFICIAL_WRITTEN_CONFIRMATION | U02 | 개인 연구, active contract only |
| P05 향후 개인 실거래 시스템 입력 | REQUIRES_CONFIRMATION | WRITTEN_CONFIRMATION_REQUIRED | K02·K09·K10·U02 | 개인 투자 목적은 허용; 실제 주문용 비조회형 경계는 Broker Gate에서 별도 확인 |

### Access

| Right | Verdict | Evidence | Source | Notes |
|---|---|---|---|---|
| A01 승인 API의 프로그램 자동 호출 | ALLOWED | OFFICIAL_API_DOC | K03~K08 | key·서비스 승인·유효기간·한도 내 |
| A02 예약 실행 운영 | ALLOWED | OFFICIAL_WRITTEN_CONFIRMATION | K01·K02·U02 | 승인 API·한도·active contract 범위 |
| A03 반복 수집·재시도·갱신 감지 | ALLOWED | OFFICIAL_WRITTEN_CONFIRMATION | K01·K02·U02 | 개인 연구·반복 이용, 한도 준수 |
| A04 다년 historical retrieval | ALLOWED | OFFICIAL_WRITTEN_CONFIRMATION | K01·K04·U02 | 제공 API·호출한도 안; 무제한 bulk 권리 아님 |
| A05 지원 범위 historical retrieval | ALLOWED | OFFICIAL_API_DOC | K04~K08 | 제공기간·허용 API 한정 |

자동화 PASS는 승인 API, active contract, 개인 비상업 목적과 공식 호출한도 안에서만 성립한다. 무제한 bulk, rate-limit 우회, scraping 또는 승인되지 않은 서비스로 확대하는 권리는 아니다.

### Storage

| Right | Verdict | Evidence | Source | Notes |
|---|---|---|---|---|
| S01 Local PC 저장 | ALLOWED | OFFICIAL_WRITTEN_CONFIRMATION | U02 | 본인 전용, active contract only |
| S02 개인 Cloud 저장 | ALLOWED | OFFICIAL_WRITTEN_CONFIRMATION | U02 | 본인만 접근, active contract only |
| S03 Supabase metadata 저장 | ALLOWED | OFFICIAL_WRITTEN_CONFIRMATION | U02 | 본인 전용 project, source-derived metadata 포함 |
| S04 Object Storage 저장 | ALLOWED | OFFICIAL_WRITTEN_CONFIRMATION | U02 | 본인 전용 개인 Cloud 범위 |
| S05 Parquet 저장 | ALLOWED | OFFICIAL_WRITTEN_CONFIRMATION | U02 | 개인 연구용 변환 |
| S06 Database normalization | ALLOWED | OFFICIAL_WRITTEN_CONFIRMATION | U02 | 개인 연구용 정규화 |
| S07 Raw data 장기 저장 | ALLOWED | OFFICIAL_WRITTEN_CONFIRMATION | U02 | 계약 연속 유지 중에만 |

S03은 공급 symbol/분류/행 수준 값 등을 포함하는 catalog를 말한다. 실제 저장은 active-term license metadata와 접근통제를 결합해야 한다. 이번 rebaseline에서는 Supabase에 어떤 metadata도 쓰지 않았다.

### Transformation

| Right | Verdict | Evidence | Source | Notes |
|---|---|---|---|---|
| T01 CSV → Parquet | ALLOWED | OFFICIAL_WRITTEN_CONFIRMATION | U02 | 개인 연구, active contract only |
| T02 Schema normalization | ALLOWED | OFFICIAL_WRITTEN_CONFIRMATION | U02 | 개인 연구, active contract only |
| T03 Derived dataset 생성 | ALLOWED | OFFICIAL_WRITTEN_CONFIRMATION | U02 | 개인 연구·보관, 제3자 배포 금지 |
| T04 Adjusted dataset 생성 | ALLOWED | OFFICIAL_WRITTEN_CONFIRMATION | U02 | 권리상 허용; 조정 의미·품질은 미검증 |
| T05 Factor 계산 | ALLOWED | OFFICIAL_WRITTEN_CONFIRMATION | U02 | 개인 연구, 공식 KRX 지표로 오인 금지 |
| T06 Backtest dataset 생성 | ALLOWED | OFFICIAL_WRITTEN_CONFIRMATION | U02 | active contract only |
| T07 가공 화면 제공, 광고·유료 기능 없음 | ALLOWED | OFFICIAL_FAQ | K02 | 출처표시·원천공유 제외 |

T07의 화면 제공과 다운로드 가능한 dataset 배포는 별도다. T01~T06의 ALLOWED는 U02의 개인 사용 확인에 근거하며 원본과 자체 계산값의 분리, 왜곡 방지, 공식 KRX 지표로 오인시키지 않는 조건을 유지한다.

### Retention during valid service

| Right | Verdict | Evidence | Source | Notes |
|---|---|---|---|---|
| R01 장기 보관 | ALLOWED | OFFICIAL_WRITTEN_CONFIRMATION | U02 | 계약 연속 유지 중 연구 목적 |
| R02 백업 | ALLOWED | OFFICIAL_WRITTEN_CONFIRMATION | U02 | 본인 전용 장애복구 목적 |
| R03 여러 copy | ALLOWED | OFFICIAL_WRITTEN_CONFIRMATION | U02 | Local/개인 Cloud, 접근통제·필요 최소 |
| R04 Disaster recovery copy | ALLOWED | OFFICIAL_WRITTEN_CONFIRMATION | U02 | 본인 전용, active contract only |
| R05 Historical snapshot 유지 | ALLOWED | OFFICIAL_WRITTEN_CONFIRMATION | U02 | 반복 Backtest, active contract only |

### Post-termination

| Right | Verdict | Evidence | Source | Notes |
|---|---|---|---|---|
| X01 기존 raw 보관 | PROHIBITED | OFFICIAL_WRITTEN_CONFIRMATION | K01 제11조③·U02 | 계약 종료 시 삭제 원칙 |
| X02 기존 normalized/Backtest dataset 보관 | PROHIBITED | OFFICIAL_WRITTEN_CONFIRMATION | K01 제11조③·U02 | 권리에 종속된 가공 데이터 삭제 |
| X03 기존 원천정보로 Backtest 재실행 | PROHIBITED | EXPLICIT_TERMS | K01 제11조③·U02 | 계약 종료 후 이용 불가 |
| X04 Derived dataset 유지 | PROHIBITED | OFFICIAL_WRITTEN_CONFIRMATION | U02 | 해당 원천 권리에 종속된 파생 dataset 삭제 |
| X05 Backup 유지·복원 | PROHIBITED | OFFICIAL_WRITTEN_CONFIRMATION | U02 | 종료 후 purge 대상; 복원·이용 불가 |

파일 형식이나 저장 위치를 바꿔 종료 조건을 우회하지 않는다. 원천 및 해당 권리에 종속된 가공·파생·backup은 purge 대상으로 추적한다. 비복원 요약 성과나 감사기록의 존속은 별도 명시 근거 없이는 배포·재사용하지 않는다.

### Distribution

| Right | Verdict | Evidence | Source | Notes |
|---|---|---|---|---|
| B01 제공받은 원천정보의 제3자 제공 | PROHIBITED | EXPLICIT_TERMS | K01 제11조② | 별도 계약 없음 |
| B02 원천정보를 공개 Repository에 저장 | PROHIBITED | EXPLICIT_TERMS | K01 제11조② | 제3자 공개 |
| B03 Derived dataset 제3자 배포·판매·공유 | PROHIBITED | OFFICIAL_WRITTEN_CONFIRMATION | U02 | 개인 사용 범위 밖 |
| B04 Raw data 재배포 | PROHIBITED | EXPLICIT_TERMS | K01 제11조② | 원천공유 |

S02는 **본인만 접근하는 개인 Cloud**라서 허용된 것이다. Private GitHub라는 이유만으로 dataset 배포가 허용되지는 않으며, 협업자·외부 서비스 접근이 생기면 권리 범위를 재검토한다. 데이터가 없는 코드/정책 문서 PR은 원천 dataset 업로드와 구분한다.

## Secondary sources

### OpenDART

| Right | Verdict | Evidence | Source | Notes |
|---|---|---|---|---|
| 개인 API 사용 | ALLOWED | EXPLICIT_TERMS | D01 제4·7조 | 개인용 승인 후 |
| 승인 API 자동 호출 | ALLOWED | OFFICIAL_API_DOC | D02·D03 | quota·접근 제한 준수 |
| Raw document/XBRL 다운로드·로컬 파일 수령 | ALLOWED | OFFICIAL_API_DOC | D02 | ZIP 제공 범위 |
| Raw/XBRL 장기 저장 | REQUIRES_CONFIRMATION | WRITTEN_CONFIRMATION_REQUIRED | D01 제16조 | 첨부 권리·보존기간 |
| Cloud/backup 보관 | REQUIRES_CONFIRMATION | WRITTEN_CONFIRMATION_REQUIRED | D01 | 처리자·복제 범위 |
| Derived financial dataset | REQUIRES_CONFIRMATION | WRITTEN_CONFIRMATION_REQUIRED | D01 제16조·D02 | 가공 DB·원문 범위 |
| 전체 제출본/정정 이력 조회 | ALLOWED | OFFICIAL_API_DOC | D03 | 수집 가능과 PIT 완전성 별도 |
| 원문/첨부 재배포 | REQUIRES_CONFIRMATION | WRITTEN_CONFIRMATION_REQUIRED | D01 제16조 | 일괄 허용·일괄 금지 단정 안 함 |
| 탈퇴 이후 보존/재사용 | UNKNOWN | UNKNOWN | D01 제20조 검토 | 명시적 허용 범위 미확보 |

D01의 저작권 관련 보충 규정은 모든 첨부를 영구 재배포할 권리의 증명이 아니다. 다운로드 명세는 실제 파일 수령의 근거이며 장기 retention 보장으로 확장하지 않는다. 비용은 원칙 무료이나 실제 key/동의/승인 상태는 UNKNOWN이다.

### ECOS

E01과 함께 준수해야 하는 E02의 현행 화면 및 2026-06-17 시행 공지 E03을 확인했다. 한국은행 작성 통계는 출처표시 아래 사용·가공·재배포를 명시한다. 타 기관 통계에는 작성기관별 조건이 적용된다.

| Right | Verdict | Evidence | Source | Notes |
|---|---|---|---|---|
| 승인 API 자동 호출 | ALLOWED | OFFICIAL_API_DOC | E04·E01 | key·과호출 제한 준수 |
| 한국은행 작성분 derived macro dataset | ALLOWED | EXPLICIT_TERMS | E02 | 출처·비왜곡·관련 정책 준수 |
| 한국은행 작성분 재배포 | ALLOWED | EXPLICIT_TERMS | E02 | 작성기관 확인 필수 |
| 타 기관 작성분 비상업적 이용 | ALLOWED | EXPLICIT_TERMS | E02 | ECOS 출처표시 |
| 타 기관 작성분 상업적 이용·재배포 | REQUIRES_CONFIRMATION | WRITTEN_CONFIRMATION_REQUIRED | E02·E01 | 해당 작성기관 승인 |
| Local 저장 형태·copy 범위 | REQUIRES_CONFIRMATION | WRITTEN_CONFIRMATION_REQUIRED | E01·E02 | 프로젝트 보관 방식 |
| Cloud/backup 저장 | REQUIRES_CONFIRMATION | WRITTEN_CONFIRMATION_REQUIRED | E01·E02 | 처리자·복제 범위 |
| 장기 raw/vintage 보존 | REQUIRES_CONFIRMATION | WRITTEN_CONFIRMATION_REQUIRED | E01·E02 | 기간·종료 후 범위 |
| 공개 metadata 이용 | ALLOWED | EXPLICIT_TERMS | E01·E02 | 작성기관 조건, 원문 의미 유지 |
| 과거 publication/revision metadata 가용성 | UNKNOWN | UNKNOWN | E04 | 권리와 coverage 구분 |
| key 종료 후 기존 파일 이용권 존속 | REQUIRES_CONFIRMATION | WRITTEN_CONFIRMATION_REQUIRED | E01·E02 | API 계약과 콘텐츠 이용권 관계 |

ECOS의 포괄적 가공 허용 근거는 인정한다. 표의 저장/기간 확인은 같은 약관에 KRX의 종료 후 금지를 끌어오는 것이 아니라, 사용자가 요구한 형태·기간별 명시 증거를 추가 확보하려는 제한이다. 실제 신청 상태 및 series별 작성기관 목록은 미확인이므로 `ECOS_READINESS=CONDITIONAL`이다.
