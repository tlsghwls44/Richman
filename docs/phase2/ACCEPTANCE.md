# Phase 2 Bounded Market Data Acceptance

Status: P2_09A_ACCEPTED / P2_09B_ACCEPTED / P2_09_ACCEPTED / P2_10_ACCEPTED / PHASE_2_IMPLEMENTATION_COMPLETE / FOUNDATION_READY<br>
Planning baseline: `main@9ecb8a006e7416679e774c79342d6b2672b28abd`<br>
Source of Truth: `main`<br>
Prior accepted P2-09A baseline: `main@8c8261c4a1318f89f3ecbe9efbf65a352017f1cf`<br>
P2-09B/P2-10 implementation base: `main@fe131421959667704208abd2730abffceb238eb0`

This document defines acceptance for the bounded Phase 2 Market Data implementation. P2-00 through P2-10 are accepted, including P2-09A contracts, P2-09B publication/replay runtime and P2-10 exact-pin fixture acceptance. `PHASE_2_IMPLEMENTATION_COMPLETE=YES` records completion of bounded Phase 2 packages; it does not promote provider ingestion, PIT/research dataset readiness, Market Data, PAPER or LIVE gates. `P2_FOUNDATION_READY=PASS` remains scoped to P2-01 through P2-04. Detailed evidence and limitations are recorded in the closeouts below.

## Entry and global safety

```text
PHASE_2_ENTRY=CONDITIONAL_READY
PHASE_2_BLOCKERS=NONE_FOR_BOUNDED_IMPLEMENTATION;BROAD_MARKET_BACKTEST_AND_PRODUCTION_DATA_APPROVAL_REMAIN_BLOCKED
MARKET_DATA_GATE=NO_GO
KRX_MARKET_CORE_GATE=CONDITIONAL_PASS
FINANCIAL_PIT_GATE=CONDITIONAL_PASS
CROSS_YEAR_TAXONOMY_DRIFT=CONDITIONAL_PASS
VINTAGE_SAFE_RESTATEMENT_COMPATIBILITY=CONDITIONAL_PASS
RESTATEMENT_CONTROL=CONDITIONAL_PASS
PERIOD_ALIGNMENT=CONDITIONAL_PASS
WITHDRAWAL_CHAIN=NOT_PROVEN
WITHDRAWAL_EVIDENCE_DEBT=OPEN
PHASE_2_IMPLEMENTATION=COMPLETE_BOUNDED
PHASE_2_IMPLEMENTATION_COMPLETE=YES
P2_00_PLAN=PASS
P2_01_IMPLEMENTATION=PASS
P2_02_METADATA_PERSISTENCE=PASS
P2_03_RAW_ARTIFACT_CAPTURE=PASS
P2_04_VALIDATION_QUARANTINE=PASS
P2_05_KRX_BOUNDED_ADAPTER=PASS
P2_07_OPENDART_PROVENANCE=PASS
P2_08_FINANCIAL_PIT=PASS
P2_FOUNDATION_READY=PASS
FOUNDATION_READY_SCOPE=BOUNDED_MARKET_DATA_FOUNDATION_ONLY
P2_BOUNDED_INGEST_READY=NO
P2_PIT_DATASET_READY=NO
P2_RESEARCH_DATASET_READY=NO
PAPER_READY=NO
LIVE_READY=NO
P2_06_KRX_NORMALIZATION_SESSION=PASS
P2_08_STATUS=PASS
P2_09A_DATASET_PUBLICATION_REPLAY_CONTRACTS=PASS
P2_09A_STATUS=PASS
P2_09A_ACCEPTANCE=PASS_WITH_FOLLOWUP
P2_09B_IMPLEMENTATION=PASS
P2_09B_ACCEPTANCE=PASS
P2_09B_STATUS=PASS
P2_09_STATUS=PASS
P2_09_OVERALL_COMPLETE=YES
P2_10_IMPLEMENTATION=PASS
P2_10_ACCEPTANCE=PASS
P2_10_STATUS=PASS
NEXT_WORK=PHASE_3_UNIVERSE_READ_ONLY_IMPLEMENTATION_AUDIT
NEXT_ENVIRONMENT=WORK
FINANCIAL_PERIOD_INTERPRETATION_IMPLEMENTED=true
FINANCIAL_SEMANTIC_PROCESSING_IMPLEMENTED=true
FINANCIAL_AVAILABLE_AT_IMPLEMENTED=true
```

Conditional entry permits safety/data-foundation implementation only. It does not approve market-complete datasets, empirical strategy performance, PAPER, LIVE or production use.

## Acceptance levels

### P2_FOUNDATION_READY

Required:

- typed manifest, source-policy, lineage, artifact, validation and quarantine contracts;
- canonical serialization and content hashing;
- minimal Alembic-owned metadata persistence after contract approval;
- rights state and expiry fail closed for ingest/read;
- immutable artifact identity and published dataset versions;
- versioned validation findings and preserved quarantine evidence;
- synthetic tests, disposable PostgreSQL integration and Foundation CI green.

Current status: `PASS`. P2-01 through P2-04 establish bounded Market Data Foundation readiness. P2-05 acceptance does not change that scope or promote `MARKET_DATA_GATE`, source/data readiness, PAPER or LIVE.

### P2_BOUNDED_INGEST_READY

Required:

- separately approved KRX/OpenDART bounded adapters;
- exact source service/resource and sanitized request identity;
- reproducible fixture capture without credential or raw payload in Git;
- count/schema/identity/rights validation and structured rejection;
- no broad collection or coverage claim.

Current status: `NO`. P2-05 KRX and P2-07 OpenDART adapter acceptance covers synthetic fixtures and fake/injected transports only. Real KRX and OpenDART provider transport and licensed/durable storage remain unapproved, so bounded real-provider ingestion is not ready.

### P2_PIT_DATASET_READY

Required:

- normalized bounded market and financial observations;
- verified session/open manifest where financial `available_at` is required;
- receipt and financial-content version lineage;
- CFS/KRW/verified fiscal context and mapping restrictions;
- direct/derived eligibility separation and restatement-compatible arithmetic;
- immutable published manifest with exclusion/quarantine/gap counts.

Current status: `NO`. Foundation CI validates bounded replay/publication paths with synthetic fixtures, but no separately accepted PIT dataset containing the full required market/financial and receipt/content lineage is designated ready. The withdrawal-chain evidence debt remains open; the runtime does not broaden provider or historical coverage.

### P2_RESEARCH_DATASET_READY

Required:

- exact manifest pinning by ResearchRun;
- deterministic replay from permitted artifacts and versions;
- synthetic/evidence fixture acceptance;
- explicit `BOUNDED_RESEARCH` or `NOT_BACKTEST_GRADE` label;
- no unsupported action, terminal value, withdrawal, taxonomy, calendar or rights state hidden as normal data.

Current status: `NO`. P2-10 accepts a bounded exact-pin fixture, but it does not establish a ResearchRun-bound research dataset or `BACKTEST_GRADE` data asset; those remain separate readiness evidence.

## Cross-level invariants

Every implementation PR must preserve:

