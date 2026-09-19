# OpenDART Cross-Year Taxonomy Drift Sample Audit Result

Status: EVIDENCE_REVIEWED / DOCS_ONLY / NO_PRODUCTION_IMPLEMENTATION
Date: 2026-09-19
Baseline: main@eefa0ba7ad4fae164a4bca3375fb06a93b30490c

## Scope and evidence boundary

This document records sanitized evidence from a user-executed authenticated, read-only OpenDART audit. The reviewer did not call OpenDART again and did not receive or store an API key, raw disclosure-list JSON, XML, XBRL, or ZIP payloads.

The verdict is bounded to Samsung Electronics, FY2023–FY2025 annual CFS filings, KRW-compatible selected facts, seven core concepts, and the exact base contexts described below. It does not certify all issuers, years, concepts, taxonomy transitions, extensions, OFS, currencies, or contexts.

## Public hypothesis and authenticated revision

The preceding public candidate discovery treated FY2023→FY2024 as a stable-control candidate and FY2024→FY2025 as a possible drift candidate. Receipt-specific XBRL evidence supersedes that hypothesis:

- FY2023→FY2024: DART taxonomy namespace changed and OperatingIncomeLoss changed expanded QName.
- FY2024→FY2025: no expanded-QName change was observed among the seven tested concepts.
- This correction is recorded explicitly; the earlier hypothesis is not rewritten as if it had been correct.

## Fixture identity

| Field | Value |
|---|---|
| Entity | 삼성전자 |
| corp_code | 00126380 |
| stock_code | 005930 |
| Statement scope | CFS |
| Tested unit | KRW-compatible facts |
| FY2023 receipt | 20240312000736 / 2024-03-12 / 사업보고서 (2023.12) |
| FY2024 receipt | 20250311001085 / 2025-03-11 / 사업보고서 (2024.12) |
| FY2025 receipt | 20260310002820 / 2026-03-10 / 사업보고서 (2025.12) |
| Version count | FY2023=1, FY2024=1, FY2025=1 |
| Authenticated list SHA-256 | 2AE6426BEFEC6FAE7C5E2CC8EBEE0E27F9BCD69011FCAC7A10F1BECCE9961E40 |

Each expected annual receipt matched exactly once.

## Receipt-specific XBRL provenance

| FY | Instance | ZIP SHA-256 | Instance SHA-256 |
|---|---|---|---|
| FY2023 | entity00126380_2023-12-31.xbrl | 27C7E4112BB8F13654FD37C83206FE572461047EF332C170426F9CE17EAAC36C | 5BD32BE07FA243E8602D0DC275B854A69061A2AB445CCF3ABA2597D2FD2490C2 |
| FY2024 | entity00126380_2024-12-31.xbrl | 695395DEA16BF90A5EB660F3265278F8ECD7E41416B0DAF8691D3399898AEE99 | 7906639A78C6CD5EB38283F6FF479634CFF9A2E476BAA9569DFA11959B7F75A6 |
| FY2025 | entity00126380_2025-12-31.xbrl | 946ED3C81628C5CB69E460217A1E3F656D857B64C9DDE15FDAC981C2D68323D1 | 28C27272EACC7BC9364ECE8951DA38039E915ADFF27E81924C1444B354223C07 |

All three downloads and ZIP validations passed, and each ZIP contained one instance XBRL. Hashes are provenance evidence only; semantic conclusions rely on facts and contexts.

## Schema and namespace evidence

| FY | schemaRef | DART namespace | IFRS namespace |
|---|---|---|---|
| FY2023 | entity00126380_2023-12-31.xsd | http://dart.fss.or.kr/taxonomy/2022-12-01/ifrs/dart | http://xbrl.ifrs.org/taxonomy/2021-03-24/ifrs-full |
| FY2024 | entity00126380_2024-12-31.xsd | http://dart.fss.or.kr/taxonomy/2024-06-30/ifrs/dart | same as FY2023 |
| FY2025 | entity00126380_2025-12-31.xsd | same as FY2024 | same as FY2023 |

