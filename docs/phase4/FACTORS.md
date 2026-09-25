# Phase 4 — Raw Factors

Status: implementation rework required after acceptance review
Acceptance baseline: `main@6bd905d5252c69427226b42dded7cb1f40ae3a26`
PR: #41 (open; not merged)
Implementation HEAD reviewed: `a7437530874f546bd343c6cadf1e37cd9b158665`
Foundation CI: Run #109 — PASS; Phase 4 acceptance — FAIL

```text
PHASE_4_FACTORS_IMPLEMENTATION=REWORK_REQUIRED
PHASE_4_FACTORS_ACCEPTANCE=FAIL
PHASE_4_FACTORS_STATUS=IN_PROGRESS
PHASE_4_STATUS=IN_PROGRESS
PHASE_4_IMPLEMENTATION_COMPLETE=NO
P2_RESEARCH_DATASET_READY=YES
RESEARCH_DATASET_SCOPE=EXACT_PINNED_SYNTHETIC_EVIDENCE_BOUNDED_RESEARCH
P2_PIT_DATASET_READY=NO
P2_BOUNDED_INGEST_READY=NO
MARKET_DATA_GATE=NO_GO
PAPER_READY=NO
LIVE_READY=NO
NEXT_WORK=PHASE_4_REWORK
```

## Contract and authority

The public entry point is `build_factor_snapshot(engine, store, research_run_id, factor_set=FACTOR_SET_V1)`. It accepts no caller-supplied security list, Universe object, materialization, source row, or observation list. It requires a persisted `ResearchRunInputPin` and resolves that row from PostgreSQL.

For each build, the implementation verifies the persisted input-pin digest, exact dataset/version/manifest, exact published Universe ID/version/date/hash, and the ResearchRun-to-Universe binding. It replays the dataset on the same transaction connection using `replay_published_dataset`, which rechecks current source rights. The exact persisted Universe definition is decoded, the accepted Phase 3 derivation is rerun, and every stored decision and evidence hash is compared with the replay. A different dataset, date, Universe, mutable alias, missing pin, changed persisted evidence, or denied current rights fails closed.

Only `UniverseDecisionStatus.INCLUDED` decisions produce factors. Every included member must have exact, non-negative integer market-cap, trading-value, and volume evidence. Missing values fail the full build; there is no row drop or imputation. Excluded members produce no observations. The expected included security set must exactly equal the observed security set, with all three factors present for each included security.

## FactorSet v1

`FACTOR_SET_V1` contains exactly these raw identity calculations:

| Factor ID | Source evidence | Representation | Unit |
|---|---|---|---|
| `SIZE_MARKET_CAP_RAW` | `UniverseDecisionEvidence.market_cap` | Exact non-negative integer | KRW |
| `LIQUIDITY_TRADING_VALUE_RAW` | `UniverseDecisionEvidence.trading_value` | Exact non-negative integer | KRW |
| `ACTIVITY_VOLUME_RAW` | `UniverseDecisionEvidence.volume` | Exact non-negative integer | Shares |

Each definition pins a factor version, source metric, unit, integer semantics, and calculation version. A `FactorSetDefinition` has its own ID/version, calculation-contract version, and canonical SHA-256. The v1 API does not assign a direction, preference, rank, percentile, or score to any raw value.

## Observation provenance and identity

Each `FactorObservation` records the as-of date, market and security identifiers, factor ID/version/definition digest, source metric and exact integer value, ResearchRun ID and input-pin digest, Universe ID/version/hash, Universe decision digest, and source evidence digest. Its SHA-256 is over the canonical observation contract; the database stores the complete canonical observation bytes as well as queryable identity/provenance columns.

The `FactorSnapshot` identity includes the Phase 4 contract version, ResearchRun ID and exact input-pin SHA, dataset/version/manifest pin, exact Universe reference/hash/date, FactorSet SHA, and sorted observation SHA values. Observation and snapshot hashes omit timestamps and processing order. Changing the run pin, Universe, factor definition/version, source metric value, or included set changes semantic identity; reordering input decisions does not.