1. PAPER/LIVE disabled and no order/broker endpoints.
2. Alembic as the only application migration path.
3. No credential, authorization header, signed secret URL or raw licensed payload in Git, manifest or logs.
4. No mutable `LATEST` input for historical ResearchRun replay.
5. No current-universe historical backfill.
6. No fake publication timestamp; `available_at` and generic `effective_at` remain distinct.
7. No silent fallback across CFS/OFS, currency, unit, taxonomy, fiscal context or restatement state.
8. No adjusted-price, terminal-return or market-completeness claim without the corresponding evidence Gate.
9. Rights and retention conditions propagate to every dependent artifact and dataset.
10. Existing Foundation CI remains green.

## Calendar deferral acceptance

```text
KRX_HISTORICAL_EXCEPTIONAL_SESSION_CALENDAR_CLASS=B
CALENDAR_DEFER_ALLOWED=YES
```

Deferral is accepted only while unsupported dates fail closed, excluded dates and reason codes are reported, and incomplete datasets cannot be labeled market-complete. Reopen before supported-range expansion, contiguous full-history backtests, additional market/session support, calendar productionization, PAPER or LIVE.

## Work-package acceptance record

| Work package | Status | Required approval evidence |
|---|---|---|
| P2-00 bounded plan | `PASS` | docs-only planning PR accepted |
| P2-01 manifest/lineage contracts | `PASS` | PR #21 merged; Foundation CI Run 52; 108 tests; migration-free; network-free |
| P2-02 metadata persistence | `PASS` | PR #23 merged; Run 57; 111 tests; Alembic 0003 accepted on richman-dev; seven private metadata tables with RLS/grant checks |
| P2-03 raw artifact capture | `PASS` | PR #25; Foundation CI Run 66; 141 tests; temporary synthetic content-addressed capture; rights and secret exclusion |
| P2-04 validation/quarantine | `PASS` | PR #27 merged; Foundation CI Run 72; 191 tests; versioned findings, preserved lineage and logical quarantine |
| P2-05 KRX bounded adapter | `PASS` | PR #29 merged; Foundation CI Run 77; 228 tests; documented success contract; approved bounded resources; synthetic fixtures/fake transport only |
| P2-06 KRX normalization/session manifest | `PASS` | PR #31 merged; Foundation CI Run 81; 292 tests; PostgreSQL integration; bounded synthetic/evidence contract |
| P2-07 OpenDART provenance | `PASS` | PR #33 merged; Run 85 / 352 tests; PostgreSQL integration; bounded synthetic provenance contract; see closeout below |
| P2-08 financial PIT | `PASS` | PR #35 merged; Foundation CI Run 90 / 460 tests; PostgreSQL integration; no new Alembic upgrade operations; synthetic/evidence-fixture boundary; see closeout below |
| P2-09 publication/replay | `PASS` | P2-09A contracts accepted; P2-09B runtime accepted in PR #39 / Foundation CI Run 100 |
| P2-10 research fixture acceptance | `PASS` | exact-pinned `BOUNDED_RESEARCH` fixture acceptance; restrictions and known gaps preserved |

## P2-01 acceptance closeout

```text
P2_01_IMPLEMENTATION=PASS
P2_01_DATASET_MANIFEST_CONTRACT=PASS
P2_01_LINEAGE_CONTRACT=PASS
P2_01_RIGHTS_CONTRACT=PASS
P2_01_VALIDATION_QUARANTINE_STRUCTURAL_CONTRACT=PASS
P2_01_PIT_FOUNDATION_CONTRACT=PASS
```

PR #21 was merged at `7191a51fd2d69af8f617bccebcb33eb106a4a9c5`. Foundation CI Run 52 passed with 108 tests. The accepted P2-01 slice is migration-free and network-free and contains no source ingestion or external payload.

At the time of the PR #21 closeout, P2-01 did not establish `P2_FOUNDATION_READY` and P2-04 had not yet started. P2-02, P2-03 and P2-04 are accepted in the closeouts below; no later work package starts automatically.


## P2-02 metadata persistence acceptance closeout

```text
P2_02_METADATA_PERSISTENCE=PASS
PR #23=MERGED
MERGE_SHA=bab7c3e72a4106b82061b2bfdea8949141527f25
FOUNDATION_CI=PASS (Run 57)
PYTEST=PASS_111_TESTS
ALEMBIC_BEFORE=0002_alembic_version_rls
ALEMBIC_AFTER=0003_market_data_metadata
ALEMBIC_CHECK=PASS
SUPABASE_NONPROD=PASS
MARKET_DATA_SCHEMA=7_TABLES
RLS_TABLES=7/7
FORCED_RLS_TABLES=0/7
RLS_POLICIES=0
APPLICATION_ROWS=0
FOUNDATION_READY_AT_HISTORICAL_CLOSEOUT=NOT_YET
```

The accepted migration created the private `market_data` schema and the seven metadata tables. Lineage uses restrictive foreign keys with no cascade deletion; `public.alembic_version` remains RLS-hardened and unchanged. No source, market or financial rows were inserted. P2-03 is accepted separately below. The later P2-04 implementation and acceptance closeout are recorded below; this historical closeout did not start P2-04.


## P2-03 raw artifact capture acceptance closeout

```text
P2_03_RAW_ARTIFACT_CAPTURE=PASS
PR #25=MERGED
MERGE_SHA=95bcfc1c90b759e26ae0d0497f392bb6763831b6
FOUNDATION_CI=PASS (Run 66)
PYTEST=PASS_141_TESTS
ALEMBIC_CHECK=PASS
WHEEL_PACKAGE=PASS
MIGRATION=NONE
DEPENDENCY_CHANGE=NONE
CLOSEOUT_DATABASE_WRITE=false
SUPABASE_MUTATED=false
SHARED_SUPABASE_MUTATION=false
REAL_SOURCE_PAYLOAD_USED=false
P2_03_TEMPORARY_SYNTHETIC_CAPTURE=PASS
DURABLE_RAW_STORAGE=NOT_APPROVED
LICENSED_PROVIDER_RAW_STORAGE=NOT_APPROVED
ENCRYPTION_AT_REST_IMPLEMENTATION=DEFERRED
P2_04_AT_HISTORICAL_CLOSEOUT=NOT_STARTED
FOUNDATION_READY_AT_HISTORICAL_CLOSEOUT=NOT_YET
```

PR #25 accepted the bounded P2-03 implementation only. The accepted implementation includes:

- `TemporaryLocalArtifactStore`;
- content-addressed object identity and physical same-byte deduplication;
- distinct capture events for repeated acquisition of the same bytes;
- deterministic request-set hashing;
- request membership validation and request-set source-lineage validation;
- a private trusted current UTC operation clock for rights evaluation;
- fail-closed rights checks before filesystem or database capture side effects;
- atomic no-clobber object installation;
- full SHA-256 and byte-length read verification;
- object-first / database-second failure handling;
- untrusted orphan objects allowed, but dangling committed capture metadata prohibited;
- idempotent exact capture retry and fail-closed conflicting capture IDs;
- prohibited secret-bearing request escape hatches.

The physical layout is `objects/sha256/{sha256[0:2]}/{sha256}-{content_length}`. The implementation is temporary, unencrypted, synthetic-only and non-durable. Real KRX/OpenDART or other licensed source payloads were not used.

Accepted review fixes:

