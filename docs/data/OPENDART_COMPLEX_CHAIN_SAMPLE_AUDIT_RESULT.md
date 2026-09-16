# Authenticated OpenDART Complex Chain Sample Audit Result

검토일: 2026-09-15  
기준선: `main@b8d460c57f4e08fc991eff2677bfe880148a283c`  
Evidence source: 사용자가 로컬에서 수행한 authenticated read-only audit의 sanitized metadata, counts, hashes 및 cleanup 결과. OpenDART API key, raw ZIP/XML/XBRL 및 개인식별정보는 Repository에 기록하지 않는다.

## Verdict

```text
MULTI_CORRECTION_CHAIN=PASS
FILING_VERSION_CHAIN=PASS
FINANCIAL_CONTENT_VERSIONING=PASS
WITHDRAWAL_CHAIN=NOT_PROVEN
PERIODIC_WITHDRAWAL_CANDIDATE_DISCOVERY=NOT_FOUND
WITHDRAWAL_EVIDENCE_DEBT=OPEN
WITHDRAWAL_LOCAL_AUDIT=DEFERRED_NO_VERIFIED_CANDIDATE

RAW_TEMP_PURGE=PASS

OPENDART_COMPLEX_CHAIN_GATE=NO_GO
RESTATEMENT_CONTROL=CONDITIONAL_PASS
FINANCIAL_PIT_GATE=CONDITIONAL_PASS
MARKET_DATA_GATE=NO_GO
PHASE_2_IMPLEMENTATION=NOT_STARTED
```

`RAW_TEMP_PURGE=PASS`는 **이번 Complex Chain local audit**의 TEMP artifact에만 적용한다. 이전 Financial PIT audit의 purge 상태를 소급 변경하지 않는다.

## Execution and security evidence

| Check | Result | Interpretation |
|---|---:|---|
| Successful authenticated API calls | 9 | Evidence에 사용한 성공 호출 |
| Total network attempts | 10 | 인증 실패 1회 포함 |
| Authentication failure attempts | 1 | `status=100`, 인증키 누락. Zero-result를 evidence에서 제외 |
| Credential logged | false | API key 값 미출력·미저장 |
| Raw documents committed | false | ZIP/XML/XBRL 미커밋 |
| Git worktree clean after audit | PASS | Local audit가 Repository를 변경하지 않음 |
| Environment key present after cleanup | false | Session 환경에서 제거 확인 |
| Current audit TEMP purge | PASS | Audit directory 삭제 확인 |

## Entity identity

Authenticated `corpCode.xml` lookup returned one matching entity.

| Field | Value |
|---|---|
| corp_code | `00377610` |
| corp_name | 세아홀딩스 |
| stock_code | `058650` |
| modify_date | `20250325` |
| match count | 1 |

## Authenticated ordered filing group

`last_reprt_at=N` and periodic-report scope returned status `000`, total count 3, and three matched filings for the same entity, fiscal period and report type.

| Version | rcept_dt | rcept_no | report_nm | rm |
|---|---|---|---|---|
| Original | `20240313` | `20240313001657` | 사업보고서 (2023.12) | `정연` |
| Correction 1 | `20240314` | `20240314000960` | [기재정정]사업보고서 (2023.12) | `정연` |
| Correction 2 | `20240318` | `20240318000571` | [기재정정]사업보고서 (2023.12) | `연` |

Dates are the API's official `rcept_dt`; they were not inferred from receipt-number prefixes. The evidence proves an authenticated ordered sequence inside one original filing group. It does not claim that OpenDART exposes a dedicated `C1 → C2` predecessor field.

## Receipt-specific XBRL evidence

All three `fnlttXbrl.xml` responses were valid ZIP packages.

| Version | ZIP SHA-256 |
|---|---|
| Original | `70a4ef928eedf01518f9c0ad8c2078a2870b28aadc52bc52fb9ac5846242d6d2` |
| Correction 1 | `01115b3b39cd4674bf7cd375c2ef0d1abb7ca2933345e08666de6b77955151e8` |
| Correction 2 | `1e0900387d2463ffe46d7cdcf3233ca041ffa5e8ffdc5f9ea97df1297cf37fb1` |

ZIP container hashes were not treated as sufficient content-version evidence. After extraction, instance XBRL comparison showed:

```text
XBRL_VALID_COUNT=3
XBRL_UNIQUE_ZIP_HASH_COUNT=3
INSTANCE_XBRL_UNIQUE_HASH_COUNT=2
C1_C2_CHANGED_INNER_FILE_COUNT=0

Original XBRL != Correction 1 XBRL
Correction 1 XBRL == Correction 2 XBRL
```

The sanitized evidence supplied logical hash labels A/B for instance contents rather than the raw files. No missing exact inner-file hash is invented.

## Receipt-specific document evidence

All three `document.xml` responses were retrieved and validated as ZIP packages.

| Version | rcept_no | ZIP SHA-256 |
|---|---|---|
| Original | `20240313001657` | `3d010f1782dfafe03a0a40edce06c1126675dfb24d29345b70a0f3bd78b50d54` |
| Correction 1 | `20240314000960` | `5bac973574b1221401ee2c6a6bdeb804190f812ced82606d01e0add562f56aae` |
| Correction 2 | `20240318000571` | `5291b1c21c754ef7e0b172d8eb5ca0ebcbef3e0f5aff6b25997682e6f7ef888c` |

