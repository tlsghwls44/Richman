# OpenDART Multiple-Correction and Withdrawal Chain Evidence

검토일: 2026-09-15  
기준선: `main@b8d460c57f4e08fc991eff2677bfe880148a283c`  
범위: 공개 DART/OpenDART 근거와 사용자가 로컬에서 수행한 authenticated read-only audit의 sanitized evidence를 이용한 multiple-correction, withdrawal 및 daily filing cutoff 검토. 이 Repository 작업에서는 OpenDART API를 호출하지 않았다.

## Verdict

```text
MULTI_CORRECTION_CHAIN=PASS
FILING_VERSION_CHAIN=PASS
FINANCIAL_CONTENT_VERSIONING=PASS
WITHDRAWAL_CHAIN=NOT_PROVEN
FILING_TIMESTAMP_DAILY_POLICY=PASS
INTRADAY_FILING_TIMESTAMP_SUPPORT=NOT_SUPPORTED
RAW_TEMP_PURGE=PASS
PERIODIC_WITHDRAWAL_CANDIDATE_DISCOVERY=NOT_FOUND
WITHDRAWAL_EVIDENCE_DEBT=OPEN
WITHDRAWAL_LOCAL_AUDIT=DEFERRED_NO_VERIFIED_CANDIDATE
OPENDART_COMPLEX_CHAIN_GATE=NO_GO
RESTATEMENT_CONTROL=CONDITIONAL_PASS
FINANCIAL_PIT_GATE=CONDITIONAL_PASS
MARKET_DATA_GATE=NO_GO
PHASE_2_IMPLEMENTATION=NOT_STARTED
```

공개 viewer evidence에 더해 authenticated corp_code, ordered receipt metadata, receipt별 document/XBRL, content hashes와 correction semantics가 확인됐다. 따라서 동일 original filing group 안의 multiple ordered corrections와 financial-content evolution 재현 범위에서 `MULTI_CORRECTION_CHAIN=PASS`, `FILING_VERSION_CHAIN=PASS`, `FINANCIAL_CONTENT_VERSIONING=PASS`다. OpenDART가 별도 immediate-predecessor field를 제공한다고 주장하지 않는다. 실제 정기보고서 withdrawal/invalidation chain은 여전히 확보되지 않았다. 상세 증거는 [Authenticated Complex Chain Sample Result](OPENDART_COMPLEX_CHAIN_SAMPLE_AUDIT_RESULT.md)에 있다.

## Official search contract

