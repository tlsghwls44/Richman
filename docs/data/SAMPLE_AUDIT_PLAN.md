# Read-only Sample Audit Plan

상태: `DRAFT_NOT_AUTHORIZED`, `SAMPLE_AUDIT=NOT_EXECUTED`.
재검토일 2026-09-14. 기준 main `c598a3aec13bff87a85e938ad2ca722e0b8bf314`.

## Entry gate

이 문서는 실행 제안의 초안이다. `KRX_ACTIVE_TERM_RIGHTS_GATE=PASS`, `MARKET_DATA_ACCESS_RIGHTS_GATE=CONDITIONAL_PASS`로 재판정됐지만 **Sample Audit은 아직 승인되거나 실행되지 않았다**. [Rights Gate](MARKET_DATA_RIGHTS_GATE.md)의 계약 연속성 제약과 [Access Checklist](KRX_ACCESS_CHECKLIST.md)의 실행 전 운영 상태를 적용한다.

계정·키·대상 API와 active-term 이용권은 확인됐다. 남은 진입 조건은 실행 시점 `LICENSE_STATUS=ACTIVE`, expiry 기록, 요청 예산·저장 위치·purge 책임자 고정, 사용자의 별도 Sample Audit 승인이다. 계약 만료 이후 이용을 허용한다고 전제하거나 파일 형식으로 종료 조건을 우회하지 않는다.

## Proposed sample boundary

| Dimension | 제안 범위 | 실행 전 확정할 근거 |
|---|---|---|
| Dates | 2018-01 첫 실제 거래일; 2020-03 변동성 구간 중 1일; 2022-01 첫 실제 거래일; 2024-01 첫 실제 거래일; 최근 완료 거래일 | 공식 거래일 자료·공지로 정확한 날짜 확정. 주중 날짜를 거래일로 추정하지 않음 |
| Markets | KOSPI, KOSDAQ | 당시 membership 기준, 현재 master 소급 금지 |
| APIs | 두 시장의 기본정보 + 일별매매, 총 4개 | K05~K08, 각 서비스 승인 상태 |
| Request budget | 4 API × 5 날짜 = 기본 20회; 재시도·승인된 보충 조회 포함 **최대 60회** 제안 | Richman 자체 상한이며 공급자 승인 한도가 아님. 응답 pagination/요청 단위 확인 후 조정은 재승인 |
| Data volume | 승인된 날짜별 응답만; 다년 연속 archive 수집 없음 | 행 수와 응답 크기 사전 확인 가능 범위 기록 |
| Credentials | 로컬 또는 승인 Secret Store | Key가 URL/로그/보고서에 노출되지 않는 승인된 실행 방법. 이 rebaseline에서 API client를 구현하지 않음 |

정확한 날짜·종목·조회 방법은 권리 해소 후 승인안에 고정한다. 현재 알려지지 않은 필드를 얻기 위해 다른 API나 Marketplace 조회로 범위를 자동 확장하지 않는다. 위 60회도 별도 실행 승인 전에는 0회 허용이다.

## Cases and observations

| Case | 확인할 것 | 비교 기준 |
|---|---|---|
| 정상 상장 | 기본정보와 매매정보 결합, 식별자·시장 일치 | 해당 시점 공식 record |
| 신규 상장 | 상장일 전후 membership, 첫 거래일 관측 | 공식 상장 이벤트. 필요 보충 날짜는 요청 예산 내 사전 승인 |
| 과거 상장폐지 | 현재 master에서 빠진 종목의 과거 존재·가격 | 공식 폐지 이벤트/기준 목록과 비교; 현재 목록만으로 누락 판정 금지 |
| 거래정지 | 행 존재 여부, 거래량 0과 결측·미거래의 차이 | 해당 날짜 정지 공지/상태 |
| 우선주 | 보통주와 식별자·주식종류 구분 | security/share type |
| 시장 이전 가능 사례 | 이전 전후 시장·유효일·동일 security 연결 | 공식 이전 사건이 확인된 사례만 선정 |

사례의 종목명/코드와 공식 사건 근거는 실행 승인 시 확정한다. 기본 5일에 사례가 포함되지 않으면 이를 숨기지 않고 `NOT_COVERED`로 남기거나 보충 조회 범위를 재승인받는다. Sample에 폐지 종목 한 개가 존재해도 전체 survivorship control PASS 근거가 되지 않는다.

## Fields and quality checks

필드: standard/short symbol, name, market, observation date, Open/High/Low/Close, Volume, Trading Value, Market Cap, Listed Shares. 각 필드에 supplied / derived / absent를 구분한다. 업종을 나타내지 않는 board/시장구분 필드를 sector로 사용하지 않는다.

요청한 날짜와 실제 반환 기준일을 대조한다. 식별자 uniqueness, 중복·누락, price 범위 관계, 음수/단위, market membership 및 상장주식수 기준일을 확인한다. 정지·기업행위 등으로 단순 관계 검사가 성립하지 않는 행은 오류로 덮어쓰지 않고 격리하여 이유를 기록한다. 결측값을 0으로 치환하거나 생존 종목만 남겨 성공률을 높이지 않는다.

가격은 공식 문서상 raw/단순주가 기준임을 기록하되 표본만으로 모든 기업행위 처리 의미를 확정하지 않는다. 자체 조정을 적용하지 않고 다른 venue 데이터와 합치지 않는다. 네 API로 직접 관측하지 못하는 corporate action, delisting return, historical sector, PIT/restatement는 `NOT_TESTED`를 유지한다.

## Rights-aware evidence and reproducibility

허용받은 보존 범위 안에서만 source/API, query date, fetched_at, response as_of, schema version, source revision(있을 때), checksum, 승인/약관 evidence ID를 기록한다. 데이터 원본·파생 테이블·credential은 Git에 넣지 않는다. Repository 산출물은 공유가 허용된 감사 요약, 범위, 건수, 결측률, 한계만 포함한다.

상세 샘플·checksum/catalog도 공개/보관 가능한 범위를 확인한다. 승인된 저장 위치와 접근자, 보존기한, backup/종료 처리 방침을 실행 기록에 고정한다. 보존 허용이 없으면 현재 재현성 설계를 충족했다고 보고하지 않는다.

## Stop conditions and reporting

인증/권한 오류, rate limit, 승인되지 않은 추가 조건, 예상보다 큰 응답, API 범위 밖 조회 필요, 저장권 불명확 발생 시 중단한다. Key 교체·우회 접속·scraping·대량 재시도로 해결하지 않는다. 일시 오류 재시도도 승인된 예산과 공급자 제한 안에서만 가능하다.

결과는 market × date × case/field별로 `OBSERVED`, `MISSING`, `NOT_COVERED`, `NOT_TESTED`와 근거를 구분한다. 실제 관측 성공, API 접근권 충족, 전체 historical completeness의 결론은 별도로 보고한다.

```text
KRX_ACTIVE_TERM_RIGHTS_GATE=PASS
MARKET_DATA_ACCESS_RIGHTS_GATE=CONDITIONAL_PASS
COVERAGE_GATE=NOT_TESTED
SAMPLE_AUDIT=NOT_EXECUTED
MARKET_DATA_GATE=NO_GO
PHASE_1_STATUS=PASS
PHASE_1_CLOSED=PASS
PHASE_2_IMPLEMENTATION=NOT_STARTED
```

표본 성공만으로 전체 Market Data Gate를 PASS하지 않는다. 이번 PR에서는 어떠한 시장 데이터 요청도 실행하지 않았으며 Sample Audit 또는 Phase 2로 자동 전환하지 않는다.
