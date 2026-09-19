# OpenDART Financial Point-in-Time Evidence Gate

> Authenticated evidence rebaseline (2026-09-14): [OpenDART PIT Sample Audit Result](OPENDART_PIT_SAMPLE_AUDIT_RESULT.md)가 아래 pre-sample verdict를 갱신한다. 현재 authoritative verdict는 다음과 같다.
>
> ```text
> OPENDART_API_ACCESS=PASS
> ORIGINAL_FILING_RETRIEVAL=PASS
> CORRECTION_CHAIN=CONDITIONAL_PASS
> FILING_TIMESTAMP=CONDITIONAL
> CFS_OFS_CONTROL=CONDITIONAL_PASS
> PERIOD_ALIGNMENT=CONDITIONAL_PASS
> PIT_VALUE_REPRODUCTION=PASS
> RESTATEMENT_CONTROL=CONDITIONAL_PASS
> FINANCIAL_PIT_GATE=CONDITIONAL_PASS
> MARKET_DATA_GATE=NO_GO
> PHASE_2_IMPLEMENTATION=NOT_STARTED
> ```

감사일: 2026-09-14  
기준선: `main` `b11a614f001ffa1e0601ed4231fbceea7e9d8126`  
범위: 공식 공개 문서와 공개 DART 화면의 read-only 검토. OpenDART 인증 호출, 원문/XBRL 다운로드, 코드·DB·loader 구현은 수행하지 않았다.

## Pre-sample baseline verdict — historical

임의의 과거 시점 `T`에서 당시 공개된 재무정보만 복원하려면 receipt별 원문과 정정본을 별도 보존하고, 공개 cutoff에 따라 유효 version을 선택해야 한다. OpenDART는 이 설계에 필요한 식별자와 원문 다운로드 경로를 제공하지만, 현재 재무제표 API만으로는 과거 as-reported version을 선택할 수 없다. Work 환경에는 인증키가 없었고 실제 receipt bytes 및 변경 숫자를 검증하지 못했으므로 Gate를 통과시키지 않는다.

| Gate | Verdict | 근거와 한계 |
|---|---|---|
| `OPENDART_API_ACCESS` | `CONDITIONAL` | 공식 API와 인증키 신청 경로는 확인. 이 감사에서는 인증 호출을 하지 않음. |
| `ORIGINAL_FILING_RETRIEVAL` | `CONDITIONAL` | `document.xml?rcept_no=...`가 receipt별 ZIP 원문을 반환한다고 명시. 표본 bytes/hash replay 미실행. |
| `CORRECTION_CHAIN` | `CONDITIONAL` | 검색의 `last_reprt_at=N`, 보고서명 접두사, `rm`으로 후보 chain 탐색 가능. predecessor/successor를 직접 주는 필드는 확인되지 않음. |
| `FILING_TIMESTAMP` | `CONDITIONAL` | 검색 응답은 `rcept_dt`(YYYYMMDD)를 제공하지만 이 경로에서 receipt time은 확인되지 않음. |
| `CFS_OFS_CONTROL` | `CONDITIONAL` | 재무 API가 `CFS`/`OFS`를 명시적으로 구분. receipt별 원문과의 실제 parity 미검증. |
| `PERIOD_ALIGNMENT` | `CONDITIONAL` | 보고서 코드·재무제표 구분·당기/누적 필드가 존재. 비12월 결산과 누적 차감 표본 미검증. |
| `PIT_VALUE_REPRODUCTION` | `FAIL` | 동일 concept의 최초값과 정정값이 실제로 다른 T1/T2/T3 표본을 아직 재현하지 못함. |
| `RESTATEMENT_CONTROL` | `FAIL` | 최초·각 정정 원문 hash, 변경 concept, chain 관계를 receipt별로 검증하지 못함. 최신값만으로는 대체 불가. |
| `FINANCIAL_PIT_GATE` | `NO_GO` | 핵심 숫자 변경 및 complete chain evidence가 없음. |

`LOCAL_OPENDART_SAMPLE_EXECUTION=COMPLETED`

```text
OPENDART_API_ACCESS=CONDITIONAL
ORIGINAL_FILING_RETRIEVAL=CONDITIONAL
CORRECTION_CHAIN=CONDITIONAL
FILING_TIMESTAMP=CONDITIONAL
CFS_OFS_CONTROL=CONDITIONAL
PERIOD_ALIGNMENT=CONDITIONAL
PIT_VALUE_REPRODUCTION=FAIL
RESTATEMENT_CONTROL=FAIL
FINANCIAL_PIT_GATE=NO_GO
MARKET_DATA_GATE=NO_GO
PHASE_2_IMPLEMENTATION=NOT_STARTED
```

