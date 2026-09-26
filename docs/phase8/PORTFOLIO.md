# Phase 8 Portfolio

## Status

```text
PHASE_8_PORTFOLIO_IMPLEMENTATION=PASS
PHASE_8_PORTFOLIO_ACCEPTANCE=PASS
PHASE_8_PORTFOLIO_STATUS=PASS
PHASE_8_STATUS=PASS
PHASE_8_IMPLEMENTATION_COMPLETE=YES
PHASE_8_CANONICAL_DECODE_BLOCKER=RESOLVED
PR=45
IMPLEMENTATION_HEAD=55f09978dcbba176fc5a3a1e8ef824b5fb1a9400
INITIAL_FOUNDATION_CI=RUN_130_FAIL_RESOLVED
FOUNDATION_CI=PASS_RUN_131
PYTEST=598_PASSED_0_SKIPPED_3_WARNINGS
POSTGRES_INTEGRATION=PASS
MIGRATION=0010_phase8_portfolio_UNCHANGED
ALEMBIC_CHECK=PASS_NO_NEW_UPGRADE_OPERATIONS
P2_RESEARCH_DATASET_READY=YES
P2_PIT_DATASET_READY=NO
P2_BOUNDED_INGEST_READY=NO
MARKET_DATA_GATE=NO_GO
BACKTEST_GRADE_READY=NO
PAPER_READY=NO
LIVE_READY=NO
```

The accepted implementation builds an immutable, exact integer target portfolio from a persisted Phase 5 Ranking and its exact Phase 7 Sector/Regime snapshot. Foundation CI Run #131 accepted the implementation with disposable PostgreSQL; Phase 8 remains a bounded research Portfolio package.

## Authority and price reference

`build_portfolio_snapshot` accepts only an SQLAlchemy engine, the accepted artifact store, exact `ranking_snapshot_sha256` and `sector_regime_snapshot_sha256` references, a `PortfolioDefinition`, and an optional exact `previous_portfolio_snapshot_sha256`. It reloads and replays the published Ranking's pinned ResearchRun/Factor/Universe dataset, rechecks current source rights, reconstructs the Sector/Regime result from that same replay, and compares it with the exact published snapshot. The Ranking and Sector/Regime SHA and `as_of_date` must match.

For signal date `T`, `SIGNAL_DATE_CLOSE_REFERENCE_V1` uses the exact KRX Daily CLOSE requested for `T` whose normalized row also has `session_date = T`. The evidence is tied to the replayed manifest, materialization, capture and row. Every selected security and every previous holding needs its own current `T` close. Missing, stale-only, future-only, duplicate, `NO_TRADE`, invalid-state, or non-positive-close evidence fails closed. Previous stored prices are never reused to mark equity.

The close is a valuation and target-construction reference. It does not represent a same-day execution price or fill. No `T+1 OPEN`, broker fill, market session guarantee, or execution claim is made.

## Definition and deterministic construction

`PortfolioDefinition` versions `portfolio_id`/`portfolio_version`, selection `TOP_K_INCLUDE_ALL_TIES_V1`, initial KRW cash, minimum cash reserve, exact rational single-name/sector/turnover caps, allocation `EQUAL_SELECTED_NOTIONAL_V1`, integerization `FLOOR_TARGET_NOTIONAL_V1`, reference price, capital and turnover policies, and result grade. Monetary inputs are strict non-negative integer KRW values (initial cash is positive); weights and turnover are reduced exact rationals. Floats are rejected.

All public definition values are freshly reconstructed and validated before database access, including nested models copied with `model_copy(update=...)`. Static defects such as zero cash, an invalid `top_k`, negative turnover, a weight over one, an invalid policy or result grade, or a reserve at least as large as initial cash are rejected before SQL.

Selection includes every persisted Ranking entry with `rank <= top_k`, including all cutoff ties. An empty selection fails. Genesis equity is `initial_cash_krw`. Successor equity is exact prior cash plus every prior integer holding marked at its exact current `T` close. Investable budget is equity less the minimum reserve; reserve must be below current equity.

With `N` selected securities, ideal notional is exactly `investable_budget / N`. Each target quantity is `floor(ideal_notional / reference_close)`. A selected member that floors to zero fails; the builder never silently drops it. Quantities are non-negative integers, and holdings plus ending cash equal pretrade equity exactly. Residual cash remains explicit state and must meet the reserve.

## Constraints and turnover

Realized holding weight is `quantity × T close / pretrade equity`; cash weight is `ending cash / pretrade equity`. These reduced rationals sum to exactly one. Each name must meet `max_single_name_weight`. Source-sector exposure groups only by the untouched Phase 7 `source_sector_label`; each sector's exact realized weight must meet `max_sector_weight`. These opaque source labels are not converted to GICS, KSIC, or another canonical taxonomy.

Turnover is `sum(abs(target_quantity - current_quantity) × T close) / pretrade equity`, under `GROSS_TRADE_NOTIONAL_OVER_EQUITY_V1`. Genesis uses zero prior quantities and the configured initial cash, so it follows the same formula. Equality to the turnover cap passes. Any cap violation fails closed. v1 performs no greedy redistribution, reweighting, or optimization: equal ideal notional, integer floor, then validate.

