# Phase 2 Bounded Market Data Acceptance

Status: P2_02_ACCEPTED / FOUNDATION_NOT_READY  
Planning baseline: `main@9ecb8a006e7416679e774c79342d6b2672b28abd`  
Current SoT: `main@bab7c3e72a4106b82061b2bfdea8949141527f25`

This document defines acceptance for the bounded Phase 2 Market Data implementation. P2-01 and P2-02 are accepted, but P2_FOUNDATION_READY is not yet achieved and the global Market Data Gate is not promoted.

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
P2_01_IMPLEMENTATION=PASS
P2_02_METADATA_PERSISTENCE=PASS
P2_FOUNDATION_READY=NOT_YET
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

Current status: `NOT_YET`. P2-01 and P2-02 are accepted; P2-03 and P2-04 remain required before foundation readiness.

### P2_BOUNDED_INGEST_READY

Required:

- separately approved KRX/OpenDART bounded adapters;
- exact source service/resource and sanitized request identity;
- reproducible fixture capture without credential or raw payload in Git;
- count/schema/identity/rights validation and structured rejection;
- no broad collection or coverage claim.

Current status: `NOT_STARTED`.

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
| P2-03 raw artifact capture | `NOT_STARTED` | immutability, dedupe, rights and secret exclusion |
| P2-04 validation/quarantine | `NOT_STARTED` | versioned findings and preserved lineage |
| P2-05 KRX bounded adapter | `NOT_STARTED` | separate API/fixture approval and market restrictions |
| P2-06 KRX normalization/session manifest | `NOT_STARTED` | separate bounded normalization and session evidence |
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

P2-01 does not establish `P2_FOUNDATION_READY`; P2-03 and P2-04 remain `NOT_STARTED`. P2-02 is accepted separately below. The next engineering step is `P2_03_READ_ONLY_IMPLEMENTATION_AUDIT`, not P2-03 implementation. No later work package starts automatically.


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
P2_FOUNDATION_READY=NOT_YET
```

The accepted migration created the private `market_data` schema and the seven metadata tables. Lineage uses restrictive foreign keys with no cascade deletion; `public.alembic_version` remains RLS-hardened and unchanged. No source, market or financial rows were inserted. P2-03 remains `NOT_STARTED`; the next work is `P2_03_READ_ONLY_IMPLEMENTATION_AUDIT`.
