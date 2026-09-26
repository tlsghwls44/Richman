# Phase 7 Sector Composition and Breadth Regime

Status: ACCEPTED — bounded point-in-time descriptive research snapshot.

```text
PHASE_7_SECTOR_REGIME_IMPLEMENTATION=PASS
PHASE_7_SECTOR_REGIME_ACCEPTANCE=PASS
PHASE_7_SECTOR_REGIME_STATUS=PASS
PHASE_7_STATUS=PASS
PHASE_7_IMPLEMENTATION_COMPLETE=YES
PR=44
IMPLEMENTATION_HEAD=104637bb05a8c8b9f1433ee1436e98ba9609964d
FOUNDATION_CI=PASS_RUN_126
PYTEST=PASS_579_TESTS_3_WARNINGS
POSTGRES_SECTOR_REGIME_INTEGRATION=PASS
MIGRATION_0009=PASS
ALEMBIC_CHECK=PASS_NO_NEW_UPGRADE_OPERATIONS
RESULT_GRADE=BOUNDED_SECTOR_REGIME_RESEARCH
P2_RESEARCH_DATASET_READY=YES
P2_PIT_DATASET_READY=NO
P2_BOUNDED_INGEST_READY=NO
MARKET_DATA_GATE=NO_GO
BACKTEST_GRADE_READY=NO
PAPER_READY=NO
LIVE_READY=NO
NEXT_WORK=PHASE_8_PORTFOLIO_BOUNDED_IMPLEMENTATION
```

## Scope and grade

Phase 7 builds `BOUNDED_SECTOR_REGIME_RESEARCH` from one exact persisted Ranking snapshot. It records point-in-time source-sector composition and a bounded source-breadth classification. It does not create an industry taxonomy, portfolio exposure, market timing model, expected-return estimate, or alpha signal.

## Authority and point-in-time rules

The public entry point accepts a `ranking_snapshot_sha256` and a `SectorRegimeDefinition`. It resolves the published Ranking from PostgreSQL, reloads its ResearchRun input pin, reconstructs and verifies the exact Factor and Universe chain, replays the pinned dataset, and rechecks current source rights. Security lists, labels, Daily/Master rows, counts, exposures, or a result cannot be injected by the caller.

For Ranking date `T`, every used KRX Daily result must have `requested_business_date = T` and each used Daily row must have `session_date = T`. Every used KRX Master result must have `requested_business_date = T`. Missing or duplicate evidence, mismatched security identity, a missing source label, a missing `previous_day_difference`, or an unexpected `NO_TRADE` ranked member fails closed. No current Master list is backfilled over an older date.

## Sector assignment and composition

`KrxMasterObservation.source_sector_label` is kept as opaque provider text. Equality and grouping use the exact source string; the system does not trim, normalize, fuzzy-match, infer from names, or map to GICS/KSIC. Existing KRX source validation still rejects blank labels.

Every exact Ranking entry must have one `SectorAssignment`, with its Ranking entry SHA, exact Master capture/content identity, row-evidence SHA, date, market, codes, and unchanged source label. Assignment security keys must exactly equal the Ranking member keys.

`RANKING_MEMBER_SHARE_V1` assigns each Ranking member an equal research weight of `1/N`. A source-label share is `label member count / N`; arithmetic uses reduced exact rationals, and all shares must sum to `1/1`. This is `RANKING_COMPOSITION_EXPOSURE`, not portfolio sector exposure.

`max_sector_member_share` is pinned in the versioned definition. A label is `ABOVE_THRESHOLD` only when its exact share is strictly greater than the threshold; equality is `AT_OR_BELOW_THRESHOLD`. The default fixture value `1/2` is a bounded research policy, not an empirically optimized threshold.

## Source breadth regime

For every Ranking member, Phase 7 reads only exact-date `KrxDailyObservation.previous_day_difference`:

* `> 0`: `ADVANCING`
* `= 0`: `UNCHANGED`
* `< 0`: `DECLINING`

