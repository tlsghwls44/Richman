# OpenDART Multiple-Correction and Withdrawal Chain Evidence

검토일: 2026-09-15  
기준선: `main@ef6a5f11392ced1423cf60b2f89a8c7a2903ed7d`  
범위: 공개 DART/OpenDART 근거만 사용한 정기보고서 multiple-correction, withdrawal 및 daily filing cutoff 검토. 인증 API 호출은 수행하지 않았다.

## Verdict

```text
MULTI_CORRECTION_CHAIN=CONDITIONAL_PASS
WITHDRAWAL_CHAIN=NOT_PROVEN
FILING_TIMESTAMP_DAILY_POLICY=PASS
INTRADAY_FILING_TIMESTAMP_SUPPORT=NOT_SUPPORTED
OPENDART_COMPLEX_CHAIN_GATE=NO_GO
RESTATEMENT_CONTROL=CONDITIONAL_PASS
FINANCIAL_PIT_GATE=CONDITIONAL_PASS
MARKET_DATA_GATE=NO_GO
USER_ACTION_REQUIRED=LOCAL_OPENDART_COMPLEX_CHAIN_SAMPLE
PHASE_2_IMPLEMENTATION=NOT_STARTED
```

복수정정이 실제로 존재하고 공식 DART viewer가 동일 회사·회계기간·보고서 유형의 receipt 세 건을 하나의 제출 묶음으로 표시한다는 점은 확인했다. 그러나 receipt별 원문/XBRL hash와 correction table, `corp_code`, `rm`, 각 predecessor edge를 authenticated evidence로 재검증하지 않았으므로 `PASS`가 아니다. 정기보고서의 실제 withdrawal/invalidation 사례는 확보하지 못했다.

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
MULTI_CORRECTION_CHAIN=CONDITIONAL_PASS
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

## PIT withdrawal model

| Field | Required meaning |
|---|---|
| `available_from` | 해당 version이 보수적 filing cutoff를 통과해 as-of query 후보가 되는 시각 |
| `superseded_at` | 공식 관계가 검증된 replacement/correction이 사용 가능해지는 시각 |
| `withdrawn_at` | 공식 철회·철회 간주·무효화 사실이 보수적 cutoff를 통과하는 시각 |
| `valid_until` | `superseded_at`과 `withdrawn_at` 중 먼저 발생한 시각의 exclusive upper bound; 둘 다 없으면 null |

Replacement 없이 철회된 filing은 `as_of >= withdrawn_at`에서 선택하지 않는다. 이전 version의 유효성이 공식적으로 회복된다는 근거가 없으면 자동 fallback하지 않고 `PIT_UNAVAILABLE_WITHDRAWN`으로 격리한다. 철회 이전 historical cutoff에서는 당시 이용 가능했던 version을 유지하되, 현재 `rm=철`을 미래에서 소급하지 않는다.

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

## Local authenticated closure plan — not executed

목표는 공개 viewer evidence를 receipt-specific evidence로 닫고 실제 withdrawal chain을 검증하는 것이다.

- 최대 12 API calls.
- 인증키는 process/session environment에만 주입하고 stdout/log/문서에 출력하지 않는다.
- `last_reprt_at=N`으로 회사·기간·보고서 유형과 모든 receipt, `corp_code`, `rcept_dt`, `report_nm`, `rm`을 확인한다.
- original + correction 1 + correction 2의 원문 및 가능하면 XBRL을 receipt별로 TEMP에 받아 ZIP validity와 SHA-256만 남긴다.
- 정정표/원문에서 각 predecessor edge와 financial filing version 여부를 검증한다.
- `rm=철` 후보는 filing, withdrawal/invalidation, replacement 또는 replacement 없음까지 공식 receipt로 연결한다.
- raw XML/XBRL/ZIP은 Git에 commit하지 않고 sanitized metadata와 digest만 반환한다.
- 완료 후 environment key를 제거하고 TEMP purge를 실제로 확인한다.

```text
USER_ACTION_REQUIRED=LOCAL_OPENDART_COMPLEX_CHAIN_SAMPLE
RAW_TEMP_PURGE=NOT_EVIDENCED
```

별도로 [OpenDART Rights Evidence](OPENDART_RIGHTS_EVIDENCE.md)의 한국어 문의문을 통해 private cloud, long-term retention, backup, derived storage, redistribution 및 post-termination 권리를 공식 확인해야 한다.

## Remaining blockers

- Receipt-specific authenticated evidence for multiple-correction edges.
- A real periodic financial filing withdrawal/invalidation chain.
- Explicit OpenDART storage/retention/backup/post-termination rights.
- Out of scope for this Gate: non-December fiscal years, quarterly YTD-to-discrete reconstruction, cross-year taxonomy drift, broader OpenDART history, KRX calendar implementation and corporate actions.

따라서 bounded value-restatement evidence는 유지되지만 closure는 완료되지 않았다.

```text
RESTATEMENT_CONTROL=CONDITIONAL_PASS
FINANCIAL_PIT_GATE=CONDITIONAL_PASS
MARKET_DATA_GATE=NO_GO
RECOMMENDED_NEXT_GATE=OPENDART_WRITTEN_RIGHTS_AND_LOCAL_COMPLEX_CHAIN_EVIDENCE_REVIEW
```