- `FINDING_A_CURRENT_RIGHTS_TIME=PASS`: the public capture API has no caller-controlled `rights_as_of`; the private trusted UTC operation clock evaluates current storage rights, so historical `fetched_at` cannot bypass an expired policy. Denial has zero filesystem/database capture side effects.
- `FINDING_B_REQUEST_SET_SOURCE_LINEAGE=PASS`: every request in `request_set` must belong to the authoritative ingestion-run source. Mixed-source request sets fail closed before storage, independently of request-set hash mismatch validation.

This historical P2-03 acceptance did not promote `P2_FOUNDATION_READY` at that time. The later P2-04 implementation and acceptance closeout are recorded below. No real source request, licensed fixture, migration, database write, shared Supabase mutation or P2-04 implementation occurred in PR #25.


## P2-04 validation/quarantine acceptance closeout

```text
P2_04_VALIDATION_QUARANTINE=PASS
PR #27=MERGED
IMPLEMENTATION_HEAD=a3a71d3bfb26b13929ce2be31f94a1e8249cd58e
MERGE_SHA=41b93a5b24563ac7c86dddf43ccd1641b2b22733
FOUNDATION_CI=PASS (Run 72)
CI_HEAD=a3a71d3bfb26b13929ce2be31f94a1e8249cd58e
PYTEST=PASS_191_TESTS
ALEMBIC_CHECK=PASS
ALEMBIC_NEW_OPERATIONS=NONE
WHEEL_PACKAGE=PASS
DEPENDENCY_AUDIT=PASS
MIGRATION=NONE
DEPENDENCY_CHANGE=NONE
SUPABASE_MUTATED=false
REAL_SOURCE_PAYLOAD_USED=false
SOURCE_SPECIFIC_RULES_USED=false
OBSERVED_SUMMARY_STRATEGY=DEFER_TYPED_SANITIZED_EVIDENCE_MODEL
P2_FOUNDATION_READY=PASS
FOUNDATION_READY_SCOPE=BOUNDED_MARKET_DATA_FOUNDATION_ONLY
MARKET_DATA_GATE=NO_GO
P2_BOUNDED_INGEST_READY=NO
P2_PIT_DATASET_READY=NO
P2_RESEARCH_DATASET_READY=NO
PAPER_READY=NO
LIVE_READY=NO
```

P2-04 acceptance evidence is source-agnostic and synthetic-only. It establishes explicit immutable `rule_id/rule_version` identity with case-insensitive rejection of mutable aliases `latest`, `current`, `head` and `default`; deterministic rule-set fingerprinting; one append-only finding for every executed rule including `VALID`; and derived aggregate disposition with precedence `REJECTED > QUARANTINED > VALID`. Severity and disposition remain orthogonal, and aggregate disposition is not persisted separately.

Rights are evaluated with a trusted UTC operation clock before retry lookup, raw read, rule execution and finding insert. The verified raw-read authority is `TemporaryLocalArtifactStore.read()`. Missing raw produces `framework.raw_integrity/p2-04-v1/CRITICAL/REJECTED/RAW_ARTIFACT_NOT_FOUND`; corrupt raw produces the corresponding `RAW_ARTIFACT_INTEGRITY_MISMATCH` finding. A raw-integrity rejection is terminal for its evaluation token: the same token reuses the historical rejection without a raw re-read or configured-rule execution, while a repaired artifact requires a new token. Framework plus configured findings for one deterministic evaluation state fail closed.

Quarantine and rejection are logical, evidence-preserving dispositions: raw bytes, artifact identity and capture lineage are not moved, renamed, rewritten or deleted. Findings are append-only deterministic UUID5 records with exact-retry verification, partial/conflict fail-closed behavior and one database transaction for a configured execution. P2-04 persists no arbitrary observed summary/value, payload excerpt, exception text or generic JSON/details metadata.

At the P2-04 closeout, the next engineering review was `P2_05_READ_ONLY_IMPLEMENTATION_AUDIT`; P2-05 and P2-06 were subsequently accepted in PRs #29 and #31. P2-07 was later accepted in PR #33. At that historical closeout, `P2_08_READ_ONLY_IMPLEMENTATION_AUDIT` was next; P2-08 was subsequently accepted in PR #35. Later, after P2-09A acceptance, `P2_09B_READ_ONLY_IMPLEMENTATION_AUDIT` became the next review; P2-09B and P2-10 were subsequently accepted in the closeout below.

## P2-05 KRX bounded adapter acceptance closeout

```text
P2_05_KRX_BOUNDED_ADAPTER=PASS
PR #29=MERGED
IMPLEMENTATION_HEAD=af139456344722f5f6735c5206478ec3cc41dd75
MERGE_SHA=b9ff8ef0752e5039874bdfce2423d5622897662f
FOUNDATION_CI=PASS_RUN_77
PYTEST=PASS_228_TESTS
ALEMBIC_CHECK=PASS_NO_NEW_UPGRADE_OPERATIONS
WHEEL_PACKAGE=PASS
DEPENDENCY_AUDIT=PASS
P2_05_SERVICE_SPEC_PIN=PASS_BOUNDED_TO_DOCUMENTED_SUCCESS_CONTRACT
KRX_PROVIDER_ERROR_ENVELOPE=DEFERRED_UNDOCUMENTED
KRX_SOURCE_KEY=krx_open_api
APPROVED_KRX_RESOURCES=kospi_security_master,kosdaq_security_master,kospi_daily_trading,kosdaq_daily_trading
REAL_KRX_HTTP_TRANSPORT_IMPLEMENTED=false
KRX_API_CALLED=false
REAL_KRX_PAYLOAD_USED=false
SOURCE_SPECIFIC_LIVE_PAYLOAD_USED=false
LICENSED_PROVIDER_RAW_STORAGE=NOT_APPROVED
DURABLE_RAW_STORAGE=NOT_APPROVED
ENCRYPTION_AT_REST_IMPLEMENTATION=DEFERRED
P2_FOUNDATION_READY=PASS
P2_BOUNDED_INGEST_READY=NO
P2_PIT_DATASET_READY=NO
P2_RESEARCH_DATASET_READY=NO
MARKET_DATA_GATE=NO_GO
PAPER_READY=NO
LIVE_READY=NO
P2_06_STATUS_AT_P2_05_CLOSEOUT=NOT_STARTED
NEXT_WORK_AT_P2_05_CLOSEOUT=P2_06_READ_ONLY_IMPLEMENTATION_AUDIT
```

Accepted boundaries and behavior:

- The service specification is pinned to the documented success contract. Only `OutBlock_1` success-envelope parsing is accepted; undocumented/error envelopes are not inferred and fail closed. The provider error envelope is deferred.
- The source key is `krx_open_api`. Approved bounded resources are `kospi_security_master`, `kosdaq_security_master`, `kospi_daily_trading` and `kosdaq_daily_trading`.
- Request identity is deterministic and semantic. Each request covers one service and one explicit business date.
- Current rights are checked before network activity without writes, then checked again before capture.
- Only a fake/injected `KrxTransport` is implemented. No real KRX HTTP transport was implemented, no KRX API was called, and no real or source-specific live KRX payload was used.
- P2-04 KRX structural validation rules are retained. Retries are limited to transient failures with a two-attempt contract. Response size is capped at 1 MiB and row count at 10,000.
- Raw and parsed payloads are excluded from diagnostic `repr`; logical raw/capture evidence is preserved; `source_revision=None` is used when unavailable.
- Licensed provider raw storage and durable raw storage are not approved. Encryption-at-rest implementation is deferred.

