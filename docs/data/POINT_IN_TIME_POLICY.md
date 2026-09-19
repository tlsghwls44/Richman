# Point-in-Time Financial and Macro Policy

상태: PROPOSED_POLICY, 구현 없음. 2026-09-14 authenticated bounded sample에서 `PIT_VALUE_REPRODUCTION=PASS`, `RESTATEMENT_CONTROL=CONDITIONAL_PASS`, `FINANCIAL_PIT_GATE=CONDITIONAL_PASS`로 재판정했다. 정책 근거는 [Financial PIT Evidence](FINANCIAL_PIT_EVIDENCE.md), [Restatement Evidence](RESTATEMENT_EVIDENCE.md), [Sample Result](OPENDART_PIT_SAMPLE_AUDIT_RESULT.md)에 있다. Exact filing time과 기간·taxonomy edge case가 미검증이므로 production/full-history PASS가 아니다.

## Time contract

| 필드 | 의미 | 없는 경우 |
|---|---|---|
| fiscal_period_start / end | 회계 측정 기간 | 보고서에서 검증; 공시일로 대체 금지 |
| filing_date | 기관이 제공하는 접수 날짜 | 결측 원인 기록 |
| accepted_at | 기관 접수 timestamp | 날짜의 00:00을 가짜 timestamp로 만들지 않음 |
| published_at | 외부 이용 가능 시각 | 날짜만 있으면 precision=date |
| available_at | 전략이 이용해도 되는 가장 이른 시각 | 보수적 규칙과 rule version으로 산출 |
| effective_at | 사건/분류/금리 등이 효력을 갖는 때 | 공개 시각과 독립; 미래 효력 사건도 이미 공지됐을 수 있음 |
| correction_at | 정정본이 공개된 시각/날짜 | 최초 공시 시각을 덮어쓰지 않음 |
| fetched_at | Richman이 원본을 수신한 UTC 시각 | 과거 공개시각으로 소급 작성 금지 |
| ingested_at / validated_at | 내부 처리 완료 시각 | fetched_at과 별도 |

원문 시간대와 정밀도를 보존하고 비교 timestamp는 UTC로 정규화한다. 한국 거래일은 Asia/Seoul calendar에 연결한다. timestamp 불명확한 자료에 장중 사용을 허용하지 않는다.

Authenticated sample은 exact filing time 부재 때문에 검증 편의상 `filing date + 1 calendar day`를 사용했고 4/4 cutoff test를 통과했다. 이는 production 규칙으로 채택하지 않는다. 기존 정책대로 날짜만 확인되면 그 날짜보다 뒤인 **첫 검증된 KRX 거래 세션의 개장 이후**부터 허용하며, 휴일·임시휴장·특별세션을 검증하지 못하면 eligibility=false다. Receipt 번호의 날짜형 prefix로 filing date/time을 추론하지 않는다.

## Two distinct replay modes

- Historical public-information reconstruction: 독립 검증된 과거 원문과 publication evidence에 기반한다. 오늘 수집했더라도 과거 원문이라는 사실이 입증되면 사용 가능하다. 결과에는 reconstructed라는 성격과 근거를 남긴다.
- Operational replay: 실제 그때 시스템이 수신·검증한 snapshot만 사용한다. 허용시각은 공개 가능시각, fetched_at, validated_at 중 가장 늦은 때 이후다. 오늘 확보한 원문을 과거 운영 결과에 몰래 주입하지 않는다.

두 모드의 dataset ID를 분리한다. 전자는 당시 시스템의 수집 성공을 증명하지 않는다. 후자는 누락·장애로 당시 모르던 값도 그대로 누락이어야 한다.

## POINT_IN_TIME_FINANCIAL_POLICY

