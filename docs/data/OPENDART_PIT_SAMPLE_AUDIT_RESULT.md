# OpenDART Authenticated Financial PIT Sample Audit Result

검토일: 2026-09-14  
Repository baseline: `main` `3da31930dcc07bc240511306239c61db3174fa6b`  
Evidence type: 사용자 로컬 authenticated execution에서 생성한 sanitized metadata·aggregate·hash와 공개 DART receipt 교차검토. Raw XML/XBRL/ZIP 및 credential은 전달받거나 저장하지 않았다.

## Decision

```text
OPENDART_API_ACCESS=PASS
ORIGINAL_FILING_RETRIEVAL=PASS
CORRECTION_CHAIN=CONDITIONAL_PASS
FILING_TIMESTAMP=CONDITIONAL
CFS_OFS_CONTROL=CONDITIONAL_PASS
PERIOD_ALIGNMENT=CONDITIONAL_PASS
PIT_VALUE_REPRODUCTION=PASS
RESTATEMENT_CONTROL=CONDITIONAL_PASS
FINANCIAL_PIT_GATE=CONDITIONAL_PASS
MARKET_DATA_GATE=NO_GO
PHASE_2_IMPLEMENTATION=NOT_STARTED
```

`FINANCIAL_PIT_GATE=CONDITIONAL_PASS`는 receipt별 원본·정정 XBRL을 구분하고 실제 변경값을 cutoff에 따라 재현할 수 있다는 bounded evidence를 뜻한다. exact filing time, multiple/withdrawal chain, 비12월 결산, 분기 누적값, taxonomy drift, full-history coverage와 보관권이 미완이므로 PASS로 올리지 않는다. 전체 `MARKET_DATA_GATE`도 기존 KRX·sector·calendar·corporate-action·macro 미결을 포함하여 `NO_GO`를 유지한다.

## Execution and security evidence

| Item | Observed | Review |
|---|---|---|
| Authenticated disclosure search | `DART_STATUS=000`, initial `ROW_COUNT=10` | OpenDART success contract와 일치 |
| Receipt identifier | length 14 | 공식 `rcept_no` contract와 일치 |
| Actual calls | approximately 11 | bounded sample; full coverage 의미 아님 |
| Credential handling | `CREDENTIAL_LOGGED=false`, `OPENDART_KEY_PRESENT=false` after audit | PASS for reported credential cleanup |
| Repository handling | `RAW_DOCUMENTS_COMMITTED=false` | raw XML/XBRL/ZIP 없음 |
| Temporary raw purge | not supplied as final evidence | `RAW_TEMP_PURGE=NOT_EVIDENCED`; PASS로 추정하지 않음 |

## Evidence register

