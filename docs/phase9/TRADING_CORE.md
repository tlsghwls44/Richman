# Phase 9 Trading Core

Status: `PASS`. Result grade: `BOUNDED_TRADING_CORE_SIMULATION`.

Phase 9 consumes one exact, published `PortfolioSnapshot` by SHA and a freshly reconstructed `TradingCoreDefinition`. The public batch builder does not accept caller supplied deltas, holdings, prices, quantities, ranking inputs, or approved intents. It reloads the published canonical Portfolio, checks its child rows, replays the persisted Ranking and Sector/Regime lineage against current source rights, reconstructs the Portfolio, and requires the exact snapshot SHA and canonical bytes to match before deriving any intent.

## Intent and batch policy

`NONZERO_PORTFOLIO_DELTA_V1` converts only deltas whose signed `quantity_delta` is nonzero. Positive values map to internal `BUY`; negative values map to internal `SELL`; requested quantity is the exact absolute value. Each deterministic intent preserves the Portfolio SHA, exact delta SHA, market and security, current and target quantities, signed delta, side, quantity, exact Phase 8 reference close, reference notional, and result grade. A zero delta creates no intent, while the exact Portfolio foreign key and canonical source retain that zero delta.

If every delta is zero, the builder publishes a deterministic `NO_ACTION` batch with no risk decisions and no OMS orders. This is a valid result.

## Risk gate

The versioned bounded risk policy checks Portfolio authority and result grade, allowed market, positive quantity, no short creation, per-order quantity and reference notional, aggregate batch reference notional, and intent count. All quantities and notionals use exact integers. A `RiskDecision` with deterministic reason codes and a canonical SHA is persisted for every nonzero intent.

`ALL_OR_NOTHING_BATCH_RISK_V1` publishes `READY` only when every intent passes. If any intent is blocked, the batch is `RISK_BLOCKED` and contains zero OMS orders. Risk does not re-optimize Portfolio constraints or select an executable subset.

## OMS state and event replay

An approved intent creates one immutable internal OMS order in `READY`. The order has no broker order number and does not imply submission. The v1 state machine is:

| Path | States |
| --- | --- |
| Submission | `READY → SUBMITTING → ACKNOWLEDGED` |
| Fills | `ACKNOWLEDGED → PARTIALLY_FILLED → FILLED` |
| Cancellation | `ACKNOWLEDGED/PARTIALLY_FILLED → CANCEL_PENDING → CANCELLED` |
| Submission failure | `SUBMITTING → REJECTED` |
| Ambiguous submission | `SUBMITTING → UNKNOWN` |
| Fill race during cancellation | `CANCEL_PENDING → PARTIALLY_FILLED → FILLED` |

Fills are cumulative exact integers. Filled quantity must remain between zero and requested quantity and may only increase; cumulative notional must be at least one KRW per filled share, monotonic, and stable when cumulative quantity is unchanged. Zero fill does not produce `PARTIALLY_FILLED`. Fill updates require a prior acknowledgement. Invalid transitions and terminal regressions fail closed.

Every state change is an immutable event with a contiguous order-local index, source system and event ID, normalized kind, optional external ID and reason code, cumulative fill values, resulting state, event SHA, and canonical bytes. The order row is immutable; current state is reconstructed only by replaying persisted events. `READY` is the initial state when an order has no events.

An exact duplicate `(order SHA, source event ID)` with the same normalized semantics reuses the stored event. Reusing the ID with different semantics is rejected. Order-level row locking and one database transaction serialize append operations, including duplicate detection and event-index assignment.

`UNKNOWN` records ambiguity, not absence. It cannot return to `READY` or `SUBMITTING` through execution observations; `AUTO_RESUBMIT=FORBIDDEN`. Only explicit reconciliation with a safe normalized external observation can append a `RECONCILIATION_RESOLVED` event.

## Reconciliation

Phase 9 defines `NormalizedExternalOrderSnapshot` and order-level findings: `MATCHED`, `EXTERNAL_MISSING`, `EXTERNAL_ORPHAN`, `STATE_MISMATCH`, `QUANTITY_MISMATCH`, `FILL_MISMATCH`, `UNKNOWN_UNRESOLVED`, and `UNKNOWN_RESOLVED`. Reconciliation runs and findings are deterministic, immutable records. An orphan is recorded as a finding and never creates a local order. A mismatch against a non-`UNKNOWN` local order remains a finding and never silently rewrites local state.

