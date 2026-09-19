# OpenDART Authenticated Period Alignment Sample Audit Result

검토일: 2026-09-16  
Repository baseline: `main@402407f75b8dd73f5fbeb043fef96d066660d17e`  
Evidence type: 사용자가 로컬에서 수행한 authenticated read-only audit의 sanitized receipt metadata, hashes, context/value summaries 및 arithmetic results. 이 Repository 작업에서는 OpenDART API를 호출하지 않았고 credential이나 raw JSON/XML/XBRL/ZIP을 전달받거나 저장하지 않았다.

## Verdict

```text
QUARTERLY_YTD_SEMANTICS=PASS
INSTANT_BALANCE_SEMANTICS=PASS
CFS_OFS_PERIOD_SCOPE=PASS
INCOME_STATEMENT_DISCRETE_PARITY=PASS
INCOME_STATEMENT_PARITY_TESTS=6/6
CASH_FLOW_PERIOD_SEMANTICS=PASS
CASH_FLOW_DISCRETE_RECONSTRUCTION=CONDITIONAL_PASS
Q4_DIRECT_COMPARATOR=NOT_AVAILABLE_IN_SAMPLE
VINTAGE_ORDER_COMPATIBILITY=PASS
VINTAGE_SAFE_RESTATEMENT_COMPATIBILITY=CONDITIONAL_PASS
DISCRETE_FLOW_RECONSTRUCTION=CONDITIONAL_PASS
NON_DECEMBER_FISCAL_YEAR=CONDITIONAL_PASS
PERIOD_ALIGNMENT=CONDITIONAL_PASS
RAW_TEMP_PURGE=PASS
FINANCIAL_PIT_GATE=CONDITIONAL_PASS
MARKET_DATA_GATE=NO_GO
PHASE_2_IMPLEMENTATION=NOT_STARTED
```

`PERIOD_ALIGNMENT=CONDITIONAL_PASS`는 삼성전자 2024년 12월 결산 CFS clean fixture에서 분기 누적·직접 3개월 값, 시점값, scope와 filing 순서를 재현한 bounded verdict다. Full-history, 모든 회사·taxonomy 또는 정정이 개입된 산술을 승인하지 않는다.

## Execution and security boundary

| Item | Evidence |
|---|---|
| API hard cap / used | 12 / 5 |
| Calls | authenticated filing list 1, receipt-specific XBRL 4 |
| Credential cleanup | `OPENDART_KEY_PRESENT=false`, `CREDENTIAL_URI_VARIABLE_PURGE=PASS` |
| Raw cleanup | `RAW_TEMP_PURGE=PASS` |
| Repository state | `GIT_WORKTREE_CLEAN=PASS` |
| Credential/raw handling | credential 미출력·미저장, raw list JSON/ZIP/XBRL TEMP-only 후 삭제 |

Authenticated list response provenance digest:

```text
9A397E941AB91C2345DE29B43D015A559167EF81336B1FBC28E78D0678A1A9E5
```

## Sample fixture

| Period | rcept_dt | rcept_no | report_nm |
|---|---|---|---|
| Q1 | 2024-05-16 | `20240516001421` | 분기보고서 (2024.03) |
| H1 | 2024-08-14 | `20240814003284` | 반기보고서 (2024.06) |
| Q3 | 2024-11-14 | `20241114002642` | 분기보고서 (2024.09) |
| FY | 2025-03-11 | `20250311001085` | 사업보고서 (2024.12) |

```text
corp_name=삼성전자
corp_code=00126380
stock_code=005930
fiscal_year=2024
LIST_STATUS=000
TARGET_COUNT=4
PERIOD_VERSION_SINGLE_RECEIPT=4/4
PERIOD_CORRECTION_COUNT=0
```

각 target period는 이 bounded search에서 receipt 하나만 확인됐다. 이 표본은 restatement가 없는 clean fixture이며 correction-aware period arithmetic의 증거가 아니다.

## Receipt-specific XBRL provenance