## Source architecture

| 경로 | 공식 contract | PIT 역할 | 금지된 해석 |
|---|---|---|---|
| 공시검색 | `list.json/xml`; 회사·기간·공시유형 검색, `rcept_no`, `rcept_dt`, `report_nm`, `rm` 반환 | 모든 제출본 후보 발견. `last_reprt_at=N` 유지 | 현재 결과의 `rm=정/철`을 최초 공시 당시 이미 알았던 정보로 간주 |
| receipt 원문 | `document.xml`; `rcept_no`로 ZIP 원문 다운로드[^5] | 각 제출 version의 불변 raw evidence 후보 | 최신 원문 하나만 저장하고 과거 값까지 대표 |
| XBRL 원문 | 정기보고서 재무제표 원본 XBRL 다운로드 경로[^6] | taxonomy, 기간, CFS/OFS, 값 비교의 우선 구조화 evidence | XBRL이 존재한다는 이유만으로 모든 보고서·모든 concept coverage 보장 |
| 단일회사 전체재무 | `fnlttSinglAcntAll`; 사업연도·보고서 코드·`CFS/OFS` 요청 | current extraction 및 receipt 원문과의 비교 보조 | 요청에 vintage `rcept_no`가 없는데 과거 최초 제출값으로 사용 |
| 다중회사/비교 기능 | 여러 회사의 주요계정·재무지표 비교 | screening·cross-check 보조 | receipt version별 historical store 대체 |
| DART viewer | receipt별 공개 원문 및 정정 묶음 확인 | 사람이 chain 후보와 정정표를 검토하는 2차 evidence | 렌더링 화면만 hash 없이 장기 재현 증거로 사용 |

공식 공시검색은 `[기재정정]`, `[첨부정정]`, `[첨부추가]`, `[정정명령부과]`, `[정정제출요구]`를 구분하고 `rm`에 후속 정정 또는 철회 상태를 표시한다. 이는 탐색 신호이지 완전한 directed chain contract가 아니다. 검색 결과를 날짜와 보고서명만으로 자동 연결하지 않는다.[^1]

공식 전체재무 API는 사업연도(2015년 이후), 보고서 코드(`11013`, `11012`, `11014`, `11011`)와 `fs_div=CFS/OFS`를 받으며 응답에 `rcept_no`, 재무제표 구분과 당기·누적 금액을 포함한다. 그러나 요청에 receipt/vintage selector가 없다. 따라서 오늘 받은 응답에 과거 filing delay를 붙이는 방식은 as-reported PIT가 아니다.[^2]

## Timestamp contract

| 필드 | 정의 | 이번 evidence에서 확인된 precision | Richman rule |
|---|---|---|---|
| `fiscal_period_end` | 측정 대상 회계기간 말 | 원문/XBRL 또는 API 기간 필드 | 공시시점으로 대체 금지 |
| `report_type` | annual/semiannual/Q1/Q3 | 공식 report code로 구분 | code와 보고서명 둘 다 보존 |
| `rcept_no` | 제출 version 식별자 | 14자리 receipt | 문자열, receipt별 raw/hash parent |
| `source_filing_date` | DART 접수/공개 날짜 | `rcept_dt=YYYYMMDD` | 원문 날짜 그대로 보존 |
| `source_published_at` | 실제 외부 공개 timestamp | 이번 evidence에서 미확인 | 추정 금지; timestamp가 없으면 null |
| `published_at_precision` | 공개 evidence 정밀도 | `date` | date-only를 00:00 또는 23:59:59로 합성 금지 |
| `next_verified_session_date` | filing date보다 엄격히 뒤인 첫 verified KRX equity session | KRX session evidence로 산출 | weekday 추정 금지 |
| `session_open_at` | 해당 session의 actual regular-session open | official rule/notice로 산출 | date-specific exception이 default를 override |
| `available_at` | 전략이 사용할 수 있는 최초 cutoff | 정책 산출값 | date-only면 next verified session의 verified open부터 |
| `availability_rule_version` | availability 산출 정책 version | rule metadata | 재현 가능한 version 보존 |
| `effective_at` | 사건·분류·금리 등이 법적·경제적으로 효력을 갖는 시각 | source/event별 | filing availability와 혼동 금지 |
| `correction_filing_date` | 정정 receipt 접수일 | 정정 receipt의 `rcept_dt` | 최초본을 overwrite하지 않음 |
| `superseded_at` | predecessor가 더 이상 최신 유효본이 아닌 시점 | chain 확인 후 산출 | 정확한 순서 미확인 시 격리 |

