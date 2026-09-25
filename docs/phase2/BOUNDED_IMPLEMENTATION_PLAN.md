# Phase 2 Bounded Market Data Implementation Plan

Status: P2_09A_ACCEPTED / P2_09B_ACCEPTED / P2_09_ACCEPTED / P2_10_ACCEPTED / PHASE_2_IMPLEMENTATION_COMPLETE / FOUNDATION_READY<br>
Planning baseline: `main@9ecb8a006e7416679e774c79342d6b2672b28abd`<br>
Source of Truth: `main`<br>
P2-09B/P2-10 implementation base: `main@fe131421959667704208abd2730abffceb238eb0`

Scope: non-production bounded Market Data foundation only

## Entry decision

```text
PHASE_2_ENTRY=CONDITIONAL_READY
PHASE_2_BLOCKERS=NONE_FOR_BOUNDED_IMPLEMENTATION;BROAD_MARKET_BACKTEST_AND_PRODUCTION_DATA_APPROVAL_REMAIN_BLOCKED
MARKET_DATA_GATE=NO_GO
FINANCIAL_PIT_GATE=CONDITIONAL_PASS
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
P2_FOUNDATION_READY=PASS
P2_BOUNDED_INGEST_READY=NO
P2_PIT_DATASET_READY=NO
P2_RESEARCH_DATASET_READY=NO
MARKET_DATA_GATE=NO_GO
PAPER_READY=NO
LIVE_READY=NO
P2_06_KRX_NORMALIZATION_SESSION=PASS
P2_07_OPENDART_PROVENANCE=PASS
P2_08_FINANCIAL_PIT=PASS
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
FINANCIAL_AVAILABLE_AT_IMPLEMENTED=true
FINANCIAL_PERIOD_INTERPRETATION_IMPLEMENTED=true
FINANCIAL_SEMANTIC_PROCESSING_IMPLEMENTED=true
```

`MARKET_DATA_GATE` and `PHASE_2_ENTRY` answer different questions. The former remains the broad data, backtest, and production approval Gate. The latter permits implementation of a restricted safety and data foundation that cannot silently represent incomplete evidence as market-complete research.

The repository contains accepted P2-00 through P2-10 bounded implementation packages. P2-01 through P2-08 retain their accepted contract boundaries; P2-09A contracts were extended by P2-09B runtime publication authority, and P2-10 accepts exact-pinned synthetic/evidence fixture replay. PR #39 passed Foundation CI Run 100 on implementation HEAD `b05092a7e30124d10d024e57342be9aad1a42d7a`; backend and frontend passed, all 496 tests passed with disposable PostgreSQL integration, migration/Alembic validation passed, and wheel/sdist, installed-wheel smoke and dependency audit passed. Real KRX/OpenDART transport and licensed/durable raw storage remain unapproved. Phase 2 bounded implementation is complete, while dataset and production readiness gates remain closed. The next review candidate is `PHASE_3_UNIVERSE_READ_ONLY_IMPLEMENTATION_AUDIT`; see [Phase 2 Acceptance](ACCEPTANCE.md).

## Primary objective

Phase 2 builds a **Trusted Bounded Market Data Foundation**:

```text
SOURCE
  -> RAW CAPTURE
  -> IDENTITY / HASH
  -> RIGHTS CHECK
  -> VALIDATION
  -> QUARANTINE
  -> NORMALIZATION
  -> PIT ELIGIBILITY
  -> VERSIONED DATASET
  -> PINNED MANIFEST
```

The primary architecture is not `API response -> database table`. A research observation must retain source metadata, rights state, content identity, validation disposition, calendar/PIT policy versions, normalization version, and dataset-manifest lineage.

## Allowed and forbidden scope

### Allowed

- Non-production Research only; PAPER and LIVE remain disabled.
- Bounded ingestion for explicitly approved source, service, market and date scopes.
- Deterministic normalization and content-addressed raw identity.
- Rights-aware lineage, validation findings, quarantine and immutable dataset versions.
- PIT-safe selection using receipt/content versions and `available_at`.
- Synthetic and sanitized evidence fixtures.
- Dataset snapshot publication and deterministic replay within rights constraints.
- Backtest input contract integration tests; no strategy-performance approval.

### Forbidden

- Factor scoring, ranking, portfolio construction, full strategy or performance claims.
- Risk, OMS, KIS Broker, PAPER/LIVE execution, trading worker or LLM trading authority.
- Dashboard expansion, production deployment or production database migration.
- Full historical calendar completion inside the bounded implementation.
- Macro, sector or valuation factors unless separately approved.
- Raw KRX/OpenDART payloads, credentials or secret-bearing request identities in Git.
- An unpinned `LATEST` dataset as a historical ResearchRun input.

## Architecture decisions

### Storage boundary

