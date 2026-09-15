# OpenDART Restatement Evidence and Version Contract

상태: `BOUNDED_EVIDENCE_CONFIRMED`. [Authenticated sample result](OPENDART_PIT_SAMPLE_AUDIT_RESULT.md)가 이 문서의 pre-sample 상태를 갱신한다.

```text
CORRECTION_CHAIN=CONDITIONAL_PASS
MULTI_CORRECTION_CHAIN=PASS
FILING_VERSION_CHAIN=PASS
FINANCIAL_CONTENT_VERSIONING=PASS
WITHDRAWAL_CHAIN=NOT_PROVEN
PIT_VALUE_REPRODUCTION=PASS
RESTATEMENT_CONTROL=CONDITIONAL_PASS
FINANCIAL_PIT_GATE=CONDITIONAL_PASS
```

삼천당제약의 숫자 비변경 정정과 제일엠앤에스의 실제 숫자 restatement를 구분했다. 제일엠앤에스 원본·정정 XBRL은 서로 다른 SHA-256, 동일한 73개 context semantics, 165개 changed numeric facts와 4/4 PIT cutoff test를 보였다. 세아홀딩스 authenticated sample은 original + correction 1 + correction 2의 ordered receipts와 content evolution을 재현했다. Correction 1은 financial XBRL을 변경했고 Correction 2는 새 filing이지만 financial XBRL은 동일했다. 따라서 multiple filing chain과 financial-content versioning은 PASS다. 별도 immediate-predecessor field가 존재한다고 주장하지 않으며 실제 정기보고서 withdrawal chain은 `NOT_PROVEN`이다. 비12월 결산·taxonomy drift도 아직 미검증이다.  

연결 문서: [Financial PIT Gate](FINANCIAL_PIT_EVIDENCE.md), [Complex Chain Evidence](OPENDART_COMPLEX_CHAIN_EVIDENCE.md), [Authenticated Complex Chain Sample](OPENDART_COMPLEX_CHAIN_SAMPLE_AUDIT_RESULT.md), [OpenDART Rights Evidence](OPENDART_RIGHTS_EVIDENCE.md), [PIT Policy](POINT_IN_TIME_POLICY.md), [Lineage Policy](DATA_LINEAGE_POLICY.md)

## Pre-sample evidence finding — historical

OpenDART는 모든 제출본 검색 후보, receipt 식별자, 원문 다운로드를 제공하므로 append-only restatement ledger를 만들 수 있는 구조적 가능성이 있다. 그러나 검색 응답은 완전한 predecessor/successor edge를 직접 제공하지 않으며, current financial API에는 receipt vintage selector가 없다. 이번 감사에서는 인증키가 없어 원문 정정표와 값 변경을 실행 검증하지 못했다.

따라서:

`CORRECTION_CHAIN=CONDITIONAL`  
`PIT_VALUE_REPRODUCTION=FAIL`  
`RESTATEMENT_CONTROL=FAIL`

## Required version model

| Field | Required meaning |
|---|---|
| `filing_id` | internal immutable ID |
| `rcept_no` | DART receipt string, unique per submitted version |
| `corp_code` | legal entity identifier |
| `report_type` | annual/semiannual/Q1/Q3 |
| `fiscal_period_start/end` | accounting measurement period |
| `fs_scope` | `CFS` or `OFS` |
| `filing_date` / precision | official receipt date and its precision |
| `effective_at` / rule version | earliest approved backtest cutoff |
| `relation_type` | original, content correction, attachment correction/addition, withdrawal, regulator correction order/request |
| `predecessor_rcept_no` | verified parent receipt; nullable until proven |
| `superseded_at` | when predecessor ceases to be latest effective version |
| `raw_sha256` | exact receipt document bytes digest |
| `xbrl_sha256` | exact XBRL package digest when present |
| `relation_evidence` | official correction table/viewer/document evidence |
| `changed_concepts` | concept/context/unit-level diff summary |

Receipt number ordering, report title similarity, or current `rm` flag alone cannot populate `predecessor_rcept_no` as confirmed. Unresolved candidates stay quarantined.

## Chain states

```mermaid
stateDiagram-v2
  [*] --> Candidate
  Candidate --> Verified: official relation evidence
  Candidate --> Quarantined: ambiguous or missing original
  Verified --> Effective: cutoff reached
  Effective --> Superseded: verified correction effective
  Effective --> Withdrawn: verified withdrawal effective
  Superseded --> Effective: historical cutoff before correction
```

`Superseded`는 삭제를 뜻하지 않는다. 과거 cutoff 재현을 위해 최초본과 모든 중간본을 유지한다. 계약·rights lifecycle에 따라 보관 자체가 금지되면 해당 downstream dataset을 차단하고 purge policy를 적용해야 한다.

