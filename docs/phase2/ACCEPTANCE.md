# Phase 2 Bounded Market Data Acceptance

Status: P2_06_ACCEPTED / FOUNDATION_READY<br>
Planning baseline: `main@9ecb8a006e7416679e774c79342d6b2672b28abd`<br>
Source of Truth: `main`<br>Accepted implementation baseline: `main@d4f91ad19de5e0fb0c27a0eda090a70987cf1dfd`

This document defines acceptance for the bounded Phase 2 Market Data implementation. P2-01 through P2-06 are accepted. `P2_FOUNDATION_READY=PASS` remains scoped to the bounded Market Data Foundation established by P2-01 through P2-04; P2-06 acceptance does not promote the global Market Data Gate or downstream readiness.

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
PHASE_2_IMPLEMENTATION=STARTED_BOUNDED
P2_00_PLAN=PASS
P2_01_IMPLEMENTATION=PASS
P2_02_METADATA_PERSISTENCE=PASS
P2_03_RAW_ARTIFACT_CAPTURE=PASS
P2_04_VALIDATION_QUARANTINE=PASS
P2_05_KRX_BOUNDED_ADAPTER=PASS
P2_FOUNDATION_READY=PASS
FOUNDATION_READY_SCOPE=BOUNDED_MARKET_DATA_FOUNDATION_ONLY
P2_BOUNDED_INGEST_READY=NO
P2_PIT_DATASET_READY=NO
P2_RESEARCH_DATASET_READY=NO
PAPER_READY=NO
LIVE_READY=NO
P2_06_KRX_NORMALIZATION_SESSION=PASS
P2_07_STATUS=NOT_STARTED
FINANCIAL_AVAILABLE_AT_IMPLEMENTED=false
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

Current status: `NO`. P2-05 KRX adapter acceptance covers synthetic fixtures and a fake/injected transport only; the OpenDART bounded adapter in P2-07 remains `NOT_STARTED`, and real provider transport/storage is not approved.

### P2_PIT_DATASET_READY

Required:

- normalized bounded market and financial observations;
- verified session/open manifest where financial `available_at` is required;
- receipt and financial-content version lineage;
- CFS/KRW/verified fiscal context and mapping restrictions;
- direct/derived eligibility separation and restatement-compatible arithmetic;
- immutable published manifest with exclusion/quarantine/gap counts.

Current status: `NOT_STARTED`.

### P2_RESEARCH_DATASET_READY

Required:

- exact manifest pinning by ResearchRun;
- deterministic replay from permitted artifacts and versions;
- synthetic/evidence fixture acceptance;
- explicit `BOUNDED_RESEARCH` or `NOT_BACKTEST_GRADE` label;
- no unsupported action, terminal value, withdrawal, taxonomy, calendar or rights state hidden as normal data.

Current status: `NOT_STARTED`.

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
| P2-07 OpenDART provenance | `NOT_STARTED` | separate receipt/content lineage approval |
| P2-08 financial PIT | `NOT_STARTED` | separate CFS/KRW/PIT acceptance |
| P2-09 publication/replay | `NOT_STARTED` | manifest immutability and deterministic replay |
| P2-10 research fixture acceptance | `NOT_STARTED` | bounded grade and known-gap reporting |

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

At the P2-04 closeout, the next engineering review was `P2_05_READ_ONLY_IMPLEMENTATION_AUDIT`; P2-05 was subsequently accepted in PR #29. At the later P2-05 closeout, P2-06 review was next. P2-06 has since been accepted in PR #31. The current next engineering step is `P2_07_READ_ONLY_IMPLEMENTATION_AUDIT`; P2-07 implementation has not started and is not approved automatically.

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

This records the P2-05 closeout state: synthetic fixture/fake-transport acceptance only, not actual KRX authenticated ingestion. `P2_BOUNDED_INGEST_READY=NO` remains because P2-07 OpenDART and real provider transport/storage are not ready. At that closeout P2-06 was not started; it was later accepted in PR #31. The current next engineering step is `P2_07_READ_ONLY_IMPLEMENTATION_AUDIT`.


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

P2-06 uses synthetic/evidence fixtures and deterministic in-memory normalized representations only. It does not implement financial PIT, OpenDART, P2-07, adjusted-price series, corporate-action adjustment, historical-universe completion, a full historical calendar, Parquet, normalized durable storage, dataset or ResearchRun publication, Factor/Ranking/Strategy, PAPER or LIVE. P2-07 remains `NOT_STARTED`; the next engineering step is `P2_07_READ_ONLY_IMPLEMENTATION_AUDIT`, which does not automatically approve implementation. `P2_BOUNDED_INGEST_READY=NO` remains because the OpenDART bounded adapter has not started and real provider transport/storage remain unapproved. `P2_FOUNDATION_READY=PASS` does not change `P2_PIT_DATASET_READY=NO`, `P2_RESEARCH_DATASET_READY=NO`, `MARKET_DATA_GATE=NO_GO`, `PAPER_READY=NO` or `LIVE_READY=NO`.
