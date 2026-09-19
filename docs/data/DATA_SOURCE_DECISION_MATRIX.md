# Data Source Decision Matrix

원 감사 기준: 2026-09-13 / main `b12c78b245ffea6f6d52f9c3a974f262ba184d68`. 2026-09-14 authenticated sample evidence는 [결과](KRX_SAMPLE_AUDIT_RESULT.md)와 [증거표](KRX_COVERAGE_EVIDENCE.md)에 추가했다.
공식 문서 근거·약관·미검증 사항은 [Audit](DATA_SOURCE_DEEP_AUDIT.md#sources)에 있다. 아래 Preferred는 조건부 기술 추천이며 사용권 또는 데이터 품질 승인과 다르다. Backup도 자동 전환 허가가 아니다.

| Dataset | Preferred | Backup | History | PIT | Delisted | Automation | Cost | License | Verdict |
|---|---|---|---|---|---|---|---|---|---|
| Symbol Master | KRX 기본정보 | 허가된 KRX 납품 + KIND/DART 대조 | KRX 서비스 2010-01-04부터; 상태/ID 체인 미검증 | 효력일·관측일 분리 필요 | 명세만으로 완전성 불명 | 승인 API 후보 | API 무료 우선, 납품 견적 미확인 | 장기 snapshot 권리 확인 | CONDITIONAL |
| Historical Universe | KRX 역사 snapshot + 사건 원장 | 역사 membership 보장 licensed feed | 2018 기준 전 종목 복원 미검증 | membership와 당시 알려진 상태 분리 | 폐지·장기정지 대조 필수 | 사건 feed의 허가 경로 미정 | 무료 우선, 유료 가능 | 사건 보관·가공 권한 미결 | CONDITIONAL |
| OHLCV | KRX 양 시장 일별매매 | 허가된 역사 납품; KIS는 표본 보조만 | 시작 공지는 있으나 종목별 coverage 미검증 | Daily 확정/수정 시각 미정 | 폐지 가격 표본 미검증 | KRX 승인 API; KIS integration 제외 | 무료 API 후보 | 원/정규화/파생/백업 권리 미결 | CONDITIONAL |
| Corporate Actions | KIND 효력 공지 + receipt 원문 | 계약된 action feed | 유형별 완전 이력 미정 | 공지·효력·권리일 분리 | 합병·청산·terminal cash 포함 필요 | 공개 화면은 API 허가 아님 | 무료 증거/유료 feed 후보 | 원문 및 가공 사건표 권리 확인 | CONDITIONAL |
| Calendar | KRX 연간 운영·예외 공지 | 허가된 공식 session 파일 | 2018 이후 모든 연도와 예외 대조 필요 | 당시 공지와 최종 실제 세션 구분 | 해당 없음 | 자동 배포 계약 미확인 | 공개 공지 우선 | calendar 가공/저장 범위 확인 | CONDITIONAL |
| Sector | 효력일 포함 KRX 산업분류 | 역사 분류 licensed feed | 현재 분류만으로 불충분 | vintage 미검증 | 폐지기업 분류 필요 | 허가 feed 미선정 | 견적 미확인 | 납품·재사용 계약 필요 | CONDITIONAL |
| Financials | OpenDART receipt 원문/XBRL | as-reported PIT 계약 feed | 전체재무 명세 2015년부터; 원문별 가용성 별도 | receipt별 최초/정정 확인 필요 | 폐지 법인 receipt coverage 미검증 | 승인 OpenDART API | 무료 우선 | 첨부 원문·장기 저장 권리 확인 | CONDITIONAL |
| Valuation | PIT 재무 + 원가격·당시 주식수 직접 계산 | 정의/vintage 있는 공급 지표 | 입력 coverage 교집합만 | 모든 분모·분자 cutoff 준수 | terminal event와 재무 결측 처리 | 입력 권리 확보 후 자체 계산 | 계산 자체 별도 구독 없음 | 파생지표 권리가 입력 계약에 종속 | CONDITIONAL |
| Macro | ECOS + 작성기관 발표 증거 | 작성기관 원문/vintage feed | series/item별 상이; 수록기간 미확정 | 조회값과 발표 vintage 별도 | 해당 없음 | ECOS 승인 API | 무료 우선 | 원 작성기관 제한·출처·보관 확인 | CONDITIONAL |

## Authenticated KRX sample rebaseline — 2026-09-14

| Dataset | New evidence | Revised Gate |
|---|---|---|
| Symbol Master | KOSPI/KOSDAQ five-date snapshots; daily/master row parity; corrected short-code join | CONDITIONAL — sampled schema works, full identity/event history not certified |
| Historical Universe | 287 securities present only in 2018 were all present in 2018 daily; two later-delisted cases officially confirmed | CONDITIONAL — full-session recall and all event types remain open |
| OHLCV | Five dates per market; no duplicate/missing IDs, date mismatch, negative or null/blank values | CONDITIONAL — price/action/update semantics not complete |
| Corporate Actions | Samsung Electronics 50:1 split and suspension window match issuer primary disclosures | CONDITIONAL — one split cannot cover all action types |
| Calendar | Sample dates returned consistently | CONDITIONAL — complete official session/exception calendar not tested |

`KRX_SAMPLE_AUDIT=PASS`, `KRX_MARKET_CORE_GATE=CONDITIONAL_PASS`, and `COVERAGE_GATE=CONDITIONAL_PASS` apply only to the bounded evidence. The dataset-level verdicts above remain CONDITIONAL and the overall `MARKET_DATA_GATE=NO_GO`.

## OpenDART financial PIT rebaseline — 2026-09-14

| Dataset | New evidence | Revised Gate |
|---|---|---|
| Financials | Official search/receipt/XBRL/current financial API contracts reviewed; authenticated receipt bytes not fetched | CONDITIONAL source feasibility; `FINANCIAL_PIT_GATE=NO_GO` |
| Restatements | Correction/withdrawal discovery signals exist, but no complete byte-verified chain or changed-value T1/T2/T3 test | `RESTATEMENT_CONTROL=FAIL` |
| Filing time | Official search response exposes receipt date; exact public time not established by reviewed contract | CONDITIONAL; next verified KRX session rule remains |
| Rights | XML extraction/research use is positively described; long-term raw/XBRL retention, backup, normalized corpus and derived retention not explicit | CONDITIONAL |

`OPENDART_API_ACCESS=CONDITIONAL`, `PIT_VALUE_REPRODUCTION=FAIL`, and `FINANCIAL_PIT_GATE=NO_GO`. The bounded KRX verdicts remain unchanged: `KRX_MARKET_CORE_GATE=CONDITIONAL_PASS`, `COVERAGE_GATE=CONDITIONAL_PASS`. Overall `MARKET_DATA_GATE=NO_GO`.

## Authenticated OpenDART PIT sample rebaseline — 2026-09-14

| Dataset | New evidence | Revised Gate |
|---|---|---|
| API/search | Authenticated status 000, 14-character receipts, about 11 bounded calls | `OPENDART_API_ACCESS=PASS` |
| Original filing retrieval | Original/corrected document and XBRL ZIP reacquisition, validity and distinct hashes | `ORIGINAL_FILING_RETRIEVAL=PASS` |
| Restatement | JEIL M&S FY2024 CFS: 73/73 semantic contexts, 165 changed numeric facts, 135 core changes | `RESTATEMENT_CONTROL=CONDITIONAL_PASS` |
| PIT selection | Revenue T0/T1/T2/T3 selection 4/4; correction not backfilled | `PIT_VALUE_REPRODUCTION=PASS` |
| Scope/period | CFS/OFS dimension separation in one annual December-fiscal-year case | `CFS_OFS_CONTROL=CONDITIONAL_PASS`, `PERIOD_ALIGNMENT=CONDITIONAL` |
| Timestamp | Filing date available; exact public time not established | `FILING_TIMESTAMP=CONDITIONAL` |
| Rights | Long-term raw/XBRL retention and backup/derived retention still not explicit | CONDITIONAL |

`FINANCIAL_PIT_GATE=CONDITIONAL_PASS`: bounded path viability is evidenced, but multiple/withdrawal chains, non-December years, quarterly YTD, taxonomy drift, broader coverage and rights remain open. `KRX_MARKET_CORE_GATE=CONDITIONAL_PASS` and `COVERAGE_GATE=CONDITIONAL_PASS` are unchanged. Overall `MARKET_DATA_GATE=NO_GO`, and `PHASE_2_IMPLEMENTATION=NOT_STARTED`.

## Excluded or limited paths

- 현재 상장목록을 과거에 적용: FAIL. historical membership 대체 불가.
- 현재 재작성된 연도별 재무 API 값에 공시 지연만 더하기: historical PIT 용도 FAIL.
- 산업분류 대신 소속부 사용, 현재 sector 소급: FAIL.
- pykrx를 원천 데이터나 사용권으로 취급: FAIL. wrapper는 KRX/Naver 접근 구현이며 core 수집 후보에서 제외.
- FnSpace 공개 기본 license의 DB 구축 경로: FAIL. 별도 계약이 요구를 해결하는지는 미확인.
- 금융위 시세 API: 지연/가공·재배포 제한 때문에 주 수집원으로 선정하지 않음. 원 공급이 같아 KRX 독립 검증원도 아님.
- KIS 차트: broker 보조 후보. 장기 보관·폐지·조정 정의가 미검증이므로 완전 역사 원장으로 선정하지 않음.

## Acceptance order

1. 허용 목적/저장/보존/파생/계약 종료/클라우드 권리 확인.
2. identifier와 historical membership, 폐지 및 세션의 전수 coverage 확인.
3. 원가격·기업행위의 의미와 사건 표본 검증.
4. 재무 원문 vintage, restatement, 업종/거시 발표 이력의 별도 수용.
5. dataset manifest와 재현성 규칙 검증 후 사용자에게 구현 승인 요청.

`MARKET_DATA_GATE=NO_GO`. 한 후보 API가 무료이고 동작하더라도 나머지 필수 증거를 대체하지 않는다. [G01–G08](DATA_SOURCE_DEEP_AUDIT.md#required-evidence-before-reopening-the-gate)의 미결을 해소하기 전 Phase 2 구현 범위는 0이다.

## OpenDART official written-rights rebaseline — 2026-09-15

사용자가 받은 OpenDART/FSS 공식 회신의 sanitized 의미를 [OpenDART Rights Evidence](OPENDART_RIGHTS_EVIDENCE.md)에 기록했다. 개인식별정보, 계정정보, credential 및 회신 원문은 Repository에 저장하지 않았다.

| Dataset / right | Written evidence | Revised Gate |
|---|---|---|
| Private storage and retention | 본인 전용 local/private cloud, active-term raw XML/XBRL 장기 보관 허용 | `OPENDART_PRIVATE_CLOUD_RIGHT=PASS`, `OPENDART_LONG_TERM_RETENTION_RIGHT=PASS` |
| Backup | 본인 전용 장애복구 backup/duplicate 허용 | `OPENDART_BACKUP_RIGHT=PASS` |
| Transformation and PIT corpus | Parsing, normalization, Parquet, PIT financial dataset 생성·보관 허용 | `OPENDART_NORMALIZATION_RIGHT=PASS` |
| Derived/internal research | Ratio/factor 파생 및 반복 개인 backtest 허용 | `OPENDART_DERIVED_DATA_RIGHT=PASS`, `OPENDART_INTERNAL_BACKTEST_RIGHT=PASS` |
| Redistribution | Raw 배포 금지; 원천을 복원할 수 없는 직접 도출 연구 결과 공개 가능 | `OPENDART_REDISTRIBUTION_RIGHT=CONDITIONAL_PASS` |
| Post-termination | Raw/backup purge; raw-equivalent normalized 자료는 별도 허용 없이는 이용중단; non-reversible derived result는 개인 재사용 가능 | `OPENDART_POST_TERMINATION_RIGHT=CONDITIONAL_PASS` |

`OPENDART_ACTIVE_TERM_RIGHTS_GATE=PASS`, `OPENDART_RIGHTS_GATE=CONDITIONAL_PASS`로 재판정한다. Raw redistribution restriction과 post-termination lifecycle 조건 때문에 전체 Rights Gate를 PASS로 올리지 않는다.

Complex-chain 및 전체 Gate는 변경하지 않는다: `MULTI_CORRECTION_CHAIN=CONDITIONAL_PASS`, `WITHDRAWAL_CHAIN=NOT_PROVEN`, `OPENDART_COMPLEX_CHAIN_GATE=NO_GO`, `FINANCIAL_PIT_GATE=CONDITIONAL_PASS`, `MARKET_DATA_GATE=NO_GO`, `PHASE_2_IMPLEMENTATION=NOT_STARTED`.

## Authenticated OpenDART complex-chain sample rebaseline — 2026-09-15

사용자가 로컬에서 수행한 authenticated read-only audit의 sanitized evidence는 [Complex Chain Sample Result](OPENDART_COMPLEX_CHAIN_SAMPLE_AUDIT_RESULT.md)에 기록했다. API key와 raw ZIP/XML/XBRL은 Repository에 포함하지 않았다.

| Dataset / control | New evidence | Revised Gate |
|---|---|---|
| Entity and filing group | 세아홀딩스 authenticated corp_code 단일 match와 동일 FY2023 사업보고서 receipt 3건 | `FILING_VERSION_CHAIN=PASS` |
| Multiple corrections | Original, correction 1, correction 2의 공식 `rcept_dt`, `rm`, receipt별 document/XBRL 확보 | `MULTI_CORRECTION_CHAIN=PASS` |
| Financial-content versions | Original→C1 instance XBRL 변경, C1→C2 instance XBRL 동일; financial/non-financial correction semantics 일치 | `FINANCIAL_CONTENT_VERSIONING=PASS` |
| Withdrawal | 한화생명 periodic filing 45건에서 `rm=철` 0건인 negative sample뿐 | `WITHDRAWAL_CHAIN=NOT_PROVEN` |
| Cleanup | Session key 제거, current audit TEMP 삭제, clean worktree 확인 | `RAW_TEMP_PURGE=PASS` — current Complex Chain audit only |

PASS는 동일 original filing group의 authenticated ordered corrections와 content evolution 재현 범위다. OpenDART가 explicit immediate-predecessor field를 제공한다거나 full-history completeness가 확인됐다는 의미가 아니다.

`OPENDART_COMPLEX_CHAIN_GATE=NO_GO`, `RESTATEMENT_CONTROL=CONDITIONAL_PASS`, `FINANCIAL_PIT_GATE=CONDITIONAL_PASS`, `MARKET_DATA_GATE=NO_GO`, `PHASE_2_IMPLEMENTATION=NOT_STARTED`를 유지한다. 다음 blocker는 실제 정기보고서 withdrawal/invalidation chain이다.


## OpenDART periodic-withdrawal candidate discovery rebaseline — 2026-09-16

공개 공식 source 기반 candidate discovery에서는 A001/A002/A003 periodic financial filing의 filing → withdrawal/invalidation → replacement 또는 verified no-replacement 구조를 receipt 수준으로 입증할 strong/medium candidate를 찾지 못했다. OpenDART 검색 계약의 `rm=철`은 철회 또는 철회 간주 상태 신호지만 관계 chain 자체를 제공하지 않는다. 자본시장법 제122조 제6항의 철회 간주 규정을 periodic filing evidence로 전용하지 않는다.

```text
PERIODIC_WITHDRAWAL_CANDIDATE_DISCOVERY=NOT_FOUND
STRONG_CANDIDATE_COUNT=0
MEDIUM_CANDIDATE_COUNT=0
PRIMARY_CANDIDATE=NONE
WITHDRAWAL_CHAIN=NOT_PROVEN
WITHDRAWAL_EVIDENCE_DEBT=OPEN
WITHDRAWAL_LOCAL_AUDIT=DEFERRED_NO_VERIFIED_CANDIDATE
WITHDRAWAL_FAIL_CLOSED_POLICY=DEFINED_NOT_EMPIRICALLY_VALIDATED
WITHDRAWAL_SEARCH=DEFERRED
OPENDART_COMPLEX_CHAIN_GATE=NO_GO
RESTATEMENT_CONTROL=CONDITIONAL_PASS
FINANCIAL_PIT_GATE=CONDITIONAL_PASS
MARKET_DATA_GATE=NO_GO
PHASE_2_IMPLEMENTATION=NOT_STARTED
RECOMMENDED_NEXT_GATE=OPENDART_CROSS_YEAR_TAXONOMY_DRIFT_EVIDENCE
```

정확한 결론은 `NO_VERIFIED_PERIODIC_WITHDRAWAL_CANDIDATE_FOUND`이며 withdrawal 부재를 의미하지 않는다. Verified candidate가 없으므로 random authenticated scanning과 local API budget은 활성화하지 않는다. Withdrawal debt는 공식 receipt 발견, 공식 evidence 개선 또는 historical corpus audit에서 periodic `rm=철` row가 발견될 때 재개한다.


## Authenticated OpenDART period-alignment sample rebaseline — 2026-09-16

사용자가 로컬에서 수행한 bounded authenticated read-only audit의 sanitized evidence는 [Period Alignment Sample Result](OPENDART_PERIOD_ALIGNMENT_SAMPLE_AUDIT_RESULT.md)에 기록했다. Credential과 raw JSON/XML/XBRL/ZIP은 Repository에 포함하지 않았고, 호출 5회 후 key·TEMP cleanup과 clean worktree가 확인됐다.

| Dataset / control | New evidence | Revised Gate |
|---|---|---|
| Quarterly income flow | 삼성전자 2024 CFS Revenue/OperatingIncomeLoss/ProfitLoss의 Q2/Q3 YTD subtraction과 direct 3-month fact 6/6 exact parity | `QUARTERLY_YTD_SEMANTICS=PASS`, `INCOME_STATEMENT_DISCRETE_PARITY=PASS` |
| Cash flow | Q1/H1/Q3/FY operating cash flow가 fiscal-year-start 누적 duration context | `CASH_FLOW_PERIOD_SEMANTICS=PASS`; direct discrete comparator 부재로 reconstruction은 `CONDITIONAL_PASS` |
| Balance sheet | 네 quarter-end instant context, Assets=Liabilities+Equity 4/4 | `INSTANT_BALANCE_SEMANTICS=PASS` |
| Statement scope | base CFS dimension을 고정하고 detail dimension 및 OFS 혼합 제외 | `CFS_OFS_PERIOD_SCOPE=PASS`; broader global control은 `CFS_OFS_CONTROL=CONDITIONAL_PASS` |
| Vintage order | Q1→H1→Q3→FY input order 3/3 | `VINTAGE_ORDER_COMPATIBILITY=PASS`; restatement-aware arithmetic은 `NOT_TESTED` |
| Remaining edge cases | Q4/cash-flow direct comparator, non-December year, taxonomy drift, correction-aware vintage | `DISCRETE_FLOW_RECONSTRUCTION=CONDITIONAL_PASS`, `NON_DECEMBER_FISCAL_YEAR=NOT_TESTED` |

```text
PERIOD_ALIGNMENT=CONDITIONAL_PASS
FINANCIAL_PIT_GATE=CONDITIONAL_PASS
MARKET_DATA_GATE=NO_GO
PHASE_2_IMPLEMENTATION=NOT_STARTED
RECOMMENDED_NEXT_GATE=OPENDART_CROSS_YEAR_TAXONOMY_DRIFT_EVIDENCE
```

이 rebaseline은 한 회사·한 회계연도·12월 결산·CFS clean fixture에 한정된다. Withdrawal debt, restatement control과 다른 Market Data Gate는 변경하지 않는다.


## Authenticated OpenDART non-December fiscal-year sample rebaseline — 2026-09-16

사용자가 로컬에서 수행한 bounded authenticated read-only audit의 sanitized evidence는 [Non-December Fiscal Year Sample Result](OPENDART_NON_DECEMBER_FISCAL_YEAR_SAMPLE_AUDIT_RESULT.md)에 기록했다. Credential과 raw corpCode/list JSON/XML/XBRL/ZIP은 Repository에 포함하지 않았고, 호출 6회 후 key·TEMP cleanup과 clean worktree가 확인됐다.

| Dataset / control | New evidence | Revised Gate |
|---|---|---|
| Entity and receipt chain | 금비 corp_code 단일 match, FY2025 Q1/H1/Q3/FY receipt 4건, correction 0 | `NON_DECEMBER_CANDIDATE=PASS` |
| Fiscal boundary | 2024-10-01~2025-09-30, duration/instant context 10/10 | `FISCAL_YEAR_BOUNDARY_SEMANTICS=PASS`, `NON_DECEMBER_YTD_SEMANTICS=PASS` |
| Income flow | fiscal Q2/Q3 Revenue/OperatingIncomeLoss/ProfitLoss derived/direct 6/6 exact parity | `NON_DECEMBER_INCOME_STATEMENT_DISCRETE_PARITY=PASS` |
| Balance sheet | fiscal period-end instant와 회계등식 4/4 | `NON_DECEMBER_INSTANT_SEMANTICS=PASS` |
| Scope/unit/order | CFS, KRW, Q1→H1→Q3→FY input order | scope/unit/vintage-order `PASS` |
| Remaining limits | Q4/cash-flow direct comparator, restatement-aware arithmetic, broader non-December/history | `NON_DECEMBER_FISCAL_YEAR=CONDITIONAL_PASS` |

```text
PERIOD_ALIGNMENT=CONDITIONAL_PASS
VINTAGE_SAFE_RESTATEMENT_COMPATIBILITY=CONDITIONAL_PASS
FINANCIAL_PIT_GATE=CONDITIONAL_PASS
MARKET_DATA_GATE=NO_GO
PHASE_2_IMPLEMENTATION=NOT_STARTED
RECOMMENDED_NEXT_GATE=OPENDART_CROSS_YEAR_TAXONOMY_DRIFT_EVIDENCE
```

Fiscal quarter identity는 calendar-month mapping이 아니라 verified fiscal-period XBRL context에서 파생한다. 이 rebaseline은 한 회사·한 FY·무정정 CFS fixture에 한정되며 withdrawal debt, restatement control과 다른 Market Data Gate를 변경하지 않는다.


## Authenticated OpenDART vintage-safe restatement arithmetic rebaseline — 2026-09-19

사용자가 로컬에서 수행한 bounded authenticated read-only audit의 sanitized evidence는 [Vintage-Safe Restatement Arithmetic Sample Result](OPENDART_VINTAGE_SAFE_RESTATEMENT_ARITHMETIC_SAMPLE_AUDIT_RESULT.md)에 기록했다. Credential과 raw corpCode/list JSON/XML/XBRL/ZIP은 Repository에 포함하지 않았고, 호출 5회 후 key·TEMP cleanup과 clean worktree가 확인됐다.

| Dataset / control | New evidence | Revised Gate |
|---|---|---|
| Entity and receipt chain | 하이소닉(현 케이이엠텍) corp_code 단일 match; Q1 original → H1 original → Q1 correction | `AUTHENTICATED_RECEIPT_CHAIN=PASS`, `RECEIPT_DATE_ORDERING=PASS` |
| Core restatement | Q1 OperatingIncomeLoss·ProfitLoss 각각 +540,000,000 변경 | `Q1_RESTATEMENT_VALUE_CHANGE=PASS` |
| Direct comparator | H1 receipt의 Revenue/OperatingIncomeLoss/ProfitLoss direct Q2 fact | `DIRECT_Q2_COMPARATOR=PASS` |
| CUT_A | original Q1 subtraction 1/3 match, two concepts +540,000,000 mismatch | direct fact PASS, derived batch FALSE, mixed-vintage rejection PASS |
| CUT_B | corrected Q1 subtraction 3/3 exact parity | `PASS_BOUNDED_TO_TESTED_CONCEPTS_AND_CONTEXT` |
| Compatibility | CFS, KRW, stable QNames, compatible fiscal duration | scope/unit/QName PASS |
| Remaining boundary | Exact KRX-session effective_at, Q3/Q4, OFS/non-KRW, cross-year taxonomy and broader history | global PASS 아님 |

```text
VINTAGE_ARITHMETIC_CANDIDATE=PASS
LOOKAHEAD_CONTAMINATION_RISK_DEMONSTRATED=PASS
MIXED_VINTAGE_FAILURE_DEMONSTRATED=PASS
VINTAGE_SAFE_RESTATEMENT_COMPATIBILITY=CONDITIONAL_PASS
RESTATEMENT_CONTROL=CONDITIONAL_PASS
FINANCIAL_PIT_GATE=CONDITIONAL_PASS
MARKET_DATA_GATE=NO_GO
PHASE_2_IMPLEMENTATION=NOT_STARTED
RECOMMENDED_NEXT_GATE=OPENDART_CROSS_YEAR_TAXONOMY_DRIFT_EVIDENCE
```

Direct discrete fact와 cross-receipt derived reconstruction은 독립 eligibility를 가진다. Availability alone은 restatement compatibility가 아니며, 호환성이 입증되지 않은 subtraction은 `RESTATEMENT_VERSION_MISMATCH`로 fail closed 한다.


## Authenticated OpenDART cross-year taxonomy-drift rebaseline — 2026-09-19

사용자가 로컬에서 수행한 bounded authenticated read-only audit의 sanitized evidence는 [Cross-Year Taxonomy Drift Sample Result](OPENDART_CROSS_YEAR_TAXONOMY_DRIFT_SAMPLE_AUDIT_RESULT.md)에 기록했다. Credential과 raw list JSON/XML/XBRL/ZIP은 Repository에 포함하지 않았고, 호출 4회 후 key·TEMP cleanup이 확인됐다.

| Dataset / control | New evidence | Revised Gate |
|---|---|---|
| Annual receipt chain | 삼성전자 FY2023/FY2024/FY2025 annual receipt 각각 단일 match | AUTHENTICATED_ANNUAL_RECEIPT_CHAIN=PASS |
| Base fact coverage | 7 concepts × 3 FY, 각 pair 단일 selected CFS fact | CORE_FACT_COVERAGE=PASS, CORE_FACT_TESTS=21/21 |
| Taxonomy drift | FY2023→FY2024 DART namespace 변경, OperatingIncomeLoss expanded QName 변경 | version/QName drift detection PASS |
| Comparative bridge | FY2023→FY2024 및 FY2024→FY2025 각각 7/7 exact value parity | OPERATING_INCOME_CROSS_TAXONOMY_BRIDGE=PASS |
| Base context/unit/precision | selected facts 기준 context signature, unit, decimals 7/7 안정 | all PASS |
| Mapping control | source expanded QName와 canonical concept 분리; 미해결 drift fail closed | CANONICAL_MAPPING_REQUIRED=PASS |
| Remaining boundary | one entity, three FY, CFS, KRW-compatible facts, seven concepts | CROSS_YEAR_TAXONOMY_DRIFT=CONDITIONAL_PASS |

~~~text
DRIFTED_CORE_CONCEPTS=1/7
DRIFTED_CONCEPT=OperatingIncomeLoss
STABLE_CORE_CONCEPTS=6/7
FY23_TO_FY24_VALUE_PARITY=7/7
FY24_TO_FY25_VALUE_PARITY=7/7
FY23_TO_FY24_QNAME_CHANGED=1/7
FY24_TO_FY25_QNAME_CHANGED=0/7
CANONICAL_MAPPING_REQUIRED=PASS
CROSS_YEAR_TAXONOMY_DRIFT=CONDITIONAL_PASS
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

이 evidence는 public candidate hypothesis를 수정한다. FY2023→FY2024에서 실제 drift가 있었고 FY2024→FY2025 tested core concepts는 0/7 QName change였다. Same local name/value 자동 mapping은 금지하며 broader taxonomy·entity·scope·currency/history debt는 남는다.


## KRX trading-session financial availability rebaseline — 2026-09-19

| Control | Evidence | Verdict |
|---|---|---|
| Normal session | Official KRX regular trading 09:00~15:30 | PASS |
| Holiday rule | Official KRX holiday categories | PASS |
| Exceptional controls | Official KIND 2024 CSAT and 2025 year-opening notices | PASS_BOUNDED_TO_TESTED_OFFICIAL_CONTROLS |
| Next session date | Five authenticated KOSPI Daily fixtures | PASS (5/5) |
| Same-day rejection | date-only filing cannot be used on filing date | PASS |
| Session open mapping | default plus effective-dated official override | CONDITIONAL_PASS |
| Financial available_at | next verified session's verified open | CONDITIONAL_PASS |

Gate ID `KRX_TRADING_SESSION_EFFECTIVE_AT_EVIDENCE`는 traceability를 위해 유지한다. Financial PIT field는 `available_at`이고 generic `effective_at`을 재정의하지 않는다. Unverified session/open time은 각각 `UNVERIFIED_TRADING_SESSION`, `UNVERIFIED_SESSION_OPEN_TIME`으로 fail closed 한다.

~~~text
KRX_TRADING_SESSION_EFFECTIVE_AT=CONDITIONAL_PASS
TIME_FIELD_SEMANTICS=ALIGNED_AFTER_DOC_UPDATE
CROSS_YEAR_TAXONOMY_DRIFT=CONDITIONAL_PASS
VINTAGE_SAFE_RESTATEMENT_COMPATIBILITY=CONDITIONAL_PASS
RESTATEMENT_CONTROL=CONDITIONAL_PASS
PERIOD_ALIGNMENT=CONDITIONAL_PASS
FINANCIAL_PIT_GATE=CONDITIONAL_PASS
KRX_MARKET_CORE_GATE=CONDITIONAL_PASS
MARKET_DATA_GATE=NO_GO
WITHDRAWAL_CHAIN=NOT_PROVEN
WITHDRAWAL_EVIDENCE_DEBT=OPEN
PHASE_2_IMPLEMENTATION=NOT_STARTED
RECOMMENDED_NEXT_GATE=KRX_HISTORICAL_EXCEPTIONAL_SESSION_CALENDAR_COMPLETENESS_EVIDENCE
~~~