`rcept_no`의 숫자 크기나 파일명으로 정확한 공개시각을 만들어내지 않는다. 향후 운영 수집에서는 `fetched_at`과 `validated_at`도 별도 기록하며, historical reconstruction과 당시 실제 수신 상태인 operational replay를 분리한다.

## Reporting scope contract

- Annual, semiannual, Q1, Q3는 report code별 dataset partition으로 분리한다.
- `CFS`와 `OFS`는 서로 다른 observation scope다. 같은 회사·기간·concept라도 혼합하거나 fallback 결합하지 않는다.
- 연결재무가 존재하면 전략별로 CFS 우선 여부를 명시한다. CFS 부재 시 OFS를 사용하려면 별도 eligibility reason과 scope flag가 필요하다.
- 손익·현금흐름의 `current quarter`와 `cumulative YTD`를 구분한다. 분기 flow는 호환되는 동일 scope·단위·taxonomy의 누적값끼리만 차감한다.
- 재무상태표는 point-in-time balance, 손익·현금흐름은 기간 flow다. 둘을 동일 period semantics로 취급하지 않는다.
- 결산월 변경, 회계기간 길이 변경, 통화·단위 변경, taxonomy mapping 불명은 계산 중지 사유다.

## Financial concept feasibility

| Concept | 재현 후보 | Gate condition |
|---|---|---|
| Revenue | XBRL concept + statement context | CFS/OFS, continuing/discontinued operations, period and unit match |
| Operating income | XBRL/API account + statement context | 업종·taxonomy별 의미 확인; 이름만으로 merge 금지 |
| Net income | consolidated total vs owners attributable 분리 | factor 정의에 사용 지분범위 명시 |
| Assets / liabilities / equity | balance-sheet instant context | same fiscal instant, scope, unit |
| Operating cash flow | cumulative duration context | standalone quarter 계산 시 compatible YTD subtraction |
| EPS / BPS | 원문은 검증 보조 | 가중평균/기말 주식수, treasury/dilution, stock class를 PIT 입력으로 직접 계산 가능성 평가 |

## Sample cases selected

이 표는 로컬 authenticated audit의 최소 대상이다. 공개 evidence로 filing 존재를 확인했지만 숫자 변경은 확인하지 않았으므로 모두 acceptance fixture가 아니다.

| Case | 대상과 이유 | 현재 공개 evidence | 로컬에서 반드시 확인할 것 |
|---|---|---|---|
| A — normal | 삼성전자 2024 사업보고서. 대형 상장사·CFS/OFS 및 주요 concept 정상 경로 확인용 | DART receipt 후보 `20250311001085`; 로컬 검색으로 재확정 필요 | receipt 원문/XBRL hash, CFS/OFS, 7 concepts, API parity |
| B — correction | 네오크레마 2025 반기보고서. 최초와 기재정정 receipt가 공개 viewer에서 함께 확인되는 사례 | 최초 `20250814004461`, 정정 `20251016000348` 후보[^7] | 실제 정정표, 같은 concept의 값 변경, predecessor relation, T1/T2/T3 |
| C — complex | 포스코인터내셔널 2025 사업보고서 정정. 합병 이력이 있는 연결기업의 scope·taxonomy·정정 복합성 probe | 발행사 IR에 2026-03-18 `[기재정정]사업보고서 (2025.12)` 표시[^8] | DART list로 모든 receipt 확정, 정정 횟수, 연결범위/기간 영향, 값 변경. 조건 미충족 시 API 검색으로 실제 복수정정·연결범위 변경 사례를 대체 선정 |

Case C의 합병 이력과 해당 정정 내용이 직접 관련됐다고 주장하지 않는다. 로컬 원문 정정표가 복잡성 조건을 충족하지 않으면 fixture에서 제외하고, 동일 기준을 충족하는 실제 회사를 다시 선택한다.

## Look-ahead rejection rules