## Result, identity, and persistence

`PortfolioSnapshot` preserves both exact authority SHAs, previous Portfolio SHA when present, date and dataset lineage, full Definition and hash, current reference-price evidence, holdings, target quantities, holding/sector/cash realized weights, deltas, equity/cash accounting, exact gross notional and turnover, constraint summary, and `BOUNDED_RESEARCH_PORTFOLIO` grade. Each holding retains market/code identity, signal rank, exact source `RankingEntry` SHA, opaque source-sector label, exact `SectorAssignment` SHA, exact close evidence, quantity, value, realized weight, and child SHA.

`PortfolioRebalanceDelta` describes only `current_quantity`, `target_quantity`, and signed `quantity_delta` for each security in the union of previous and target holdings. It also binds the current T reference price and absolute delta notional. Positive means an increased target quantity, negative a reduced target quantity, and zero unchanged. It is a desired quantity transition, not a BUY/SELL order or broker command.

Snapshot identity binds the exact Ranking and Sector/Regime SHAs, prior Portfolio SHA, complete versioned Definition, date and replayed price evidence, quantities, holdings/cash and weights, source-sector aggregation, deltas, turnover, constraints, and result grade. Canonical sorting makes input/retrieval order irrelevant; runtime timestamps are excluded.

Migration `0010_phase8_portfolio` adds `portfolio_snapshots`, `portfolio_holdings`, and `portfolio_rebalance_deltas`. Foreign keys bind the snapshot to exact Ranking/Sector/date authority, successors to their prior snapshot, holdings to exact Ranking entries and Sector assignments, and prior delta quantities to prior persisted holdings when present. Parent and children publish in one transaction. A database trigger rejects incomplete publication and protects all published rows from mutation. Exact retry reuses a verified publication; a different semantic result at the same portfolio ID/version/date conflicts. Any failed child insert rolls back the parent and all children.

## Phase boundary and remaining limitations

This result is bounded research portfolio construction over the accepted synthetic/evidence fixture. It does not establish PIT readiness, backtest-grade data, alpha or performance, actual fees/taxes, slippage, executable quantity at a broker, paper/live readiness, or operational risk controls.

Phase 9 owns conversion of these target transitions into Trading Intent and all broker/order concepts. This phase adds no BUY/SELL execution command, order identifier, side/order type/TIF, fills, OMS, reconciliation, broker position sync, kill switch, max-loss runtime control, PAPER API, or KIS API. Shorting, leverage, margin, derivatives, fractional shares, optimization, tax/commission/slippage models, and alpha claims are deferred.

Local tests cover definition boundary revalidation, exact rationals, tied selection, equal notional/floor quantities, zero-share rejection, cash/equity conservation, name/sector/turnover limits, provenance identity, stale/future/NO_TRADE prices, and genesis/successor delta arithmetic.

## Acceptance evidence — 2026-09-26

PR #45 was accepted after the Run #130 PostgreSQL failure was traced to direct Pydantic JSON parsing of canonical artifact bytes containing `$uuid` and `$date` tags. Rework commit `55f09978dcbba176fc5a3a1e8ef824b5fb1a9400` decodes with the canonical codec, validates the resulting typed model, and requires an exact canonical byte round-trip before a persisted Portfolio or Sector/Regime snapshot is accepted as authority. Regression tests verify tagged UUID/date restoration, byte-for-byte round-trip, malformed UUID rejection, and rejection of noncanonical whitespace.

Foundation CI Run #131 passed on the exact rework head. Backend and Frontend Foundation jobs passed. The disposable PostgreSQL suite reported 598 passed, 0 skipped, and 3 warnings; migration 0010 upgraded and Alembic reported no new upgrade operations. The Portfolio genesis/successor integration completed all checks: exact prior snapshot lineage for removed and unchanged holdings, no prior-holding FK for a new holding, retry and conflict behavior, published-row immutability, incomplete-publication rejection, rollback without partial parent state, and denial after current source rights were revoked. Migration 0010 and Portfolio business semantics were unchanged by the canonical decoding rework.

```text
PHASE_8_PORTFOLIO_ACCEPTANCE=PASS
PHASE_8_PORTFOLIO_STATUS=PASS
PHASE_8_IMPLEMENTATION_COMPLETE=YES
RESULT_GRADE=BOUNDED_RESEARCH_PORTFOLIO
P2_RESEARCH_DATASET_READY=YES
P2_PIT_DATASET_READY=NO
P2_BOUNDED_INGEST_READY=NO
MARKET_DATA_GATE=NO_GO
BACKTEST_GRADE_READY=NO
TRADING_CORE_READY=NO
PAPER_READY=NO
LIVE_READY=NO
NEXT_WORK=PHASE_9_TRADING_CORE_BOUNDED_IMPLEMENTATION
```

P2 Research readiness is limited to the exact-pinned synthetic/evidence-backed research fixture. Phase 8 does not establish adjusted-price or corporate-action authority, a full verified session calendar, PIT data readiness, backtest-grade readiness, trading readiness, broker execution, PAPER or LIVE readiness. See the Roadmap for current project state.
