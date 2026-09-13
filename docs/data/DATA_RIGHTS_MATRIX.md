# Data Rights Matrix

검토일 2026-09-13. 적용 baseline `a6e39b626541e25466ac05a866fc87830339a9e4`.
Source ID는 [Evidence register](MARKET_DATA_RIGHTS_GATE.md#evidence-register)에 연결된다.

## Reading rules

ALLOWED는 해당 행의 좁은 범위에 명시적 근거가 있다는 뜻이다. 실제 계정 승인 또는 모든 이용 방식의 허용을 뜻하지 않는다. PROHIBITED는 현재 확인한 표준 조건의 금지이며 별도 유효 계약의 존재를 가정하지 않는다. REQUIRES_CONFIRMATION은 관련 문구는 있으나 구체 사용범위에 회신이 필요하다. UNKNOWN은 근거가 없다.

Evidence enum: EXPLICIT_TERMS, OFFICIAL_FAQ, OFFICIAL_API_DOC, ACCOUNT_FLOW, WRITTEN_CONFIRMATION_REQUIRED, UNKNOWN. ACCOUNT_FLOW 증거는 이번에 확보하지 않았다. 확인 필요 행의 Source는 관련성/미결 근거이며 ALLOWED의 증거가 아니다.

질의 Q1~Q7은 [사용자 확인 요청안](KRX_ACCESS_CHECKLIST.md#provider-questions)에 있다. 제안하는 Richman 사용 형태는 공급자 문구와 구분한다.

## KRX dataset scope

네 dataset 모두 동일한 공개 공통약관 K01과 FAQ K02를 적용해 검토한다. 각 API의 로그인 후 별도 조건은 UNKNOWN이며, 한 서비스 승인이 다른 서비스 승인으로 전파되지 않는다.

| Dataset | API doc | Public history guidance | Actual account approval |
|---|---|---|---|
| KOSPI 기본정보 | [K05](https://openapi.krx.co.kr/contents/OPP/USES/service/OPPUSES002_S2.cmd?BO_ID=PiwgMdTwmsenXhmqqxuj) | 2010-01-04 이후 | UNKNOWN |
| KOSDAQ 기본정보 | [K06](https://openapi.krx.co.kr/contents/OPP/USES/service/OPPUSES002_S2.cmd?BO_ID=CifLHplnUFMgpHIMMPXs) | 2010-01-04 이후 | UNKNOWN |
| KOSPI 일별매매 | [K07](https://openapi.krx.co.kr/contents/OPP/USES/service/OPPUSES002_S2.cmd?BO_ID=JvJFzlAENzZlPBDNGAWC) | 2010-01-04 이후 | UNKNOWN |
| KOSDAQ 일별매매 | [K08](https://openapi.krx.co.kr/contents/OPP/USES/service/OPPUSES002_S2.cmd?BO_ID=hZjGpkllgCBCWqeTsYFj) | 2010-01-04 이후 | UNKNOWN |

### Purpose

| Right | Verdict | Evidence | Source | Notes |
|---|---|---|---|---|
| P01 개인 연구 | ALLOWED | OFFICIAL_FAQ | K02 | 개인용·비상업 목적 |
| P02 개인 투자 | ALLOWED | OFFICIAL_FAQ | K02 | 본인 투자 목적 |
| P03 비상업 Quant Research 목적 | ALLOWED | OFFICIAL_FAQ | K02 | P01 범위; 저장/가공 별도 |
| P04 자동매매 연구 Backtest 입력 전체 경로 | REQUIRES_CONFIRMATION | WRITTEN_CONFIRMATION_REQUIRED | K01·K02 | Q2·Q5 |
| P05 향후 개인 실거래 시스템 입력 | REQUIRES_CONFIRMATION | WRITTEN_CONFIRMATION_REQUIRED | K02·K09·K10 | Q7 |

### Access

| Right | Verdict | Evidence | Source | Notes |
|---|---|---|---|---|
| A01 승인 API의 프로그램 자동 호출 | ALLOWED | OFFICIAL_API_DOC | K03~K08 | key·서비스 승인·유효기간·한도 내 |
| A02 예약 실행 운영 | REQUIRES_CONFIRMATION | WRITTEN_CONFIRMATION_REQUIRED | K01·K02 | Q1; 운영 수집 계획 |
| A03 반복 수집·재시도·갱신 감지 | REQUIRES_CONFIRMATION | WRITTEN_CONFIRMATION_REQUIRED | K01·K02 | Q1; 재수집 규모 |
| A04 Bulk retrieval / 다년 전체 archive | REQUIRES_CONFIRMATION | WRITTEN_CONFIRMATION_REQUIRED | K01·K04 | Q1; API 수치한도≠bulk 승인 |
| A05 지원 범위 historical retrieval | ALLOWED | OFFICIAL_API_DOC | K04~K08 | 제공기간·허용 API 한정 |

A02/A03의 확인은 예약 함수 자체의 금지 주장과 다르다. 승인 목적·실제 수집량·반복 재수집 계획이 포함된 운영 이용권을 확정하려는 Gate다. 일일한도는 K01/K02로 확인했지만 별도 운영 공지·계정 제한은 아직 확인하지 못했다. 재시도 한도나 적절한 스케줄을 임의로 공급자 승인값으로 만들지 않는다.

### Storage

| Right | Verdict | Evidence | Source | Notes |
|---|---|---|---|---|
| S01 Local PC 저장 | REQUIRES_CONFIRMATION | WRITTEN_CONFIRMATION_REQUIRED | K01 | Q2 |
| S02 Cloud 저장 | REQUIRES_CONFIRMATION | WRITTEN_CONFIRMATION_REQUIRED | K01 | Q3 |
| S03 Supabase metadata 저장 | REQUIRES_CONFIRMATION | WRITTEN_CONFIRMATION_REQUIRED | K01 | Q3; source-derived 항목 |
| S04 Object Storage 저장 | REQUIRES_CONFIRMATION | WRITTEN_CONFIRMATION_REQUIRED | K01 | Q3 |
| S05 Parquet 저장 | REQUIRES_CONFIRMATION | WRITTEN_CONFIRMATION_REQUIRED | K01·K02 | Q2 |
| S06 Database normalization | REQUIRES_CONFIRMATION | WRITTEN_CONFIRMATION_REQUIRED | K01·K02 | Q2 |
| S07 Raw data 장기 저장 | REQUIRES_CONFIRMATION | WRITTEN_CONFIRMATION_REQUIRED | K01 | Q5·Q6 |

S03은 공급 symbol/분류/행 수준 값 등을 포함하는 catalog를 말한다. Richman 자체 run ID만 저장하는 것까지 공급 데이터 복제라고 단정하지 않는다. 실제 column 범위를 정해 문의한다. 이번에는 Supabase에 어떤 metadata도 쓰지 않았다.

### Transformation

| Right | Verdict | Evidence | Source | Notes |
|---|---|---|---|---|
| T01 CSV → Parquet | REQUIRES_CONFIRMATION | WRITTEN_CONFIRMATION_REQUIRED | K01·K02 | Q2; lossless 여부 |
| T02 Schema normalization | REQUIRES_CONFIRMATION | WRITTEN_CONFIRMATION_REQUIRED | K01·K02 | Q2; 단위·타입 |
| T03 Derived dataset 생성 | REQUIRES_CONFIRMATION | WRITTEN_CONFIRMATION_REQUIRED | K01·K02 | Q2 |
| T04 Adjusted dataset 생성 | REQUIRES_CONFIRMATION | WRITTEN_CONFIRMATION_REQUIRED | K01·K02 | Q2; 경제값 변경 |
| T05 Factor 계산 | REQUIRES_CONFIRMATION | WRITTEN_CONFIRMATION_REQUIRED | K01·K02·K09 | Q2; 지수산출 구분 |
| T06 Backtest dataset 생성 | REQUIRES_CONFIRMATION | WRITTEN_CONFIRMATION_REQUIRED | K01·K02 | Q2·Q5 |
| T07 가공 화면 제공, 광고·유료 기능 없음 | ALLOWED | OFFICIAL_FAQ | K02 | 출처표시·원천공유 제외 |

T07의 화면 제공과 다운로드 가능한 dataset 배포는 별도다. K01 제12조의 부가정보 면책만으로 T01~T06 전체를 허용 처리하지 않는다. 원본과 자체 계산값의 분리, 왜곡 방지, 공식 KRX 지표로 오인시키지 않는 설계를 요청안에 포함한다.

### Retention during valid service

| Right | Verdict | Evidence | Source | Notes |
|---|---|---|---|---|
| R01 장기 보관 | REQUIRES_CONFIRMATION | WRITTEN_CONFIRMATION_REQUIRED | K01 | Q5 |
| R02 백업 | REQUIRES_CONFIRMATION | WRITTEN_CONFIRMATION_REQUIRED | K01 | Q4 |
| R03 여러 copy | REQUIRES_CONFIRMATION | WRITTEN_CONFIRMATION_REQUIRED | K01 | Q4 |
| R04 Disaster recovery copy | REQUIRES_CONFIRMATION | WRITTEN_CONFIRMATION_REQUIRED | K01·K10 | Q4; 계약 범위 구분 |
| R05 Historical snapshot 유지 | REQUIRES_CONFIRMATION | WRITTEN_CONFIRMATION_REQUIRED | K01 | Q5 |

### Post-termination

| Right | Verdict | Evidence | Source | Notes |
|---|---|---|---|---|
| X01 기존 raw 비사용 보관 | REQUIRES_CONFIRMATION | WRITTEN_CONFIRMATION_REQUIRED | K01 제11조③ | Q6; 보관/사용 분리 |
| X02 기존 dataset 비사용 보관 | REQUIRES_CONFIRMATION | WRITTEN_CONFIRMATION_REQUIRED | K01 제11조③ | Q6 |
| X03 기존 원천정보로 Backtest 재실행 | PROHIBITED | EXPLICIT_TERMS | K01 제11조③ | 계약 종료 후 이용 |
| X04 Derived dataset 유지 | REQUIRES_CONFIRMATION | WRITTEN_CONFIRMATION_REQUIRED | K01 제11조③ | Q6; 파생물 범위 |
| X05 Backup 유지 | REQUIRES_CONFIRMATION | WRITTEN_CONFIRMATION_REQUIRED | K01 제11조③ | Q6; 삭제·복원 범위 |

종료 후 normalized 파일을 raw와 다른 확장자로 보관했다고 X03 제한이 사라지지 않는다. 비복원 가능한 통계 결과/이미지/실험기록의 존속 여부는 파생물별로 질문한다. 명시하지 않은 즉시 전량 폐기 의무를 만들어내지도 않는다.

### Distribution

| Right | Verdict | Evidence | Source | Notes |
|---|---|---|---|---|
| B01 제공받은 원천정보의 제3자 제공 | PROHIBITED | EXPLICIT_TERMS | K01 제11조② | 별도 계약 없음 |
| B02 원천정보를 공개 Repository에 저장 | PROHIBITED | EXPLICIT_TERMS | K01 제11조② | 제3자 공개 |
| B03 Derived 결과 공개 일반 | REQUIRES_CONFIRMATION | WRITTEN_CONFIRMATION_REQUIRED | K02·K09 | Q7; T07만 한정 허용 |
| B04 Raw data 재배포 | PROHIBITED | EXPLICIT_TERMS | K01 제11조② | 원천공유 |

Private GitHub나 암호화 cloud라는 이유만으로 S02/B01을 ALLOWED로 바꾸지 않는다. 데이터가 없는 코드/정책 문서 PR은 원천 데이터셋 업로드와 구분한다.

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
