# OpenDART Authenticated Vintage-Safe Restatement Arithmetic Sample Audit Result

검토일: 2026-09-19  
Repository baseline: `main@6f8ae5d4add96c30cd3a7eb7353b374ea235d046`  
Evidence type: 사용자가 로컬에서 수행한 authenticated read-only audit의 sanitized corpCode·receipt metadata, hashes, XBRL context/value summaries 및 arithmetic results. 이 Repository 작업에서는 OpenDART API를 호출하지 않았고 credential이나 raw corpCode/list JSON/XML/XBRL/ZIP을 전달받거나 저장하지 않았다.

## Verdict

```text
VINTAGE_ARITHMETIC_CANDIDATE=PASS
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
SCOPE_COMPATIBILITY=PASS
UNIT_COMPATIBILITY=PASS
QNAME_COMPATIBILITY=PASS
VINTAGE_SAFE_RESTATEMENT_COMPATIBILITY=CONDITIONAL_PASS
RESTATEMENT_CONTROL=CONDITIONAL_PASS
FINANCIAL_PIT_GATE=CONDITIONAL_PASS
MARKET_DATA_GATE=NO_GO
PHASE_2_IMPLEMENTATION=NOT_STARTED
```

`VINTAGE_SAFE_RESTATEMENT_COMPATIBILITY=CONDITIONAL_PASS`는 하이소닉(현 케이이엠텍) FY2024 한 회사·한 회계연도·Q2 reconstruction·CFS·KRW 및 Revenue/OperatingIncomeLoss/ProfitLoss 세 concept에 한정된다. Full-history, 모든 회사·concept·scope·currency, Q3/Q4, exact effective time 또는 production engine 동작을 승인하지 않는다.

## Execution and security boundary

| Item | Evidence |
|---|---|
| API hard cap / used | 8 / 5 |
| Calls | corpCode archive 1, authenticated disclosure list 1, receipt-specific XBRL 3 |
| Credential cleanup | `OPENDART_KEY_PRESENT=false`, `CREDENTIAL_URI_VARIABLE_PURGE=PASS` |
| Raw cleanup | `RAW_TEMP_PURGE=PASS` |
| Local Repository state | `GIT_WORKTREE_CLEAN=PASS` |
| Raw handling | corpCode/list JSON/XML 및 XBRL ZIP/instance는 TEMP-only 후 삭제 |
| Repository boundary | credential과 raw payload 미포함 |

## Fixture identity

Historical issuer name은 하이소닉이고 current corpCode name은 케이이엠텍이다. 동일 corp_code와 stock_code가 연결되므로 회사명 변경을 다른 entity로 해석하지 않는다.

```text
corp_code=00542898
historical_corp_name=하이소닉
current_corp_name=케이이엠텍
stock_code=106080
fiscal_year=2024
statement_scope=CFS
currency=KRW
TARGET_RECONSTRUCTION=Q2
TARGET_FORMULA=H1_YTD-Q1_YTD
TARGET_CORP_MATCH_COUNT=1
```

corpCode provenance:

```text
CORPCODE_ZIP_SHA256=AEC42DB89DE902A52FD3C337CD1E48BEA6E2BA8D9C1392482375BB7AC6E40E7D
CORPCODE_XML_SHA256=2CCAC99EDA483F80FED23DEA275630B877C9DDD53CC8228AD417A8C689F3FA90
```

## Authenticated receipt chain

| Version | rcept_dt | rcept_no | report_nm |
|---|---|---|---|
| Q1 original | 2024-05-16 | `20240516002339` | 분기보고서 (2024.03) |
| H1 original | 2024-08-14 | `20240814004554` | 반기보고서 (2024.06) |
| Q1 correction | 2024-08-20 | `20240820000331` | [기재정정]분기보고서 (2024.03) |

```text
LIST_STATUS=000
TOTAL_COUNT=14
Q1_ORIGINAL_MATCH=1
H1_ORIGINAL_MATCH=1
Q1_CORRECTION_MATCH=1
Q1_VERSION_COUNT=2
H1_VERSION_COUNT=1
H1_CORRECTION_COUNT=0
RECEIPT_DATE_ORDERING=PASS
ORDER=Q1_ORIGINAL<H1_ORIGINAL<Q1_CORRECTION
LIST_SHA256=0AA55B447031635591EE145B61CF6219BB6746D1B8072089F5D2042455BBB130
```

Receipt date ordering은 검증됐지만 정확한 production `effective_at`은 별도 verified KRX trading calendar 정책을 따른다. 따라서 `CUT_A_EFFECTIVE_AT_VERIFIED=PASS`로 판정하지 않는다.

## Receipt-specific XBRL provenance

