# KRX Access Checklist

검토일 2026-09-13. 기준선과 공식 Source ID는 [Rights Gate](MARKET_DATA_RIGHTS_GATE.md#evidence-register)를 따른다.

## Current boundary

`KRX_ACCOUNT_READY=UNKNOWN`, `KRX_API_ACCESS_APPROVED=UNKNOWN`.

공개 메뉴, 로그인 화면, 서비스 상세의 `API 이용신청` 링크까지 확인했다. 로그인·본인인증·약관 동의·신청 제출은 수행하지 않았다. 아래 로그인 뒤 경로는 공개 메뉴와 공식 절차 안내에서 확인한 진입점이다. 실제 인증 후 신청 양식, 목적 선택지, 제출 버튼명, 추가 약관은 미확인이다. 없는 UI를 추정해 클릭하도록 안내하지 않는다.

KRX는 `APPLY_NOW` 후보지만, 계정/인증키 승인이 저장권 문제를 해결하지 않는다. 아래 Q1~Q7 문의는 로그인 없이 먼저 진행할 수 있다. 요구와 충돌하는 약관에 동의해야만 문의할 수 있는 것은 아니다. 이미 승인된 계정이라면 신규 신청 대신 승인 상태만 확인한다.

## USER_ACTION_REQUIRED

| Step | 서비스 / 목적 | 실제 확인한 화면·클릭 | 신청 / 비용 / Credential | Work에 알려줄 결과 |
|---|---|---|---|---|
| USER_ACTION_REQUIRED_STEP_1 | KRX / 계정 접근 확인 | [Open API](https://openapi.krx.co.kr/) → `로그인`; 사용자가 로그인 또는 화면의 회원가입·본인인증 진행 | 계정 없을 때만 가입; API 무료 안내 K02; 계정 인증정보는 사용자만 입력 | 로그인 성공 여부만 |
| USER_ACTION_REQUIRED_STEP_2 | KRX / 인증키 신청 조건 확인 | `마이페이지` → [API 인증키 신청](https://openapi.krx.co.kr/contents/OPP/MYPG/mypage/OPPMYPG001.cmd) | 사용자만 약관 확인·동의 여부 결정·신청. 인증키 발급 대상; 세부 양식은 미확인 | 신청 가능/제출/대기/승인 상태, 추가 조건 유무. 양식이 다르면 비밀 없는 메뉴명만 |
| USER_ACTION_REQUIRED_STEP_3 | KRX / 키 승인·유효기간 확인 | `마이페이지` → [API 인증키 발급내역](https://openapi.krx.co.kr/contents/OPP/MYPG/mypage/OPPMYPG002.cmd) | 신규 신청 아님; 발급된 키는 로컬/승인 Secret Store에만 보관 | 발급 여부, 승인일·만료일. **키 값 제외** |
| USER_ACTION_REQUIRED_STEP_4 | KRX / 네 서비스별 승인 | `서비스 소개` → [서비스 목록](https://openapi.krx.co.kr/contents/OPP/INFO/service/OPPINFO004.cmd) → 아래 네 서비스 상세 → `API 이용신청` | 서비스별 사용자 신청·동의; 무료 API 범위. 새 키 발급과 서비스 활용 승인은 구분 | 네 서비스 각각 대기/승인/거절, 허용 기간·특별 조건. 실제 제출 UI는 사용자 확인 |
| USER_ACTION_REQUIRED_STEP_5 | KRX / 이용권 미결 해소 | 공식 사이트 footer 문의 주소 `krxdata@krx.co.kr`에 아래 질문을 사용자가 발송; 적절한 담당자 회신 요청 | API 신청과 독립적인 문의. 유료 계약/결제는 승인하지 않음. Credential 불필요 | Q1~Q7 답변·조건·적용 약관 버전/일자. 개인정보·인증정보 제거 후 공유 가능한 내용만 |

비용 근거는 [공식 FAQ K02](https://openapi.krx.co.kr/contents/OPP/COMM/faq/OPPCOMM004.cmd)다. 추가 유료 계약이 제시되면 신청을 계속하지 말고 조건만 확인한다. 위 문의는 Work가 발송하지 않았다.

대상 서비스는 [유가증권 종목기본정보 K05](https://openapi.krx.co.kr/contents/OPP/USES/service/OPPUSES002_S2.cmd?BO_ID=PiwgMdTwmsenXhmqqxuj), [코스닥 종목기본정보 K06](https://openapi.krx.co.kr/contents/OPP/USES/service/OPPUSES002_S2.cmd?BO_ID=CifLHplnUFMgpHIMMPXs), [유가증권 일별매매정보 K07](https://openapi.krx.co.kr/contents/OPP/USES/service/OPPUSES002_S2.cmd?BO_ID=JvJFzlAENzZlPBDNGAWC), [코스닥 일별매매정보 K08](https://openapi.krx.co.kr/contents/OPP/USES/service/OPPUSES002_S2.cmd?BO_ID=hZjGpkllgCBCWqeTsYFj)다.

목적 입력란이 있으면 실제 개인 연구 계획을 정확히 기재한다. 특정 목적 선택지가 존재한다고 가정하지 않는다. 승인 확인을 위한 `이용현황` 공개 메뉴도 있으나 인증 후 화면은 검증하지 않았다. 공식 절차 근거는 [K03](https://openapi.krx.co.kr/contents/OPP/INFO/OPPINFO003.jsp)다.

## Provider questions

아래는 **예정된 사용 방식에 대한 문의 초안**이다. 현재 수집·운영 중이라고 표현하지 않는다. 비밀정보나 실제 데이터 첨부는 필요하지 않다. 일반 FAQ 링크만 회신되면 해소되지 않은 행은 그대로 유지한다.

> 개인 비상업 Quant Research 프로젝트 Richman에서 KOSPI/KOSDAQ 종목기본정보와 일별매매정보를 사용하려 합니다. 원천 데이터는 공개하지 않고 본인만 접근할 계획입니다. 아래 각각의 허용 여부, 근거 조항, 별도 승인 필요 여부를 확인 부탁드립니다. 아직 데이터 수집·자동매매를 실행하지 않았습니다.

| Question | 확인받을 정확한 사용 범위 | 관련 Matrix |
|---|---|---|
| Q1 | 승인 API를 예약 호출하여 일별 자료를 반복 수집하고, 정정 감지용 재조회 및 다년 historical retrieval을 수행하는 운영 계획. 요청량·주기·재시도·bulk 제한과 별도 승인 필요 여부 | A02~A04 |
| Q2 | 로컬에 원본을 저장하고 CSV/JSON → Parquet 변환, 타입·단위 normalization, 별도 기업행위 조정본, factor/valuation/Backtest dataset을 만드는 행위. 원본과 자체 계산값을 분리하고 공식 KRX 지표로 표시하지 않는 개인 연구 | S01·S05~S06, T01~T06, P04 |
| Q3 | 본인 전용 암호화 Cloud/Object Storage에 보관하는 행위와 공급 symbol/분류 등 source-derived catalog를 Supabase PostgreSQL에 저장하는 행위. Cloud 사업자의 처리·저장 관여가 제3자 제공에 해당하는지, 위치/접근 조건 | S02~S04 |
| Q4 | Local 원본, Cloud backup, disaster recovery copy 등 복수 사본 유지. 허용 copy 수·위치·복원 절차·사업자 접근 제한 | R02~R04 |
| Q5 | 유효한 이용관계가 유지되는 동안 연구 재현성을 위해 다년 raw/normalized/derived snapshot과 정정 전 vintage를 보관하고 반복 Backtest하는 행위. 보존기간 상한·최신본 교체/삭제 의무 | S07, R01·R05, P04 |
| Q6 | 키 만료·미갱신·계약 종료 각각에 대해 raw/normalized/derived/backup의 비사용 보관과 삭제 범위·기한, 재실행/복원 가능 여부. 종료 후 이용 제한과 충돌하는 재현성 요구를 허용하는 별도 유효 승인 경로가 있는지 | X01~X05 |
| Q7 | 향후 본인 계좌의 deterministic 자동매매 입력과 개인 factor 계산에 Daily Open API를 사용하는 경우 별도 비조회형/지수 계약 적용 여부. 원천을 복원할 수 없는 요약 성과·factor 결과 공개와 dataset 배포의 경계 | P05, T05, B03 |

Q6은 현 약관의 금지 조항을 추론으로 무효화하려는 질문이 아니다. 표준조건을 변경할 수 있는 권한과 적용범위가 명확한 증거가 없으면 종료 후 Backtest FAIL을 유지한다. Q7은 실거래/공개를 허가 없이 진행하기 위한 요청이 아니며 이번 Phase 범위에도 포함되지 않는다.

## Evidence to return and credential boundary

Work에는 계정 준비 여부, 네 API 승인 상태, 만료일, 동의 약관 버전, 권리 질문별 회신만 알려준다. 문서/PR에 남길 수 있는 회신 범위도 확인한다. API key·secret·password·token·계정 식별정보·인증 헤더·DSN은 채팅, PR, 로그, Repository에 넣지 않는다. 화면 전체를 공유하지 말고 해당 상태만 적거나 민감값을 제거한다.

권리의 구체 조건과 공식 회신일/출처를 Matrix 행에 연결한 후 별도 검토한다. `approved=true` 한 줄만으로 storage/retention/backtest 권리를 PASS하지 않는다.

## Secondary sources: no application now

| Source | 지금 사용자가 할 일 | 추후 목적 / 공개 진입점 | 비용·Credential 판단 |
|---|---|---|---|
| OpenDART | 없음 — APPLY_LATER | 재무 원문 권리 해소 후 `인증키 신청/관리` → `인증키 신청`; 인증 후 양식 미확인 | 기본 무료 안내 D01; 추후 사용자 인증키 신청 |
| ECOS | 없음 — APPLY_LATER | 작성기관·보존 조건 확인 후 [공식 API](https://ecos.bok.or.kr/api/#/)에서 신청 안내 확인; 인증 후 클릭 경로 미확정 | 무료 안내 E01; 추후 사용자 인증키 신청 |
| KIS | 없음 — APPLY_LATER | 별도 Broker Gate 때 공식 절차 확인 | 이번에는 조사/가입/키 생성하지 않음 |

권리 회신과 계정 승인 전에는 Sample Audit도 실행하지 않는다. Phase 2 구현과 PR merge는 별도 사용자 승인 대상이다.