- PostgreSQL stores metadata, lineage, policy/version state, validation findings and relations.
- Rights-approved large raw/normalized observations remain object/Parquet-oriented.
- DuckDB remains a research-consumption candidate, not a required first-package dependency.
- The accepted P2-03 implementation uses canonical synthetic payloads and `TemporaryLocalArtifactStore` in temporary local storage for bounded fixtures. It introduces no durable storage provider, Parquet/DuckDB dependency or migration.
- Alembic remains the sole application-owned database migration path. Supabase Dashboard DDL is prohibited.

### Artifact identity and capture

Raw bytes are immutable. `content_sha256` is calculated over payload bytes only, never over authorization headers, credentials, signed URLs or secret-bearing request data.

Required capture metadata:

- source and source resource;
- sanitized request/query identity and its canonical hash;
- provider source revision when available, otherwise explicit `UNKNOWN`;
- content SHA-256, byte length and format;
- fetched timestamp and source publication/effective metadata where evidenced;
- rights policy version and retention class;
- artifact location reference;
- parser/normalization version and ingestion run ID.

The same bytes have the same raw artifact identity. A repeated acquisition may create a new capture record without duplicating or mutating the underlying artifact identity.

### Rights propagation

Every capture and dataset version must reference a source policy version. Eligibility is derived from policy state and permitted purpose, not manually asserted without lineage.

```text
if LICENSE_STATUS != ACTIVE or (valid_until is set and current_time >= valid_until):
    DENY_INGEST_AND_READ
```

The generic policy contract must represent `RIGHTS_ELIGIBLE`, `LICENSE_STATUS`, `POLICY_VERSION`, `RETENTION_CLASS`, permitted purposes and storage, and `PURGE_DEPENDENCY`. It must support KRX active-term-only use and OpenDART lifecycle distinctions without encoding credentials. Renewal automation and destructive purge execution are later operational work.

### Validation and quarantine

Validation disposition and research grade are separate axes:

- disposition: `VALID`, `QUARANTINED`, `REJECTED`;
- dataset grade: `NOT_BACKTEST_GRADE`, `BOUNDED_RESEARCH`, and reserved `BACKTEST_GRADE`.

Each finding retains `rule_id`, `rule_version`, severity, a symbolic sanitized reason code, source artifact/capture lineage and timestamp. P2-04 does not persist an arbitrary observed summary, observed value, details JSON or provider metadata. If evidence beyond symbolic reason codes is later justified, it requires a separately reviewed typed and sanitized evidence model. Quarantine preserves bytes and lineage subject to rights; it never silently deletes or converts invalid observations into missing/zero values.

### PIT and financial restrictions

`available_at` remains distinct from generic `effective_at`. A date-only filing is ineligible on the filing date. Its earliest bounded availability is the verified opening of the first independently verified KRX equity session strictly after the source filing date.

Unresolved dates fail closed with `UNVERIFIED_TRADING_SESSION` or `UNVERIFIED_SESSION_OPEN_TIME`. Receipt and financial-content lineages are append-only; a future correction cannot rewrite an earlier cutoff.

Initial financial support is restricted to CFS, KRW, verified concept mappings and verified fiscal contexts. December fiscal-year hard-coding is prohibited. Fiscal-year changes, shortened/extended periods, unresolved taxonomy, OFS and non-KRW observations remain quarantined unless separately supported. Direct-fact eligibility and derived-reconstruction eligibility are evaluated independently.

### Market restrictions

- Preserve raw-like nominal observations; do not claim adjusted-price semantics.
- Current universe data cannot be backfilled into historical dates.
- Unknown security status is `EXECUTION_INELIGIBLE`.
- Unsupported corporate-action exposure is `RUN_INELIGIBLE` for performance-grade evaluation.
- Unknown terminal value retains the position state and rejects the final performance claim.

## Historical calendar decision

```text
KRX_HISTORICAL_EXCEPTIONAL_SESSION_CALENDAR_CLASS=B
CALENDAR_DEFER_ALLOWED=YES
```

Only dates in a verified session/open manifest may create financial `available_at`. Weekday-to-session and universal 09:00 assumptions are prohibited. Excluded dates and reason codes are recorded in the dataset manifest, and incomplete runs cannot be presented as market-complete.

Reopen the calendar completeness Gate before expanding the supported historical range, running contiguous full-history studies, introducing additional markets/sessions, productionizing the calendar engine, or entering PAPER/LIVE.

## Dataset manifest contract

Every published dataset version is immutable and pinnable. Candidate fields:

- manifest schema version, dataset ID and immutable dataset version;
- creation timestamp, application Git SHA and dependency-lock hash;
- sorted source policy versions and source artifact/capture hashes;
- normalization, validation-rule, calendar, PIT-rule, taxonomy-mapping and corporate-action versions;
- coverage start/end, markets, statement scope and explicit restrictions;
- observation, excluded-observation and quarantine counts;
- known gaps and structured reason codes;
- research grade and publication state;
- canonical manifest SHA-256, excluding only the hash field itself.