| ID | Evidence type | Description | Boundary |
|---|---|---|---|
| U-OD-01 | `USER_SANITIZED_EXECUTION` | authenticated search success, about 11 calls, no credential logging | Work에서 호출을 독립 replay하지 않음 |
| U-OD-02 | `USER_SANITIZED_METADATA` | 회사·보고서·receipt·filing date와 report role | raw response 없음 |
| U-OD-03 | `USER_SANITIZED_HASH` | receipt별 XBRL ZIP validity와 SHA-256 | hash는 identity evidence이지 source rights evidence 아님 |
| U-OD-04 | `USER_SANITIZED_AGGREGATE` | context/fact counts와 semantic mismatch count | full XBRL corpus 아님 |
| U-OD-05 | `USER_SANITIZED_VALUE_TEST` | 7개 core CFS 값과 T0/T1/T2/T3 selection | 단일 회사·연간·12월 결산 표본 |
| O-OD-01 | `OFFICIAL_API_DOC` | [공시검색](https://opendart.fss.or.kr/guide/detail.do?apiGrpCd=DS001&apiId=2019001) | `rcept_no`, `rcept_dt`, correction/withdrawal discovery contract |
| O-OD-02 | `OFFICIAL_API_DOC` | [공시서류 원본파일](https://opendart.fss.or.kr/guide/detail.do?apiGrpCd=DS001&apiId=2019003) | receipt별 document ZIP contract |
| O-OD-03 | `OFFICIAL_API_DOC` | [재무제표 원본 XBRL](https://opendart.fss.or.kr/guide/detail.do?apiGrpCd=DS003&apiId=2019019) | XBRL receipt/report download contract |
| O-OD-04 | `OFFICIAL_API_DOC` | [단일회사 전체재무제표](https://opendart.fss.or.kr/guide/detail.do?apiGrpCd=DS003&apiId=2019020) | CFS/OFS·report code·current response contract; vintage selector 대체 불가 |

공개 DART receipt URL과 검색 색인은 회사·보고서·receipt 존재를 보조 확인했다. Work의 공개 viewer fetch는 502로 raw content를 재검증하지 못했으므로, 수치·hash·context 결과는 U-OD evidence로 명확히 한정한다.

## Case A — Samsung Electronics normal periodic filing

- 2022–2025 정기보고서 16건을 authenticated search로 조회했다.
- 해당 bounded result에서 정정·철회 후보가 없었다.
- 정상적인 annual/semiannual/quarterly discovery baseline으로만 사용한다.
- 이 결과는 삼성전자 전체 DART 역사에 정정이 없다는 주장이 아니다.

## Case B-1 — Sam Chun Dang Pharm non-numeric correction

| Version | `rcept_no` | reported `rcept_dt` | Report |
|---|---|---|---|
| Original | `20260320001096` | `20260320` | 사업보고서 (2025.12) |
| Corrected | `20260602000573` | `20260604` | [기재정정]사업보고서 (2025.12) |

- receipt별 document/XBRL ZIP 재취득, ZIP validity 및 서로 다른 SHA-256이 보고됐다.
- `CHANGED_NUMERIC_FACTS=0`, `ORIGINAL_ONLY_CORE=0`, `CORRECTED_ONLY_CORE=0`.
- 정정 제출은 반드시 숫자 정정을 뜻하지 않는다는 negative-control 사례다.
- corrected receipt 번호의 날짜형 prefix와 보고된 `rcept_dt`가 다르다. Richman은 두 source field를 그대로 보존하고 receipt 번호에서 filing date/time을 추론하지 않는다.

## Case B-2 — JEIL M&S financial restatement

| Version | `rcept_no` | Filing date | Report |
|---|---|---|---|
| Original | `20250407002516` | 2025-04-07 | 사업보고서 (2024.12) |
| Corrected | `20260604000112` | 2026-06-04 | [기재정정]사업보고서 (2024.12) |

`20250320000260` 사업보고서제출기한연장신고서는 periodic financial statement version이 아니므로 이 chain에서 제외한다. 공시 검색 결과를 보고서명만으로 연결하지 않고 report type과 원문 역할을 검증해야 한다.

### Reproducible objects

```text
ORIGINAL_XBRL_ZIP_VALID=true
ORIGINAL_XBRL_SHA256=5175dd5fbd4d47c17387468abb41a7a6687baf6e00c45610815b0f377352445a
CORRECTED_XBRL_ZIP_VALID=true
CORRECTED_XBRL_SHA256=5a51f924ef96318610923ddc1bd707deee9ef9f72a0579b4f5b908f7884e7e3e
```

서로 다른 hash는 두 receipt package가 구분된다는 evidence다. 내용의 의미적 차이는 아래 context/fact 비교로 별도 검증한다.

### Context and fact parity

```text
ORIGINAL_CONTEXT_COUNT=73
CORRECTED_CONTEXT_COUNT=73
COMMON_CONTEXT_COUNT=73
COMMON_CONTEXT_RATIO=1
CONTEXT_SEMANTIC_MISMATCH_COUNT=0

ORIGINAL_NUMERIC_FACTS=655
CORRECTED_NUMERIC_FACTS=708
COMMON_NUMERIC_FACT_KEYS=557
CHANGED_NUMERIC_FACTS=165
CORE_FINANCIAL_CHANGE_COUNT=135
ORIGINAL_ONLY_CORE=38
CORRECTED_ONLY_CORE=135
```

Context ID 문자열뿐 아니라 period/dimension semantics가 모두 일치했다고 보고됐다. 전체 fact 수와 common/only count는 서로 양립하며, core count는 전체 fact count의 부분집합으로 해석한다.

### Required concept changes — CFS, FY 2024

| Concept | Original | Corrected |
|---|---:|---:|
| Revenue | 247,486,444,077 | 149,488,935,612 |
| OperatingIncomeLoss | -129,616,247,330 | -87,813,977,555 |
| ProfitLoss | -121,503,849,953 | -104,872,944,785 |
| Assets | 323,358,429,639 | 478,192,127,798 |
| Liabilities | 342,334,702,797 | 498,037,054,409 |
| Equity | -18,976,273,158 | -19,844,926,611 |
| CashFlowsFromUsedInOperatingActivities | -63,556,938,225 | -63,971,954,951 |

독립 산술검사에서 양 version 모두 `Assets = Liabilities + Equity`가 정확히 성립한다. 이는 제출값의 외부 정확성을 보증하지 않지만 sanitized evidence의 내부 일관성을 지지한다. CFS와 OFS는 XBRL dimension으로 분리됐으며, 이번 표는 CFS만 사용한다.

## PIT cutoff test

Exact public filing time은 확인되지 않았다. 로컬 validation은 오직 이 sample에 대해 `effective_at = filing date + 1 calendar day`를 사용했다. 이는 production 규칙이 아니다. Richman production policy는 날짜만 확인되는 경우 **그 날짜보다 뒤인 첫 검증된 KRX 거래 세션의 개장 이후**를 사용하며, holiday/exception session을 calendar로 확인하지 못하면 eligibility=false다.

| Cutoff | Expected | Selected value: Revenue CFS |
|---|---|---:|
| T0 = 2025-04-06 | none | none |
| T1 = 2025-04-08 | original | 247,486,444,077 |
| T2 = 2026-06-03 | original | 247,486,444,077 |
| T3 = 2026-06-05 | corrected | 149,488,935,612 |

```text
PIT_TEST_COUNT=4
PIT_TEST_PASS_COUNT=4
PIT_TEST_FAIL_COUNT=0
PIT_VALUE_REPRODUCTION=PASS
```

이 테스트는 후일 정정값이 T1/T2로 소급되지 않고 correction cutoff 이후 T3에서만 선택된다는 것을 입증하는 bounded evidence다.

## Gate review

| Gate | Verdict | Basis and remaining limit |
|---|---|---|
| `OPENDART_API_ACCESS` | `PASS` | authenticated search status 000과 receipt discovery 성공 |
| `ORIGINAL_FILING_RETRIEVAL` | `PASS` | original/corrected receipt별 document/XBRL ZIP 재취득과 validity/hash 확인 |
| `CORRECTION_CHAIN` | `CONDITIONAL_PASS` | 두 2-version chain과 extension-report exclusion 확인; multiple correction·withdrawal 미검증 |
| `FILING_TIMESTAMP` | `CONDITIONAL` | official date 사용 가능; exact public time 없음 |
| `CFS_OFS_CONTROL` | `CONDITIONAL_PASS` | one real restatement에서 XBRL dimension separation 확인; broader taxonomy/company coverage 미검증 |
| `PERIOD_ALIGNMENT` | `CONDITIONAL` | December annual instant/duration context 확인; non-December와 quarterly YTD 미검증 |
| `PIT_VALUE_REPRODUCTION` | `PASS` | one changed CFS concept에 대한 T0/T1/T2/T3 4/4 통과 |
| `RESTATEMENT_CONTROL` | `CONDITIONAL_PASS` | numeric and non-numeric corrections 구분, append-only selection 입증; complex chains 미검증 |
| `FINANCIAL_PIT_GATE` | `CONDITIONAL_PASS` | OpenDART PIT path viability 입증; production/full-history acceptance는 아님 |
| `MARKET_DATA_GATE` | `NO_GO` | financial 및 비금융 blocking gaps가 남음 |

## Blocking gaps

1. Exact filing/receipt public time과 same-day ordering.
2. Multiple correction and withdrawal chain, missing-original recovery.
3. Broader non-December coverage, fiscal-year change and shortened/extended fiscal periods beyond the bounded 금비 FY2025 fixture.
4. Quarterly cumulative YTD to discrete-quarter reconstruction.
5. Taxonomy/context drift across years and industries.
6. Broader company, report-type, delisted-company and history coverage.
7. Long-term raw/XBRL retention, cloud backup, normalized/derived retention rights.
8. `RAW_TEMP_PURGE=PASS` final cleanup evidence.
9. Existing KRX full-history/calendar/action/terminal-value, historical sector and macro vintage gaps.

## Recommended next gate

`RECOMMENDED_NEXT_GATE=OPENDART_CROSS_YEAR_TAXONOMY_DRIFT_EVIDENCE`

이 next Gate는 rights와 multiple/withdrawal/period edge-case evidence를 닫기 위한 문서·sample 검증이다. Phase 2 loader, factor, DB schema 또는 production pipeline 구현 승인이 아니다.



## Period-alignment evidence supplement — 2026-09-16

기존 annual restatement sample과 별도로 삼성전자 2024년 Q1/H1/Q3/FY receipt 4건을 authenticated read-only로 검증했다. 상세 evidence와 hash는 [Period Alignment Sample Audit Result](OPENDART_PERIOD_ALIGNMENT_SAMPLE_AUDIT_RESULT.md)에 있다.

```text
API_CALLS_USED=5
PERIOD_VERSION_SINGLE_RECEIPT=4/4
PERIOD_CORRECTION_COUNT=0
INCOME_STATEMENT_PARITY_TESTS=6/6
BALANCE_SANITY_PASS=4/4
VINTAGE_ORDER_PASS=3/3
RAW_TEMP_PURGE=PASS
```

이 clean CFS fixture는 Q2/Q3 income-statement YTD subtraction의 direct parity, 누적 operating-cash-flow context, balance-sheet instant semantics와 filing order를 지지한다. 후속 별도 fixture에서 correction-aware vintage arithmetic은 bounded `CONDITIONAL_PASS`, 비12월 결산도 bounded `CONDITIONAL_PASS`로 재판정됐지만 Q4·cash-flow direct comparator와 broader coverage는 미검증이다.

```text
QUARTERLY_YTD_SEMANTICS=PASS
INSTANT_BALANCE_SEMANTICS=PASS
CFS_OFS_PERIOD_SCOPE=PASS
INCOME_STATEMENT_DISCRETE_PARITY=PASS
CASH_FLOW_PERIOD_SEMANTICS=PASS
CASH_FLOW_DISCRETE_RECONSTRUCTION=CONDITIONAL_PASS
Q4_DIRECT_COMPARATOR=NOT_AVAILABLE_IN_SAMPLE
VINTAGE_ORDER_COMPATIBILITY=PASS
VINTAGE_SAFE_RESTATEMENT_COMPATIBILITY=CONDITIONAL_PASS
DISCRETE_FLOW_RECONSTRUCTION=CONDITIONAL_PASS
NON_DECEMBER_FISCAL_YEAR=CONDITIONAL_PASS
PERIOD_ALIGNMENT=CONDITIONAL_PASS
FINANCIAL_PIT_GATE=CONDITIONAL_PASS
MARKET_DATA_GATE=NO_GO
PHASE_2_IMPLEMENTATION=NOT_STARTED
RECOMMENDED_NEXT_GATE=OPENDART_CROSS_YEAR_TAXONOMY_DRIFT_EVIDENCE
```


## Non-December fiscal-year evidence supplement — 2026-09-16

금비 FY2025 authenticated sample은 calendar month가 아닌 fiscal-period XBRL context를 기준으로 Q1/H1/Q3/FY를 정렬했고, fiscal Q2/Q3 income-statement subtraction을 direct 3-month fact와 6/6 비교했다. 상세 결과는 [Non-December Fiscal Year Sample Result](OPENDART_NON_DECEMBER_FISCAL_YEAR_SAMPLE_AUDIT_RESULT.md)에 있다.

```text
NON_DECEMBER_CANDIDATE=PASS
FISCAL_YEAR_BOUNDARY_SEMANTICS=PASS
NON_DECEMBER_YTD_SEMANTICS=PASS
NON_DECEMBER_INSTANT_SEMANTICS=PASS
NON_DECEMBER_INCOME_STATEMENT_DISCRETE_PARITY=PASS
NON_DECEMBER_PARITY_TESTS=6/6
NON_DECEMBER_FISCAL_YEAR=CONDITIONAL_PASS
PERIOD_ALIGNMENT=CONDITIONAL_PASS
VINTAGE_SAFE_RESTATEMENT_COMPATIBILITY=CONDITIONAL_PASS
RAW_TEMP_PURGE=PASS
FINANCIAL_PIT_GATE=CONDITIONAL_PASS
MARKET_DATA_GATE=NO_GO
PHASE_2_IMPLEMENTATION=NOT_STARTED
RECOMMENDED_NEXT_GATE=OPENDART_CROSS_YEAR_TAXONOMY_DRIFT_EVIDENCE
```


## Vintage-safe restatement arithmetic evidence supplement — 2026-09-19

하이소닉(현 케이이엠텍) FY2024 authenticated receipt별 XBRL의 상세 evidence는 [Vintage-Safe Restatement Arithmetic Sample](OPENDART_VINTAGE_SAFE_RESTATEMENT_ARITHMETIC_SAMPLE_AUDIT_RESULT.md)에 있다.

```text
AUTHENTICATED_RECEIPT_CHAIN=PASS
Q1_RESTATEMENT_VALUE_CHANGE=PASS
DIRECT_Q2_COMPARATOR=PASS
RECEIPT_DATE_ORDERING=PASS
CUT_A_DIRECT_Q2_FACT_ELIGIBILITY=PASS
CUT_A_DERIVED_BATCH_ELIGIBILITY=FALSE
CUT_A_MIXED_VINTAGE_REJECTION=PASS
CUT_A_QUARANTINED_CONCEPTS=OperatingIncomeLoss,ProfitLoss
CUT_B_POST_CORRECTION_PARITY=PASS
CUT_B_DERIVED_Q2_COMPATIBILITY=PASS_BOUNDED_TO_TESTED_CONCEPTS_AND_CONTEXT
LOOKAHEAD_CONTAMINATION_RISK_DEMONSTRATED=PASS
MIXED_VINTAGE_FAILURE_DEMONSTRATED=PASS
VINTAGE_SAFE_RESTATEMENT_COMPATIBILITY=CONDITIONAL_PASS
RAW_TEMP_PURGE=PASS
```

CUT_A의 cross-receipt derived batch는 two-concept mismatch로 격리하지만 같은 H1 receipt의 direct Q2 fact는 독립적으로 eligible하다. CUT_B parity는 한 entity·FY·Q2·CFS/KRW·세 concept/context에만 적용한다. Exact trading-session `effective_at`, Q3/Q4, OFS/non-KRW 및 cross-year taxonomy는 별도 evidence가 필요하다.

```text
RESTATEMENT_CONTROL=CONDITIONAL_PASS
FINANCIAL_PIT_GATE=CONDITIONAL_PASS
MARKET_DATA_GATE=NO_GO
PHASE_2_IMPLEMENTATION=NOT_STARTED
RECOMMENDED_NEXT_GATE=OPENDART_CROSS_YEAR_TAXONOMY_DRIFT_EVIDENCE
```


## Cross-year taxonomy-drift evidence supplement — 2026-09-19

삼성전자 FY2023~FY2025 annual CFS의 receipt-specific XBRL 상세 결과는 [Cross-Year Taxonomy Drift Sample](OPENDART_CROSS_YEAR_TAXONOMY_DRIFT_SAMPLE_AUDIT_RESULT.md)에 있다.

~~~text
AUTHENTICATED_ANNUAL_RECEIPT_CHAIN=PASS
RECEIPT_SPECIFIC_XBRL=PASS
CORE_FACT_TESTS=21/21
COMPARATIVE_FACT_TESTS=14/14
TAXONOMY_VERSION_DRIFT_DETECTED=PASS
CORE_CONCEPT_EXPANDED_QNAME_DRIFT_DETECTED=PASS
DRIFTED_CORE_CONCEPTS=1/7
DRIFTED_CONCEPT=OperatingIncomeLoss
FY23_TO_FY24_VALUE_PARITY=7/7
FY24_TO_FY25_VALUE_PARITY=7/7
OPERATING_INCOME_CROSS_TAXONOMY_BRIDGE=PASS
CANONICAL_MAPPING_REQUIRED=PASS
CROSS_YEAR_TAXONOMY_DRIFT=CONDITIONAL_PASS
RAW_TEMP_PURGE=PASS
~~~

Comparative bridge는 bounded mapping evidence이며 same local name/value/QName만으로 automatic equivalence를 허용하지 않는다. 미해결 drift는 TAXONOMY_DRIFT_UNRESOLVED로 격리한다.

~~~text
VINTAGE_SAFE_RESTATEMENT_COMPATIBILITY=CONDITIONAL_PASS
RESTATEMENT_CONTROL=CONDITIONAL_PASS
PERIOD_ALIGNMENT=CONDITIONAL_PASS
FINANCIAL_PIT_GATE=CONDITIONAL_PASS
MARKET_DATA_GATE=NO_GO
WITHDRAWAL_CHAIN=NOT_PROVEN
WITHDRAWAL_EVIDENCE_DEBT=OPEN
PHASE_2_IMPLEMENTATION=NOT_STARTED
RECOMMENDED_NEXT_GATE=KRX_TRADING_SESSION_EFFECTIVE_AT_EVIDENCE
~~~