FY2023→FY2024 has an observed DART taxonomy namespace-version change. FY2024→FY2025 uses the same tested DART namespace. A changed schemaRef or year alone is not evidence of semantic concept drift.

Expanded QName identity is the pair (namespace URI, local name); the lexical prefix is not concept identity.

## Core fact coverage

The current-year base CFS selector found exactly one fact for every FY/concept pair:

- Revenue
- OperatingIncomeLoss
- ProfitLoss
- Assets
- Liabilities
- Equity
- CashFlowsFromUsedInOperatingActivities

~~~text
CORE_FACT_COVERAGE=PASS
CORE_FACT_TESTS=21/21
DRIFTED_CORE_CONCEPTS=1/7
DRIFTED_CONCEPT=OperatingIncomeLoss
STABLE_CORE_CONCEPTS=6/7
~~~

OperatingIncomeLoss changed expanded QName because the DART namespace changed while its local name remained the same:

~~~text
FY2023={http://dart.fss.or.kr/taxonomy/2022-12-01/ifrs/dart}OperatingIncomeLoss
FY2024={http://dart.fss.or.kr/taxonomy/2024-06-30/ifrs/dart}OperatingIncomeLoss
FY2025={http://dart.fss.or.kr/taxonomy/2024-06-30/ifrs/dart}OperatingIncomeLoss
~~~

This is expanded-QName drift, not prefix drift.

## Comparative-filing bridge

The FY2024 filing contained FY2023 comparative facts, and the FY2025 filing contained FY2024 comparative facts. All seven target concepts were found exactly once in each bridge.

| Bridge | Fact coverage | Exact value parity | Expanded-QName changes |
|---|---:|---:|---:|
| FY2023 original → FY2023 comparative in FY2024 filing | 7/7 | 7/7 | 1/7 |
| FY2024 original → FY2024 comparative in FY2025 filing | 7/7 | 7/7 | 0/7 |

For OperatingIncomeLoss, the FY2023 comparative fact inside the FY2024 taxonomy used the FY2024 DART namespace and preserved exact value parity with the FY2023 original.

~~~text
OPERATING_INCOME_CROSS_TAXONOMY_BRIDGE=PASS
~~~

This is bounded empirical mapping evidence. It does not authorize automatic equivalence based only on the same local name or same value.

## Context, unit, and precision

The analysis was limited to the 21 selected base financial-statement facts, not every note or disclosure context with matching dates.

~~~text
CORE_BASE_CONTEXT_SIGNATURE_STABILITY=PASS
CONTEXT_SIGNATURE_TESTS=7/7
UNIT_STABILITY=PASS
UNIT_STABILITY_TESTS=7/7
DECIMALS_STABILITY=PASS
DECIMALS_STABILITY_TESTS=7/7
~~~

The selected facts used compatible CFS base contexts with ConsolidatedAndSeparateFinancialStatementsAxis=ConsolidatedMember. These results do not assert that all note contexts are stable across years.

## Canonical mapping contract

Source expanded QName and Richman canonical concept are separate identities:

~~~text
SOURCE_EXPANDED_QNAME != PERMANENT_CANONICAL_CONCEPT_ID
~~~

Each mapped fact must preserve at least:

- entity, fiscal year, report type, receipt and financial-content version;
- statement scope;
- source namespace URI, local name, expanded QName, and taxonomy/schema version;
- statement role when available;
- context period and context dimensions/members;
- unit and decimals/scale;
- canonical concept ID;
- mapping method, mapping evidence, and mapping version.

The mapping path is taxonomy-version-aware:

~~~text
source_expanded_qname
    -> evidence-backed taxonomy-version mapping
    -> canonical_concept_id
~~~

A comparative-filing bridge is accepted as mapping evidence for the tested OperatingIncomeLoss transition. It is not a universal mapping rule.

## Fail-closed comparability contract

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

Same local name, same value, or same QName alone is insufficient. Unresolved drift must be quarantined:

~~~text
CROSS_YEAR_COMPARABILITY=false
QUARANTINE_REASON=TAXONOMY_DRIFT_UNRESOLVED
~~~

Source lineage remains immutable after canonicalization.

## Gate verdict

~~~text
CROSS_YEAR_TAXONOMY_CANDIDATE=PASS
AUTHENTICATED_ANNUAL_RECEIPT_CHAIN=PASS
RECEIPT_SPECIFIC_XBRL=PASS
CORE_FACT_COVERAGE=PASS
CORE_FACT_TESTS=21/21
COMPARATIVE_FACT_TESTS=14/14
TAXONOMY_VERSION_DRIFT_DETECTED=PASS
CORE_CONCEPT_EXPANDED_QNAME_DRIFT_DETECTED=PASS
DRIFTED_CORE_CONCEPTS=1/7
DRIFTED_CONCEPT=OperatingIncomeLoss
STABLE_CORE_CONCEPTS=6/7
FY23_TO_FY24_VALUE_PARITY=7/7
FY24_TO_FY25_VALUE_PARITY=7/7
FY23_TO_FY24_QNAME_CHANGED=1/7
FY24_TO_FY25_QNAME_CHANGED=0/7
OPERATING_INCOME_CROSS_TAXONOMY_BRIDGE=PASS
CORE_BASE_CONTEXT_SIGNATURE_STABILITY=PASS
UNIT_STABILITY=PASS
DECIMALS_STABILITY=PASS
CANONICAL_MAPPING_REQUIRED=PASS
CROSS_YEAR_TAXONOMY_DRIFT=CONDITIONAL_PASS
RAW_TEMP_PURGE=PASS
~~~

CROSS_YEAR_TAXONOMY_DRIFT=CONDITIONAL_PASS is bounded to one entity, three fiscal years, two adjacent-year bridges, CFS, KRW-compatible selected facts, seven concepts, and tested annual base contexts. It is not a full-history or production mapping approval.

The global state remains:

~~~text
VINTAGE_SAFE_RESTATEMENT_COMPATIBILITY=CONDITIONAL_PASS
RESTATEMENT_CONTROL=CONDITIONAL_PASS
PERIOD_ALIGNMENT=CONDITIONAL_PASS
FINANCIAL_PIT_GATE=CONDITIONAL_PASS
MARKET_DATA_GATE=NO_GO
WITHDRAWAL_CHAIN=NOT_PROVEN
WITHDRAWAL_EVIDENCE_DEBT=OPEN
PHASE_2_IMPLEMENTATION=NOT_STARTED
~~~

## Security and execution evidence

~~~text
API_HARD_CAP=6
AUTHENTICATED_CALLS_USED=4
UNUSED_RESERVE=2
OPENDART_KEY_PRESENT=false
RAW_TEMP_PURGE=PASS
CREDENTIAL_URI_VARIABLE_PURGE=PASS
RAW_PAYLOAD_COMMITTED=false
~~~

## Remaining evidence debt and next Gate

- Verified KRX-session effective_at is still unresolved and directly controls look-ahead safety for every filing.
- Q3/Q4 and cash-flow vintage arithmetic/direct comparators remain incomplete.
- Fiscal-year changes, shortened/extended periods, broader entities, OFS, non-KRW, extensions, histories, and taxonomy transitions remain untested.
- Periodic withdrawal evidence debt remains open.
- Other Market Data Gates remain unresolved.

~~~text
BLOCKING_GAPS=VERIFIED_KRX_SESSION_EFFECTIVE_AT;Q3_Q4_AND_CASH_FLOW_VINTAGE_ARITHMETIC;FISCAL_YEAR_CHANGE_AND_BROADER_TAXONOMY_COVERAGE;WITHDRAWAL_EVIDENCE_DEBT;OTHER_MARKET_DATA_GATES
RECOMMENDED_NEXT_GATE=KRX_TRADING_SESSION_EFFECTIVE_AT_EVIDENCE
~~~