Factor values are Python integers and reject booleans and floats. No float conversion, approximate decimal, or `Decimal.normalize()` is used. PostgreSQL stores each integer as canonical non-negative decimal text, preserving arbitrarily large source integers without a signed 64-bit cap or lossy conversion. Ratios and financial decimals require a separate exact numeric contract in a later phase.

## Persistence and publication

Migration `0006_phase4_factors` adds `factor_snapshots` and `factor_observations`. Snapshot rows bind through composite foreign keys to the exact ResearchRun input pin and exact Universe dataset/date/hash. Each observation binds to its snapshot identity and exact Universe decision/evidence hashes. The snapshot stores the canonical FactorSet definition and semantic SHA; observations store exact values, hashes, provenance, and canonical bytes.

Publication writes the draft snapshot, all observations, and published state in one database transaction. A database guard checks the observation count before publication. Any replay, validation, or insert failure rolls the transaction back. Published snapshots and their observations reject updates and deletes. Retrying the same ResearchRun and FactorSet replays authority and reuses the exact identity; a different semantic result under the same ResearchRun/FactorSet ID/version fails closed.

## Deferred scope and Phase 5 boundary

`MOMENTUM_STATUS=DEFERRED_CORPORATE_ACTION_AND_ADJUSTED_PRICE_EVIDENCE`. Raw close history is not a valid substitute for adjusted prices and corporate-action authority, so no momentum factor or historical-close calculation is exposed.

`VALUE_FACTOR_STATUS=DEFERRED_CANONICAL_ISSUER_MAPPING` and `QUALITY_FACTOR_STATUS=DEFERRED_CANONICAL_ISSUER_MAPPING`. No financial fact is joined to a KRX security by name, short code, standard code, or guessed corporation code. These factors require a versioned authoritative issuer mapping.

Cross-sectional normalization, percentile, z-score, winsorization, composite score, ranking, weighting, portfolio construction, and backtesting remain outside Phase 4. They are downstream work, beginning with the Phase 5 Ranking contract.

## CI evidence and acceptance finding

```text
FOUNDATION_CI_RUN=109
CI_HEAD=a7437530874f546bd343c6cadf1e37cd9b158665
PHASE_4_FACTORS_ACCEPTANCE=FAIL
BACKEND_FOUNDATION=PASS
FRONTEND_FOUNDATION=PASS
PYTEST=518_PASSED_0_SKIPPED
POSTGRES_FACTOR_INTEGRATION=PASS
MIGRATION_0006=PASS
ALEMBIC_CHECK=PASS_NO_NEW_OPERATIONS
WHEEL_SDIST_BUILD=PASS
BUILT_WHEEL_SMOKE=PASS
DEPENDENCY_AUDIT=PASS
RUFF_CHECK=PASS
RUFF_FORMAT=PASS
MYPY=PASS
REPOSITORY_GUARD=PASS
```

Run #109 executed disposable PostgreSQL: 518 passed, no skips. Migration 0006, Alembic check, wheel/sdist build, installed-wheel smoke, dependency audits, repository guard, and Frontend foundation passed. Run #108's reused Universe fixture ID was corrected by a test-only change.

Acceptance nevertheless fails because `FactorSetDefinition.model_copy(update=...)` can create an instance with an incomplete factors tuple without running Pydantic validators. The public `build_factor_snapshot` checks only `isinstance(factor_set, FactorSetDefinition)` and then derives from the supplied tuple. A copied one-factor set can therefore be persisted under the normal factor-set ID/version, bypassing exact v1 coverage. Rework must revalidate the factor set at the public boundary and test incomplete copied sets fail before any write. This is an implementation contract blocker; CI passing does not close it.

Local checks were 403 passed and 115 PostgreSQL-gated skips; CI, not that local run, is the PostgreSQL evidence. No real KRX/OpenDART payload or shared Supabase mutation was used. The previously accepted `P2_RESEARCH_DATASET_READY=YES` remains bounded synthetic/evidence research; PIT, provider ingestion, Market Data, PAPER, and LIVE gates remain closed.
