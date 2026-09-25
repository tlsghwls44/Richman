# Phase 5 Ranking

## Status and scope

Phase 5 v1 is a bounded research ranking over the exact Phase 4 raw factors:

- `SIZE_MARKET_CAP_RAW`
- `LIQUIDITY_TRADING_VALUE_RAW`
- `ACTIVITY_VOLUME_RAW`

The ranking policy is not an empirical alpha claim or a return forecast. Phase 5 acceptance is complete on Foundation CI Run #117; a pass does not make the research fixture backtest-grade.

```text
PHASE_5_RANKING_IMPLEMENTATION=PASS
PHASE_5_RANKING_ACCEPTANCE=PASS
PHASE_5_RANKING_STATUS=PASS
PHASE_5_STATUS=PASS
PHASE_5_IMPLEMENTATION_COMPLETE=YES
PR #42=ACCEPTED
CI_HEAD=3d741086b000028de8e0d0f916933f1889ba212e
FOUNDATION_CI=PASS_RUN_117
PYTEST=PASS_535_TESTS_NO_SKIPS
POSTGRES_RANKING_INTEGRATION=PASS
MIGRATION_0007=PASS
ALEMBIC_CHECK=PASS
NEXT_WORK=PHASE_6_BACKTESTING_BOUNDED_IMPLEMENTATION
```

## Input authority and provenance

The public builder accepts a SQLAlchemy engine, the existing temporary artifact store, a `research_run_id`, and a versioned `RankingDefinition`. It accepts no caller security list, factor rows, `FactorSnapshot`, normalized score, or ranking entry.

The builder resolves the persisted ResearchRun input pin and requires an already published Phase 4 `FactorSnapshot` for the exact v1 FactorSet. It replays the pinned dataset through the accepted P2-09 authority path to recheck current rights, reconstructs the exact pinned Universe, derives the expected raw factors, and compares the result to the immutable persisted FactorSnapshot and observations. The Ranking identity retains the input-pin SHA, FactorSnapshot SHA, dataset/manifest pin, Universe ID/version/date/SHA, and source FactorObservation SHAs.

Caller-supplied `RankingDefinition` values are reconstructed from Python data and validated again before the database transaction begins. Nested factor directions, identities, versions, and integer weights therefore pass fresh validation at the public boundary.

## Definition v1

`RankingDefinition` pins the exact Phase 4 FactorSet identity and SHA, normalization and singleton policy versions, tie policy, missing policy, factor direction, and integer weight for each factor. All three directions are `HIGHER_IS_BETTER`. This direction is a ranking-policy choice only.

The default ranking is `bounded-research-equal-weight` version `v1`, with weight `1` for each factor. Custom positive integer weights are included in the versioned definition digest and change Ranking identity. Booleans and floating-point values are not accepted as weights.

## Exact cross-sectional normalization

`PERCENTILE_MIDRANK_V1` ranks each factor independently over the complete included security set. For a security with raw value `x`, let `L` be the number of securities with a strictly lower value, `E` the number tied at `x`, and `N` the number of included securities. When `N > 1`, the exact score is:

```text
(2 × L + E) / (2 × N)
```

Equal raw values always receive equal scores. Security codes do not break factor ties. For a one-security cross-section, the versioned `SINGLETON_SCORE_HALF_V1` policy assigns `1/2` to every factor.

Normalized scores use `ExactRationalScore`: integer numerator, positive integer denominator, reduced canonical form, and a value from zero through one. Equivalent forms such as `2/4` canonicalize to `1/2`. Ranking calculations use Python integer and rational arithmetic; no float or approximate decimal is used.

## Missing coverage, contributions, and composite score

`FAIL_CLOSED` applies to every included security. Each must have exactly one observation for each of the three v1 factors. An incomplete persisted snapshot, missing factor, empty ranking universe, duplicate observation, or duplicate contribution fails the complete Ranking build. There is no dropping, imputation, or zero substitution.

Each entry stores a factor contribution with factor ID/version/definition SHA, raw integer value, normalized exact score, direction, exact positive integer weight, exact weighted contribution, and source FactorObservation SHA. For factor `f`:

```text
contribution[f] = normalized_score[f] × integer_weight[f]
composite_score = sum(contribution[f] for all three factors)
```

The contract validates the contribution multiplication and the exact equality between contribution sum and composite score. `RankingEntry` and `RankingSnapshot` identities include these explainable values and provenance.

## Final ordering and identity

Entries sort by composite score descending. `COMPETITION_RANK_V1` assigns the same rank to equal composite scores, with gaps after ties (for example `1, 1, 3`). Canonical entry serialization separately sorts by `(market, short_code)` so input processing order never assigns different ranks or changes bytes.

The ranking snapshot SHA covers the exact ResearchRun pin, exact FactorSnapshot SHA, dataset and Universe/date provenance, full RankingDefinition and its hash, normalization/singleton/tie/missing policies, normalized scores, contributions, composite scores, and ranks. It excludes runtime timestamps and processing order.

## Persistence and Phase 6 boundary

Migration `0007_phase5_ranking` adds `ranking_snapshots`, `ranking_entries`, and `ranking_factor_contributions`. Snapshot records bind by foreign key to the exact Phase 4 FactorSnapshot, FactorSet SHA, ResearchRun pin, and Universe/date identity. Arbitrary integers and rational parts persist as canonical decimal text. Entry and contribution records also retain canonical bytes and SHA-256 identities.

Snapshot, entries, and contributions publish in one PostgreSQL transaction. An exact same-run/same-definition retry verifies and reuses the existing immutable result. A conflicting result under the same logical ranking key fails closed. Database triggers reject mutation after publication and prevent children from being written outside the draft publication transaction.

Phase 5 stops at Ranking. Phase 6 may pin this exact Ranking snapshot for backtesting; this implementation adds no simulator, portfolio construction, transaction cost model, historical optimization, strategy signal, broker, PAPER, or LIVE behavior.

## Readiness

```text
P2_RESEARCH_DATASET_READY=YES
RESEARCH_DATASET_SCOPE=EXACT_PINNED_SYNTHETIC_EVIDENCE_BOUNDED_RESEARCH
P2_PIT_DATASET_READY=NO
P2_BOUNDED_INGEST_READY=NO
MARKET_DATA_GATE=NO_GO
PAPER_READY=NO
LIVE_READY=NO
```