Canonical serialization fixes field names, timestamp format, Unicode form, decimal representation, list ordering and null handling. Published dataset versions cannot be edited; corrections create a new version.

`BACKTEST_GRADE` is reserved until all completeness Gates required by that dataset scope are explicitly satisfied. Phase 2 bounded outputs normally remain `BOUNDED_RESEARCH` or `NOT_BACKTEST_GRADE`.

## ResearchRun contract

A ResearchRun pins the exact dataset manifest SHA/version together with calendar, PIT, taxonomy, action, code and dependency versions. Mutable aliases and `LATEST` references are prohibited as historical inputs:

```text
UNPINNED_LATEST_DATASET -> PROHIBITED
```

## Historical minimal metadata model

No database migration is part of the first implementation package. After pure contracts are accepted, a dedicated migration package may introduce only:

| Logical entity | Business key and semantics | Mutability / lineage | Primary indexes |
|---|---|---|---|
| `data_source_policy_versions` | `(source_key, policy_version)`; purpose, rights, validity, retention/purge policy | append-only version; superseding creates a new row | source + version unique; validity lookup |
| `ingestion_runs` | immutable run ID and sanitized request-set hash | lifecycle state may advance; terminal inputs immutable | source policy, started/finished, status |
| `raw_artifacts` | `(sha256, content_length)` payload identity | identity immutable; lifecycle/location state rights-controlled | SHA unique |
| `artifact_captures` | capture ID; run, resource/query hash, fetched time, artifact | append-only acquisition lineage | run, source/resource, fetched time |
| `validation_results` | `(subject, rule_id, rule_version, evaluated_at)` | append-only finding; no overwrite of prior evaluation | subject/disposition/severity/reason |
| `dataset_versions` | `(dataset_id, dataset_version)` and manifest hash | draft may be abandoned; published row immutable | dataset/version and manifest hash unique |
| `dataset_version_artifacts` | dataset version to capture/artifact relation | append-only before atomic publish; frozen afterward | both foreign-key directions |

Quarantine is represented by structured validation disposition and reason codes in the first schema; a separate quarantine table is added only if workflow requirements justify it. Dataset eligibility is derived through foreign-key lineage to captures and policy versions. Retention/purge processing must be able to find every dependent normalized object, dataset, cache and backup without storing credentials.

## Ordered work packages

| Package | Purpose | Exit condition |
|---|---|---|
| `P2-00` | This docs-only bounded entry and acceptance plan | reviewed PR; no implementation |
| `P2-01` | Dataset manifest and lineage **pure contracts** | deterministic models/hash/serialization and fail-closed unit tests |
| `P2-02` | Minimal metadata persistence | one Alembic migration, disposable-DB integrity and immutability tests |
| `P2-03` | Raw artifact identity/capture abstraction | temporary local fixture capture, dedupe, lineage and secret exclusion |
| `P2-04` | Validation/quarantine framework | versioned findings, disposition transitions and preserved evidence |
| `P2-05` | KRX Daily/Master bounded adapter | accepted by PR #29 for the documented success contract and bounded resources using synthetic fixtures/fake transport; no live API or broad collection |
| `P2-06` | KRX normalized observations and verified session manifest | raw-like nominal data, identity/status/session guardrails |
| `P2-07` | OpenDART receipt/content provenance adapter | append-only receipt, artifact and content-version lineage |
| `P2-08` | Financial normalized observations and PIT selection | bounded CFS/KRW mapping and conservative `available_at` |
| `P2-09` | Dataset publication and deterministic replay | P2-09A contract foundation accepted; P2-09B runtime/publication authority remains |
| `P2-10` | Synthetic/evidence-fixture research dataset acceptance | bounded dataset accepted without broad performance claim |

Each package is separately reviewed and must preserve Foundation CI. A package cannot silently activate the next one.

## P2-01 implementation closeout

The original planning baseline named `P2-01_DATASET_MANIFEST_AND_INGESTION_LINEAGE_CONTRACTS` as the first code package. It was implemented and accepted in PR #21; the bounded package remains storage-independent, migration-free and network-free.

Goal:

- establish typed, storage-independent contracts for source policy references, ingestion runs, raw artifact identity, validation disposition, quarantine reasons and dataset manifests;
- provide canonical serialization and SHA-256 helpers;
- reject missing policy/version metadata, secret-bearing fields, mutable latest references and unsupported grade promotion;
- avoid network transports, DB migrations and source-specific adapters.

Accepted implementation files from PR #21:

```text
core/market_data/__init__.py
core/market_data/contracts.py
core/market_data/canonical.py
tests/test_market_data_contracts.py
```

No dependency, `pyproject.toml` or lockfile change was required; Python standard library and existing Pydantic were sufficient, and the existing `core` wheel package configuration included the new package.

P2-01 DB scope: none. P2-02 now owns the accepted metadata persistence layer; the migration head is `0003_market_data_metadata` after PR #23 and the richman-dev non-production acceptance.