The three counts must sum to `N`, with exact Ranked-member coverage. Net breadth is `(advancing_count - declining_count) / N`, stored as a signed reduced rational. No float, close-to-close return, or adjusted return is calculated.

`SOURCE_BREADTH_THRESHOLD_V1` pins exact thresholds satisfying `-1 <= negative < positive <= 1`:

* `net breadth >= positive threshold`: `POSITIVE_BREADTH`
* `net breadth <= negative threshold`: `NEGATIVE_BREADTH`
* otherwise: `MIXED_BREADTH`

The default fixture thresholds are `+1/3` and `-1/3`. They classify this source-breadth heuristic only. They do not mean bull/bear market, risk-on/risk-off, recession, volatility regime, expected return, or a timing signal.

## Identity and persistence

Snapshot identity binds the exact Ranking SHA, ResearchRun/input-pin, dataset/version, and Universe lineage; date; full definition and version hashes; source labels; Master and Daily capture/content/evidence hashes; every assignment and breadth observation; exact shares, thresholds, counts, and classification. The Ranking SHA binds its exact dataset manifest; the snapshot also persists the manifest and materialization identities for lineage lookup. Per-row evidence hashes use only that exact-date capture and row, so later-date row changes do not enter the old snapshot identity. Canonical sorting makes input and database retrieval order irrelevant. Runtime timestamps do not enter semantic identity.

Migration `0009_phase7_sector_regime` adds immutable snapshot, assignment, exposure, and breadth-observation tables. Foreign keys bind the result to the exact Ranking and each child row to its exact RankingEntry. Publication inserts parent and all child evidence in one transaction; database guards reject incomplete publication and any mutation of published rows. A matching Ranking/definition retry reuses the publication; a semantic conflict fails closed. Current rights are checked again before replay/build, including retries.

## Acceptance evidence — 2026-09-26

PR #44 accepted the bounded Phase 7 implementation at `104637bb05a8c8b9f1433ee1436e98ba9609964d`. Foundation CI Run #126 passed on that implementation head: Backend and Frontend jobs passed; Python 3.12 pytest reported 579 passed with 3 warnings and no skips. Disposable PostgreSQL ran migration 0009 and the Sector/Regime publication integration, including exact Ranking authority, current-rights recheck, complete assignment/exposure/breadth persistence, exact retry, conflict rejection, immutability, incomplete-publication rejection, and rollback without partial records. Alembic check found no new upgrade operations.

Acceptance confirms exact-date Ranking/Daily/Master binding, source-sector-only assignment authority, complete member coverage, exact rational exposure and breadth policy, deterministic historical identity, and pre-database definition revalidation. Migration metadata matched the migration schema. The docs closeout changes only README, roadmap, and this Phase 7 document.

## Phase 8 boundary

Phase 8 may pin a `sector_regime_snapshot_sha256` as research provenance and inspect the preserved source labels, composition shares, thresholds, evidence hashes, and breadth classification. It must continue to treat this result as bounded descriptive evidence. Portfolio weights, rebalancing, market timing, strategy tuning, paper trading, and live trading are outside this contract.

## Readiness and limitations

The result grade remains `BOUNDED_SECTOR_REGIME_RESEARCH`. Phase 7 does not establish canonical industry taxonomy, portfolio exposure, bull/bear or risk-on/risk-off prediction, market timing, complete PIT coverage, bounded ingestion readiness, a performance result, or readiness for paper/live trading. The project gates remain `P2_RESEARCH_DATASET_READY=YES` only for `EXACT_PINNED_SYNTHETIC_EVIDENCE_BOUNDED_RESEARCH`, `P2_PIT_DATASET_READY=NO`, `P2_BOUNDED_INGEST_READY=NO`, `MARKET_DATA_GATE=NO_GO`, `BACKTEST_GRADE_READY=NO`, `PAPER_READY=NO`, and `LIVE_READY=NO`. Next work: `PHASE_8_PORTFOLIO_BOUNDED_IMPLEMENTATION`.