1. corp_code는 법인 식별자이며 종목/우선주/상장 구간은 별도 mapping한다.
2. 원문 접수번호별 bytes/hash와 출처를 보존할 권한이 확보된 경우만 historical evidence로 사용한다.
3. 검색은 최초·정정·철회 제출본을 모두 추적한다. 최신본만 조회해 역사 corpus를 만들지 않는다. 페이지 총건수, 3개월 등 요청 제한, 중복 receipt, 누락 구간을 검증한다.
4. 연도/보고서별 convenience API는 비교·추출 보조다. 반환 receipt와 해당 원문 값이 일치하는지 확인하지 않으면 historical PIT 입력이 아니다.
5. 공개 날짜만 확인되면 **그 날짜보다 뒤인 첫 검증된 KRX 거래 세션의 개장 이후**부터 허용한다. 거래일 파일이 미검증이면 eligibility=false. 같은 날 공시 전 거래에 사용하지 않는다.
6. 정확한 공개시각이 확보되면 그 시각 이후의 다음 전략 decision cutoff에서 사용한다. 같은 timestamp 내 순서가 불명하면 한 decision 늦추거나 제외한다.
7. 상충하는 동일일 정정본의 최종 순서를 증명하지 못하면 다음날이라는 이유만으로 임의 선택하지 않는다. 원문 관계/순서 증거를 확보할 때까지 해당 항목 격리한다.
8. fiscal_period가 과거여도 이후 보고서의 비교열에서 처음 얻은 값은 이후 보고서 공개 전 사용 금지다.
9. 관측 결측과 실제 0, 보고 안 함, parsing 실패, 통화/단위 불명을 구분한다. 미래 관측값으로 backfill하지 않는다.

