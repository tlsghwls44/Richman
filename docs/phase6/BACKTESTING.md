# Phase 6 bounded backtesting

Status: accepted bounded synthetic backtesting implementation; Foundation CI Run #123 passed.

```text
PHASE_6_BACKTESTING_IMPLEMENTATION=PASS
PHASE_6_BACKTESTING_ACCEPTANCE=PASS
PHASE_6_STATUS=PASS
PHASE_6_IMPLEMENTATION_COMPLETE=YES
PR=43
IMPLEMENTATION_HEAD=e03194dc08360896536beaf582c90ccc0a1ea098
FOUNDATION_CI=PASS_RUN_123
PYTEST=560_PASSED_3_WARNINGS
POSTGRES_BACKTEST_INTEGRATION=PASS
MIGRATION_0008=PASS
ALEMBIC_CHECK=PASS_NO_NEW_UPGRADE_OPERATIONS
BACKTEST_RESULT_GRADE=BOUNDED_SYNTHETIC_BACKTEST
BACKTEST_GRADE_READY=NO
ADJUSTED_PRICE_AUTHORITY=NO
CORPORATE_ACTION_AUTHORITY=NO
FULL_SESSION_CALENDAR=NO
PIT_DATASET_READY=NO
P2_RESEARCH_DATASET_READY=YES
RESEARCH_DATASET_SCOPE=EXACT_PINNED_SYNTHETIC_EVIDENCE_BOUNDED_RESEARCH
P2_PIT_DATASET_READY=NO
P2_BOUNDED_INGEST_READY=NO
MARKET_DATA_GATE=NO_GO
PAPER_READY=NO
LIVE_READY=NO
NEXT_WORK=PHASE_7_SECTOR_REGIME_BOUNDED_IMPLEMENTATION
```

This simulator checks reproducibility, PIT mechanics, and exact fill/cost arithmetic on the existing synthetic evidence fixture. Its outputs are not evidence of strategy performance or a production return expectation.

## Authority and signal timing

The public API is `build_backtest(engine, store, definition)`. A `BacktestDefinition` contains an ordered sequence of `(ranking_snapshot_sha256, as_of_date)` references. It carries no Ranking entries, prices, returns, fills, or portfolio rows. The public boundary reconstructs the supplied definition and nested references with Pydantic before opening a transaction, so `model_copy(update=...)` cannot bypass validation.

At least three distinct, strictly increasing persisted Ranking dates are required. The builder resolves each exact published Ranking, loads its persisted ResearchRun pin, replays the exact dataset and Universe/Factor chain, re-derives the Ranking, verifies its stored bytes and hashes, and rechecks current source rights. A missing, altered, unpublished, or rights-denied authority fails closed.

Each step takes selection only from the signal Ranking at date `T`. The immediately following supplied Ranking at date `T2` is used only to locate and replay that execution-date dataset. Its Ranking score and rank never affect the prior step's selection. `T2` must be later than `T`; same-day fills are rejected.

The fill policy is `NEXT_PINNED_DATE_OPEN_CLOSE_V1`. Its date label is `NEXT_PINNED_DATE`, not “next trading session”: full historical KRX calendar coverage is unavailable, so gaps are neither inferred nor filled. Each selected security must have exactly dated `T2` Daily evidence in the next Ranking's exact dataset. Missing or ambiguous evidence, `NO_TRADE`, or non-positive OPEN/CLOSE prices prevents publication. Delisting, suspension, and terminal values are not inferred.

## Selection and research-only contracts

`TOP_K_INCLUDE_ALL_TIES_V1` selects every signal Ranking entry whose competition rank is at most `top_k`. Every selected security receives exact equal fractional weight `1/N`; a cutoff tie can make `N` greater than `top_k`. Securities are ordered by market and short code for deterministic serialization.

`BacktestTarget`, `SimulatedOrderIntent`, and `SimulatedFill` are minimal research contracts. They contain fractional weights and exact price evidence, with no integer shares, cash optimizer, lot-size rule, position constraint, broker semantics, or partial-fill model. These are not Phase 8 Portfolio or Phase 9 Execution implementations.

## Exact prices, costs, and equity

For each security:

```text
gross_return = (T2_CLOSE - T2_OPEN) / T2_OPEN
gross_contribution = target_weight * gross_return
cost_contribution = target_weight * (entry_cost_bps + exit_cost_bps) / 10000
net_contribution = gross_contribution - cost_contribution
```

The versioned cost policy is `FIXED_ENTRY_EXIT_BPS_V1`. Entry and exit bps are exact non-negative integers pinned by the definition. They are a reproducible research assumption, not actual Korean exchange fees, taxes, or a broker schedule. Step gross return, cost, and net return are exact sums of the selected securities' contributions. Float arithmetic is not used; signed reduced rational values are canonicalized before hashing and persistence.