| Period | ZIP SHA-256 | Instance SHA-256 |
|---|---|---|
| Q1 | `2C971FD44068C8E824480711B21E529A04BA0E5B640FEF29F728A671BDA02ED4` | `91472DA77585D9D78F216B591FA82ED45FE123B72FE52D9DB8D424D3A93AD20E` |
| H1 | `66CFEA34A60EEE7CA36EDA0E1C7BD5F01643B234793A684040F61E0128121F10` | `D0851DD40DD2732DDA5AE816882CDE7016A539452D70CC84B12AA0EEEE05079E` |
| Q3 | `377C88E8786BB99D6E912FD235C8E993859F5CEF588644FCA63A56BA18A3F0A0` | `7FFD71F1C17601A7DA37479CA10EEEEAECCCA9DA2CC756465DC12F84FD6639A9` |
| FY | `695395DEA16BF90A5EB660F3265278F8ECD7E41416B0DAF8691D3399898AEE99` | `7906639A78C6CD5EB38283F6FF479634CFF9A2E476BAA9569DFA11959B7F75A6` |

네 ZIP 모두 validation에 성공했고 ZIP마다 단일 instance XBRL이 확인됐다. Container hash만으로 의미를 추론하지 않고 instance context와 fact를 사용했다.

## Base CFS selection

Core concepts:

- `ifrs-full:Revenue`
- `dart:OperatingIncomeLoss`
- `ifrs-full:ProfitLoss`
- `ifrs-full:CashFlowsFromUsedInOperatingActivities`
- `ifrs-full:Assets`
- `ifrs-full:Liabilities`
- `ifrs-full:Equity`

Base CFS fact는 `ConsolidatedAndSeparateFinancialStatementsAxis=ConsolidatedMember`이고 추가 analytical dimension이 없는 context에서 선택했다. Equity component, fair-value hierarchy 등 detail dimension fact는 base statement 값에서 제외했다. CFS와 OFS를 silent fallback 또는 mixed subtraction으로 결합하지 않는다.

## Income-statement duration evidence

Revenue의 관측 기간과 값:

| Observation | Duration | Value |
|---|---|---:|
| Q1 YTD | 2024-01-01 ~ 2024-03-31 | 71,915,601,000,000 |
| H1 YTD | 2024-01-01 ~ 2024-06-30 | 145,983,903,000,000 |
| Q2 direct 3M | 2024-04-01 ~ 2024-06-30 | 74,068,302,000,000 |
| Q3 YTD | 2024-01-01 ~ 2024-09-30 | 225,082,634,000,000 |
| Q3 direct 3M | 2024-07-01 ~ 2024-09-30 | 79,098,731,000,000 |
| FY | 2024-01-01 ~ 2024-12-31 | 300,870,903,000,000 |

`OperatingIncomeLoss`와 `ProfitLoss`도 같은 duration 구조를 보였다.

### Direct discrete parity

| Concept | Quarter | Derived | Direct | Delta | Result |
|---|---|---:|---:|---:|---|
| Revenue | Q2 | 74,068,302,000,000 | 74,068,302,000,000 | 0 | PASS |
| Revenue | Q3 | 79,098,731,000,000 | 79,098,731,000,000 | 0 | PASS |
| OperatingIncomeLoss | Q2 | 10,443,878,000,000 | 10,443,878,000,000 | 0 | PASS |
| OperatingIncomeLoss | Q3 | 9,183,371,000,000 | 9,183,371,000,000 | 0 | PASS |
| ProfitLoss | Q2 | 9,841,345,000,000 | 9,841,345,000,000 | 0 | PASS |
| ProfitLoss | Q3 | 10,100,904,000,000 | 10,100,904,000,000 | 0 | PASS |

```text
DISCRETE_DIRECT_COMPARABLE_TESTS=6
DISCRETE_DIRECT_PASS=6
DISCRETE_DIRECT_FAIL=0
```

따라서 이 표본의 세 income-statement concept에서 `H1_YTD - Q1_YTD`와 `Q3_YTD - H1_YTD`가 direct 3-month fact와 6/6 exact parity를 보였다.

## Q4 boundary

`FY_YTD - Q3_YTD`로 산출한 후보값:

| Concept | Derived Q4 |
|---|---:|
| Revenue | 75,788,269,000,000 |
| OperatingIncomeLoss | 6,492,703,000,000 |
| ProfitLoss | 7,754,394,000,000 |

Annual base context에서 2024-10-01~2024-12-31 direct Q4 comparator를 확보하지 못했다. 따라서 `Q4_DIRECT_COMPARATOR=NOT_AVAILABLE_IN_SAMPLE`이며 Q4를 direct-parity PASS로 세지 않는다.

## Cash-flow duration evidence