## P2-01 accepted evidence

```text
P2_01_IMPLEMENTATION=PASS
P2_01_DATASET_MANIFEST_CONTRACT=PASS
P2_01_LINEAGE_CONTRACT=PASS
P2_01_RIGHTS_CONTRACT=PASS
P2_01_VALIDATION_QUARANTINE_STRUCTURAL_CONTRACT=PASS
P2_01_PIT_FOUNDATION_CONTRACT=PASS
FOUNDATION_CI=PASS (Run 52)
PYTEST=PASS_108_TESTS
```

PR #21 was merged at `7191a51fd2d69af8f617bccebcb33eb106a4a9c5`. The accepted slice is migration-free and network-free; it does not include source ingestion, PIT selection, a validation/quarantine framework, or any production data adapter. At the time of the PR #21 closeout, `P2_FOUNDATION_READY` was not established and P2-04 had not yet started. Subsequent P2-02, P2-03 and P2-04 acceptance evidence is recorded below.

The P2-02 read-only implementation audit and bounded implementation were completed in PR #23, and P2-03 was implemented and accepted in PR #25. The P2-04 read-only implementation audit returned `READY`; P2-04 was subsequently implemented and merged in PR #27. P2-05 was accepted in PR #29, P2-06 in PR #31 and P2-07 in PR #33. At that historical closeout, `P2_08_READ_ONLY_IMPLEMENTATION_AUDIT` was next; P2-08 was subsequently accepted in PR #35. After P2-09A acceptance, `P2_09B_READ_ONLY_IMPLEMENTATION_AUDIT` became the next review; PR #39 later accepted P2-09B and P2-10 in the closeout below.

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
FOUNDATION_READY_AT_HISTORICAL_CLOSEOUT=NOT_YET
```

PR #23 adds the private `market_data` schema and exactly seven metadata tables through Alembic revision `0003_market_data_metadata`. The accepted non-production state has seven RLS-enabled tables, no policies, no client schema usage, unchanged `public.alembic_version` hardening, and zero application/source rows. P2-03 is accepted separately below. The P2-04 implementation and acceptance closeout were completed later in PR #27; this historical closeout did not start P2-04.

## P2-03 raw artifact capture acceptance closeout

P2-03 was implemented and accepted in PR #25. This section records the bounded implementation evidence; it does not start P2-04 or approve real source ingestion.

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

Accepted evidence includes `TemporaryLocalArtifactStore`, content-addressed object identity, physical same-byte deduplication with distinct capture events, deterministic request-set hashing, request membership and authoritative source-lineage validation, trusted current-rights evaluation, fail-closed rights checks before storage, atomic no-clobber installation, full SHA-256/length verification, object-first/database-second handling, allowed but untrusted orphan objects, prohibited dangling committed captures, idempotent exact retries, conflicting capture-ID rejection and prohibited secret-bearing request escape hatches.

Review fixes are accepted as `FINDING_A_CURRENT_RIGHTS_TIME=PASS` and `FINDING_B_REQUEST_SET_SOURCE_LINEAGE=PASS`. The physical layout is `objects/sha256/{sha256[0:2]}/{sha256}-{content_length}`. The implementation remains temporary, unencrypted, synthetic-only and non-durable. Real KRX/OpenDART payloads were not used. At the time of the PR #25 closeout, P2-04 had not started. The later PR #27 implementation and acceptance closeout are recorded below.

## P2-04 validation/quarantine acceptance closeout

P2-04 was implemented in PR #27 and accepted at the current Source of Truth. It is a source-agnostic, synthetic-only validation/quarantine framework; it does not implement KRX/OpenDART parsing, source adapters, normalization, Parquet generation or dataset publication.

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

The accepted implementation records explicit immutable `(rule_id, rule_version)` identity, rejects mutable version aliases, fingerprints a sorted rule set deterministically, persists one append-only finding per executed rule including `VALID`, and derives aggregate disposition with `REJECTED > QUARANTINED > VALID`. Severity and disposition remain orthogonal. The aggregate is not persisted separately.

The trusted current UTC operation clock evaluates rights before retry lookup, raw read, rule execution and finding insert. Raw bytes are read only through the verified `TemporaryLocalArtifactStore.read()` path. Missing or corrupt objects create sanitized reserved `framework.raw_integrity/p2-04-v1` rejections. A raw-integrity rejection is terminal for its evaluation token; repaired bytes require a new token, while the historical rejection remains append-only. Logical quarantine and rejection preserve raw bytes and capture lineage.

Finding IDs are deterministic UUID5 values. Exact retries verify and reuse immutable findings, partial or conflicting deterministic states fail closed, and all findings for one configured-rule execution commit in one transaction with rollback on failure. P2-04 persists no arbitrary observed summary/value, payload excerpt, exception text or generic JSON/details metadata. At the time of the P2-04 closeout, the next engineering review was `P2_05_READ_ONLY_IMPLEMENTATION_AUDIT`; P2-05 has since been accepted in PR #29.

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
PAPER_READY=NO
LIVE_READY=NO
P2_06_STATUS_AT_P2_05_CLOSEOUT=NOT_STARTED
NEXT_WORK_AT_P2_05_CLOSEOUT=P2_06_READ_ONLY_IMPLEMENTATION_AUDIT
```