Equity starts at `1/1`. Each step applies `equity_after = equity_before * (1 + step_net_return)`. The step retains cumulative return, peak equity, and exact peak-to-current drawdown. Overall, IS, and OOS summaries retain compounded gross/net return, the sum of step cost rates, maximum drawdown, and step/selection/fill counts. No Sharpe, CAGR, annualized volatility, alpha, beta, information ratio, significance, expected return, or production-performance statistic is produced.

## IS/OOS boundary

`oos_start_signal_date` is part of the immutable definition. A step is `IN_SAMPLE` when its signal date is earlier than that boundary and `OUT_OF_SAMPLE` when it is on or after it. The v1 contract requires at least one step in each split. The same Ranking sequence, selection policy, `top_k`, fill policy, and costs apply across both splits. There is no post-boundary tuning or parameter optimizer.

## Identity and persistence

The result SHA-256 covers the complete definition and ordered Ranking references, every step and exact fill, the IS/OOS/overall summaries, and the restricted grade. Definition changes, Ranking SHA changes, or cost changes therefore change the result identity.

Migration `0008_phase6_backtesting` adds `backtest_runs`, `backtest_steps`, and `backtest_fills`. Runs pin canonical definition, ordered Ranking sequence, complete canonical result, and summary hashes. Steps bind both persisted signal and execution Ranking snapshots plus the exact execution ResearchRun/dataset/materialization lineage. Fills bind to a selected entry in the signal Ranking and retain OPEN/CLOSE, price-evidence SHA, exact contributions, and canonical bytes.

The builder replays rights before both new publication and retry. Runs, ordered steps, and fills publish in one transaction. Database foreign keys bind each step to persisted Rankings and each fill to its persisted signal entry. A publication trigger requires all ordered steps and their fills before a run can become published. Published records are immutable. An exact retry reuses the same result; a different result under the same backtest ID/version is a conflict. Any failure rolls the whole publication back.

## Explicit restrictions and deferred scope

```text
BACKTEST_RESULT_GRADE=BOUNDED_SYNTHETIC_BACKTEST
BACKTEST_GRADE_READY=NO
ADJUSTED_PRICE_AUTHORITY=NO
CORPORATE_ACTION_AUTHORITY=NO
FULL_SESSION_CALENDAR=NO
PIT_DATASET_READY=NO
```

PIT completeness and full calendar coverage are not established. Prices are not adjusted and there is no corporate-action authority. The bounded fixture therefore cannot support a `BACKTEST_GRADE` claim, performance conclusion, or production readiness decision.

Integer-share optimization, cash and lot constraints, portfolio optimizer, sector/regime overlays, parameter and walk-forward optimization, broker orders, partial fills, order books, actual fee/tax schedules, corporate actions, adjusted-price generation, PAPER, and LIVE remain deferred. These do not change the readiness gates listed above.

## CI acceptance and rework closure

Foundation CI Run #122 initially failed on three integration/schema test defects: missing ORM metadata declarations for two migration 0008 indexes, a stale expected migration head, and a list/tuple mismatch in an execution-date assertion. Rework corrected metadata and test expectations only; migration 0008 and Backtest semantics remained unchanged. The fixes are on implementation head `e03194dc08360896536beaf582c90ccc0a1ea098`.

Foundation CI Run #123 passed on Python 3.12 with disposable PostgreSQL: 560 tests passed, 3 warnings, no skips. The PostgreSQL Backtest integration executed migration 0008, publication, exact retry/idempotency, conflict rejection, run/step/fill immutability, incomplete-publication guard, atomic rollback, and rights recheck. Alembic check passed with no new upgrade operations; wheel/sdist build, installed-wheel smoke, dependency audit, repository guard, Ruff, formatting, mypy, and Frontend foundation passed.

The simulator’s accepted grade remains `BOUNDED_SYNTHETIC_BACKTEST`. `NEXT_PINNED_DATE` is not a verified next market session; costs are synthetic fixed-bps assumptions. Adjusted-price authority, corporate-action authority, a full historical session calendar, complete PIT dataset readiness, and any alpha/performance claim remain absent. `P2_RESEARCH_DATASET_READY=YES` applies only to `EXACT_PINNED_SYNTHETIC_EVIDENCE_BOUNDED_RESEARCH`; `P2_PIT_DATASET_READY=NO`, `P2_BOUNDED_INGEST_READY=NO`, `MARKET_DATA_GATE=NO_GO`, `PAPER_READY=NO`, and `LIVE_READY=NO` remain. Next: `PHASE_7_SECTOR_REGIME_BOUNDED_IMPLEMENTATION`.
