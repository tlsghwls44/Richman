# KRX Trading-Session Available-at Sample Audit Result

Status: EVIDENCE_REVIEWED / DOCS_ONLY / NO_PRODUCTION_IMPLEMENTATION
Date: 2026-09-19
Baseline: main@a9f16e9428a3f90b6e905277c7fb730a39532171
Gate traceability ID: KRX_TRADING_SESSION_EFFECTIVE_AT_EVIDENCE

## Scope and semantic boundary

This document records sanitized evidence from a user-executed authenticated, read-only KRX KOSPI Daily audit and independent official KRX/KIND public evidence review. The reviewer did not call KRX or OpenDART and did not receive an API key or raw market rows.

The traceability Gate ID retains `EFFECTIVE_AT`, but the financial PIT field under validation is `available_at`. Generic `effective_at` remains the time an event, classification, or rate legally or economically takes effect.

Required filing availability metadata:

- `source_filing_date`
- `source_published_at`
- `published_at_precision`
- `next_verified_session_date`
- `session_open_at`
- `available_at`
- `availability_rule_version`

Date-only evidence uses `published_at_precision=date`. It does not synthesize a 00:00 or 23:59:59 publication timestamp.

## Official KRX public contract

| Control | Official evidence | Finding |
|---|---|---|
| Normal stock regular session | [Global KRX Trading Hours](https://global.krx.co.kr/contents/GLB/06/0602/0602020204/GLB0602020204T1.jsp) | Trading 09:00~15:30 |
| Exchange holidays | [Global KRX Trading Hours](https://global.krx.co.kr/contents/GLB/06/0602/0602020204/GLB0602020204T1.jsp) | Saturday, public holidays, Labor Day, year-end closing day, and KRX-designated closure |
| 2024-11-14 CSAT | [Official KIND KOSPI notice](https://kind.krx.co.kr/external/2024/10/31/000086/20241031000185/99303.htm) | Regular market 10:00~16:30 |
| 2025-01-02 year-opening | [Official KIND KOSPI notice](https://kind.krx.co.kr/external/2024/12/17/000106/20241217000237/99303.htm) | Regular market 10:00~15:30 |
| 2025-01-02 year-opening | [Official KIND KOSDAQ notice](https://kind.krx.co.kr/external/2024/12/17/000102/20241216000236/70780.htm) | Regular market 10:00~15:30 |

The direct official archive URLs resolve the earlier `EXCEPTION_NOTICE_PRIMARY_ARCHIVE_URLS_NOT_FULLY_CAPTURED` limitation for these two bounded controls. They do not establish a complete historical exception archive.

~~~text
PUBLIC_CONTRACT_REVIEW=PASS
NORMAL_SESSION_PUBLIC_EVIDENCE=PASS
HOLIDAY_RULE_PUBLIC_EVIDENCE=PASS
EXCEPTIONAL_SESSION_CONTROLS=PASS_BOUNDED_TO_TESTED_OFFICIAL_CONTROLS
~~~

## Authenticated local session-date evidence

The user executed five bounded KOSPI Daily queries under a hard cap of six. The sixth reserve call was not used.

| Fixture | source_filing_date | Expected next session | Reason | HTTP | Row count | RETURNED_BAS_DD | Date match | Result |
|---|---|---|---|---|---:|---|---|---|
| A | 2024-05-16 | 2024-05-17 | NORMAL_NEXT_WEEKDAY | PASS | 953 | 20240517 | true | PASS |
| B | 2024-08-14 | 2024-08-16 | PUBLIC_HOLIDAY_SKIP | PASS | 957 | 20240816 | true | PASS |
| C | 2025-02-14 | 2025-02-17 | WEEKEND_SKIP | PASS | 962 | 20250217 | true | PASS |
| D | 2025-08-14 | 2025-08-18 | PUBLIC_HOLIDAY_PLUS_WEEKEND_SKIP | PASS | 962 | 20250818 | true | PASS |
| E | 2025-03-11 | 2025-03-12 | NORMAL_NEXT_WEEKDAY | PASS | 961 | 20250312 | true | PASS |

~~~text
AUTHENTICATED_KRX_SESSION_SAMPLE=PASS
SESSION_TESTS=5/5
SESSION_PASS=5
SESSION_FAIL=0
NEXT_VERIFIED_SESSION_MAPPING=PASS
API_CALLS_USED=5
API_CALL_HARD_CAP=6
API_CALLS_REMAINING=1
~~~

The Daily endpoint proves data presence for these five KOSPI session dates. It has no authoritative regular-session opening clock field and therefore does not independently prove `session_open_at`.

## Combined date and open-time contract

Session-date evidence and official open-time evidence have separate roles:

1. Authenticated Daily evidence verifies the bounded session date.
2. Official KRX rule or date-specific KIND notice verifies the applicable regular-session opening time.
3. A date-specific official exception overrides the default 09:00 KST opening time.

Production must support a default rule plus effective-dated overrides. It must not equate weekday with trading session or trading session with a universal 09:00 open.

~~~text
if published_at_precision == date:
    same_filing_date_eligible = false

    next_session = first independently verified KRX equity session
                   strictly after source_filing_date

    if next_session is unresolved:
        eligibility = false
        reason = UNVERIFIED_TRADING_SESSION

    if next_session.actual_regular_open is unresolved:
        eligibility = false
        reason = UNVERIFIED_SESSION_OPEN_TIME

    otherwise:
        available_at = next_session.actual_regular_open
~~~

Session rules are evaluated in `Asia/Seoul`. Store local source date/time and a normalized UTC equivalent without discarding the source timezone and rule version.

~~~text
DATE_ONLY_FILING_SAME_DAY_REJECTION=PASS
SESSION_OPEN_TIME_MAPPING=CONDITIONAL_PASS
FINANCIAL_FILING_AVAILABLE_AT_RULE=CONDITIONAL_PASS
TIME_FIELD_SEMANTICS=ALIGNED_AFTER_DOC_UPDATE
KRX_TRADING_SESSION_EFFECTIVE_AT=CONDITIONAL_PASS
~~~

## Evidence boundary

The bounded verdict covers:

- five date-only filing fixtures;
- authenticated KOSPI Daily evidence for five expected next-session dates;
- official KRX stock regular-session and holiday rules;
- holiday/weekend transitions in the tested fixtures;
- two official exceptional-session controls;
- daily-strategy financial availability.

It does not certify:

- every historical exceptional session or full calendar completeness;
- exact intraday OpenDART publication timestamps;
- pre-market or after-hours strategies;
- broker order acceptance or exchange outages;
- individual-security suspension or tradability;
- derivatives, commodities, or every authenticated KOSDAQ session.

Accordingly, session-open mapping and the financial available-at rule remain conditional rather than global PASS.

## Security and execution evidence

~~~text
KRX_KEY_PRESENT=false
CREDENTIAL_HEADER_VARIABLE_PURGE=PASS
REQUEST_URI_VARIABLE_PURGE=PASS
RAW_KRX_ROWS_COMMITTED=false
GIT_WORKTREE_CLEAN=PASS
API_CALLS_USED=5
API_CALL_HARD_CAP=6
API_CALLS_REMAINING=1
~~~

No credential, header, request URI, or raw response rows are recorded in this repository.

## Gate verdict and global safety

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
~~~

No global Gate is promoted by this bounded evidence.

## Blocking gaps and next Gate

- Full historical exceptional-session and KRX equity-calendar completeness remains unverified.
- Intraday publication timestamps and same-day use remain unsupported.
- Q3/Q4 and cash-flow vintage arithmetic/direct comparators remain incomplete.
- Fiscal-year changes, broader entity/scope/currency/taxonomy coverage, withdrawal evidence debt, and other Market Data Gates remain open.

~~~text
BLOCKING_GAPS=FULL_HISTORICAL_KRX_EXCEPTIONAL_SESSION_AND_CALENDAR_COMPLETENESS;INTRADAY_PUBLICATION_TIMESTAMP_UNSUPPORTED;Q3_Q4_AND_CASH_FLOW_VINTAGE_ARITHMETIC;FISCAL_YEAR_CHANGE_AND_BROADER_FINANCIAL_COVERAGE;WITHDRAWAL_EVIDENCE_DEBT;OTHER_MARKET_DATA_GATES
RECOMMENDED_NEXT_GATE=KRX_HISTORICAL_EXCEPTIONAL_SESSION_CALENDAR_COMPLETENESS_EVIDENCE
~~~