| Observation | Duration | Operating cash flow |
|---|---|---:|
| Q1 | 2024-01-01 ~ 2024-03-31 | 11,866,306,000,000 |
| H1 | 2024-01-01 ~ 2024-06-30 | 28,761,716,000,000 |
| Q3 | 2024-01-01 ~ 2024-09-30 | 50,960,350,000,000 |
| FY | 2024-01-01 ~ 2024-12-31 | 72,982,621,000,000 |

이 표본의 operating cash flow는 cumulative duration context다. 차감 후보는 Q1 11,866,306,000,000, Q2 16,895,410,000,000, Q3 22,198,634,000,000, Q4 22,022,271,000,000이다. Direct Q2/Q3/Q4 cash-flow comparator가 없어 기간 의미는 PASS지만 산술 결과는 `CONDITIONAL_PASS`다.

## Balance-sheet instant evidence

Assets, Liabilities, Equity는 각각 Q1 2024-03-31, H1 2024-06-30, Q3 2024-09-30, FY 2024-12-31 instant context에서 관측됐다.

```text
BALANCE_SANITY_TESTS=4
BALANCE_SANITY_PASS=4
BALANCE_SANITY_FAIL=0
```

각 period에서 `Assets - Liabilities - Equity = 0`이었다. 이는 instant 값을 YTD flow subtraction에 사용하지 않는 정책을 지지한다.

## Vintage boundary

Filing order는 Q1 2024-05-16 → H1 2024-08-14 → Q3 2024-11-14 → FY 2025-03-11이고, Q2/Q3/Q4 재구성 입력 순서가 3/3 올바르다.

```text
VINTAGE_ORDER_PASS=3/3
VINTAGE_ORDER_COMPATIBILITY=PASS
VINTAGE_SAFE_RESTATEMENT_COMPATIBILITY=CONDITIONAL_PASS
```

이 삼성전자 clean fixture 자체에는 정정 receipt가 없었다. 후속 [Vintage-Safe Restatement Arithmetic Sample](OPENDART_VINTAGE_SAFE_RESTATEMENT_ARITHMETIC_SAMPLE_AUDIT_RESULT.md)은 별도 하이소닉 FY2024 fixture에서 cutoff별 mixed-vintage rejection과 direct-vs-derived eligibility를 검증하여 global verdict를 bounded `CONDITIONAL_PASS`로 갱신한다.

## Reconstruction eligibility contract

Discrete subtraction은 flow account에만 허용하며 아래가 모두 호환되어야 한다.

- same entity and fiscal year
- same statement scope and CFS/OFS
- same concept/taxonomy semantics
- same currency and unit
- compatible duration and consolidation scope
- compatible continuing/discontinued-operation scope
- no unresolved restatement mismatch
- each input is the compatible financial-content version available at cutoff

하나라도 불일치하면 `DISCRETE_RECONSTRUCTION_ELIGIBILITY=false`와 구체적 quarantine reason을 기록한다. Instant balance는 차감하지 않는다. Direct 3-month fact가 존재하면 derived 값과 parity를 검사하며, 차감값을 무조건 우선하지 않는다.

## Gate impact

이 evidence는 기존 `PERIOD_ALIGNMENT=CONDITIONAL`을 bounded `CONDITIONAL_PASS`로 올린다. 그러나 다음은 유지한다.

```text
WITHDRAWAL_CHAIN=NOT_PROVEN
WITHDRAWAL_EVIDENCE_DEBT=OPEN
RESTATEMENT_CONTROL=CONDITIONAL_PASS
FINANCIAL_PIT_GATE=CONDITIONAL_PASS
MARKET_DATA_GATE=NO_GO
PHASE_2_IMPLEMENTATION=NOT_STARTED
```

## Remaining gaps

- Q4 및 cash-flow discrete direct comparator.
- Restatement가 개입된 cutoff별 compatible-vintage subtraction은 별도 bounded fixture에서 `CONDITIONAL_PASS`; Q3/Q4, OFS/non-KRW 및 broader coverage는 미검증.
- Non-December FY2025 bounded fixture는 `CONDITIONAL_PASS`; 결산월 변경·단축/연장 사업연도와 broader non-December coverage는 미검증.
- Cross-year taxonomy/context drift와 broader company/history coverage.
- Periodic withdrawal evidence debt와 기타 Market Data Gate gaps.

