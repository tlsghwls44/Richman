# OpenDART Authenticated Non-December Fiscal Year Sample Audit Result

검토일: 2026-09-16  
Repository baseline: `main@5318127494e6f600e2827b1b1cdf36ae440d3368`  
Evidence type: 사용자가 로컬에서 수행한 authenticated read-only audit의 sanitized corpCode/receipt metadata, hashes, XBRL context/value summaries 및 arithmetic results. 이 Repository 작업에서는 OpenDART API를 호출하지 않았고 credential이나 raw corpCode/list JSON/XML/XBRL/ZIP을 전달받거나 저장하지 않았다.

## Verdict

```text
NON_DECEMBER_CANDIDATE=PASS
FISCAL_YEAR_BOUNDARY_SEMANTICS=PASS
NON_DECEMBER_YTD_SEMANTICS=PASS
NON_DECEMBER_INSTANT_SEMANTICS=PASS
NON_DECEMBER_INCOME_STATEMENT_DISCRETE_PARITY=PASS
NON_DECEMBER_PARITY_TESTS=6/6
NON_DECEMBER_CASH_FLOW_PERIOD_SEMANTICS=PASS
NON_DECEMBER_CASH_FLOW_DIRECT_COMPARATOR=NOT_AVAILABLE_IN_SAMPLE
NON_DECEMBER_SCOPE_COMPATIBILITY=PASS
NON_DECEMBER_UNIT_COMPATIBILITY=PASS
NON_DECEMBER_VINTAGE_ORDER_COMPATIBILITY=PASS
NON_DECEMBER_Q4_DIRECT_COMPARATOR=NOT_AVAILABLE_IN_SAMPLE
NON_DECEMBER_FISCAL_YEAR=CONDITIONAL_PASS
PERIOD_ALIGNMENT=CONDITIONAL_PASS
VINTAGE_SAFE_RESTATEMENT_COMPATIBILITY=NOT_TESTED
RAW_TEMP_PURGE=PASS
FINANCIAL_PIT_GATE=CONDITIONAL_PASS
MARKET_DATA_GATE=NO_GO
PHASE_2_IMPLEMENTATION=NOT_STARTED
```

`NON_DECEMBER_FISCAL_YEAR=CONDITIONAL_PASS`는 금비 FY2025 한 회사·한 회계연도·CFS·무정정 clean fixture에서 fiscal context와 Q2/Q3 income-statement arithmetic을 재현한 bounded verdict다. Full-history, 모든 결산월·회사·taxonomy, 결산월 변경 또는 restatement-aware arithmetic을 승인하지 않는다.

## Execution and security boundary

| Item | Evidence |
|---|---|
| API hard cap / used | 8 / 6 |
| Calls | corpCode archive 1, authenticated filing list 1, receipt-specific XBRL 4 |
| Credential cleanup | `OPENDART_KEY_PRESENT=false`, `CREDENTIAL_URI_VARIABLE_PURGE=PASS` |
| Raw cleanup | `RAW_TEMP_PURGE=PASS` |
| Repository state | `GIT_WORKTREE_CLEAN=PASS` |
| Raw handling | corpCode/list JSON/XML, ZIP, XBRL은 TEMP-only 후 삭제 |
| Repository boundary | credential과 raw payload 미포함 |

corpCode provenance:

```text
CORPCODE_ZIP_SHA256=AEEA9CEE553A9C4F27C7E5266575FE0B248C9E78BF49CBF2A68AE2C9371EB407
CORPCODE_XML_SHA256=42760032C2F4B57B2F62476DCC2C4F4C11834AF373E2F7A475AE320AA7E3ED0B
GEUMBI_MATCH_COUNT=1
```

## Fixture and authenticated receipt chain

```text
corp_name=금비
corp_code=00168401
stock_code=008870
market=KOSPI
fiscal_year=FY2025
fiscal_year_start=2024-10-01
fiscal_year_end=2025-09-30
LIST_STATUS=000
TOTAL_COUNT=4
CORRECTION_COUNT=0
SINGLE_VERSION_PERIOD_COUNT=4/4
```

| Period | rcept_dt | rcept_no | report_nm |
|---|---|---|---|
| Q1 | 2025-02-14 | `20250214001827` | 분기보고서 (2024.12) |
| H1 | 2025-05-15 | `20250515002574` | 반기보고서 (2025.03) |
| Q3 | 2025-08-14 | `20250814002001` | 분기보고서 (2025.06) |
| FY | 2025-12-15 | `20251215000379` | 사업보고서 (2025.09) |