This records the P2-05 closeout state: synthetic fixture/fake-transport acceptance only, not actual KRX authenticated ingestion. `P2_BOUNDED_INGEST_READY=NO` remains because real provider transport/storage are not approved. At that closeout P2-06 was not started; it was later accepted in PR #31. P2-07's read-only implementation audit became next at the later P2-06 closeout; PR #33 subsequently accepted P2-07. At that historical closeout, `P2_08_READ_ONLY_IMPLEMENTATION_AUDIT` became next; P2-08 was later accepted in PR #35. Later, after P2-09A acceptance, `P2_09B_READ_ONLY_IMPLEMENTATION_AUDIT` became the next review; P2-09B and P2-10 were subsequently accepted in the closeout below.


## P2-06 KRX normalization/session manifest acceptance closeout - 2026-09-24

```text
P2_06_KRX_NORMALIZATION_SESSION=PASS
PR #31=MERGED
IMPLEMENTATION_HEAD=65939a51db2a99a4ec88b4aa612ae29de185eede
MERGE_SHA=d4f91ad19de5e0fb0c27a0eda090a70987cf1dfd
FOUNDATION_CI=PASS_RUN_81
PYTEST=PASS_292_TESTS
POSTGRESQL_INTEGRATION=PASS
ALEMBIC_CHECK=PASS_NO_NEW_UPGRADE_OPERATIONS
WHEEL_PACKAGE=PASS
DEPENDENCY_AUDIT=PASS
REAL_KRX_HTTP_TRANSPORT_IMPLEMENTED=false
KRX_API_CALLED=false
REAL_KRX_PAYLOAD_USED=false
LICENSED_PROVIDER_RAW_STORAGE=NOT_APPROVED
DURABLE_RAW_STORAGE=NOT_APPROVED
ENCRYPTION_AT_REST_IMPLEMENTATION=DEFERRED
FINANCIAL_AVAILABLE_AT_IMPLEMENTED=false
P2_FOUNDATION_READY=PASS
P2_BOUNDED_INGEST_READY=NO
P2_PIT_DATASET_READY=NO
P2_RESEARCH_DATASET_READY=NO
MARKET_DATA_GATE=NO_GO
PAPER_READY=NO
LIVE_READY=NO
P2_07_STATUS=NOT_STARTED
NEXT_WORK=P2_07_READ_ONLY_IMPLEMENTATION_AUDIT
```

### Accepted normalization authority and validation

- Normalization authority is the DB-authoritative P2-05 capture. Public normalization accepts authoritative lineage identifiers and a store; caller-supplied raw bytes, hashes, capture references or disposition do not establish authority.
- The resource/date request identity is recomputed and bound to the authoritative capture's `request_sha256`. The exact configured P2-05 KRX rule set is used, and only aggregate `VALID` produces normalized observations. `QUARANTINED` and `REJECTED` captures produce no normalized observations.
- Current rights are rechecked before the separate verified normalization read. Validation and normalization use distinct raw reads.
- Daily and Master observations are strict, frozen typed models. Integer source values remain exact `int`; `FLUC_RT` is `Decimal`; no float, locale coercion or imputation is used. Prices remain raw-like nominal source values without adjustment semantics.
- Daily `BAS_DD` becomes the observation date and Daily `ISU_CD` becomes `short_code`, preserving leading zeroes. `CMPPREVDD_PRC` remains signed.
- A no-trade row may have zero open/high/low, volume and trading value with a positive close. It is annotated `NO_TRADE_OR_SUSPENSION_CANDIDATE` with `trade_activity=NO_TRADE` and `tradability=UNKNOWN`; this does not infer formal suspension. Traded rows have `trade_activity=TRADED`, no status annotation, and `tradability=UNKNOWN`; activity alone does not prove execution eligibility.
- Master `ISU_CD` maps to `standard_code`; Master `ISU_SRT_CD` maps to `short_code`. `ISU_ABBRV` and `ISU_ENG_NM` are preserved as source text. `LIST_DD` must not exceed the requested business date. `PARVAL` is preserved losslessly as source text in P2-06 v1, and provider market labels remain source labels. Market is derived from the resource.

### Identity, pairing and semantic hash

- Daily/Master identity pairing is `Master.ISU_SRT_CD = Daily.ISU_CD`; `Master.ISU_CD = Daily.ISU_CD` is not asserted.
- A combined bounded snapshot requires the same market, requested business date and exact short-code set. `PAIRING_MISMATCH` yields no complete combined snapshot and silently drops no row; individually normalized results may remain valid.
- `NORMALIZATION_VERSION=p2-06-v1`. Normalized lineage retains `capture_id`, raw `content_sha256`, `content_length`, resource, requested business date, normalization version, validation evaluation token and validation rule-set fingerprint.
- Semantic/content hashes exclude `capture_id` and `validation_evaluation_token`, while remaining sensitive to raw artifact identity/hash, resource/date, rule-set fingerprint, normalization version and normalized values. There is no normalized DB table or durable publication.

### Accepted session evidence and fail-closed behavior

- The session manifest is immutable and strictly typed with venue `KRX`, market `KOSPI`/`KOSDAQ`, `calendar_date`, timezone `Asia/Seoul`, `TRADING`/`CLOSED`, separate `date_verified` and `time_verified`, and explicit open/close timestamps only when verified. `CLOSED` entries cannot have verified trading times.
- The bounded evidence fixtures are regular 09:00-15:30, 2024-11-14 CSAT 10:00-16:30, and 2025-01-02 year opening 10:00-15:30. These fixtures do not claim complete historical KRX calendar coverage.
- A caller-created normalized model cannot verify a session. Authoritative date verification requires a DB capture, request/resource/date binding, P2-05 aggregate `VALID`, and non-empty authoritative Daily normalization. A valid Daily capture verifies the trading date only; it does not verify open time.
- Unknown dates fail with `UNVERIFIED_TRADING_SESSION`; unknown open times fail with `UNVERIFIED_SESSION_OPEN_TIME`. Weekdays do not imply sessions, missing data does not imply a holiday, and 09:00 is not inferred for every trading day. Next-session resolution cannot cross an unknown manifest gap.

### Deferred scope and readiness

P2-06 uses synthetic/evidence fixtures and deterministic in-memory normalized representations only. It does not implement financial PIT, OpenDART, adjusted-price series, corporate-action adjustment, historical-universe completion, a full historical calendar, Parquet, normalized durable storage, dataset or ResearchRun publication, Factor/Ranking/Strategy, PAPER or LIVE. At the P2-06 historical closeout, P2-07 remained `NOT_STARTED` and `P2_07_READ_ONLY_IMPLEMENTATION_AUDIT` was next; P2-07 was subsequently accepted in PR #33 below. At the P2-06 closeout, the next engineering review was `P2_07_READ_ONLY_IMPLEMENTATION_AUDIT`; P2-07 and P2-08 were subsequently accepted in PRs #33 and #35. Later, after P2-09A acceptance, `P2_09B_READ_ONLY_IMPLEMENTATION_AUDIT` became the next review; P2-09B and P2-10 were subsequently accepted in the closeout below. `P2_BOUNDED_INGEST_READY=NO` remains because real KRX/OpenDART provider transport and licensed/durable storage remain unapproved. `P2_FOUNDATION_READY=PASS` does not change `P2_PIT_DATASET_READY=NO`, `P2_RESEARCH_DATASET_READY=NO`, `MARKET_DATA_GATE=NO_GO`, `PAPER_READY=NO` or `LIVE_READY=NO`.