```text
BLOCKING_GAPS=CROSS_YEAR_TAXONOMY_DRIFT;Q3_Q4_AND_CASH_FLOW_VINTAGE_ARITHMETIC;FISCAL_YEAR_CHANGE_AND_BROADER_NON_DECEMBER_COVERAGE;WITHDRAWAL_EVIDENCE_DEBT;OTHER_MARKET_DATA_GATES
RECOMMENDED_NEXT_GATE=OPENDART_CROSS_YEAR_TAXONOMY_DRIFT_EVIDENCE
```


## Non-December fiscal-year evidence supplement — 2026-09-16

[Non-December Fiscal Year Sample Result](OPENDART_NON_DECEMBER_FISCAL_YEAR_SAMPLE_AUDIT_RESULT.md)는 금비 FY2025 CFS clean fixture의 authenticated receipt별 XBRL에서 2024-10-01~2025-09-30 fiscal boundary를 검증했다. Context 10/10, Q2/Q3 income-statement direct parity 6/6, balance sanity 4/4, CFS/KRW scope와 vintage order가 모두 일치했다.

```text
FISCAL_YEAR_BOUNDARY_SEMANTICS=PASS
NON_DECEMBER_YTD_SEMANTICS=PASS
NON_DECEMBER_INSTANT_SEMANTICS=PASS
NON_DECEMBER_INCOME_STATEMENT_DISCRETE_PARITY=PASS
NON_DECEMBER_PARITY_TESTS=6/6
NON_DECEMBER_CASH_FLOW_PERIOD_SEMANTICS=PASS
NON_DECEMBER_CASH_FLOW_DIRECT_COMPARATOR=NOT_AVAILABLE_IN_SAMPLE
NON_DECEMBER_Q4_DIRECT_COMPARATOR=NOT_AVAILABLE_IN_SAMPLE
NON_DECEMBER_FISCAL_YEAR=CONDITIONAL_PASS
PERIOD_ALIGNMENT=CONDITIONAL_PASS
VINTAGE_SAFE_RESTATEMENT_COMPATIBILITY=CONDITIONAL_PASS
```

PASS는 한 회사·한 FY·무정정 CFS fixture에 한정한다. Fiscal identity와 산술은 calendar month가 아니라 verified fiscal-period XBRL context에서 파생한다.


## Vintage-safe restatement arithmetic evidence supplement — 2026-09-19

[Vintage-Safe Restatement Arithmetic Sample](OPENDART_VINTAGE_SAFE_RESTATEMENT_ARITHMETIC_SAMPLE_AUDIT_RESULT.md)은 하이소닉(현 케이이엠텍) FY2024 CFS/KRW의 Q1 original, H1 original, Q1 correction receipt별 XBRL을 검증했다.

- CUT_A의 H1 YTD − Q1 original은 Revenue만 direct Q2와 일치하고 OperatingIncomeLoss와 ProfitLoss는 각각 540,000,000원 불일치하여 derived batch를 격리했다.
- 같은 H1 receipt의 direct Q2 fact는 derived arithmetic과 독립적으로 eligible하다.
- CUT_B의 H1 YTD − Q1 corrected는 세 concept 모두 direct Q2와 3/3 exact parity였다.
- 미래 correction을 CUT_A에 소급하면 수치상 parity를 만들지만 look-ahead contamination이다.
- Receipt date ordering은 PASS이나 verified KRX session 기반 exact `effective_at`은 별도 debt다.

```text
VINTAGE_ARITHMETIC_CANDIDATE=PASS
CUT_A_DIRECT_Q2_FACT_ELIGIBILITY=PASS
CUT_A_DERIVED_BATCH_ELIGIBILITY=FALSE
CUT_A_MIXED_VINTAGE_REJECTION=PASS
CUT_B_POST_CORRECTION_PARITY=PASS
CUT_B_DERIVED_Q2_COMPATIBILITY=PASS_BOUNDED_TO_TESTED_CONCEPTS_AND_CONTEXT
LOOKAHEAD_CONTAMINATION_RISK_DEMONSTRATED=PASS
MIXED_VINTAGE_FAILURE_DEMONSTRATED=PASS
VINTAGE_SAFE_RESTATEMENT_COMPATIBILITY=CONDITIONAL_PASS
```

이 verdict는 한 회사·한 FY·Q2·CFS/KRW·세 concept에 한정한다. `PERIOD_ALIGNMENT=CONDITIONAL_PASS`, `RESTATEMENT_CONTROL=CONDITIONAL_PASS`, `FINANCIAL_PIT_GATE=CONDITIONAL_PASS`, `MARKET_DATA_GATE=NO_GO`를 유지한다.