## Case chain status

### Case A — Samsung Electronics 2024 annual report

- 목적: normal filing, CFS/OFS, 7개 핵심 concept 및 current API parity 기준선.
- 공개 receipt 후보: `20250311001085`.
- 상태: `CANDIDATE`; authenticated list와 receipt download로 재확정 필요.
- acceptance: 원문/XBRL hash, report period, CFS/OFS, concept/context/unit가 일치하고 unexpected later correction이 없는지 확인.

### Case B — NeoCremar 2025 semiannual correction

```text
20250814004461  initial half-year report
        ↓ relation not yet byte-verified
20251016000348  corrected half-year report
```

- 공개 DART viewer에서 최초 receipt와 후속 정정본 묶음이 확인되는 실제 사례다.
- 상태: `PARTIAL_PUBLIC_EVIDENCE`.
- 미완: correction table, predecessor edge, XBRL availability, changed numeric concept, exact public time.
- 이 사례에서 실제 재무 concept 값이 변하지 않았다면 PIT 숫자 테스트로 사용하지 않는다.

### Case C — POSCO International 2025 annual correction

- 발행사 공시 목록은 2026-03-18 기재정정 사업보고서 존재를 보여준다.
- 합병 이력이 있는 연결기업의 scope/taxonomy/period 복합성을 probe하기 위한 후보일 뿐, 이번 정정이 합병 또는 연결범위 변경 때문이라고 단정하지 않는다.
- 상태: `DISCOVERY_REQUIRED`; OpenDART list로 original/all corrections/withdrawals와 DART receipt를 먼저 확정한다.
- 복수 정정 또는 연결범위·기간·taxonomy 변화가 확인되지 않으면 Case C를 실제 조건 충족 회사로 교체한다.

## Concept diff contract

동일 concept 비교 key는 최소 다음을 포함한다.

`corp_code + fiscal_period + report_type + fs_scope + statement + concept_id + context_period + unit + dimensional_members`

표시 계정명만 같다는 이유로 비교하지 않는다. diff 결과는 다음으로 구분한다.

- `UNCHANGED`: normalized value와 context가 동일.
- `VALUE_CHANGED`: 동일 semantic key에서 값 변경.
- `CONTEXT_CHANGED`: 연결/별도, 기간, dimension, currency/unit 변화.
- `PRESENTATION_CHANGED`: label/order만 변경.
- `ADDED` / `REMOVED`: 한 version에만 존재.
- `UNMAPPABLE`: taxonomy/context ambiguity; 자동 factor 입력 금지.

## PIT selection algorithm contract

1. cutoff 이하 `effective_at`인 receipt만 후보로 둔다.
2. 해당 cutoff 당시에 이미 확인된 relation evidence만 적용한다. 현재 `rm`로 과거 상태를 재작성하지 않는다.
3. 같은 chain에서 cutoff까지 공개된 마지막 verified receipt를 선택한다.
4. withdrawal 이후 사용할 유효 predecessor가 공식적으로 확인되지 않으면 결측/격리한다.
5. chain ambiguity, CFS/OFS mismatch, period mismatch, raw hash mismatch는 fail closed.

## T1/T2/T3 test that must pass locally

| Cutoff | Expected filing | Expected value |
|---|---|---|
| T1 — original `effective_at` 직후 | original receipt | original concept value/hash |
| T2 — correction `effective_at` 직전 | original receipt | same original value/hash |
| T3 — correction `effective_at` 이후 | corrected receipt | corrected, demonstrably different value/hash |

테스트는 같은 entity, fiscal period, report type, CFS/OFS, concept, context, unit에서 수행한다. 값이 같거나 original bytes가 없거나 relation이 불명확하면 `PIT_VALUE_REPRODUCTION`은 PASS가 아니다.

## Acceptance evidence checklist

- [ ] authenticated API access and endpoint status.
- [ ] `last_reprt_at=N` list result with all receipts and pagination summary.
- [ ] original and each correction/withdrawal raw SHA-256.
- [ ] official relation evidence for every edge.
- [ ] CFS/OFS and fiscal period verified.
- [ ] at least one materially changed required concept.
- [ ] T1/T2/T3 automated or independently repeatable selection result.
- [ ] date/time precision and conservative next-session rule recorded.
- [ ] raw files and credentials absent from Git.
- [ ] storage/retention/backup/derived-data rights confirmed.

이 checklist의 남은 edge case가 완료되기 전에는 `FINANCIAL_PIT_GATE=PASS`로 승격하지 않는다. 현재는 `FINANCIAL_PIT_GATE=CONDITIONAL_PASS`다.