## P2-07 OpenDART provenance closeout

Closeout date: 2026-09-24

```text
P2_07_OPENDART_PROVENANCE=PASS
PR #33=MERGED
IMPLEMENTATION_HEAD=2f0921fc27a2c689e75510ddc4c6d9e474e91adb
MERGE_SHA=77ef3b7c0164bb1f3b7fb6a700ab86b6b9345717
FOUNDATION_CI=PASS_RUN_85
PYTEST=PASS_352_TESTS
POSTGRESQL_INTEGRATION=PASS
ALEMBIC_CHECK=PASS_NO_NEW_UPGRADE_OPERATIONS
WHEEL_PACKAGE=PASS
DEPENDENCY_AUDIT=PASS
DATABASE_CHANGED=false
SUPABASE_MUTATED=false
CLOSEOUT_DATABASE_WRITE=false
MIGRATION_CHANGED=false
CONFIG_CHANGED=false
DEPENDENCY_CHANGED=false
PYPROJECT_CHANGED=false
P2_FOUNDATION_READY=PASS
P2_BOUNDED_INGEST_READY=NO
P2_PIT_DATASET_READY=NO
P2_RESEARCH_DATASET_READY=NO
FINANCIAL_PIT_GATE=CONDITIONAL_PASS
MARKET_DATA_GATE=NO_GO
PAPER_READY=NO
LIVE_READY=NO
P2_08_STATUS=NOT_STARTED
README_PROGRESS_BOARD=ADDED
README_PROGRESS_BOARD_POLICY=ACCEPTED_STATE_ONLY
RECOMMENDED_NEXT_WORK=P2_08_READ_ONLY_IMPLEMENTATION_AUDIT
NEXT_ENVIRONMENT=WORK
P2_08_IMPLEMENTATION_APPROVED=false
```

### Accepted source and transport boundary

```text
OPENDART_SOURCE_KEY=opendart_open_api
OPENDART_RESOURCES=disclosure_receipt_search,original_disclosure_document,receipt_financial_xbrl
REAL_OPENDART_HTTP_TRANSPORT_IMPLEMENTED=false
OPENDART_API_CALLED=false
REAL_OPENDART_PAYLOAD_USED=false
```

P2-07 is synthetic/evidence-fixture-only. No API key/configuration or live HTTP client exists. The accepted source contract records bounded receipt discovery and receipt-linked content lineage; it does not establish live OpenDART ingestion.

### Bounded receipt discovery

- One request selects one `corp_code` of exactly eight digits and one disclosure detail type, limited to `A001`, `A002` or `A003`.
- The inclusive date interval is at most 31 calendar dates. `last_reprt_at=N`, `page_no=1` and `page_count=100` are fixed. There is one transport attempt, no automatic pagination and no fetch-all history.
- A page/count mismatch or a multi-page result is `DISCOVERY_TRUNCATED`; it yields no usable complete discovery result.
- Provider result `013` is bounded `NO_DATA` for that exact request only. It does not establish that a company has no disclosures globally.

### Receipt identity and correction limits

```text
OPENDART_RCEPT_NO_INTERNAL_CONTRACT=14_DIGIT_DISCOVERED_RECEIPT
OPENDART_RCEPT_NO_WIRE_SPEC_DEBT=OPEN
RM_SOURCE_ONLY=true
CORRECTION_PARENT_INFERENCE=false
NUMERIC_RESTATEMENT_INFERENCE=false
WITHDRAWAL_CHAIN=NOT_PROVEN
WITHDRAWAL_EVIDENCE_DEBT=OPEN
```

`rcept_no` and `rcept_dt` are retained independently. `rcept_dt` is never inferred from the `rcept_no` prefix, and no filing timestamp is fabricated. `rm` is retained only as source evidence; it does not establish a correction parent, withdrawal target or financial restatement.

### Discovery authority for content fetch

Discovery and content use separate immutable ingestion runs (`DISCOVERY_RUN_SEPARATE_FROM_CONTENT_RUN=true`). A content fetch cannot trust a caller-created receipt object. Before the synthetic content transport runs, the implementation reloads the authoritative discovery capture, verifies the exact discovery request hash, replays the exact P2-07 discovery validation, checks current rights, verified-reads the raw discovery bytes, and re-derives the selected `rcept_no` from that capture.

Accepted content kinds are `DISCLOSURE_DOCUMENT` and `FINANCIAL_XBRL`. `DISCLOSURE_DOCUMENT` uses `original_disclosure_document` and prohibits `reprt_code`. `FINANCIAL_XBRL` uses `receipt_financial_xbrl` and requires an explicit `reprt_code`; report names are not used to infer it. Bounded content provenance retains discovery and content capture identities, `rcept_no`, content kind, applicable `reprt_code`, request hash, raw artifact SHA-256, content length, `fetched_at`, source policy/version and validation identity/fingerprint.

### Content safety and ZIP inspection

The following are Richman application safety caps, not provider guarantees:

| Limit | Cap |
|---|---:|
| Search response | 256 KiB |
| Search receipts | 100 |
| Content response | 8 MiB |
| ZIP members | 32 |
| Individual uncompressed member | 8 MiB |
| Total uncompressed content | 32 MiB |

ZIP inspection is memory-only and rejects corrupt or empty archives; unsafe, absolute or traversal paths; backslash/drive/UNC ambiguity; duplicate normalized member names; symlinks; encrypted members; nested archives; CRC/read failures; and member or total decompression limit violations. It never extracts to arbitrary filesystem paths and does not parse financial facts.

### Content drift and provenance

```text
CONTENT_DRIFT_BASELINE=VALID_P2_07_CONTENT_ONLY
```

Only a prior capture with the complete exact P2-07 v1 content rule set and every configured content validation finding `VALID` can be a drift baseline. Provider errors, malformed/rejected content and partial validation sets cannot be baselines. The comparison outcomes are:

| Prior | Current | Outcome |
|---|---|---|
| VALID A | VALID A | `VALID_CONTENT` |
| VALID A | VALID B | `RECEIPT_CONTENT_DRIFT` |
| ERROR | VALID A | `VALID_CONTENT` |
| MALFORMED | VALID A | `VALID_CONTENT` |

`RECEIPT_CONTENT_DRIFT` preserves both captures and does not overwrite or delete evidence. It produces no usable content provenance and does not imply financial restatement. A raw hash change is a raw byte-artifact version change, not a financial semantic version or restatement. Use the terms **receipt filing version** and **raw byte-artifact version**.

### Persistence and financial boundary

P2-07 reuses `data_source_policy_versions`, `ingestion_runs`, `raw_artifacts`, `artifact_captures` and `validation_findings`. It adds no receipt, content or correction-chain table and no migration. Typed receipt/content provenance is bounded, reconstructable in-memory provenance, not a durable receipt catalog. The existing temporary store remains temporary, unencrypted, synthetic-only and non-durable. Licensed OpenDART raw storage is not approved and durable OpenDART raw storage is not implemented.