An `UNKNOWN` order can resolve only when its correlation key and requested quantity match authoritative normalized external evidence. Because local fills are unknown by definition, the external cumulative fill evidence becomes the resolved quantity and notional. Explicit resolution preserves partial `CANCEL_PENDING` or `CANCELLED` states when supported by the normalized snapshot. The resulting resolution event remains in the event history. These contracts are synthetic in Phase 9; there is no external connection.

## Persistence and atomicity

Migration `0011_phase9_trading_core` adds bounded tables for batches, intents, risk decisions, OMS order identities, append-only OMS events, reconciliation runs, and reconciliation findings. Trading batches reference the exact Portfolio SHA. Intents use a composite foreign key to the exact Portfolio delta SHA and a composite batch/Portfolio key. OMS orders reference an exact intent in the same batch. Published batch, intent, decision, and order identities are immutable. Events and reconciliation results are append-only.

Initial publication inserts the batch, all intents, all risk decisions, and the approved OMS orders in one transaction. A blocked batch persists all decisions and zero orders. A failure rolls the publication back without partial rows. Exact batch retries recheck current rights before reusing records. Event appends lock their order row, and restart reconstruction uses only the order identity and persisted event history; no in-memory cache is authoritative.

## Explicit boundaries

`BROKER_TRANSPORT=NONE`. Phase 9 does not call KIS, issue credentials, query an account, submit or cancel a real order, look up a broker order number, or execute PAPER or LIVE. Foundation safety remains `TRADING_ENABLED=false` and `LIVE_TRADING_ENABLED=false`; `TradingMode.LIVE` remains unavailable. `TRADING_CORE_READY=NO`, `PAPER_READY=NO`, and `LIVE_READY=NO` remain.

## Acceptance closeout — 2026-09-27

Foundation CI Run #137 passed on acceptance head `2d50af057905a6897c86cdcd33576b25cb110364`. Backend and Frontend jobs passed; disposable PostgreSQL ran the full suite with 625 passed and 3 warnings. Migration `0011_phase9_trading_core` upgraded in the PostgreSQL test fixture, Alembic reported no new upgrade operations, and wheel/sdist build, installed-wheel smoke, and dependency audit passed.

The failed runs remain documented: Run #134 found child-row readback ordering, fixed by `1a8097f6577a6204bb22142a55590706d2b4b0fb`; Run #135 found global TradingIntent persistence scope, fixed by `917817ea1f672b1daf3f0c8b4a40e31ab422e822`; Run #136 found that the test expected rights denial before any revocation. Acceptance commit `2d50af057905a6897c86cdcd33576b25cb110364` now verifies that an exact retry is reused while rights are active and that the same Trading request is denied after the source policy is actually marked `REVOKED`. The acceptance harness correction did not change Trading Core semantics or migration 0011.

```text
PHASE_9_TRADING_CORE_ACCEPTANCE=PASS
PHASE_9_TRADING_CORE_STATUS=PASS
PHASE_9_IMPLEMENTATION_COMPLETE=YES
PHASE_9_PR=46
PHASE_9_ACCEPTANCE_HEAD=2d50af057905a6897c86cdcd33576b25cb110364
FOUNDATION_CI=PASS_RUN_137
PYTEST=625_PASSED_3_WARNINGS
POSTGRES_TRADING_CORE_INTEGRATION=PASS
MIGRATION_0011=PASS
ALEMBIC_CHECK=PASS_NO_NEW_UPGRADE_OPERATIONS
PORTFOLIO_AUTHORITY=PASS
CURRENT_RIGHTS_RECHECK=PASS
IDEMPOTENCY=PASS
CONFLICT_REJECTION=PASS
IMMUTABILITY=PASS
ATOMICITY=PASS
BROKER_TRANSPORT=NONE
KIS_API_CALLED=NO
BROKER_CREDENTIALS_USED=NO
TRADING_ENABLED=false
LIVE_TRADING_ENABLED=false
RESULT_GRADE=BOUNDED_TRADING_CORE_SIMULATION
BOUNDED_TRADING_CORE_READY=YES
P2_RESEARCH_DATASET_READY=YES
P2_PIT_DATASET_READY=NO
P2_BOUNDED_INGEST_READY=NO
MARKET_DATA_GATE=NO_GO
BACKTEST_GRADE_READY=NO
TRADING_CORE_READY=NO
PAPER_READY=NO
LIVE_READY=NO
NEXT_WORK=PHASE_10_KIS_PAPER_READ_ONLY_IMPLEMENTATION_AUDIT
NEXT_ENVIRONMENT=WORK
```

Phase 10 is the next strict, read-only KIS API contract audit. It must not be treated as authorization for authenticated requests or actual PAPER execution. Phase 9 accepts the bounded synthetic Trading Core only; broker/PAPER/LIVE readiness remains closed.
