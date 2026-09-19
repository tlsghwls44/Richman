# KRX Authenticated Sample Audit Result

## Decision

This document reviews a user-executed, authenticated, read-only KRX Open API sample audit. It is an evidence review, not a Phase 2 implementation and not a full-history certification.

```text
KRX_SAMPLE_AUDIT=PASS
KRX_MARKET_CORE_GATE=CONDITIONAL_PASS
COVERAGE_GATE=CONDITIONAL_PASS
MARKET_DATA_GATE=NO_GO
PHASE_2_IMPLEMENTATION=NOT_STARTED
```

- Review date: 2026-09-14.
- Repository baseline reviewed: `2cdee2c7e699438fd043adb076a447c2b598ecc3`.
- The user reported `TOTAL_REAL_API_CALLS=31`, `CREDENTIAL_LOGGED=false`, and `RAW_ROWS_COMMITTED=false`.
- No credential, raw KRX response, market row, API client, loader, schema, migration, or production resource is included in this change.
- `PASS` for the sample means that the approved sample procedure produced internally consistent sanitized evidence. It does not mean complete historical coverage.

## Executed scope

Four approved services were queried on five dates: KOSPI/KOSDAQ daily trading information and KOSPI/KOSDAQ security master. The KRX service pages state that all four datasets are available from 2010-01-04; actual coverage was tested only on the five dates below.

| Sample date | Selection reason | KOSPI rows | KOSDAQ rows | Daily/Master parity |
|---|---|---:|---:|---|
| 2018-01-02 | First sampled 2018 session | 887 | 1,270 | Exact in both markets |
| 2020-03-19 | Volatility-period sample | 916 | 1,415 | Exact in both markets |
| 2022-01-03 | First sampled 2022 session | 942 | 1,536 | Exact in both markets |
| 2024-01-02 | First sampled 2024 session | 953 | 1,704 | Exact in both markets |
| 2026-09-11 | Recent completed sample date | 943 | 1,822 | Exact in both markets |

All 20 Stage A requests returned HTTP 200. This establishes authenticated access to the four services at the audit time; it does not establish a service-level availability guarantee or all-error behavior.

Official service descriptions:

- [KRX KOSPI daily trading information](https://openapi.krx.co.kr/contents/OPP/USES/service/OPPUSES002_S2.cmd?BO_ID=JvJFzlAENzZlPBDNGAWC)
- [KRX KOSDAQ daily trading information](https://openapi.krx.co.kr/contents/OPP/USES/service/OPPUSES002_S2.cmd?BO_ID=hZjGpkllgCBCWqeTsYFj)
- [KRX KOSPI security master](https://openapi.krx.co.kr/contents/OPP/USES/service/OPPUSES002_S2.cmd?BO_ID=PiwgMdTwmsenXhmqqxuj)
- [KRX KOSDAQ security master](https://openapi.krx.co.kr/contents/OPP/USES/service/OPPUSES002_S2.cmd?BO_ID=CifLHplnUFMgpHIMMPXs)

## Schema parity and identifier correction

Observed daily fields:

`BAS_DD`, `ISU_CD`, `ISU_NM`, `MKT_NM`, `SECT_TP_NM`, `TDD_CLSPRC`, `CMPPREVDD_PRC`, `FLUC_RT`, `TDD_OPNPRC`, `TDD_HGPRC`, `TDD_LWPRC`, `ACC_TRDVOL`, `ACC_TRDVAL`, `MKTCAP`, `LIST_SHRS`.

Observed master fields:

`ISU_CD`, `ISU_SRT_CD`, `ISU_NM`, `ISU_ABBRV`, `ISU_ENG_NM`, `LIST_DD`, `MKT_TP_NM`, `SECUGRP_NM`, `SECT_TP_NM`, `KIND_STKCERT_TP_NM`, `PARVAL`, `LIST_SHRS`.

The identifiers are not semantically identical across these responses. Master `ISU_CD` is the 12-character standard-code family, while daily `ISU_CD` is the six-character short code. The validated join is:

```text
Master.ISU_SRT_CD = Daily.ISU_CD
```

The original local result produced by comparing `Master.ISU_CD` directly to `Daily.ISU_CD` is rejected as invalid evidence and must not be retained in any Gate conclusion.

Within this sampled schema, all requested fields were present and the corrected join produced exact daily/master row parity. `KRX_SCHEMA_PARITY=PASS` is therefore limited to the four sampled API schemas and dates. Schema evolution still requires source revision and fetch-time metadata.

## Quality summaries

Across all Stage A samples:

| Check | Observed result |
|---|---:|
| Duplicate identifiers | 0 |
| Missing identifiers | 0 |
| Future listing dates | 0 |
| Response/request date mismatch | 0 |
| Invalid OHLC under the audit's trade-aware rule | 0 |
| Negative numeric values | 0 |
| Null or blank values | 0 |
| Zero-volume securities | Present |

These aggregates do not prove that every value is economically correct. They demonstrate structural consistency for the sampled snapshots.

## Historical membership evidence

The corrected short-code comparison between 2018-01-02 and 2026-09-11 produced:

| Set difference | Count | Matching 2018 daily rows |
|---|---:|---:|
| KOSPI 2018-only | 89 | 89 |
| KOSDAQ 2018-only | 198 | 198 |
| KOSPI 2026-only | 145 | Not applicable |
| KOSDAQ 2026-only | 750 | Not applicable |

All 287 securities that were present in the 2018 masters but absent from the 2026 masters were present in the 2018 daily datasets. The sampled 2026-only securities had `LIST_DD` after 2018-01-02, so no future-listing leakage was observed.

This is strong evidence that the API date parameter returns date-varying historical snapshots rather than merely relabeling the current list. It is not proof that every delisted, transferred, renamed, suspended, or re-listed security is complete on every session.

## Official event cross-checks

| Security | Sanitized sample evidence | Official primary-source cross-check | Conclusion |
|---|---|---|---|
| SBS미디어홀딩스, 101060 | Present in 2018 master and daily; absent from 2026 master | [KIND delisting notice](https://kind.krx.co.kr/external/2022/01/13/000449/20220113001380/68051.htm) identifies A101060, delisting on 2022-01-18 for dissolution following absorption into TY Holdings | Confirmed future-delisted security exists in the sampled historical data |
| 광림, 014200 | Present in 2018 master and daily; absent from 2026 master | [KRX/KIND market notice](https://kind.krx.co.kr/external/2025/11/13/000346/20251113000892/70780.htm) records the 2025-02-10 delisting decision, injunction delay, and resumed liquidation trading on 2025-11-17 through 2025-11-25. A [subsequent filed report](https://kind.krx.co.kr/external/2025/11/14/003176/20251114007348/11013.htm) states the delisting date as 2025-11-26 | Confirmed future-delisted security exists in the sampled historical data |

The [2025-01-15 corrected market notice viewer](https://kind.krx.co.kr/common/disclsviewer.do?acptno=20250115000450&docno=&method=search&viewerhost=) is an earlier correction in the 광림 review chain, not the terminal proof by itself. The terminal conclusion relies on the later KRX procedure-resumption notice and subsequent filing above. Two confirmed cases support a bounded delisted-coverage finding only.

## Zero-volume and suspension semantics

For some 2018-01-02 rows, the user observed `Open=High=Low=0`, `Close>0`, `Volume=0`, `TradingValue=0`, `MarketCap>0`, and `ListedShares>0`.

Such a row is not automatically corrupt. The minimum classification contract is:

```text
PRICE_RECORD_VALID=true
TRADE_ACTIVITY=NO_TRADE
STATUS_CLASSIFICATION=NO_TRADE_OR_SUSPENSION_CANDIDATE
TRADABILITY=UNKNOWN_UNTIL_EVENT_CROSSCHECK
```

- Do not require positive O/H/L when volume and trading value are zero.
- Do not synthesize O/H/L from close.
- Do not infer a formal suspension from zero volume alone.
- Preserve close, market cap, and listed shares as supplied, with their source date.
- Resolve suspension/tradability using an effective-dated KRX/KIND status event. Until then, fail closed for execution eligibility.

Therefore `KRX_SUSPENSION_SEMANTICS=CONDITIONAL`: the observed encoding is understood as a no-trade candidate, but the sample did not cross-check every such row to an official suspension event.

## Samsung Electronics corporate-action probe

The user-provided sample shows a discontinuity from KRW 2,650,000 before the event to prices near KRW 53,000 after the event, with zero-volume rows during the intervening suspension. Samsung Electronics' official disclosures confirm a 50:1 split, a trading suspension from 2018-04-30 through 2018-05-03, and listing of the new shares on 2018-05-04:

- [Decision on Stock Split (Update), 2018-03-16](https://www.samsung.com/global/ir/reports-disclosures/public-disclosure-view.71206/)
- [Update on Stock Split, 2018-04-20](https://www.samsung.com/global/ir/reports-disclosures/public-disclosure-view.71265/)
- [Samsung listing information](https://www.samsung.com/global/ir/stock-information/listing-Info/)

The sample is consistent with a historical nominal/raw-like price representation: pre-event observations remain in pre-split units, suspension dates retain the old close with zero O/H/L and volume, and the resumed session is in post-split units. This single event does not establish all corporate-action types, adjustment rules, historical rewrite behavior, rounding, dividends, rights issues, mergers, or terminal returns. No automatic price adjustment is authorized by this finding.

## Gate verdicts

| Gate | Verdict | Basis / boundary |
|---|---|---|
| KRX_API_ACCESS | PASS | Authenticated HTTP 200 evidence for all four approved services; 31 total calls |
| KRX_SCHEMA_PARITY | PASS | Required fields and corrected identifier relationship observed across the sampled APIs/dates |
| KRX_HISTORICAL_QUERY | PASS | Five dates returned distinct, internally consistent market snapshots; no date mismatch |
| KRX_HISTORICAL_UNIVERSE | CONDITIONAL | Strong five-date evidence; no full-session or all-event reconciliation |
| KRX_DELISTED_COVERAGE | CONDITIONAL | 287 historical-only securities had daily rows; two cases officially confirmed as later delisted |
| KRX_PRICE_SEMANTICS | CONDITIONAL | Nominal/raw-like behavior supported by one split and zero-trade rows; general semantics not certified |
| KRX_SUSPENSION_SEMANTICS | CONDITIONAL | Encoding observed; formal event linkage not complete |
| KRX_CORPORATE_ACTION_SEMANTICS | CONDITIONAL | Samsung 50:1 probe passed; action-type coverage remains incomplete |
| SURVIVORSHIP_CONTROL | CONDITIONAL | Historical-only securities are retained, but terminal values and full-period completeness remain open |
| KRX_SAMPLE_AUDIT | PASS | Approved bounded audit executed within 31 calls with sanitized, coherent evidence |
| KRX_MARKET_CORE_GATE | CONDITIONAL_PASS | Daily/master source is viable for a bounded foundation, subject to remaining completeness controls |
| COVERAGE_GATE | CONDITIONAL_PASS | Coverage is now tested, but only by samples—not certified across all sessions or events |
| MARKET_DATA_GATE | NO_GO | PIT financials/restatements, historical sector, calendar completeness, corporate actions, and full survivorship remain unresolved |

## Blocking gaps

1. Full-session KOSPI/KOSDAQ membership reconciliation from the approved start date, including code changes, transfers, re-listings, preferred shares, SPAC/REIT classification, and unexplained differences.
2. Complete delisted-price and terminal-value policy validation, including liquidation trading, cash consideration, merger exchange, and unknown recovery.
3. Corporate-action coverage beyond one split: reverse splits, capital reductions, rights/bonus issues, dividends, mergers, spin-offs, and identifier changes.
4. Effective-dated suspension and market-status event coverage, plus a complete official trading calendar and exceptional sessions.
5. Point-in-time OpenDART financial filings, original/corrected filing chains, historical sector classifications, and macro vintages.
6. Dataset-level replay/checksum and KRX license-continuity controls must be tested during an explicitly approved implementation phase.

## Recommended next gate

`RECOMMENDED_NEXT_GATE=FINANCIAL_PIT_AND_RESTATEMENT_EVIDENCE_GATE`

The KRX market-core candidate is sufficiently evidenced for a future bounded implementation proposal, but the overall Market Data Gate remains NO_GO. Before Phase 2 approval, prioritize OpenDART point-in-time filing/revision evidence and separately define a full-period KRX completeness plan. No implementation starts from this document.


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