```text
LICENSED_OPENDART_RAW_STORAGE_APPROVED=false
DURABLE_OPENDART_RAW_STORAGE_IMPLEMENTED=false
FINANCIAL_PERIOD_INTERPRETATION_IMPLEMENTED=false
FINANCIAL_SEMANTIC_PROCESSING_IMPLEMENTED=false
FINANCIAL_AVAILABLE_AT_IMPLEMENTED=false
```

P2-07 does not implement financial fact normalization, period interpretation, CFS/OFS selection, financial arithmetic, restatement compatibility, taxonomy or canonical-concept mapping, financial PIT selection, financial `available_at`, dataset publication, ResearchRun publication or P2-08.

`P2_BOUNDED_INGEST_READY=NO` remains because real KRX and OpenDART provider transport/storage remain unapproved; the accepted adapters are bounded synthetic/fake-transport contracts. `P2_FOUNDATION_READY=PASS` does not promote `P2_PIT_DATASET_READY=NO`, `P2_RESEARCH_DATASET_READY=NO`, `MARKET_DATA_GATE=NO_GO`, `PAPER_READY=NO` or `LIVE_READY=NO`. Withdrawal-chain evidence debt remains open.

## P2-08 Financial PIT acceptance closeout

Closeout date: 2026-09-24

```text
P2_08_FINANCIAL_PIT=PASS
P2_08_STATUS=PASS
PR #35=MERGED
IMPLEMENTATION_HEAD=34dd9d7dcf23f4143929d2bb37ca49bf5e1ba681
MERGE_SHA=62172332897e9331f82adee25f7752bb9fb2cf9c
FOUNDATION_CI=PASS_RUN_90
CI_HEAD=34dd9d7dcf23f4143929d2bb37ca49bf5e1ba681
PYTEST=PASS_460_TESTS
POSTGRESQL_INTEGRATION=PASS
ALEMBIC_CHECK=PASS_NO_NEW_UPGRADE_OPERATIONS
WHEEL_SDIST_BUILD=PASS
BUILT_WHEEL_SMOKE=PASS
DEPENDENCY_AUDIT=PASS
MIGRATION_CHANGED=false
DEPENDENCY_CHANGED=false
CONFIG_CHANGED=false
FINANCIAL_PERIOD_INTERPRETATION_IMPLEMENTED=true
FINANCIAL_SEMANTIC_PROCESSING_IMPLEMENTED=true
FINANCIAL_AVAILABLE_AT_IMPLEMENTED=true
P2_FOUNDATION_READY=PASS
P2_BOUNDED_INGEST_READY=NO
P2_PIT_DATASET_READY=NO
P2_RESEARCH_DATASET_READY=NO
FINANCIAL_PIT_GATE=CONDITIONAL_PASS
WITHDRAWAL_CHAIN=NOT_PROVEN
WITHDRAWAL_EVIDENCE_DEBT=OPEN
MARKET_DATA_GATE=NO_GO
PAPER_READY=NO
LIVE_READY=NO
P2_09_STATUS=NOT_STARTED
P2_10_STATUS=NOT_STARTED
NEXT_WORK=P2_09_READ_ONLY_IMPLEMENTATION_AUDIT
NEXT_ENVIRONMENT=WORK
```

These `true` implementation flags refer only to the bounded accepted P2-08 contract below. They do not assert broad production readiness or full historical financial coverage.

### Accepted P2-08A normalization contract

- Financial PIT normalization replays authoritative P2-07 `FINANCIAL_XBRL` captures and rechecks current rights before reading raw content.
- ZIP/XML/XBRL parsing is secure and bounded. DTD/entity input fails closed; remote taxonomy/schema resolution is disabled.
- Scope is CFS and KRW only, with exact `Decimal` semantics and seven bounded canonical concepts. Mapping is taxonomy-aware and exact. Source QName, context and unit are preserved.
- Comparative facts are excluded. Duplicate semantic facts fail closed, and one reporting entity is required.
- The normalization hash is source-bound; the financial semantic hash is deterministic over financial meaning.

### Accepted P2-08B availability, correction and period contract

- Authoritative `rcept_dt` becomes `source_filing_date` at DATE precision. No synthetic filing time is created.
- `available_at` is the first independently verified KRX session strictly after the filing date. The bounded P2-06 session manifest is pinned by exact version and hash and includes normal, CSAT and year-opening session evidence. Unknown sessions or opens fail closed; a caller-supplied arbitrary manifest cannot grant eligibility.
- Correction versions resolve at receipt level; selection never uses latest-by-date. An unsafe successor blocks predecessor fallback, predecessor-only facts fail after supersession, and successor-added facts become usable only after activation. Receipt families include `reporting_period_end`; cross-report and cross-period correction edges fail closed.
- T1/T2/T3 point-in-time behavior is supported. Q2 is H1 YTD minus Q1 YTD, and Q3 is Q3 YTD minus H1 YTD, each with direct-comparator parity. Mixed-vintage reconstruction fails closed. Direct facts remain independently usable if derived reconstruction fails.

Fixed versions:

```text
P2_08_NORMALIZATION_VERSION=p2-08-v1
P2_08_MAPPING_VERSION=p2-08-mapping-v1
P2_08_AVAILABILITY_RULE_VERSION=p2-08-availability-v1
P2_08_RECONSTRUCTION_RULE_VERSION=p2-08-reconstruction-v1
P2_08_SESSION_MANIFEST_VERSION=p2-06-session-fixtures-v1
P2_08_SESSION_MANIFEST_SHA256=548e1fb2184b183c14d4a55ab21a5be9b6da237a5c751558191edd6209657e80
```

### Synthetic/evidence-fixture limits and deferred scope

```text
REAL_OPENDART_HTTP_TRANSPORT_IMPLEMENTED=false
REAL_KRX_HTTP_TRANSPORT_IMPLEMENTED=false
OPENDART_API_CALLED=false
KRX_API_CALLED=false
REAL_PROVIDER_PAYLOAD_USED=false
DURABLE_FINANCIAL_STORAGE_IMPLEMENTED=false
FINANCIAL_OBSERVATION_TABLE_IMPLEMENTED=false
Q4_RECONSTRUCTION=false
DISCRETE_CASH_FLOW_RECONSTRUCTION=false
OFS_SUPPORTED=false
NON_KRW_SUPPORTED=false
FULL_HISTORICAL_KRX_CALENDAR_SUPPORTED=false
INTRADAY_OPENDART_PUBLICATION_TIME_SUPPORTED=false
REAL_CORRECTION_CHAIN_AUTHORITY_IMPLEMENTED=false
WITHDRAWAL_CHAIN=NOT_PROVEN
WITHDRAWAL_EVIDENCE_DEBT=OPEN
```

The accepted behavior is synthetic/evidence-fixture-only. It does not implement durable normalized financial publication, a financial observation table, real provider ingestion or real correction/withdrawal-chain authority. Acceptance does not imply broad/full historical financial coverage.

At the P2-08 closeout, P2-09 had not started and its read-only implementation audit was next. P2-09A was subsequently implemented and accepted below. P2_PIT_DATASET_READY=NO remained at that historical closeout because P2-09A was a contract layer only. P2-09B runtime authority was subsequently accepted below; no separately accepted PIT dataset asset has been designated ready, and withdrawal evidence and broader provider/session coverage remain unresolved. No Gate was promoted by that closeout.