Authenticated list provenance:

```text
1D6FE2A61A3CA1C3B27388CD0562E47C3B984F2BF0EE6D93C31FB43AD2C55BF6
```

네 target period가 각각 receipt 하나로 일치했고 correction은 0건이었다. 이는 clean fixture임을 지지하지만 correction-aware arithmetic evidence는 아니다.

## Receipt-specific XBRL provenance

| Period | ZIP SHA-256 | Instance SHA-256 |
|---|---|---|
| Q1 | `66C510A0E6FA684EE815B9B15F799EABE99599F2E0A8A5904A508EA738AC0B71` | `E9758DA4F3B6EAAA14B0D60C494888E80D0D5F99FA3907EE3249A404B03C28D3` |
| H1 | `CACEF2BDBBF11388783955D98649A677BE55466052E8EB23AAEED7917C4ABF45` | `5B6A2E5C209A763BE1F8C64DAD24B706B91A9141D250679B3CFBB697E69076C9` |
| Q3 | `44C0AF8A71BBCF311A2D41D53A8AFAFD3A660996D83ACC394E0AAD9DEC20B367` | `69EC5D1B7ACED65C6B29E2847DB006D16075B40F0D2C037D51B11918338DF778` |
| FY | `5C3CBE6FCC0937B4210B8F3CBB4FF726F0C3311BB89F9C6322CCE155B6280D09` | `40D692E8647803A881FAC11B7345E3CCB4EB261A1E035C6169EB61AB14CA4244` |

모든 ZIP validation이 성공했고 ZIP마다 단일 instance XBRL이 확인됐다. Hash는 provenance이며 의미 판정은 instance context와 fact를 사용했다.

## Fiscal-year context evidence

| Observation | Expected XBRL period | Result |
|---|---|---|
| Q1 YTD | 2024-10-01 ~ 2024-12-31 | PASS |
| H1 YTD | 2024-10-01 ~ 2025-03-31 | PASS |
| Q2 direct | 2025-01-01 ~ 2025-03-31 | PASS |
| Q3 YTD | 2024-10-01 ~ 2025-06-30 | PASS |
| Q3 direct | 2025-04-01 ~ 2025-06-30 | PASS |
| FY | 2024-10-01 ~ 2025-09-30 | PASS |
| Q1 instant | 2024-12-31 | PASS |
| H1 instant | 2025-03-31 | PASS |
| Q3 instant | 2025-06-30 | PASS |
| FY instant | 2025-09-30 | PASS |

```text
FISCAL_CONTEXT_CHECKS=10
FISCAL_CONTEXT_PASS=10
```

2025-01-01~2025-03-31은 달력상 Q1처럼 보이지만 금비 FY2025에서는 fiscal Q2 direct period다. Fiscal quarter identity는 보고서 제목의 월이나 달력 분기가 아니라 verified XBRL context와 fiscal-year boundary에서 파생해야 한다.

## Base CFS compatibility

Base facts는 `ConsolidatedAndSeparateFinancialStatementsAxis=ConsolidatedMember`이고 추가 analytical dimension이 없는 context에서 선택했다.

```text
SCOPE_VALUES=CFS
SCOPE_COMPATIBILITY=PASS
UNIT_VALUES=KRW
UNIT_COMPATIBILITY=PASS
```

검증 concept은 Revenue, OperatingIncomeLoss, ProfitLoss, CashFlowsFromUsedInOperatingActivities, Assets, Liabilities, Equity다. Detail dimension fact를 base statement 값으로 대체하지 않고 CFS/OFS를 혼합하지 않는다.

## Income-statement non-December discrete parity

| Concept | Fiscal quarter | Derived | Direct | Delta | Result |
|---|---|---:|---:|---:|---|
| Revenue | Q2 | 62,619,356,358 | 62,619,356,358 | 0 | PASS |
| Revenue | Q3 | 64,913,056,003 | 64,913,056,003 | 0 | PASS |
| OperatingIncomeLoss | Q2 | -623,135,973 | -623,135,973 | 0 | PASS |
| OperatingIncomeLoss | Q3 | 2,735,477,356 | 2,735,477,356 | 0 | PASS |
| ProfitLoss | Q2 | -608,264,084 | -608,264,084 | 0 | PASS |
| ProfitLoss | Q3 | 766,984,529 | 766,984,529 | 0 | PASS |

