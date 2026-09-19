# KRX Coverage Evidence Register

## Scope and handling

This register contains only sanitized counts, schemas, classifications, and official public references from the 2026-09-14 review. It contains no API credential, raw response, row-level market dataset, or secret-derived checksum.

| Evidence ID | Type | Description | Handling |
|---|---|---|---|
| U-KRX-01 | USER_SANITIZED_EXECUTION | 31 authenticated read-only calls; no credential logged; no raw rows committed | User statement accepted for bounded audit execution |
| U-KRX-02 | USER_SANITIZED_AGGREGATE | Five-date row counts and quality aggregates for KOSPI/KOSDAQ daily and master | Counts only; no raw row retained in Git |
| U-KRX-03 | USER_SANITIZED_SCHEMA | Observed daily/master field names and corrected identifier join | Field names only |
| U-KRX-04 | USER_SANITIZED_MEMBERSHIP | 2018-only/2026-only set counts and daily-row parity | Aggregate set counts only |
| U-KRX-05 | USER_SANITIZED_PROBE | Samsung Electronics event-window prices and volumes | Minimal public security case; no response payload |
| O-KRX-01 | OFFICIAL_API_DOC | [KOSPI daily service](https://openapi.krx.co.kr/contents/OPP/USES/service/OPPUSES002_S2.cmd?BO_ID=JvJFzlAENzZlPBDNGAWC) | Source start guidance and service identity |
| O-KRX-02 | OFFICIAL_API_DOC | [KOSDAQ daily service](https://openapi.krx.co.kr/contents/OPP/USES/service/OPPUSES002_S2.cmd?BO_ID=hZjGpkllgCBCWqeTsYFj) | Source start guidance and service identity |
| O-KRX-03 | OFFICIAL_API_DOC | [KOSPI master service](https://openapi.krx.co.kr/contents/OPP/USES/service/OPPUSES002_S2.cmd?BO_ID=PiwgMdTwmsenXhmqqxuj) | Master service identity |
| O-KRX-04 | OFFICIAL_API_DOC | [KOSDAQ master service](https://openapi.krx.co.kr/contents/OPP/USES/service/OPPUSES002_S2.cmd?BO_ID=CifLHplnUFMgpHIMMPXs) | Master service identity |
| O-KIND-01 | OFFICIAL_MARKET_NOTICE | [SBS미디어홀딩스 delisting](https://kind.krx.co.kr/external/2022/01/13/000449/20220113001380/68051.htm) | Delisting date, reason, code, merger context |
| O-KIND-02 | OFFICIAL_MARKET_NOTICE | [광림 procedure resumption](https://kind.krx.co.kr/external/2025/11/13/000346/20251113000892/70780.htm) | Delisting decision and liquidation-trading chain |
| O-KIND-03 | OFFICIAL_FILED_REPORT | [광림 subsequent report](https://kind.krx.co.kr/external/2025/11/14/003176/20251114007348/11013.htm) | Delisting date 2025-11-26 |
| O-KIND-04 | OFFICIAL_CORRECTION_VIEWER | [광림 2025-01-15 corrected notice](https://kind.krx.co.kr/common/disclsviewer.do?acptno=20250115000450&docno=&method=search&viewerhost=) | Earlier correction in review chain; not terminal proof alone |
| O-SEC-01 | ISSUER_PRIMARY_DISCLOSURE | [Samsung split decision update](https://www.samsung.com/global/ir/reports-disclosures/public-disclosure-view.71206/) | 5,000→100 face value; 50:1 shares; schedule |
| O-SEC-02 | ISSUER_PRIMARY_DISCLOSURE | [Samsung split schedule update](https://www.samsung.com/global/ir/reports-disclosures/public-disclosure-view.71265/) | Suspension 2018-04-30–05-03; listing 05-04 |
| O-SEC-03 | ISSUER_PRIMARY_REFERENCE | [Samsung listing information](https://www.samsung.com/global/ir/stock-information/listing-Info/) | New-share listing and post-split share counts |

## Aggregate evidence

| Market | 2018-01-02 | 2020-03-19 | 2022-01-03 | 2024-01-02 | 2026-09-11 |
|---|---:|---:|---:|---:|---:|
| KOSPI | 887 | 916 | 942 | 953 | 943 |
| KOSDAQ | 1,270 | 1,415 | 1,536 | 1,704 | 1,822 |

For every market/date pair, daily and master counts matched. Duplicate IDs, missing IDs, future list dates, response-date mismatches, invalid OHLC under the no-trade-aware rule, negative values, and null/blanks were zero. Zero-volume rows were present and are analyzed as a separate state rather than deleted.

## Identifier evidence

| Dataset | Field | Observed meaning | Join rule |
|---|---|---|---|
| Master | `ISU_CD` | 12-character standard-code family | Do not join directly to daily `ISU_CD` |
| Master | `ISU_SRT_CD` | Six-character short code | Join to daily `ISU_CD` within source/date/market scope |
| Daily | `ISU_CD` | Six-character short code | `Master.ISU_SRT_CD = Daily.ISU_CD` |

The discarded direct comparison is explicitly excluded from the evidence chain. Future ingestion must retain both identifiers as strings and include source/date/market in uniqueness checks.

## Historical membership evidence

```text
KOSPI_2018_ONLY_COUNT=89
KOSPI_2026_ONLY_COUNT=145
KOSDAQ_2018_ONLY_COUNT=198
KOSDAQ_2026_ONLY_COUNT=750
KOSPI_2018_ONLY_WITH_DAILY=89
KOSDAQ_2018_ONLY_WITH_DAILY=198
```

The evidence supports these narrow propositions:

1. Historical snapshots vary by requested date.
2. The 2018 snapshot does not contain sampled future listings from the 2026-only set.
3. Securities absent from the 2026 snapshot are not automatically removed from the 2018 daily dataset.
4. At least two securities in that historical-only population are independently confirmed as later delisted.

It does not support a claim of zero omissions across all dates from 2010 onward.

## Delisted case evidence

### SBS미디어홀딩스 / 101060

- U-KRX-04: present in the 2018 master and daily snapshot; absent in 2026.
- O-KIND-01: KRX/KIND identifies A101060, delisting on 2022-01-18, with dissolution following absorption into TY Holdings.
- Finding: `TRUE_FUTURE_DELISTED_CASE=CONFIRMED`.

### 광림 / 014200

- U-KRX-04: present in the 2018 master and daily snapshot; absent in 2026.
- O-KIND-02: KRX records the delisting decision, injunction delay, and resumed liquidation trading through 2025-11-25.
- O-KIND-03: the subsequent filing states delisting on 2025-11-26.
- O-KIND-04: an earlier corrected notice is part of the chain but is not treated as terminal proof by itself.
- Finding: `TRUE_FUTURE_DELISTED_CASE=CONFIRMED`.

`KRX_DELISTED_COVERAGE=CONDITIONAL`: two cases demonstrate inclusion behavior; they do not measure total delisted-security recall.

## Zero-trade evidence contract

The following observed pattern is valid for structural ingestion:

| Field group | Observed value | Interpretation |
|---|---|---|
| Open/High/Low | 0 | No intraday trade prices supplied; not automatically bad data |
| Close | Positive | Supplied reference/close value; preserve without inventing O/H/L |
| Volume/Trading Value | 0 | No executed value in the daily row |
| Market Cap/Listed Shares | Positive | Security and capitalization fields remain represented |

Required downstream states:

- `NO_TRADE_OR_SUSPENSION_CANDIDATE=true`
- `FORMAL_SUSPENSION=UNKNOWN` until event evidence is joined
- `EXECUTION_ELIGIBLE=false` while status is unresolved
- quality metrics must count the pattern separately from corrupt/null/negative rows

## Corporate-action evidence

The Samsung Electronics probe and O-SEC-01 through O-SEC-03 agree on the 50:1 split window. The KRX daily observations retain pre-split nominal units before/during suspension and post-split units on resumption. This supports `RAW_LIKE_NOMINAL_PRICE_EVIDENCE=OBSERVED_ONE_EVENT`.

It does not determine whether the service can revise older rows later, how every action type is encoded, or whether adjusted series can be derived without additional event data. `KRX_CORPORATE_ACTION_SEMANTICS=CONDITIONAL` remains unchanged.

## Evidence limitations

- Raw responses and secret-bearing request logs were intentionally unavailable for this repository review.
- No independent replay of the authenticated calls was performed.
- Five dates are not a session-complete or action-complete population.
- Daily/master row parity is not an independent truth set because both services are from KRX.
- The two delisting cases validate existence, not recall or terminal-return completeness.
- No full official suspension-event join, calendar reconstruction, sector history, financial PIT chain, or restatement chain was executed.

## Gate snapshot

```text
KRX_API_ACCESS=PASS
KRX_SCHEMA_PARITY=PASS
KRX_HISTORICAL_QUERY=PASS
KRX_HISTORICAL_UNIVERSE=CONDITIONAL
KRX_DELISTED_COVERAGE=CONDITIONAL
KRX_PRICE_SEMANTICS=CONDITIONAL
KRX_SUSPENSION_SEMANTICS=CONDITIONAL
KRX_CORPORATE_ACTION_SEMANTICS=CONDITIONAL
SURVIVORSHIP_CONTROL=CONDITIONAL
KRX_SAMPLE_AUDIT=PASS
KRX_MARKET_CORE_GATE=CONDITIONAL_PASS
COVERAGE_GATE=CONDITIONAL_PASS
MARKET_DATA_GATE=NO_GO
```


## KRX trading-session available-at evidence supplement — 2026-09-19

상세 결과는 [KRX Trading-Session Available-at Sample Audit Result](KRX_TRADING_SESSION_AVAILABLE_AT_SAMPLE_AUDIT_RESULT.md)에 있다.

- Authenticated KOSPI Daily session-date mapping: 5/5 PASS.
- Official regular-session trading: 09:00~15:30.
- Official holiday rules: Saturday, public holidays, Labor Day, year-end closing day, and KRX-designated closures.
- Official exception controls: 2024-11-14 CSAT 10:00~16:30 and 2025-01-02 year-opening 10:00~15:30.
- Financial filing `available_at` is distinct from generic `effective_at`.
- Unverified session or opening time fails closed.

~~~text
KRX_TRADING_SESSION_EFFECTIVE_AT=CONDITIONAL_PASS
NEXT_VERIFIED_SESSION_MAPPING=PASS
SESSION_OPEN_TIME_MAPPING=CONDITIONAL_PASS
FINANCIAL_FILING_AVAILABLE_AT_RULE=CONDITIONAL_PASS
KRX_MARKET_CORE_GATE=CONDITIONAL_PASS
MARKET_DATA_GATE=NO_GO
PHASE_2_IMPLEMENTATION=NOT_STARTED
RECOMMENDED_NEXT_GATE=KRX_HISTORICAL_EXCEPTIONAL_SESSION_CALENDAR_COMPLETENESS_EVIDENCE
~~~