다음 입력은 자동 reject 대상이다.

1. `available_at` 이전 filing 사용.
2. 후일 정정값을 최초 공시 직후 cutoff로 소급.
3. 오늘 검색에서 보이는 `rm=정/철`을 과거 cutoff의 knowledge로 사용.
4. 최신 taxonomy mapping을 원문 context 검증 없이 역사 전체에 적용.
5. CFS와 OFS 혼합 또는 silent fallback.
6. fiscal period, duration/instant, quarter/YTD, currency/unit 불일치.
7. 후속 보고서의 비교열에서 처음 얻은 과거값을 그 후속 보고서 공개 전 사용.

## Local authenticated evidence procedure

작업 환경에는 OpenDART 인증키가 없다. 사용자는 인증키를 채팅·문서·Git에 제공하지 않고 로컬 shell의 현재 process/session environment에만 주입한다. `.env`, command argument, shell history, stdout에 값을 남기지 않는다.

### Call budget

`MAX_REAL_API_CALLS=40`

| 단계 | 최대 호출 | 목적 |
|---|---:|---|
| corp code archive | 1 | 세 회사의 `corp_code` 확인; TEMP에서만 처리 |
| disclosure list | 9 | 각 회사·기간, `last_reprt_at=N`, pagination 확인 |
| receipt document/XBRL | 18 | 최초·정정·추가정정별 원문과 XBRL |
| single-company CFS/OFS | 8 | normal/correction current API parity와 no-vintage limitation 확인 |
| retry/error budget | 4 | transient failure에만 사용; 이유와 count 기록 |

### Required sanitized return

- `TOTAL_REAL_API_CALLS`, HTTP/API status summary, credential logged=false.
- case별 `corp_code`, `report_nm`, `rcept_no`, `rcept_dt`, report code, CFS/OFS.
- receipt raw ZIP 및 extracted XML/XBRL SHA-256; raw bytes는 TEMP 삭제 전 로컬 evidence manifest에만 보존하고 Git에 commit하지 않음.
- correction predecessor/successor 근거가 들어 있는 정정표·원문 section name과 relation verdict.
- fiscal period, statement type, concept identifier/name, unit, duration/instant.
- 동일 concept에 대해 `VALUE_CHANGED=true`, 최초/정정 값의 salted 또는 canonical value hash. 대규모 숫자 dump 금지.
- exact filing time을 공식 response/source에서 찾았는지 여부. 못 찾으면 `precision=date`.
- CFS/OFS와 current API의 receipt/value parity verdict.
- raw documents committed=false, credential logged=false.

### PIT acceptance test

실제 값이 달라진 Case B 또는 C 하나에서:

- `T1`: 최초 filing의 보수적 `available_at` 직후.
- `T2`: correction `available_at` 직전.
- `T3`: correction `available_at` 이후.
- 동일 company, fiscal period, CFS/OFS, concept, unit에 대해 T1/T2는 original hash/value, T3는 corrected hash/value를 선택해야 한다.
- 값이 같거나 관계가 불명확하면 테스트를 통과한 것으로 세지 않는다.

## Rights recheck

공식 OpenDART 소개는 DART 공시원문을 XML로 내려받아 원하는 자료를 추출·활용할 수 있고 개인·기업·기관이 이용할 수 있다고 안내한다.[^3] 이는 개인 연구용 extraction 가능성의 긍정 근거다. 그러나 공개 이용약관 검토만으로 원문/XBRL의 장기 raw retention, cloud backup, normalized corpus 및 downstream factor의 영구 보관·재배포 권리를 명시적으로 확정하지 못했다.[^4]

따라서 `OPENDART_PIT_STORAGE_RIGHTS=CONDITIONAL`이다. 인증키 신청 약관/계정 flow 또는 금융감독원 서면 확인에서 local/cloud 저장, 장기 retention, backup, normalized/derived data, 계약 종료 처리까지 확인하기 전 immutable production archive를 승인하지 않는다. raw 또는 대규모 파생 데이터는 GitHub에 저장하지 않는다.

## Pre-sample blocking gaps — superseded by authenticated result