```text
DISCRETE_COMPARABLE_TESTS=6
DISCRETE_PASS=6
DISCRETE_FAIL=0
```

이 bounded fixture에서 `H1_YTD - Q1_YTD`와 `Q3_YTD - H1_YTD`가 fiscal direct 3-month facts와 6/6 exact parity를 보였다.

## Q4 and cash-flow limits

`FY_YTD - Q3_YTD`의 derived Q4 후보:

| Concept | Derived Q4 |
|---|---:|
| Revenue | 61,253,434,763 |
| OperatingIncomeLoss | -231,659,051 |
| ProfitLoss | 1,757,395,072 |

Direct fiscal Q4 comparator가 없어 `NON_DECEMBER_Q4_DIRECT_COMPARATOR=NOT_AVAILABLE_IN_SAMPLE`이다.

Operating cash flow는 Q1/H1/Q3/FY 모두 fiscal-year-start 기반 cumulative duration이었다. 차감 후보는 Q1 3,138,548,656, Q2 264,476,432, Q3 7,385,866,722, Q4 2,944,874,618이다. Direct Q2/Q3/Q4 cash-flow comparator가 없으므로 period semantics만 PASS이며 discrete direct parity는 주장하지 않는다.

## Instant balance evidence

Assets, Liabilities, Equity는 Q1/H1/Q3/FY의 각 fiscal period-end instant에서 관측됐고 네 period 모두 `Assets - Liabilities - Equity = 0`이었다.

```text
BALANCE_TESTS=4
BALANCE_PASS=4
NON_DECEMBER_INSTANT_SEMANTICS=PASS
```

Instant balance를 YTD flow subtraction 대상으로 사용하지 않는다.

## Vintage boundary

Filing order는 Q1 2025-02-14 → H1 2025-05-15 → Q3 2025-08-14 → FY 2025-12-15이고, Q2/Q3/Q4 reconstruction input order는 3/3 올바르다.

```text
NON_DECEMBER_VINTAGE_ORDER_COMPATIBILITY=PASS
VINTAGE_SAFE_RESTATEMENT_COMPATIBILITY=NOT_TESTED
```

Correction이 없는 fixture이므로 cutoff별로 정정된 Q1/H1 version을 선택하는 control은 검증하지 않았다.

## Production period contract

```text
Fiscal quarter identity and discrete reconstruction
MUST be derived from verified fiscal-period XBRL context,
not hard-coded calendar-month mappings.
```

각 observation은 entity, fiscal-year start/end, duration 또는 instant, CFS/OFS, concept semantics, currency, unit, dimension set, filing receipt, financial-content version과 effective cutoff를 보존해야 한다. 호환성이 하나라도 불명확하면 subtraction을 수행하지 않고 격리한다.

## Gate impact

```text
NON_DECEMBER_FISCAL_YEAR=CONDITIONAL_PASS
PERIOD_ALIGNMENT=CONDITIONAL_PASS
VINTAGE_SAFE_RESTATEMENT_COMPATIBILITY=NOT_TESTED
WITHDRAWAL_CHAIN=NOT_PROVEN
WITHDRAWAL_EVIDENCE_DEBT=OPEN
RESTATEMENT_CONTROL=CONDITIONAL_PASS
FINANCIAL_PIT_GATE=CONDITIONAL_PASS
MARKET_DATA_GATE=NO_GO
PHASE_2_IMPLEMENTATION=NOT_STARTED
```

## Remaining gaps

- Restatement가 개입된 cutoff별 compatible-vintage subtraction.
- Direct Q4 및 operating-cash-flow discrete comparator.
- 결산월 변경·단축/연장 사업연도와 다른 비12월 회사·업종.
- Cross-year taxonomy/context drift와 broader company/history coverage.
- Periodic withdrawal evidence debt와 기타 Market Data Gate gaps.

```text
BLOCKING_GAPS=VINTAGE_SAFE_RESTATEMENT_ARITHMETIC;Q4_AND_CASH_FLOW_DIRECT_COMPARATORS;FISCAL_YEAR_CHANGE_AND_BROADER_NON_DECEMBER_COVERAGE;CROSS_YEAR_TAXONOMY_DRIFT;WITHDRAWAL_EVIDENCE_DEBT;OTHER_MARKET_DATA_GATES
RECOMMENDED_NEXT_GATE=OPENDART_VINTAGE_SAFE_RESTATEMENT_ARITHMETIC_EVIDENCE
```