| Receipt | Instance | ZIP SHA-256 | Instance SHA-256 |
|---|---|---|---|
| Q1 original | `entity00542898_2024-03-31.xbrl` | `D70591D8599092EF0B9FD30354342AC50657343BF7311BBE0F369470AC7FF89E` | `D78CA823CDEAEC12C89D8F9552DA04E53457AF08C5487EB9EFE7139D51C95019` |
| H1 original | `entity00542898_2024-06-30.xbrl` | `7BFB30CBC536A52FAD343CA1251F22A7A0DC0BBECA4752F2C09BC9E15586EECF` | `AF230DBC7A4FF835B6727236DD1280DED73F9B0A2A882D5A3904414343362B50` |
| Q1 correction | `entity00542898_2024-03-31.xbrl` | `00ED6200FCC0533024090B35C5474371772E106EE6D5864532F3EF32BFD4EDE0` | `11585141151D665C6908C3D916A798E9A6DB899B939C4E5FD1FF9081FFD07C26` |

세 ZIP validation이 성공했고 각각 단일 instance XBRL이 있었다. Q1 original과 correction의 instance hash는 다르다. Hash 차이는 provenance이며 의미 판정은 fact와 context를 사용했다.

## Fact compatibility

| Control | Evidence | Verdict |
|---|---|---|
| QName | `ifrs-full:Revenue`, `dart:OperatingIncomeLoss`, `ifrs-full:ProfitLoss`가 세 receipt에서 안정적 | `QNAME_COMPATIBILITY=PASS` |
| Scope | base CFS context | `SCOPE_COMPATIBILITY=PASS` |
| Unit | KRW | `UNIT_COMPATIBILITY=PASS` |
| Q1 duration | 2024-01-01~2024-03-31 | compatible |
| H1 YTD duration | 2024-01-01~2024-06-30 | compatible |
| H1 direct Q2 duration | 2024-04-01~2024-06-30 | comparator available |

PASS는 이 fixture와 세 concept의 receipt-specific context에 한정한다.

## Q1 financial restatement

| Concept | Q1 original | Q1 corrected | Delta |
|---|---:|---:|---:|
| Revenue | 4,264,452,898 | 4,264,452,898 | 0 |
| OperatingIncomeLoss | -1,673,067,371 | -1,133,067,371 | +540,000,000 |
| ProfitLoss | -2,053,087,104 | -1,513,087,104 | +540,000,000 |

```text
Q1_CORE_RESTATEMENT_CHANGED=2/3
Q1_RESTATEMENT_VALUE_CHANGE=PASS
```

## H1 and direct Q2 comparator

| Concept | H1 YTD | H1 receipt direct Q2 |
|---|---:|---:|
| Revenue | 8,761,764,641 | 4,497,311,743 |
| OperatingIncomeLoss | -2,235,380,370 | -1,102,312,999 |
| ProfitLoss | -1,000,329,184 | 512,757,920 |

H1 receipt 자체에 direct 3-month fact가 있으므로 `DIRECT_Q2_COMPARATOR=PASS`다.

## CUT_A — H1 receipt state

CUT_A는 H1 receipt 시점에 존재했던 Q1 original과 H1 original을 선택한다. 2024-08-20 Q1 correction은 아직 존재하지 않으므로 선택할 수 없다.

| Concept | H1 YTD − Q1 original | Direct Q2 | Delta | Derived eligibility |
|---|---:|---:|---:|---|
| Revenue | 4,497,311,743 | 4,497,311,743 | 0 | PASS |
| OperatingIncomeLoss | -562,312,999 | -1,102,312,999 | +540,000,000 | QUARANTINE |
| ProfitLoss | 1,052,757,920 | 512,757,920 | +540,000,000 | QUARANTINE |

```text
CUT_A_TESTS=3
CUT_A_MATCH=1
CUT_A_MISMATCH=2
CUT_A_DIRECT_Q2_FACT_ELIGIBILITY=PASS
CUT_A_DERIVED_BATCH_ELIGIBILITY=FALSE
CUT_A_MIXED_VINTAGE_REJECTION=PASS
CUT_A_QUARANTINED_CONCEPTS=OperatingIncomeLoss,ProfitLoss
CUT_A_QUARANTINE_REASON=RESTATEMENT_VERSION_MISMATCH
```

Derived reconstruction이 격리되더라도 같은 유효한 H1 receipt의 compatible direct Q2 fact까지 무효가 되는 것은 아니다. Direct fact와 derived fact의 eligibility를 독립 판정한다.

## CUT_B — after Q1 correction

CUT_B는 Q1 correction과 H1 original을 사용한다.