- 인증 OpenDART 접근과 서비스별 승인 상태 미검증.
- Case B/C receipt별 원문/XBRL bytes와 hash 미확보.
- 실제 숫자가 달라진 concept의 T1/T2/T3 미재현.
- 완전한 correction/withdrawal chain과 exact predecessor relation 미입증.
- 접수 `date`보다 정밀한 공식 public availability time 미입증.
- CFS/OFS, 비12월 결산, cumulative YTD, taxonomy drift 표본 미검증.
- 장기 원문/XBRL 저장·backup·derived retention 권리 확인 미완.

`MARKET_DATA_GATE=NO_GO`. 이 Gate 외에도 historical sector vintage, full calendar/actions coverage, macro vintage 등 기존 미결이 남아 있다.

## Sources

[^1]: 금융감독원 OpenDART, [공시검색 개발가이드](https://opendart.fss.or.kr/guide/detail.do?apiGrpCd=DS001&apiId=2019001), `last_reprt_at`, `rcept_no`, `rcept_dt`, 정정·철회 표시.
[^2]: 금융감독원 OpenDART, [단일회사 전체 재무제표 개발가이드](https://opendart.fss.or.kr/guide/detail.do?apiGrpCd=DS003&apiId=2019020), 사업연도·보고서 코드·CFS/OFS 및 응답 필드.
[^3]: 금융감독원 OpenDART, [Open API 소개](https://opendart.fss.or.kr/intro/main.do), 공시원문 XML 다운로드·추출·활용 안내.
[^4]: 금융감독원 OpenDART, [이용약관](https://opendart.fss.or.kr/intro/terms.do), 서비스 이용·인증키·저작권 관련 조항. 명시되지 않은 저장권을 추론으로 승인하지 않음.
[^5]: 금융감독원 OpenDART, [공시서류 원본파일 개발가이드](https://opendart.fss.or.kr/guide/detail.do?apiGrpCd=DS001&apiId=2019003), receipt별 ZIP 원문.
[^6]: 금융감독원 OpenDART, [재무제표 원본 XBRL 공개 페이지](https://opendart.fss.or.kr/disclosureinfo/fnltt/xbrl/main.do), XBRL 기반 자료의 정확성·완전성 유의 및 공시보고서 대조 안내.
[^7]: DART, [네오크레마 최초 반기보고서 viewer](https://dart.fss.or.kr/dsaf001/main.do?rcpNo=20250814004461), 후속 정정본 존재를 표시하는 공개 receipt 화면. 실제 변경 숫자는 로컬 원문 audit 전 미확정.
[^8]: 포스코인터내셔널, [사업보고서 목록](https://www.poscointl.com/businessReport), 2026-03-18 기재정정 사업보고서 표시. DART receipt와 변경 내용은 로컬 audit에서 재확정.


## Authenticated period-alignment sample rebaseline — 2026-09-16

[Period Alignment Sample Audit Result](OPENDART_PERIOD_ALIGNMENT_SAMPLE_AUDIT_RESULT.md)는 삼성전자 2024년 CFS의 Q1/H1/Q3/FY receipt별 XBRL에서 duration·instant context를 검증했다. Revenue, OperatingIncomeLoss, ProfitLoss의 Q2/Q3 누적 차감은 direct 3-month fact와 6/6 exact parity였고, Assets/Liabilities/Equity의 네 instant에서 회계등식이 4/4 성립했다. Operating cash flow는 네 보고기간 모두 cumulative duration으로 확인됐다.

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
```

이 PASS들은 bounded Samsung 2024 CFS evidence다. Global `CFS_OFS_CONTROL=CONDITIONAL_PASS`는 broader company/taxonomy coverage 때문에 유지한다. Q4·현금흐름 direct comparator, correction-aware vintage arithmetic, 비12월 결산과 taxonomy drift가 미검증이므로 `FINANCIAL_PIT_GATE=CONDITIONAL_PASS`, `MARKET_DATA_GATE=NO_GO`, `PHASE_2_IMPLEMENTATION=NOT_STARTED`를 유지한다.


## Authenticated non-December fiscal-year sample rebaseline — 2026-09-16

[Non-December Fiscal Year Sample Result](OPENDART_NON_DECEMBER_FISCAL_YEAR_SAMPLE_AUDIT_RESULT.md)는 금비 FY2025의 2024-10-01~2025-09-30 fiscal boundary, Q1/H1/Q3/FY receipt별 XBRL context, CFS/KRW scope, balance instant와 fiscal Q2/Q3 direct parity를 검증했다.

```text
FISCAL_CONTEXT_PASS=10/10
NON_DECEMBER_INCOME_STATEMENT_DISCRETE_PARITY=PASS
NON_DECEMBER_PARITY_TESTS=6/6
NON_DECEMBER_INSTANT_SEMANTICS=PASS
NON_DECEMBER_CASH_FLOW_PERIOD_SEMANTICS=PASS
NON_DECEMBER_Q4_DIRECT_COMPARATOR=NOT_AVAILABLE_IN_SAMPLE
NON_DECEMBER_CASH_FLOW_DIRECT_COMPARATOR=NOT_AVAILABLE_IN_SAMPLE
NON_DECEMBER_FISCAL_YEAR=CONDITIONAL_PASS
PERIOD_ALIGNMENT=CONDITIONAL_PASS
VINTAGE_SAFE_RESTATEMENT_COMPATIBILITY=CONDITIONAL_PASS
RAW_TEMP_PURGE=PASS
```

이 verdict는 한 회사·한 FY·clean CFS fixture에 한정한다. Restatement가 개입된 cutoff 산술, 결산월 변경·단축/연장 사업연도, broader history/taxonomy는 검증하지 않았다. 따라서 `RESTATEMENT_CONTROL=CONDITIONAL_PASS`, `FINANCIAL_PIT_GATE=CONDITIONAL_PASS`, `MARKET_DATA_GATE=NO_GO`, `PHASE_2_IMPLEMENTATION=NOT_STARTED`를 유지한다.

`RECOMMENDED_NEXT_GATE=OPENDART_CROSS_YEAR_TAXONOMY_DRIFT_EVIDENCE`


## Authenticated vintage-safe restatement arithmetic rebaseline — 2026-09-19

[Vintage-Safe Restatement Arithmetic Sample](OPENDART_VINTAGE_SAFE_RESTATEMENT_ARITHMETIC_SAMPLE_AUDIT_RESULT.md)은 하이소닉(현 케이이엠텍) FY2024의 authenticated receipt chain과 receipt-specific CFS/KRW XBRL을 검증했다.

| Control | Evidence | Verdict |
|---|---|---|
| Receipt chain | Q1 original 2024-05-16 → H1 original 2024-08-14 → Q1 correction 2024-08-20 | `AUTHENTICATED_RECEIPT_CHAIN=PASS` |
| Q1 restatement | OperatingIncomeLoss와 ProfitLoss가 각각 +540,000,000 변경 | `Q1_RESTATEMENT_VALUE_CHANGE=PASS` |
| Direct comparator | H1 receipt의 direct Q2 fact 확보 | `DIRECT_Q2_COMPARATOR=PASS` |
| CUT_A | H1 YTD − Q1 original: Revenue만 일치, 두 concept 불일치 | derived batch FALSE, two concepts quarantined |
| CUT_B | H1 YTD − Q1 corrected: 세 concept 3/3 exact parity | bounded compatibility PASS |
| Failure controls | future correction 소급 및 availability-only subtraction의 실제 위험 재현 | look-ahead/mixed-vintage demonstration PASS |

```text
VINTAGE_ARITHMETIC_CANDIDATE=PASS
RECEIPT_DATE_ORDERING=PASS
CUT_A_DIRECT_Q2_FACT_ELIGIBILITY=PASS
CUT_A_DERIVED_BATCH_ELIGIBILITY=FALSE
CUT_A_MIXED_VINTAGE_REJECTION=PASS
CUT_B_POST_CORRECTION_PARITY=PASS
CUT_B_DERIVED_Q2_COMPATIBILITY=PASS_BOUNDED_TO_TESTED_CONCEPTS_AND_CONTEXT
LOOKAHEAD_CONTAMINATION_RISK_DEMONSTRATED=PASS
MIXED_VINTAGE_FAILURE_DEMONSTRATED=PASS
VINTAGE_SAFE_RESTATEMENT_COMPATIBILITY=CONDITIONAL_PASS
RAW_TEMP_PURGE=PASS
```

Direct fact와 derived reconstruction은 독립 eligibility를 가진다. Availability alone은 restatement compatibility가 아니며 불명확한 cross-receipt subtraction은 `RESTATEMENT_VERSION_MISMATCH`로 격리한다. Receipt date ordering은 검증됐지만 verified KRX trading session 기반 exact financial `available_at`을 확정한 것은 아니다. Generic `effective_at`은 filing availability와 별도다.

이 verdict는 한 회사·한 FY·Q2·CFS/KRW·세 concept에 한정한다. `RESTATEMENT_CONTROL=CONDITIONAL_PASS`, `FINANCIAL_PIT_GATE=CONDITIONAL_PASS`, `MARKET_DATA_GATE=NO_GO`, `PHASE_2_IMPLEMENTATION=NOT_STARTED`를 유지한다.

`RECOMMENDED_NEXT_GATE=OPENDART_CROSS_YEAR_TAXONOMY_DRIFT_EVIDENCE`


## Authenticated cross-year taxonomy-drift rebaseline — 2026-09-19

[Cross-Year Taxonomy Drift Sample](OPENDART_CROSS_YEAR_TAXONOMY_DRIFT_SAMPLE_AUDIT_RESULT.md)은 삼성전자 FY2023~FY2025 annual CFS receipt별 XBRL에서 21개 current-year base facts와 14개 comparative bridge facts를 검증했다.

- FY2023→FY2024 DART taxonomy namespace가 2022-12-01에서 2024-06-30으로 변경됐다.
- 일곱 core concepts 중 OperatingIncomeLoss만 expanded QName drift를 보였고, 나머지 6개는 안정적이었다.
- 두 comparative bridge는 각각 7/7 exact value parity였다.
- OperatingIncomeLoss bridge는 bounded canonical mapping evidence를 제공하지만 same-local-name 또는 same-value 자동 mapping을 허용하지 않는다.
- Selected base context signature, unit, decimals는 각 7/7 안정적이었다.

~~~text
CROSS_YEAR_TAXONOMY_CANDIDATE=PASS
CORE_FACT_TESTS=21/21
COMPARATIVE_FACT_TESTS=14/14
TAXONOMY_VERSION_DRIFT_DETECTED=PASS
CORE_CONCEPT_EXPANDED_QNAME_DRIFT_DETECTED=PASS
OPERATING_INCOME_CROSS_TAXONOMY_BRIDGE=PASS
CANONICAL_MAPPING_REQUIRED=PASS
CROSS_YEAR_TAXONOMY_DRIFT=CONDITIONAL_PASS
~~~

Verdict는 한 entity·FY2023~FY2025·CFS·KRW-compatible facts·7개 concept·tested annual base contexts에 한정한다. All issuers/history/concepts, OFS/non-KRW, extension mapping, arbitrary context, automatic same-local-name/value equivalence는 승인하지 않는다. Unresolved drift는 TAXONOMY_DRIFT_UNRESOLVED로 fail closed 한다.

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


## KRX trading-session available-at evidence rebaseline — 2026-09-19

[KRX Trading-Session Available-at Sample Audit Result](KRX_TRADING_SESSION_AVAILABLE_AT_SAMPLE_AUDIT_RESULT.md)은 five authenticated KOSPI Daily queries로 five expected next-session dates를 5/5 확인했다. Clock-time evidence는 Daily response가 아니라 official KRX trading-hours rule과 date-specific KIND notices에서 확인했다.

~~~text
PUBLIC_CONTRACT_REVIEW=PASS
NORMAL_SESSION_PUBLIC_EVIDENCE=PASS
HOLIDAY_RULE_PUBLIC_EVIDENCE=PASS
EXCEPTIONAL_SESSION_CONTROLS=PASS_BOUNDED_TO_TESTED_OFFICIAL_CONTROLS
AUTHENTICATED_KRX_SESSION_SAMPLE=PASS
SESSION_TESTS=5/5
NEXT_VERIFIED_SESSION_MAPPING=PASS
DATE_ONLY_FILING_SAME_DAY_REJECTION=PASS
SESSION_OPEN_TIME_MAPPING=CONDITIONAL_PASS
FINANCIAL_FILING_AVAILABLE_AT_RULE=CONDITIONAL_PASS
TIME_FIELD_SEMANTICS=ALIGNED_AFTER_DOC_UPDATE
KRX_TRADING_SESSION_EFFECTIVE_AT=CONDITIONAL_PASS
~~~

이 verdict는 five date-only fixtures, KOSPI Daily session-date evidence, KRX stock regular-session rule, tested holiday/weekend transitions와 two official exceptional controls에 한정한다. Full historical exceptional-session calendar, intraday publication timestamps, after-hours/pre-market, outages, individual-security tradability와 KOSDAQ authenticated parity를 인증하지 않는다.

~~~text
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