근거: OpenDART [검색 계약](https://opendart.fss.or.kr/guide/detail.do?apiGrpCd=DS001&apiId=2019001), [전체재무 요청](https://opendart.fss.or.kr/guide/detail.do?apiGrpCd=DS003&apiId=2019020), [접수 원문](https://opendart.fss.or.kr/guide/detail.do?apiGrpCd=DS001&apiId=2019003). 날짜만 있는 접수와 vintage 지정 없는 재무 요청의 차이를 정책으로 보완하며, 날짜 규칙만으로 수정값 문제를 해결한다고 주장하지 않는다.

## Filing-version and financial-content lineage

Authenticated 세아홀딩스 sample은 `filing_version != financial_content_version`임을 입증했다. Original에서 Correction 1은 financial XBRL이 변경됐지만, Correction 1에서 Correction 2는 새 receipt/document를 만들면서 instance XBRL은 동일했다. 근거는 [Authenticated Complex Chain Sample](OPENDART_COMPLEX_CHAIN_SAMPLE_AUDIT_RESULT.md)에 있다.

1. 모든 유효한 `rcept_no`는 독립된 append-only `filing_version`으로 보존한다.
2. `financial_content_version`은 동일 entity/period/report scope에서 normalized XBRL 또는 financial semantics가 실제 변경된 경우에만 새로 만든다.
3. 새 receipt는 그 자체만으로 새 financial snapshot을 의미하지 않는다.
4. Financial content가 동일한 후속 filing은 새 filing version을 가지되 기존 financial-content version을 참조한다.
5. As-of query는 먼저 당시 유효한 filing version을 고른 뒤 그 filing이 참조하는 financial-content version을 선택한다.
6. ZIP container hash 차이는 content 변경의 충분조건이 아니다. 압축 해제한 instance/content와 correction semantics를 비교한다.
7. OpenDART가 explicit immediate-predecessor field를 제공한다고 가정하지 않는다. 동일 original filing group의 공식 날짜·metadata·정정표로 검증된 순서만 사용한다.
8. Withdrawal이 확인되면 filing validity cutoff를 먼저 적용한다. Financial content가 같더라도 철회된 filing을 계속 선택하지 않는다.

```text
MULTI_CORRECTION_CHAIN=PASS
FILING_VERSION_CHAIN=PASS
FINANCIAL_CONTENT_VERSIONING=PASS
WITHDRAWAL_CHAIN=NOT_PROVEN
```

## RESTATEMENT_POLICY

- 초기 제출본과 모든 정정/철회는 append-only version으로 연결한다. 원본을 정정값으로 overwrite하지 않는다.
- revision chain에는 predecessor, successor, relation evidence, 공개 가능시각, 변경된 항목을 기록한다. 연결 근거가 없으면 receipt 번호의 크기나 보고서명만으로 자동 확정하지 않는다.
- as_of cutoff에는 그때까지 공개된 유효 제출본 중 관계가 검증된 최신본만 고른다. 이후 정정은 이후 cutoff에만 영향을 준다.
- **현재 검색 응답의 정정/철회 표시도 미래 정보일 수 있다.** 오늘 보이는 표시 때문에 당시 유효했던 최초본을 역사 전체에서 제외하지 않는다. 철회 공개 이후에는 별도 이용중지/결측 정책을 적용한다.
- 공급자가 동일 receipt bytes를 재작성하면 content hash가 다른 source revision으로 격리한다. receipt ID만으로 immutable을 보증하지 않는다.
- as_reported와 latest_restated 연구 데이터셋을 분리한다. 후자는 회계 비교 연구용이지 당시 매매 가능 정보의 증거가 아니다.
- 원문 최초본이 없어 정정본만 남으면 `PIT_UNRECOVERABLE`로 표시한다. 임의 지연이나 추정으로 PASS 처리하지 않는다.

예시(가상): 최초 보고서 공개일 2020-04-29, 정정일 2020-05-15라면 2020-05-01 cutoff의 값에 5월 정정값을 넣지 않는다. 최초본도 calendar 기반 이용시각을 통과해야 한다. 그 날짜가 거래일인지와 실제 주문 가능 여부는 별도이며 이 예시는 거래일을 보증하지 않는다.

## Accounting and historical valuation

연결/별도, 지배기업/비지배지분, 계속/중단영업, 통화와 단위, 계정 taxonomy, 결산월, 기간길이를 명시한다. 같은 이름의 계정을 무조건 동일 의미로 합치지 않는다. 해당 법인에 연결재무가 없으면 별도 선택 정책을 기록하고 계열사 간 합산하지 않는다.

TTM은 cutoff에서 알려진 일관된 범위·정책의 기간만 사용한다. 누적 현금흐름/손익을 분기값으로 바꿀 때 호환되는 누적 기간끼리 차감하고 양쪽 vintage를 남긴다. 결산월 변경·단위 변경·restatement 불일치는 계산 중지 사유다.

| 지표 후보 | 자체 계산 정의안 | 차단 조건 |
|---|---|---|
| PER / earnings yield | 동일 주주범위 시총 / TTM 귀속이익, 역수 | 적자 PER는 N/A; 적자 yield는 별도 명시, 회계범위 불일치 차단 |
| PBR | 해당 지분범위 시총 / 귀속자본 | 자본 0 이하, 우선주 배분 불명 |
| PSR | 명시한 전체 equity 시총 / TTM 매출 | 지분/연결범위 불일치; 매출 0 이하 |
| FCF yield | TTM(영업현금흐름 - 명시적 capex) / 대응 시총 | capex sign·범위·누적기간 불명 |
| EV / EBITDA | (시총 + 정의된 부채 + 필요 조정 - 현금) / TTM EBITDA | 우선주/비지배지분 조정 불명, EBITDA 0 이하, D&A 불명 |

이는 계산 후보 정의이지 구현 또는 투자 유효성 승인 아니다. EPS는 가중평균 주식수, BPS는 기말 관련 주식수와 연결될 수 있으므로 같은 분모로 대체하지 않는다. KRX 상장주식수와 treasury-adjusted outstanding, diluted shares를 구분한다. 보통주 가격에 전체 자본을 임의 배분하지 않는다. 모든 주식수·부채·현금도 cutoff에 알려진 값이어야 한다.

## Macro release policy

관측월/분기와 발표일을 분리한다. ECOS의 현재 시계열을 historical vintage로 부르지 않는다. GDP 속보/잠정/확정, CPI 기준년/계절조정, 통화량 revision은 공개 버전별로 관리한다. 금리 결정시각과 시행일, FX fixing과 발표시각도 별도다.

[한국은행 통계공표일정](https://www.bok.or.kr/portal/stats/statsPublictSchdul/listCldr.do?menuNo=200775)은 예정 발표 탐색원이다. 실제 발표 원문/시각을 대조하고 일정만으로 조기 공개를 가정하지 않는다. 과거 vintage 부재 지표는 descriptive-only로 격리하거나 regime 입력에서 제외한다.

## Future acceptance tests — not executed

- 공개 전/당일/다음 세션 경계, 휴일, 시각 불명, 동일일 정정 순서.
- 최초값과 후일 정정값이 다른 원문; cutoff를 바꾸면 의도한 시점에만 값 변경.
- 현재 rm 표시가 과거 최초본 eligibility를 바꾸지 않음.
- 사후 비교열·미래 주식수·최신 macro 값이 과거 계산에 침투하면 reject.
- 운영 replay는 늦게 수신한 원문을 과거 snapshot에 추가하지 않음.
- 폐지법인·비12월 결산·연결/별도·누적 CF와 단위 예외 표본.

이 시험의 fixture 확보와 실행 증거 없이는 하위 Gate PASS 불가. [Lineage](DATA_LINEAGE_POLICY.md)와 [Storage](DATA_STORAGE_STRATEGY.md)를 함께 적용한다.


## Period-alignment contract — authenticated bounded evidence

[Period Alignment Sample Audit Result](OPENDART_PERIOD_ALIGNMENT_SAMPLE_AUDIT_RESULT.md)의 삼성전자 2024년 CFS clean fixture에서 income-statement Q2/Q3 YTD subtraction과 direct 3-month facts가 6/6 exact parity를 보였고, operating cash flow는 누적 duration, balance sheet는 instant context로 확인됐다.

### Observation classes

- Flow duration: Revenue, OperatingIncomeLoss, ProfitLoss, Operating Cash Flow.
- Instant: Assets, Liabilities, Equity. Instant 값은 YTD subtraction 대상이 아니다.
- `CFS`와 `OFS`는 독립 observation scope다. Silent fallback 또는 mixed subtraction을 금지한다.
- Additional analytical dimensions가 없는 base statement context만 사용한다. Detail dimension fact를 base 값으로 대체하지 않는다.

### Discrete reconstruction

```text
Q1_discrete = Q1_YTD
Q2_discrete = H1_YTD - Q1_YTD
Q3_discrete = Q3_YTD - H1_YTD
Q4_discrete = FY_YTD - Q3_YTD
```

이 식은 flow account에만 적용한다. Direct 3-month fact가 존재하면 derived 값과 parity를 검증하고, derived 값을 무조건 우선하지 않는다. Q4와 cash-flow direct comparator가 없는 현재 표본에서는 해당 산술을 direct-parity PASS로 간주하지 않는다.

### Eligibility and vintage safety

차감 전 동일 entity, fiscal year, CFS/OFS, concept semantics, currency, unit, compatible duration·consolidation·continuing/discontinued-operation scope 및 restatement compatibility를 확인한다. 하나라도 불일치하면 `DISCRETE_RECONSTRUCTION_ELIGIBILITY=false`와 quarantine reason을 기록한다.

`Q2_discrete_at_T`는 cutoff `T`에서 이용 가능했던 H1과 호환 Q1 financial-content version만 사용한다. 후일 정정된 Q1을 과거 H1 cutoff로 소급하지 않는다. [Vintage-Safe Restatement Arithmetic Sample](OPENDART_VINTAGE_SAFE_RESTATEMENT_ARITHMETIC_SAMPLE_AUDIT_RESULT.md)은 실제 정정 fixture에서 direct fact와 derived reconstruction을 분리하고 mixed-vintage를 격리했으므로 `VINTAGE_SAFE_RESTATEMENT_COMPATIBILITY=CONDITIONAL_PASS`다.

```text
QUARTERLY_YTD_SEMANTICS=PASS
INSTANT_BALANCE_SEMANTICS=PASS
CFS_OFS_PERIOD_SCOPE=PASS
INCOME_STATEMENT_DISCRETE_PARITY=PASS
CASH_FLOW_PERIOD_SEMANTICS=PASS
CASH_FLOW_DISCRETE_RECONSTRUCTION=CONDITIONAL_PASS
DISCRETE_FLOW_RECONSTRUCTION=CONDITIONAL_PASS
NON_DECEMBER_FISCAL_YEAR=CONDITIONAL_PASS
PERIOD_ALIGNMENT=CONDITIONAL_PASS
```


## Fiscal-year boundary contract — non-December evidence

[Non-December Fiscal Year Sample Result](OPENDART_NON_DECEMBER_FISCAL_YEAR_SAMPLE_AUDIT_RESULT.md)의 금비 FY2025 CFS fixture는 fiscal year가 2024-10-01~2025-09-30이고, 달력상 2025-01-01~2025-03-31이 fiscal Q2 direct period임을 receipt별 XBRL context로 확인했다.

Production period logic은 다음을 준수한다.

- Fiscal quarter identity를 calendar month나 보고서 제목만으로 생성하지 않는다.
- Verified XBRL duration/instant context와 fiscal-year start/end를 authoritative boundary로 사용한다.
- 각 observation에 entity, fiscal year, period start/end 또는 instant, CFS/OFS, concept semantics, currency, unit, dimensions, filing receipt와 financial-content version을 보존한다.
- Flow subtraction은 같은 fiscal year와 호환 scope·concept·unit·duration·vintage에서만 수행한다.
- Instant balance는 차감하지 않는다.
- Direct 3-month fact가 있으면 derived 값과 parity를 검사하며 derived 값을 무조건 우선하지 않는다.
- 결산월 변경, 단축·연장 사업연도 또는 호환되지 않는 context는 `DISCRETE_RECONSTRUCTION_ELIGIBILITY=false`로 격리한다.
- 후일 정정된 입력을 과거 cutoff에 소급하지 않는다.

```text
FISCAL_YEAR_BOUNDARY_SEMANTICS=PASS
NON_DECEMBER_FISCAL_YEAR=CONDITIONAL_PASS
PERIOD_ALIGNMENT=CONDITIONAL_PASS
VINTAGE_SAFE_RESTATEMENT_COMPATIBILITY=CONDITIONAL_PASS
```

위 PASS는 금비 FY2025 bounded clean fixture에 한정된다. Restatement-aware arithmetic과 broader fiscal-year patterns는 별도 Gate다.

## Vintage-safe restatement arithmetic contract

[Vintage-Safe Restatement Arithmetic Sample](OPENDART_VINTAGE_SAFE_RESTATEMENT_ARITHMETIC_SAMPLE_AUDIT_RESULT.md)의 하이소닉(현 케이이엠텍) FY2024 CFS fixture는 Q1 original → H1 original → Q1 correction 순서를 receipt별 XBRL로 검증했다. H1 YTD에서 Q1 original을 차감한 CUT_A는 OperatingIncomeLoss와 ProfitLoss가 direct Q2보다 각각 540,000,000원 어긋났고, Q1 correction을 사용한 CUT_B는 Revenue를 포함한 세 concept이 direct Q2와 3/3 일치했다.

Production reconstruction은 다음 계약을 적용한다.

- `AVAILABLE_AT_CUTOFF`와 `RESTATEMENT_COMPATIBLE`을 독립 조건으로 평가한다.
- Entity, fiscal year, CFS/OFS, concept/QName semantics, currency, unit, duration 및 financial-content restatement state가 모두 호환되어야 한다.
- 가용 version만으로 호환성을 입증할 수 없으면 `DISCRETE_RECONSTRUCTION_ELIGIBILITY=false`와 `RESTATEMENT_VERSION_MISMATCH` reason으로 격리한다.
- 같은 valid receipt에 compatible direct discrete fact가 있으면 direct-fact eligibility는 derived eligibility와 별도로 판정한다.
- 미래 correction이 direct comparator와 수치상 일치하더라도 과거 cutoff로 소급하지 않는다.
- Receipt date ordering은 verified KRX trading-session 기반 production `available_at`과 구분한다. Generic `effective_at`은 사건·분류·금리 등의 법적·경제적 효력 시각으로 유지한다.
- CUT_B compatibility PASS는 해당 entity·FY·Q2·CFS·KRW·세 concept/context에만 적용하며 임의의 latest/older receipt 조합으로 일반화하지 않는다.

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

정확한 financial filing `available_at`, Q3/Q4, OFS/non-KRW, cross-year taxonomy drift 및 broader company/history는 별도 evidence가 필요하다.


## Cross-year taxonomy and canonical-concept contract

[Cross-Year Taxonomy Drift Sample](OPENDART_CROSS_YEAR_TAXONOMY_DRIFT_SAMPLE_AUDIT_RESULT.md)의 삼성전자 FY2023~FY2025 bounded evidence에서 DART taxonomy namespace 변경과 OperatingIncomeLoss expanded-QName drift가 확인됐다. 다음-year comparative filing은 해당 concept의 taxonomy-version bridge와 exact value parity를 제공했다.

Production PIT design은 source identity와 canonical identity를 분리한다.

- Expanded QName은 (namespace URI, local name)으로 보존한다. Prefix는 identity가 아니다.
- Source namespace/local name/expanded QName, schema/taxonomy version, scope, context, unit, decimals와 receipt/financial-content lineage를 잃지 않는다.
- Canonical mapping에는 mapping method, evidence, version을 기록한다.
- Same local name, same label, same value 또는 same QName만으로 cross-year equivalence를 자동 승인하지 않는다.
- Comparative-filing bridge는 해당 bounded transition의 evidence이지 전 taxonomy에 적용하는 규칙이 아니다.
- Canonicalization 이후에도 original source lineage를 보존한다.

~~~text
CROSS_YEAR_COMPARABLE =
    SAME_ENTITY
AND COMPATIBLE_FISCAL_ROLE
AND COMPATIBLE_STATEMENT_SCOPE
AND COMPATIBLE_ECONOMIC_CONCEPT
AND COMPATIBLE_CONTEXT_SEMANTICS
AND COMPATIBLE_CURRENCY_UNIT
AND COMPATIBLE_RESTATEMENT_STATE
AND RESOLVED_TAXONOMY_MAPPING
~~~

한 조건이라도 미해결이면:

~~~text
CROSS_YEAR_COMPARABILITY=false
QUARANTINE_REASON=TAXONOMY_DRIFT_UNRESOLVED
~~~

현재 evidence는 삼성전자 한 entity·세 FY·두 bridge·CFS·KRW-compatible facts·7개 concept에 한정하므로 CROSS_YEAR_TAXONOMY_DRIFT=CONDITIONAL_PASS다. Mapping production implementation은 아직 시작하지 않는다.

~~~text
RECOMMENDED_NEXT_GATE=KRX_TRADING_SESSION_EFFECTIVE_AT_EVIDENCE
~~~


## KRX trading-session financial availability contract — 2026-09-19

Gate traceability ID는 `KRX_TRADING_SESSION_EFFECTIVE_AT_EVIDENCE`로 유지한다. 다만 이 Gate가 검증하는 financial PIT field는 generic `effective_at`이 아니라 `available_at`이다. 상세 evidence는 [KRX Trading-Session Available-at Sample Audit Result](KRX_TRADING_SESSION_AVAILABLE_AT_SAMPLE_AUDIT_RESULT.md)에 기록한다.

Financial filing metadata는 다음을 분리해 보존한다.

- `source_filing_date`: source institution의 receipt/publication date.
- `source_published_at`: 실제 외부 공개 시각을 확인한 경우에만 기록.
- `published_at_precision`: `timestamp` 또는 `date`; date-only evidence를 가짜 시각으로 승격하지 않는다.
- `next_verified_session_date`: filing date보다 엄격히 뒤인 첫 verified KRX equity session.
- `session_open_at`: 해당 session의 effective-dated actual regular-session open.
- `available_at`: 전략이 해당 filing을 사용할 수 있는 최초 시각.
- `availability_rule_version`: 적용한 availability 정책 version.

Date-only filing contract:

~~~text
if published_at_precision == date:
    same_filing_date_eligible = false

    if next KRX equity session is not independently verified:
        eligibility = false
        reason = UNVERIFIED_TRADING_SESSION

    if applicable regular-session open is not verified:
        eligibility = false
        reason = UNVERIFIED_SESSION_OPEN_TIME

    otherwise:
        available_at = next_verified_session.session_open_at
~~~

`filing_date 00:00` 또는 `filing_date 23:59:59`를 publication timestamp로 합성하지 않는다. Weekday를 session으로, session을 09:00 open으로 자동 간주하지 않는다. Default regular open은 공식 KRX rule의 09:00 KST이지만 date-specific official exception이 이를 override한다. Local source timezone `Asia/Seoul`과 normalized UTC를 함께 보존한다.

Bounded evidence는 five date-only fixtures의 next-session mapping 5/5, normal rule, holiday rules, 2024-11-14 CSAT 10:00 open 및 2025-01-02 year-opening 10:00 open을 확인했다. Full historical exceptional-session completeness는 아직 확인하지 않았다.

~~~text
DATE_ONLY_FILING_SAME_DAY_REJECTION=PASS
NEXT_VERIFIED_SESSION_MAPPING=PASS
SESSION_OPEN_TIME_MAPPING=CONDITIONAL_PASS
FINANCIAL_FILING_AVAILABLE_AT_RULE=CONDITIONAL_PASS
TIME_FIELD_SEMANTICS=ALIGNED_AFTER_DOC_UPDATE
KRX_TRADING_SESSION_EFFECTIVE_AT=CONDITIONAL_PASS
RECOMMENDED_NEXT_GATE=KRX_HISTORICAL_EXCEPTIONAL_SESSION_CALENDAR_COMPLETENESS_EVIDENCE
~~~