The accepted adapter uses deterministic semantic request identity and one service with one explicit business date. It performs a write-free current-rights preflight before network activity and a second current-rights check before capture. Only a fake/injected `KrxTransport` is implemented; no real KRX HTTP transport or API call was made. Parsing is pinned to the documented `OutBlock_1` success envelope. Undocumented or error envelopes are not guessed and fail closed; the provider error envelope remains deferred.

The bounded resources are `kospi_security_master`, `kosdaq_security_master`, `kospi_daily_trading` and `kosdaq_daily_trading` under source key `krx_open_api`. The implementation preserves P2-04 KRX structural validation rules; retries transient failures only, with a two-attempt contract; caps responses at 1 MiB and rows at 10,000; and excludes raw/parsed payloads from diagnostic representations. It preserves logical raw/capture evidence and uses `source_revision=None` when unavailable. No real payload or source-specific live payload was used.

This paragraph records the P2-05 closeout state: acceptance was synthetic-fixture/fake-transport only. `P2_BOUNDED_INGEST_READY=NO` remains because P2-07 OpenDART and the real provider transport/storage path are not ready. P2-06 was not started at that historical closeout and was subsequently accepted in PR #31; see the P2-06 closeout below.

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
FINANCIAL_AVAILABLE_AT_IMPLEMENTED=false
P2_FOUNDATION_READY=PASS
P2_BOUNDED_INGEST_READY=NO
P2_PIT_DATASET_READY=NO
P2_RESEARCH_DATASET_READY=NO
MARKET_DATA_GATE=NO_GO
PAPER_READY=NO
LIVE_READY=NO
P2_07_STATUS_AT_P2_06_CLOSEOUT=NOT_STARTED
NEXT_WORK_AT_P2_06_CLOSEOUT=P2_07_READ_ONLY_IMPLEMENTATION_AUDIT
```

P2-06 accepts DB-authoritative P2-05 captures, exact request/resource/date binding, the exact P2-05 KRX validation rules with aggregate `VALID` only, and a current-rights recheck before the separate normalization raw read. Daily/Master values are strict typed `int`/`Decimal` data with no floats, locale coercion or imputation; source identifiers retain leading zeroes, Master source codes/names and par-value text remain distinct/lossless, and prices remain raw-like nominal values. Trade activity does not imply tradability: both traded and no-trade observations use `UNKNOWN`.

Complete Daily/Master snapshots require matching market/date and exact short-code sets. Semantic hashes exclude capture and evaluation IDs while retaining artifact, resource/date, rule, version and observation sensitivity. Session-date verification requires an authoritative non-empty Daily capture that passed validation; session time remains unverified unless separately evidenced. The immutable Asia/Seoul manifest contains only bounded regular, CSAT and year-opening evidence fixtures and fails closed on unknown dates, open times and gaps. See [Phase 2 Acceptance](ACCEPTANCE.md#p2-06-krx-normalizationsession-manifest-acceptance-closeout-2026-09-24) for the full accepted contract.

P2-06 uses synthetic/evidence fixtures and deterministic in-memory normalized representations. Financial `available_at`, financial PIT, adjusted prices, corporate actions, historical-universe completion, full historical calendar coverage, Parquet, normalized durable storage, dataset/ResearchRun publication, Factor/Ranking/Strategy, PAPER and LIVE remain deferred. Licensed provider raw storage and durable raw storage are not approved; encryption at rest is deferred. At the P2-06 closeout, P2-07 and its read-only audit were pending; PR #33 subsequently accepted P2-07 below. `P2_FOUNDATION_READY=PASS` does not change the bounded-ingest, PIT, research, market-data, PAPER or LIVE gates listed above.

## P2-07 OpenDART receipt/content provenance acceptance closeout — 2026-09-24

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
OPENDART_SOURCE_KEY=opendart_open_api
OPENDART_RESOURCES=disclosure_receipt_search,original_disclosure_document,receipt_financial_xbrl
REAL_OPENDART_HTTP_TRANSPORT_IMPLEMENTED=false
OPENDART_API_CALLED=false
REAL_OPENDART_PAYLOAD_USED=false
MIGRATION_CHANGED=false
CONFIG_CHANGED=false
DEPENDENCY_CHANGED=false
PYPROJECT_CHANGED=false
OPENDART_RCEPT_NO_WIRE_SPEC_DEBT=OPEN
WITHDRAWAL_CHAIN=NOT_PROVEN
WITHDRAWAL_EVIDENCE_DEBT=OPEN
P2_FOUNDATION_READY=PASS
P2_BOUNDED_INGEST_READY=NO
P2_PIT_DATASET_READY=NO
P2_RESEARCH_DATASET_READY=NO
FINANCIAL_PIT_GATE=CONDITIONAL_PASS
MARKET_DATA_GATE=NO_GO
PAPER_READY=NO
LIVE_READY=NO
P2_08_STATUS=NOT_STARTED
NEXT_WORK=P2_08_READ_ONLY_IMPLEMENTATION_AUDIT
NEXT_ENVIRONMENT=WORK
P2_08_IMPLEMENTATION_APPROVED=false
```