[OpenDART 공시검색 개발가이드](https://opendart.fss.or.kr/guide/detail.do?apiGrpCd=DS001&apiId=2019001)는 다음을 명시한다.

- `last_reprt_at=N`: 최종보고서뿐 아니라 최초·정정 제출을 포함한 전체 공시를 조회하는 경로.
- `rcept_no`: 14자리 접수번호.
- `rcept_dt`: 접수일자 `YYYYMMDD`.
- `rm=정`: 이후 정정 제출이 존재함.
- `rm=철`: 철회되었거나 철회 간주된 보고서이며 철회보고서 또는 정정명령 부과사항을 참조해야 함.

현재 응답의 `rm`은 사후 상태 신호일 수 있으므로 과거 cutoff 이전에 알려진 사실처럼 소급 적용하지 않는다.

## Multiple-correction public evidence

### Primary case — SeAH Holdings FY2023 annual report

공식 [DART receipt viewer](https://dart.fss.or.kr/dsaf001/main.do?rcpNo=20240313001657)는 아래 세 제출을 같은 회사·기간의 사업보고서 묶음으로 표시한다.

| Version | corp_code | corp_name | fiscal_period | report_type | rcept_no | official displayed rcept_dt | report_nm | rm |
|---|---|---|---|---|---|---|---|---|
| Original | NOT_ESTABLISHED_PUBLICLY | 세아홀딩스 | 2023.12 | 사업보고서 | `20240313001657` | 2024-03-13 | 사업보고서 (2023.12) | NOT_OBSERVED |
| Correction 1 | NOT_ESTABLISHED_PUBLICLY | 세아홀딩스 | 2023.12 | 사업보고서 | `20240314000960` | 2024-03-14 | [기재정정]사업보고서 (2023.12) | NOT_OBSERVED |
| Correction 2 | NOT_ESTABLISHED_PUBLICLY | 세아홀딩스 | 2023.12 | 사업보고서 | `20240318000571` | 2024-03-18 | [기재정정]사업보고서 (2023.12) | NOT_OBSERVED |

접수일은 viewer가 표시한 공식 날짜를 사용했다. `rcept_no` prefix를 날짜로 해석하지 않았다. `corp_code`와 `rm`은 이 공개 viewer에서 확인되지 않았으므로 임의로 채우지 않았다.

### Independent corroborating case — Sebang FY2024 annual report

공식 [DART receipt viewer](https://dart.fss.or.kr/dsaf001/main.do?rcpNo=20250318000667)는 사업보고서 (2024.12)의 original `20250313001459`(2025-03-13), correction `20250314000719`(2025-03-14), second correction `20250318000667`(2025-03-18)을 같은 제출 묶음으로 표시한다.

이 두 공개 사례는 multiple-correction 존재와 동일 filing group의 순서를 입증한다. 하지만 제목과 viewer grouping만으로 version-to-version financial value 변경이나 정확한 predecessor relation을 모두 확정하지 않는다.

```text
PUBLIC_ONLY_MULTI_CORRECTION_CHAIN=CONDITIONAL_PASS
```

## Withdrawal chain evidence

공식 검색 계약은 `rm=철`의 의미를 제공하지만, 이번 공개 근거 검토에서는 정기 재무보고서에 대해 다음 구조를 receipt 단위로 모두 확인한 실제 사례를 찾지 못했다.

```text
Filing
  ↓
Withdrawal / deemed withdrawal / invalidation
  ↓
Replacement filing, or verified absence of replacement
```

검색 결과의 보고서명, 접수번호 순서 또는 `rm=철`만으로 replacement와 predecessor를 추정하지 않는다.

```text
WITHDRAWAL_CHAIN=NOT_PROVEN
```

## Periodic withdrawal candidate discovery — 2026-09-16

공개 공식 source를 이용해 A001/A002/A003 사업·반기·분기보고서의 receipt-level withdrawal chain 후보를 재검토했으나 strong/medium candidate를 확보하지 못했다.

```text
PERIODIC_WITHDRAWAL_CANDIDATE_DISCOVERY=NOT_FOUND
STRONG_CANDIDATE_COUNT=0
MEDIUM_CANDIDATE_COUNT=0
PRIMARY_CANDIDATE=NONE
WITHDRAWAL_EVIDENCE_DEBT=OPEN
WITHDRAWAL_LOCAL_AUDIT=DEFERRED_NO_VERIFIED_CANDIDATE
WITHDRAWAL_SEARCH=DEFERRED
```

정확한 결론은 `NO_VERIFIED_PERIODIC_WITHDRAWAL_CANDIDATE_FOUND`다. 이는 periodic withdrawal이 존재하지 않는다거나 OpenDART에 withdrawal 사례가 없다는 뜻이 아니다. 공식 검색 계약의 `rm=철`은 철회 또는 철회 간주 상태 신호지만, 그 자체로 periodic financial filing, predecessor, withdrawal receipt, replacement 또는 replacement absence를 입증하지 않는다. 기재정정·정정명령부과·정정제출요구와 철회·철회 간주도 구분한다. 자본시장법 제122조 제6항의 철회 간주는 증권신고서 규정이므로 periodic filing evidence로 전용하지 않는다.

검증 가능한 후보가 없으므로 random authenticated API scanning은 수행하지 않았고 local call budget도 활성화하지 않았다. 향후 공식 periodic withdrawal receipt, 개선된 공식 evidence 또는 historical corpus audit의 periodic `rm=철` row가 발견될 때만 이 evidence debt를 재개한다.

## PIT withdrawal model

| Field | Required meaning |
|---|---|
| `available_from` | 해당 version이 보수적 filing cutoff를 통과해 as-of query 후보가 되는 시각 |
| `superseded_at` | 공식 관계가 검증된 replacement/correction이 사용 가능해지는 시각 |
| `withdrawn_at` | 공식 철회·철회 간주·무효화 사실이 보수적 cutoff를 통과하는 시각 |
| `valid_until` | `superseded_at`과 `withdrawn_at` 중 먼저 발생한 시각의 exclusive upper bound; 둘 다 없으면 null |

Replacement 없이 철회된 filing은 `as_of >= withdrawn_at`에서 선택하지 않는다. 이전 version의 유효성이 공식적으로 회복된다는 근거가 없으면 자동 fallback하지 않고 `PIT_UNAVAILABLE_WITHDRAWN`으로 격리한다. 철회 이전 historical cutoff에서는 당시 이용 가능했던 version을 유지하되, 현재 `rm=철`을 미래에서 소급하지 않는다.

`WITHDRAWAL_FAIL_CLOSED_POLICY=DEFINED_NOT_EMPIRICALLY_VALIDATED`: 위 정책은 conservative design contract이며 실제 periodic withdrawal 표본으로 empirical PASS를 받지 않았다.

## Filing date policy for Richman daily/weekly scope

OpenDART 공개 검색 계약에서 확인한 정밀도는 `rcept_dt` 날짜다. exact public timestamp는 이번 근거로 입증되지 않았다. 따라서 production 후보 정책은 다음과 같다.

```text
effective_at = next verified KRX trading session after rcept_dt
```

- 해당 다음 세션의 strategy decision cutoff부터 사용한다.
- filing 당일 생성하는 signal에는 사용하지 않는다.
- 휴일·임시휴장·특별세션을 포함한 KRX calendar가 검증되지 않으면 eligibility를 부여하지 않는다.
- sample 검증의 `filing date + 1 calendar day`는 production 규칙이 아니다.
- 정확한 filing timestamp가 없는 상태에서 intraday 또는 same-day 전략 사용을 금지한다.

이 규칙은 date-only 정보가 미래 값으로 침투하는 것을 방지하므로 현재 daily/weekly rotation scope에는 충분히 보수적이다. 다만 exact timestamp 자체를 복원한 것은 아니므로 기존 `FILING_TIMESTAMP=CONDITIONAL`은 유지한다.

```text
FILING_TIMESTAMP_DAILY_POLICY=PASS
INTRADAY_FILING_TIMESTAMP_SUPPORT=NOT_SUPPORTED
```

## Authenticated local closure result

기존 closure plan은 사용자의 local read-only audit로 실행됐다. 성공 API 호출 9회, network attempt 10회 중 인증키 누락 1회는 `status=100`으로 분리하고 결과 evidence에서 제외했다.

세아홀딩스 `corp_code=00377610`과 세 receipt의 공식 `rcept_dt`, `rm`, receipt별 document/XBRL 및 correction table 의미를 확인했다. Original에서 Correction 1은 financial XBRL이 변경됐고, Correction 1에서 Correction 2는 filing receipt만 바뀌고 instance XBRL은 동일했다.

```text
MULTI_CORRECTION_CHAIN=PASS
FILING_VERSION_CHAIN=PASS
FINANCIAL_CONTENT_VERSIONING=PASS
```

한화생명 2020-01-01~2026-09-15의 periodic filing 45건에서는 `rm=철`이 발견되지 않았다. 이는 negative sample일 뿐 withdrawal 부재를 일반화하지 않는다.

```text
WITHDRAWAL_CHAIN=NOT_PROVEN
RAW_TEMP_PURGE=PASS
```

Cleanup PASS는 이번 Complex Chain audit에만 적용한다. 이전 Financial PIT audit의 `RAW_TEMP_PURGE=NOT_EVIDENCED`를 소급 변경하지 않는다. Credential과 raw ZIP/XML/XBRL은 Repository에 포함되지 않았다.

## Remaining blockers

- A real periodic financial filing withdrawal/invalidation chain (`WITHDRAWAL_EVIDENCE_DEBT=OPEN`); public candidate discovery found no verified candidate and local audit is deferred.
- Period alignment remains bounded `CONDITIONAL_PASS`; 금비 FY2025 non-December evidence와 별도 vintage-safe restatement arithmetic evidence는 각각 `CONDITIONAL_PASS`다. Q3/Q4·cash-flow comparators, verified KRX-session effective_at, fiscal-year changes, cross-year taxonomy drift와 broader historical coverage remain open. See [Period Alignment Sample](OPENDART_PERIOD_ALIGNMENT_SAMPLE_AUDIT_RESULT.md), [Non-December Sample](OPENDART_NON_DECEMBER_FISCAL_YEAR_SAMPLE_AUDIT_RESULT.md), and [Vintage-Safe Restatement Arithmetic Sample](OPENDART_VINTAGE_SAFE_RESTATEMENT_ARITHMETIC_SAMPLE_AUDIT_RESULT.md).
- Other Market Data Gate gaps outside this evidence.
- Out of scope for this Gate: non-December fiscal years, quarterly YTD-to-discrete reconstruction, cross-year taxonomy drift, broader OpenDART history, KRX calendar implementation and corporate actions.

따라서 bounded value-restatement evidence는 유지되지만 closure는 완료되지 않았다.

```text
RESTATEMENT_CONTROL=CONDITIONAL_PASS
FINANCIAL_PIT_GATE=CONDITIONAL_PASS
MARKET_DATA_GATE=NO_GO
RECOMMENDED_NEXT_GATE=OPENDART_CROSS_YEAR_TAXONOMY_DRIFT_EVIDENCE
```