Some DART document payloads are not accepted as a single fully well-formed document by a strict XML parser. The local audit used loose text extraction for correction metadata. This is a parser-handling observation, not evidence of download failure or source-data corruption.

## Correction semantics

### Correction 1 — financial content changed

The document identified:

- correction date: 2024-03-14
- corrected filing: 사업보고서 (2023.12)
- original filing date: 2024-03-13
- affected sections: consolidated cash-flow statement and separate cash-flow statement
- reason: sign correction due to a simple clerical error

This is consistent with `Original XBRL != Correction 1 XBRL`.

### Correction 2 — filing changed, financial content unchanged

The document identified:

- correction date: 2024-03-18
- corrected filing: 사업보고서 (2023.12)
- original filing date: 2024-03-13
- affected section: director/officer candidate and dismissal-target information
- reason: simple clerical correction

This is consistent with `Correction 1 XBRL == Correction 2 XBRL`.

## Versioning contract

```text
filing_version != financial_content_version
```

- `filing_version`: preserve every valid receipt in official order with its own receipt metadata and document digest.
- `financial_content_version`: create a new version only when normalized XBRL/financial content changes under a verified semantic comparison.
- A new `rcept_no` never implies by itself that a new financial snapshot exists.
- Correction 2 remains a new filing version even though it reuses the financial-content version established by Correction 1.
- Filing lineage and financial-content lineage must remain separately queryable.

## PASS boundary

`MULTI_CORRECTION_CHAIN=PASS` means only:

> Richman can reproduce multiple authenticated, ordered correction receipts and their financial-content evolution inside the same original filing group.

It does not mean:

- OpenDART provides an explicit immediate-predecessor field.
- Every company, period or correction type is complete.
- Withdrawal behavior has been proven.
- Full-history PIT completeness has passed.

`FILING_VERSION_CHAIN=PASS` is supported by entity identity, official receipt dates, report metadata, `rm` sequence and receipt-specific documents.

`FINANCIAL_CONTENT_VERSIONING=PASS` is supported by extracted instance-content comparison plus correction-section semantics, including one financial change followed by one non-financial filing change.

## Withdrawal negative sample

Authenticated periodic-report search for Hanwha Life returned:

| Field | Value |
|---|---|
| corp_code | `00113058` |
| corp_name | 한화생명 |
| stock_code | `088350` |
| period | 2020-01-01 through 2026-09-15 |
| search status | `000` |
| total periodic filings | 45 |
| withdrawal matches | 0 |

This proves only that no `rm=철` was found in these 45 filings. It does not prove that OpenDART has no periodic-report withdrawal cases.

```text
WITHDRAWAL_CHAIN=NOT_PROVEN
PERIODIC_WITHDRAWAL_CANDIDATE_DISCOVERY=NOT_FOUND
WITHDRAWAL_EVIDENCE_DEBT=OPEN
WITHDRAWAL_LOCAL_AUDIT=DEFERRED_NO_VERIFIED_CANDIDATE
```

A follow-up public-source candidate discovery found no verified A001/A002/A003 periodic filing withdrawal chain. This is bounded as `NO_VERIFIED_PERIODIC_WITHDRAWAL_CANDIDATE_FOUND`; it is not evidence that periodic withdrawal does not exist. No authenticated OpenDART call, credential use, random scanning or local audit was performed for that discovery cycle.

The existing conservative policy remains:

- record `withdrawn_at` and `valid_until`
- do not select a withdrawn filing after the withdrawal cutoff
- do not automatically fall back when no officially valid replacement/predecessor is proven

`WITHDRAWAL_FAIL_CLOSED_POLICY=DEFINED_NOT_EMPIRICALLY_VALIDATED`. Search and local audit are deferred until a verified official candidate or a periodic `rm=철` row is found.

## Gate impact

```text
OPENDART_ACTIVE_TERM_RIGHTS_GATE=PASS
OPENDART_RIGHTS_GATE=CONDITIONAL_PASS

MULTI_CORRECTION_CHAIN=PASS
FILING_VERSION_CHAIN=PASS
FINANCIAL_CONTENT_VERSIONING=PASS
WITHDRAWAL_CHAIN=NOT_PROVEN

OPENDART_COMPLEX_CHAIN_GATE=NO_GO
RESTATEMENT_CONTROL=CONDITIONAL_PASS
FINANCIAL_PIT_GATE=CONDITIONAL_PASS
MARKET_DATA_GATE=NO_GO
PHASE_2_IMPLEMENTATION=NOT_STARTED
```

The Complex Chain Gate remains `NO_GO` because a real periodic-filing withdrawal/invalidation chain is still not proven. Rights lifecycle restrictions and the other Market Data Gate gaps also remain.

```text
BLOCKING_GAPS=WITHDRAWAL_EVIDENCE_DEBT_OPEN;PERIOD_ALIGNMENT;OTHER_FINANCIAL_PIT_EDGE_CASES;OTHER_MARKET_DATA_GATES
RECOMMENDED_NEXT_GATE=OPENDART_PERIOD_ALIGNMENT_EVIDENCE
```