P2-07 records bounded, synthetic/evidence-fixture-only receipt discovery and receipt-linked content provenance using fake transport. It makes no OpenDART API call and uses no real provider payload. Discovery is limited to one exactly eight-digit `corp_code`, one `A001`/`A002`/`A003` detail type, at most 31 inclusive calendar dates, fixed `last_reprt_at=N`, `page_no=1`, `page_count=100`, one transport attempt, no pagination and no fetch-all history. Page/count mismatch or multiple pages produce `DISCOVERY_TRUNCATED` with no usable complete result; result `013` means bounded `NO_DATA` for that exact request only.

Discovery and content use separate immutable ingestion runs. Content fetch reloads and verifies the authoritative discovery capture, exact request hash and exact P2-07 validation; it checks current rights and verified-reads the raw discovery bytes before re-deriving the selected `rcept_no` and invoking synthetic content transport. `rcept_no` and `rcept_dt` remain independent; no timestamp or date is inferred. Full content-kind, provenance, drift, ZIP safety and storage rules are recorded in [Phase 2 Acceptance](ACCEPTANCE.md#p2-07-opendart-provenance-closeout). OpenDART wire-spec debt and withdrawal evidence debt remain open; `rm` is source evidence only, with no correction-parent or numeric-restatement inference.

P2-07 adds no receipt/content/correction-chain tables or migration and does not change configuration, dependencies or `pyproject.toml`. It does not implement financial period interpretation, financial semantic processing or financial `available_at`. At the P2-07 closeout, `P2_08_READ_ONLY_IMPLEMENTATION_AUDIT` was next; P2-08 was subsequently accepted in PR #35. P2-09A was later accepted as recorded below. After P2-09A acceptance, `P2_09B_READ_ONLY_IMPLEMENTATION_AUDIT` in `WORK` became the next review; PR #39 later accepted P2-09B and P2-10 in the closeout below.


## P2-09A dataset publication/replay contract acceptance closeout

Accepted implementation baseline: `main@8c8261c4a1318f89f3ecbe9efbf65a352017f1cf`

P2-09A was implemented in PR #37 and merged at `8c8261c4a1318f89f3ecbe9efbf65a352017f1cf` from implementation HEAD `2247ec18921d1f89f03075ac079a6449dd40cfbd`. Foundation CI Runs 96 (PR head) and 97 (merge commit) passed; backend pytest reported 492 passed, including PostgreSQL integration. Alembic check, wheel/sdist build, installed-wheel smoke and dependency audit passed. No migration, dependency or configuration change was made.

```text
P2_09A_DATASET_PUBLICATION_REPLAY_CONTRACTS=PASS
P2_09A_STATUS=PASS
P2_09A_ACCEPTANCE=PASS_WITH_FOLLOWUP
P2_09_STATUS=IN_PROGRESS
P2_09_OVERALL_COMPLETE=NO
P2_10_STATUS=NOT_STARTED
P2_FOUNDATION_READY=PASS
P2_BOUNDED_INGEST_READY=NO
P2_PIT_DATASET_READY=NO
P2_RESEARCH_DATASET_READY=NO
MARKET_DATA_GATE=NO_GO
PAPER_READY=NO
LIVE_READY=NO
NEXT_WORK=P2_09B_READ_ONLY_IMPLEMENTATION_AUDIT
```

P2-09A accepts a typed deterministic replay recipe (`p2-09-replay-v1`) referencing supported P2-06 KRX normalization/session and P2-08 Financial PIT contracts. The versioned manifest (`p2-09-v1`) uses strict canonical decoding and exact canonical byte round-trip. Dataset references are versioned; the declared grade is `NOT_BACKTEST_GRADE`. A contract field of `PUBLISHED` does not itself grant publication authority.

Materialization identity uses the versioned semantic projection (`p2-09-materialization-v1`) and deterministic SHA-256, with stable ordering and intended provenance-only fields outside the semantic hash. Semantic content changes alter identity. Decimal fields use `p2-09-decimal-identity-v1`: exact `Decimal.as_tuple()` sign/coefficient/exponent identity, independent of active context, scale-equivalent values canonicalized equally, distinct high-precision values preserved, deterministic signed-zero handling, and large/small exponents without fixed-point expansion.

P2-01 generic canonical serialization is unchanged. The P2-01 golden manifest hash regression passed within the full suite: `ccd9be4c5a9b3a01943e8e3fa50ada9c56b8effc821183accd64bd574f636d90`.

At the P2-09A closeout, P2-09A was contract-only and P2-09B was the next read-only audit. P2-09B runtime authority and the remaining contract follow-ups were subsequently accepted in the closeout below. See [Phase 2 Acceptance](ACCEPTANCE.md) for the full historical and current evidence.

## P2-09B / P2-10 implementation candidate submission snapshot on `feat/p2-09b-p2-10-phase2-completion`

Source baseline: `main@fe131421959667704208abd2730abffceb238eb0`. The statuses below are the submission-time candidate snapshot; the accepted outcome is recorded in the closeout section below.

```text
P2_09B_IMPLEMENTATION=PASS_LOCAL_CANDIDATE
P2_09B_STATUS=IN_PROGRESS_PENDING_FOUNDATION_CI_AND_ACCEPTANCE
P2_09_STATUS=IN_PROGRESS
P2_09_OVERALL_COMPLETE=NO
P2_10_IMPLEMENTATION=PASS_LOCAL_CANDIDATE
P2_10_STATUS=IN_PROGRESS_PENDING_FOUNDATION_CI_AND_ACCEPTANCE
MIGRATION=0004_p2_09_runtime
POSTGRESQL_INTEGRATION=NOT_RUN_NO_DISPOSABLE_DATABASE
P2_PIT_DATASET_READY=NO
P2_RESEARCH_DATASET_READY=NO
MARKET_DATA_GATE=NO_GO
PAPER_READY=NO
LIVE_READY=NO
NEXT_WORK=P2_09B_P2_10_FOUNDATION_CI_AND_ACCEPTANCE
```

### Publication runtime

`DatasetPublicationSpec` accepts only dataset identity, code/lock identity, a typed P2-09 replay recipe, coverage bounds, and required restriction/gap metadata. The publisher reads captures, ingestion runs, policies and validation findings from the DB repositories; it does not treat caller-built authority snapshots as authoritative. It locks the participating capture/run/policy rows, rechecks current rights, and forwards one SQLAlchemy connection through the accepted P2-06 KRX and P2-08 Financial PIT runtime paths. The DB transaction includes validation findings generated during replay, count/hash derivation, manifest creation and registry writes.

Counts derive from replay output: eligible KRX daily/master and Financial PIT/reconstruction observations count as observations; no-trade rows, ineligible PIT/reconstruction results and normalized facts rejected by the bounded taxonomy mapping count as excluded observations. Validation findings are recomputed and any non-`VALID` finding aborts publication; published quarantine count is therefore zero. Materialization identity uses the P2-09 exact Decimal contract. A supplied manifest is accepted only when capture/finding lineage, coverage, markets, counts and materialization SHA match the authoritative replay.

The recipe contract rejects duplicate input identities and any capture referenced more than once. Manifest contracts reject duplicate capture/finding references; materialization contracts reject duplicate logical KRX, PIT and reconstruction outputs. Migration `0004_p2_09_runtime` extends `dataset_versions` for P2-09 while retaining P2-01 row shape, stores canonical recipe bytes and digest, adds `dataset_version_findings`, records published identity, and protects published rows, lineage, captures, runs and findings from mutation. Publication inserts a draft row and moves it to `PUBLISHED` inside one transaction. Exact same-version retries reuse only the same semantic publication after current-rights revalidation; changed requests fail closed. A downgrade refuses to erase any P2-09 publication row.

### P2-10 bounded research fixture acceptance

Consumers require `PinnedDatasetRef` with an exact dataset version and manifest SHA-256. Replay reloads that registry version, checks its canonical bytes and lineage, resolves current rights, reruns the typed recipe and verifies the exact materialization/counts. The accepted fixture contract is explicitly `BOUNDED_RESEARCH`. Required restrictions and known gaps remain in both the published manifest and the acceptance result, including the temporary store, synthetic-only scope, bounded KRX session calendar, unsupported OFS/non-KRW, bounded taxonomy, unresolved withdrawal chain, unsupported Q4/discrete cash-flow reconstruction and incomplete historical KRX calendar. `latest`, `current`, `head` and `default` aliases are rejected. No Factor, Ranking, Strategy or backtest engine is added.

The integration test uses a disposable PostgreSQL database, inserts synthetic evidence fixtures, and covers publication, exact replay/pinning, current-rights revocation, idempotent/conflicting retries, fail-closed manifests, transaction rollback and DB immutability. It was not run locally because neither `TEST_DATABASE_URL` nor a local PostgreSQL service was available; Foundation CI must run it. Raw fixture bytes remain in a temporary artifact store, so exact replay also requires the corresponding fixture bytes to remain available to the supplied store.



## P2-09B / P2-10 accepted implementation closeout — 2026-09-25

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
IMPLEMENTATION_PR=39
IMPLEMENTATION_HEAD=b05092a7e30124d10d024e57342be9aad1a42d7a
FOUNDATION_CI=PASS_RUN_100
BACKEND_FOUNDATION=PASS
FRONTEND_FOUNDATION=PASS
PYTEST=PASS_496_TESTS
POSTGRESQL_PUBLICATION_INTEGRATION=PASS
MIGRATION=0004_p2_09_runtime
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

Foundation CI Run 100 used Python 3.12 and disposable PostgreSQL 17; `pytest` reported 496 passed and no skipped tests. The PostgreSQL publication integration test verified authoritative DB reload and rights revocation, replay-derived counts and materialization identity, exact-pinned replay, exact idempotency and conflicting retry rejection, failure rollback of replay-created validation findings with no registry row, P2-01 row compatibility, and immutability of published versions and linked capture/finding/run authority. Migration 0004 applied successfully, and Alembic detected no new operations after upgrade. Wheel/sdist build, installed-wheel smoke, repository guard, lint/format/type checks and dependency audits passed.

P2-09B resolves capture/run/policy/finding identities from PostgreSQL, rechecks current rights, replays accepted P2-06 and P2-08 paths, recomputes observations/exclusions/quarantine and materialization SHA, verifies manifest bindings, rejects duplicate replay/capture/finding/logical observation identities, and writes the immutable registry and lineage in one transaction. Exact retries reuse the same publication only after rights revalidation; conflicting retries fail closed.

P2-10 accepts only an exact `DatasetVersionRef` plus manifest SHA pin. It reloads and replays the published registry record, rechecks current rights, returns `BOUNDED_RESEARCH`, and preserves required restrictions and known gaps. It does not implement a ResearchRun, factors, ranking, strategy or backtest engine. The fixture result does not by itself promote PIT or research dataset readiness.

Phase 2 bounded implementation is complete, but `P2_BOUNDED_INGEST_READY=NO` because real provider transport and licensed/durable raw storage remain unapproved. `P2_PIT_DATASET_READY=NO` because no separately accepted PIT dataset asset meeting the complete bounded market/financial lineage criteria is designated ready; withdrawal-chain evidence remains unresolved. `P2_RESEARCH_DATASET_READY=NO` because no ResearchRun-bound dataset is accepted. `MARKET_DATA_GATE=NO_GO`, `PAPER_READY=NO` and `LIVE_READY=NO` remain closed. Phase 3 remains `NOT_STARTED`; its next candidate is a separate read-only Universe implementation audit.
## Historical first-package test scope

The following list is the original planning test boundary. The accepted P2-01 implementation is limited to pure contract, canonicalization, hashing, rights and structural-lineage tests; PIT selection behavior and source-specific validation remain deferred.

- deterministic canonical serialization and hash;
- same bytes produce the same raw identity; changed bytes produce a different identity;
- credential/header fields cannot enter request identity, manifest or safe logs;
- source policy and rule versions are mandatory;
- invalid/expired rights deny eligibility;
- published dataset versions are immutable;
- quarantine retains artifact/capture lineage;
- unverified session prevents `available_at`;
- a future filing correction cannot alter an earlier PIT selection fixture;
- `LATEST` or unpinned dataset input is rejected;
- existing lint, formatting, strict mypy, pytest, build, repository guard and Foundation CI remain green.

Migration upgrade/current/check and disposable-DB integration become mandatory in `P2-02`, not in the migration-free first package.

## Acceptance levels

| Level | Required evidence | Does not mean |
|---|---|---|
| `P2_FOUNDATION_READY` | P2-01 through P2-04: contracts, persistence, artifact capture, validation/quarantine, rights fail-closed | source coverage or Market Data PASS |
| `P2_BOUNDED_INGEST_READY` | approved adapters reproducibly ingest bounded fixtures with lineage | bulk/history completeness |
| `P2_PIT_DATASET_READY` | bounded market/financial observations publish with verified PIT eligibility | broad taxonomy/calendar/action approval |
| `P2_RESEARCH_DATASET_READY` | an explicitly restricted manifest replays deterministically and can feed research scaffolding | `BACKTEST_GRADE`, PAPER or LIVE readiness |

All levels require exact code/data/policy versions and Foundation CI. None promotes `MARKET_DATA_GATE`, `PAPER_READY`, or `LIVE_READY`.

## Historical planning contract review verdict

The following values are retained as the historical pre-implementation planning verdict. Current implementation evidence is recorded above.

```text
DATASET_MANIFEST_CONTRACT=PASS_CANDIDATE
LINEAGE_CONTRACT=PASS_CANDIDATE
RIGHTS_PROPAGATION_CONTRACT=PASS_CANDIDATE
VALIDATION_QUARANTINE_CONTRACT=PASS_CANDIDATE
PIT_CONTRACT=PASS_CANDIDATE
```

These were historical planning verdicts. The accepted implementation and executable acceptance evidence are recorded in the P2-01 through P2-04 closeouts above.