## P2-09A Dataset Publication / Replay Contracts acceptance closeout

Closeout date: 2026-09-25

```text
P2_09A_DATASET_PUBLICATION_REPLAY_CONTRACTS=PASS
P2_09A_STATUS=PASS
P2_09A_ACCEPTANCE=PASS_WITH_FOLLOWUP
P2_09_STATUS=IN_PROGRESS
PR #37=MERGED
IMPLEMENTATION_HEAD=2247ec18921d1f89f03075ac079a6449dd40cfbd
MERGE_SHA=8c8261c4a1318f89f3ecbe9efbf65a352017f1cf
FOUNDATION_CI_PR=PASS_RUN_96
FOUNDATION_CI_POST_MERGE=PASS_RUN_97
PYTEST=PASS_492_TESTS
POSTGRESQL_INTEGRATION=PASS
ALEMBIC_CHECK=PASS
WHEEL_SDIST_BUILD=PASS
BUILT_WHEEL_SMOKE=PASS
DEPENDENCY_AUDIT=PASS
MIGRATION_CHANGED=false
DEPENDENCY_CHANGED=false
CONFIG_CHANGED=false
P2_FOUNDATION_READY=PASS
P2_BOUNDED_INGEST_READY=NO
P2_PIT_DATASET_READY=NO
P2_RESEARCH_DATASET_READY=NO
MARKET_DATA_GATE=NO_GO
PAPER_READY=NO
LIVE_READY=NO
P2_10_STATUS=NOT_STARTED
NEXT_WORK=P2_09B_READ_ONLY_IMPLEMENTATION_AUDIT
NEXT_ENVIRONMENT=WORK
```

### Accepted P2-09A contract layer

**Replay recipe.** The typed, fixed-version recipe (`p2-09-replay-v1`) binds supported P2-06 KRX normalization/session references and P2-08 Financial PIT references. Its semantic inputs are canonicalized deterministically; pinned versions prevent mutable `latest` recipe inputs.

**Manifest.** The versioned P2-09 manifest (`p2-09-v1`) has fail-closed field and invariant validation, strict canonical decoding, and exact canonical byte round-trip. Dataset references are versioned; the declared allowed grade is `NOT_BACKTEST_GRADE`. A manifest `PUBLISHED` value is a contract field only and does not establish runtime publication authority.

**Materialization identity.** The `p2-09-materialization-v1` semantic SHA-256 is deterministic over a canonical semantic projection with stable ordering. Intended provenance-only metadata is excluded from that semantic identity; changes to included semantic content change the hash.

**Exact Decimal identity.** `P2_09_MATERIALIZATION_DECIMAL_IDENTITY_VERSION=p2-09-decimal-identity-v1` uses `Decimal.as_tuple()`-based exact sign/coefficient/exponent identity. It is independent of active decimal context; scale-equivalent values share identity while distinct high-precision values remain distinct. Signed zero is deterministic. Large and small exponents are represented without fixed-point expansion.

**Legacy compatibility.** The P2-01 generic canonical serializer is unchanged. Its golden manifest hash regression passed in the full pytest suite: `ccd9be4c5a9b3a01943e8e3fa50ada9c56b8effc821183accd64bd574f636d90`.

### P2-09A boundary and P2-09B requirements

P2-09A is a deterministic contract layer, not a runtime publisher. These capabilities remain unimplemented:

```text
ACTUAL_REPLAY_RUNTIME_IMPLEMENTED=false
DB_PUBLICATION_REGISTRY_IMPLEMENTED=false
PUBLICATION_AUTHORITY_IMPLEMENTED=false
AUTHORITATIVE_CAPTURE_RUNTIME_RESOLUTION=false
VALIDATION_FINDING_RUNTIME_RESOLUTION=false
ACTUAL_MATERIALIZATION_STORAGE=false
IMMUTABLE_PUBLICATION_TRANSACTION_IMPLEMENTED=false
RESEARCH_DATASET_READY=false
BACKTEST_DATASET_READY=false
P2_09_OVERALL_COMPLETE=NO
```

The following are P2-09B acceptance requirements, not P2-09A blockers:

1. Resolve authoritative captures and validation findings at runtime.
2. Recompute observation, excluded-observation and quarantine counts from replay output.
3. Recompute actual materialization SHA-256 and verify manifest/materialization binding.
4. Bind recipe, captures, findings and materialization transactionally.
5. Provide an immutable publication registry and idempotent publication semantics.
6. Establish runtime authority for `PUBLISHED`.
7. Define duplicate replay-input and duplicate logical-observation policies.

P2-09A used no real provider payload and did not mutate shared Supabase. P2-09 overall remains `IN_PROGRESS`; P2-09B implementation is not started or approved by this closeout. `P2_FOUNDATION_READY=PASS` does not promote bounded-ingest, PIT, research, Market Data, PAPER or LIVE readiness.

## README progress board maintenance

`README_PROGRESS_BOARD_POLICY=ACCEPTED_STATE_ONLY`. The README board reflects accepted Source-of-Truth state. A merged implementation PR alone does not promote a package to accepted when a closeout is required; status-changing acceptance closeouts update the board, while ordinary bugfix/review-fix commits that do not change project state need not. Detailed evidence stays in Phase docs. The board links the Phase 0 roadmap and Phase 2 plan and acceptance records.

At the P2-09A closeout, `P2_09B_READ_ONLY_IMPLEMENTATION_AUDIT` was next in the `WORK` environment. The implementation candidate and its later accepted outcome are recorded below.

## P2-09B / P2-10 implementation candidate submission snapshot — 2026-09-25

Branch: `feat/p2-09b-p2-10-phase2-completion`

Source baseline: `main@fe131421959667704208abd2730abffceb238eb0`

At candidate submission, Foundation CI and acceptance were pending; the accepted outcome is recorded in the closeout section below.

```text
P2_09B_IMPLEMENTATION=PASS_LOCAL_CANDIDATE
P2_09B_STATUS=IN_PROGRESS_PENDING_FOUNDATION_CI_AND_ACCEPTANCE
P2_09_STATUS=IN_PROGRESS
P2_09_OVERALL_COMPLETE=NO
P2_10_IMPLEMENTATION=PASS_LOCAL_CANDIDATE
P2_10_STATUS=IN_PROGRESS_PENDING_FOUNDATION_CI_AND_ACCEPTANCE
P2_BOUNDED_INGEST_READY=NO
P2_PIT_DATASET_READY=NO
P2_RESEARCH_DATASET_READY=NO
MARKET_DATA_GATE=NO_GO
PAPER_READY=NO
LIVE_READY=NO
MIGRATION_CHANGED=YES
MIGRATION=0004_p2_09_runtime
PYTEST=PASS_383_FAIL_0
POSTGRESQL_INTEGRATION=NOT_RUN_NO_DISPOSABLE_DATABASE
RUFF_CHECK=PASS
RUFF_FORMAT=PASS
MYPY=PASS_22_SOURCE_FILES
GIT_DIFF_CHECK=PASS
WHEEL_BUILD=PASS
BUILT_WHEEL_SMOKE=PASS
FOUNDATION_CI=PENDING
NEXT_WORK=P2_09B_P2_10_FOUNDATION_CI_AND_ACCEPTANCE
NEXT_ENVIRONMENT=WORK
```

### P2-09B runtime implementation