| Concept | H1 YTD − Q1 corrected | Direct Q2 | Delta |
|---|---:|---:|---:|
| Revenue | 4,497,311,743 | 4,497,311,743 | 0 |
| OperatingIncomeLoss | -1,102,312,999 | -1,102,312,999 | 0 |
| ProfitLoss | 512,757,920 | 512,757,920 | 0 |

```text
CUT_B_TESTS=3
CUT_B_MATCH=3
CUT_B_MISMATCH=0
CUT_B_POST_CORRECTION_PARITY=PASS
CUT_B_DERIVED_Q2_COMPATIBILITY=PASS_BOUNDED_TO_TESTED_CONCEPTS_AND_CONTEXT
```

이 결과를 “latest corrected prior period + 임의의 older later-period filing은 항상 compatible”로 일반화하지 않는다. 이 entity, FY2024, Q2, CFS, KRW, 세 concept 및 검증된 context의 exact direct parity만 지지한다.

## Look-ahead and mixed-vintage failure

- CUT_A에 미래 Q1 correction을 소급하면 direct Q2와 수치상 일치하지만 2024-08-20 이후 정보를 2024-08-14 receipt state에 주입한다. `LOOKAHEAD_CONTAMINATION_RISK_DEMONSTRATED=PASS`.
- CUT_A에서 availability만으로 Q1 original과 H1 YTD를 자동 차감하면 OperatingIncomeLoss와 ProfitLoss가 direct comparator와 각각 540,000,000원 불일치한다. `MIXED_VINTAGE_FAILURE_DEMONSTRATED=PASS`.
- 이 audit은 실제 production backtest engine이 오류를 범했다고 주장하지 않는다. 미래 version backfill 또는 silent mixed-vintage subtraction이 만들 수 있는 실제 데이터 구성을 입증한다.

## Production reconstruction contract

```text
RECONSTRUCTION_ELIGIBLE =
    AVAILABLE_AT_CUTOFF
AND RESTATEMENT_COMPATIBLE
AND ENTITY_COMPATIBLE
AND FISCAL_YEAR_COMPATIBLE
AND SCOPE_COMPATIBLE
AND PERIOD_COMPATIBLE
AND UNIT_COMPATIBLE
AND CONCEPT_COMPATIBLE
```

- 각 input은 cutoff에서 이용 가능했던 receipt-specific financial-content version이어야 한다.
- Availability alone은 compatibility를 의미하지 않는다.
- 호환성을 입증하지 못하면 `DISCRETE_RECONSTRUCTION_ELIGIBILITY=false`로 두고 구체적 quarantine reason을 기록한다.
- `RESTATEMENT_VERSION_MISMATCH`는 이 sample에서 검증된 reason이다.
- Direct discrete fact와 cross-receipt derived fact는 별도 eligibility를 가진다.
- Compatible direct fact가 있으면 derived reconstruction보다 우선 사용할 수 있으나 lineage와 선택 근거를 보존한다.
- Receipt date와 production `effective_at`을 구분한다. Daily strategy의 effective cutoff는 verified KRX trading session 정책을 적용하며 same-day/intraday 사용은 승인하지 않는다.

## Gate impact and limits

```text
VINTAGE_SAFE_RESTATEMENT_COMPATIBILITY=CONDITIONAL_PASS
WITHDRAWAL_CHAIN=NOT_PROVEN
WITHDRAWAL_EVIDENCE_DEBT=OPEN
RESTATEMENT_CONTROL=CONDITIONAL_PASS
FINANCIAL_PIT_GATE=CONDITIONAL_PASS
MARKET_DATA_GATE=NO_GO
PHASE_2_IMPLEMENTATION=NOT_STARTED
```

Remaining limits:

- One company, one FY, one Q2 reconstruction, CFS/KRW and three concepts only.
- Q3/Q4 vintage-safe arithmetic, OFS, non-KRW and broader company/history coverage.
- Cross-year taxonomy/context drift.
- Exact `effective_at` mapping with a verified KRX calendar.
- Q4 and operating-cash-flow direct comparators.
- Fiscal-year changes and shortened/extended fiscal periods.
- Periodic withdrawal evidence debt.
- Other KRX market-data, corporate-action, sector-history and macro-vintage Gate gaps.

```text
BLOCKING_GAPS=CROSS_YEAR_TAXONOMY_DRIFT;Q3_Q4_AND_CASH_FLOW_VINTAGE_ARITHMETIC;VERIFIED_KRX_EFFECTIVE_AT;FISCAL_YEAR_CHANGE_AND_BROADER_COVERAGE;WITHDRAWAL_EVIDENCE_DEBT;OTHER_MARKET_DATA_GATES
RECOMMENDED_NEXT_GATE=OPENDART_CROSS_YEAR_TAXONOMY_DRIFT_EVIDENCE
```