The runtime resolves recipe capture, run, policy and validation-finding identities through authoritative DB repositories. It rechecks rights at replay/publication time and locks participating records. Typed P2-06 KRX normalization and P2-08 Financial PIT/reconstruction paths run on the same SQLAlchemy connection and transaction as validation, count/hash derivation and publication registry writes. Callers cannot obtain publication authority by supplying their own capture/finding model, materialization, count or hash.

Observation, exclusion and quarantine counts come from actual replay results. The publisher recomputes the P2-09 exact Decimal materialization SHA and compares all caller-supplied manifest bindings to replay. Duplicate replay entries, any repeated capture reference, duplicate manifest findings and duplicate logical observations are rejected. A fully calculated manifest can be built directly with `DatasetPublicationSpec`; the legacy manifest-taking function also verifies every replay-derived field.

Migration `0004_p2_09_runtime` extends the existing `dataset_versions` registry with canonical replay recipe bytes/hash, materialization SHA and created/published identity fields, and adds `dataset_version_findings`. Existing P2-01 rows remain supported. Published versions, capture/finding lineage and linked capture/run/finding authority are immutable; policy records remain mutable so rights revocation continues to deny replay. Publication is written as draft, linked to its complete capture/finding lineage, then marked published within one DB transaction. Exact semantic retry reuses a published version after rechecking current rights; any conflicting retry fails closed. The migration refuses downgrade while P2-09 publication records exist.

### P2-10 exact-pin fixture acceptance

Research acceptance accepts an exact dataset/version plus manifest SHA pin, reloads the canonical registry manifest, replays the same typed recipe, and verifies counts and materialization identity. The result is explicitly graded `BOUNDED_RESEARCH`. All required restrictions and known gaps are carried through the manifest and acceptance result, including synthetic/evidence fixture scope, temporary raw storage, bounded session/taxonomy scope, unsupported OFS/non-KRW, unresolved withdrawal-chain evidence, unsupported Q4/discrete-cash-flow reconstruction and incomplete historical KRX calendar. Mutable aliases (`latest`, `current`, `head`, `default`) are rejected.

The disposable PostgreSQL integration test was added for authoritative resolution, real replay-derived results, rights revocation, idempotency/conflicts, atomic rollback, exact pinning and DB immutability. It skipped locally because the environment had no `TEST_DATABASE_URL` or local PostgreSQL service. The full local pytest suite passed 383 tests and skipped 113 tests; the skip set includes the DB integration coverage. Ruff, formatting, mypy and git diff checks passed; the wheel was built and installed-wheel smoke tests passed. Foundation CI must provide PostgreSQL evidence before this candidate is accepted.

P2-09B and P2-10 implementation do not promote `P2_BOUNDED_INGEST_READY`, PIT/research readiness, `MARKET_DATA_GATE`, `PAPER_READY` or `LIVE_READY`. No real KRX/OpenDART transport or licensed payload, shared Supabase mutation, Factor, Ranking, Strategy, backtest engine or order execution was used or added. Exact replay depends on the raw synthetic fixture bytes remaining available in the supplied temporary artifact store.


## P2-09B publication runtime and P2-10 exact-pin fixture acceptance closeout — 2026-09-25

```text
P2_09A_DATASET_PUBLICATION_REPLAY_CONTRACTS=PASS
P2_09A_STATUS=PASS
P2_09A_ACCEPTANCE=PASS_WITH_FOLLOWUP
P2_09A_FOLLOWUP=RESOLVED_BY_P2_09B
P2_09B_IMPLEMENTATION=PASS
P2_09B_ACCEPTANCE=PASS
P2_09B_STATUS=PASS
P2_09_STATUS=PASS
P2_09_OVERALL_COMPLETE=YES
P2_10_IMPLEMENTATION=PASS
P2_10_ACCEPTANCE=PASS
P2_10_STATUS=PASS
PHASE_2_IMPLEMENTATION=COMPLETE_BOUNDED
PHASE_2_IMPLEMENTATION_COMPLETE=YES
PR #39=ACCEPTANCE_PASS
IMPLEMENTATION_HEAD=b05092a7e30124d10d024e57342be9aad1a42d7a
FOUNDATION_CI=PASS_RUN_100
PYTHON=3.12
PYTEST=PASS_496_TESTS
POSTGRESQL_PUBLICATION_INTEGRATION=PASS
MIGRATION_0004=PASS
ALEMBIC_UPGRADE_HEAD=PASS
ALEMBIC_CHECK=PASS_NO_NEW_OPERATIONS
WHEEL_SDIST_BUILD=PASS
BUILT_WHEEL_SMOKE=PASS
DEPENDENCY_AUDIT=PASS
MIGRATION_CHANGED=true
DEPENDENCY_CHANGED=false
CONFIG_CHANGED=false
PYPROJECT_CHANGED=false
REAL_PROVIDER_PAYLOAD_USED=false
SUPABASE_MUTATED=false
P2_FOUNDATION_READY=PASS
P2_BOUNDED_INGEST_READY=NO
P2_PIT_DATASET_READY=NO
P2_RESEARCH_DATASET_READY=NO
FINANCIAL_PIT_GATE=CONDITIONAL_PASS
WITHDRAWAL_CHAIN=NOT_PROVEN
WITHDRAWAL_EVIDENCE_DEBT=OPEN
MARKET_DATA_GATE=NO_GO
PAPER_READY=NO
LIVE_READY=NO
PHASE_3_STATUS=NOT_STARTED
NEXT_WORK=PHASE_3_UNIVERSE_READ_ONLY_IMPLEMENTATION_AUDIT
NEXT_ENVIRONMENT=WORK
```

The PR #39 Foundation CI used Python 3.12 and a disposable PostgreSQL 17 service. All 496 tests passed, including the publication runtime integration test; the CI did not skip PostgreSQL tests. Alembic applied migration `0004_p2_09_runtime` and `alembic check` reported no new upgrade operations. The integration test verified authoritative capture/run/policy/finding resolution, current-rights revocation, replay-derived counts/hash, exact manifest pinning, idempotent and conflicting retries, rollback of replay-generated finding writes after a failed manifest check, P2-01 row-shape compatibility, and PostgreSQL rejection of mutations to published versions and linked lineage/authority. Wheel/sdist build, installed-wheel smoke, and backend/frontend dependency audits passed.

P2-09B atomically publishes replay-verified canonical manifest, recipe, capture/finding lineage and derived counts into the existing dataset registry. P2-10 reloads an exact version and manifest digest, replays current authoritative evidence, checks current rights, and returns only `BOUNDED_RESEARCH` with restrictions and known gaps intact. There is no Factor, Ranking, Strategy, or backtest implementation. Temporary synthetic artifact bytes remain necessary for replay.

Phase 2 bounded implementation completion is not data readiness. `P2_BOUNDED_INGEST_READY=NO` because real provider transport and licensed/durable raw storage remain unapproved. `P2_PIT_DATASET_READY=NO` because no separately accepted PIT dataset asset with the complete required bounded market/financial lineage is designated ready; withdrawal-chain evidence also remains unresolved. `P2_RESEARCH_DATASET_READY=NO` because the accepted fixture path is not a ResearchRun-bound research dataset. `MARKET_DATA_GATE=NO_GO`, `PAPER_READY=NO`, and `LIVE_READY=NO` remain unchanged.
