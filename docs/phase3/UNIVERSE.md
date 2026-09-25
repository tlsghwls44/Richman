# Phase 3 — Point-in-Time Research Universe

Status: accepted bounded Phase 3 Universe<br>
Acceptance baseline: `main@4db6dd5090cfb3d2ff998e2a201a48112dcf4932`<br>
PR #40 implementation HEAD: `e77e135df096c5c833b284474bcc0f3d78a69b06`

```text
PHASE_3_UNIVERSE_IMPLEMENTATION=PASS
PHASE_3_UNIVERSE_ACCEPTANCE=PASS
PHASE_3_UNIVERSE_STATUS=PASS
PHASE_3_STATUS=PASS
PHASE_3_IMPLEMENTATION_COMPLETE=YES
RESEARCH_RUN_PINNING=PASS
P2_RESEARCH_DATASET_READY=YES
P2_RESEARCH_DATASET_SCOPE=BOUNDED_RESEARCH_FIXTURE_WITH_RESTRICTIONS_AND_KNOWN_GAPS
BACKTEST_GRADE=NO
P2_PIT_DATASET_READY=NO
P2_BOUNDED_INGEST_READY=NO
MARKET_DATA_GATE=NO_GO
PAPER_READY=NO
LIVE_READY=NO
FOUNDATION_CI=PASS_RUN_105
PYTEST=PASS_508_TESTS
POSTGRESQL_UNIVERSE_INTEGRATION=PASS
MIGRATION_0005=PASS
ALEMBIC_CHECK=PASS
WHEEL_SDIST_BUILD=PASS
BUILT_WHEEL_SMOKE=PASS
DEPENDENCY_AUDIT=PASS
```

## Contract and authority

`UniverseDefinition` identifies a `universe_id` and `universe_version`, exact `PinnedDatasetRef`, `as_of_date`, selected KOSPI/KOSDAQ markets, a rule version, an optional exact provider security-type label allow-list, and optional minimum market-cap, trading-value, and volume thresholds. The rule configuration has a canonical SHA-256.

The public build API accepts only the database engine, temporary artifact store, and definition. It calls P2-10 exact dataset replay using the pinned dataset ID/version and manifest digest. It does not accept caller-supplied security lists, observations, or materializations. Registry state, replay inputs, capture lineage, validation findings, and current source rights are resolved again by P2-09/P2-10. Replay and Universe persistence share one database transaction, so rights revocation or replay failure prevents publication.

Each selected market must be present in the pinned manifest. Evidence is filtered to observations whose normalized request date exactly equals `as_of_date`; daily row dates are checked again. A missing date never falls back to the latest snapshot, a current security list, or another date. No evidence for either KRX section in a selected market fails closed. If one source side exists without the other, observed codes are retained as excluded decisions with missing-evidence reasons.

## Membership rules and reasons

The published type is `BOUNDED_RESEARCH_UNIVERSE`. Inclusion means only that the bounded research rules passed. P2-06 always exposes `tradability=UNKNOWN`; no decision treats UNKNOWN as tradable or executable.

For selected markets, inclusion requires a paired exact-date Daily/Master row, `listing_date <= as_of_date`, no `NO_TRADE` or `NO_TRADE_OR_SUSPENSION_CANDIDATE` daily state, and satisfaction of the pinned optional security-label and liquidity thresholds. Provider security-type text remains opaque and is compared byte-for-byte to the definition's explicit allow-list. A no-trade candidate is not called an official suspension.

Every decision is `INCLUDED` or `EXCLUDED`, with one or more reason codes and evidence identity. The inclusion reason is `INCLUDED_BOUNDED_RESEARCH_ELIGIBLE`. Exclusion codes implemented are:

- `LISTING_AFTER_AS_OF`
- `MARKET_NOT_ALLOWED`
- `MISSING_MASTER_EVIDENCE`
- `MISSING_DAILY_EVIDENCE`
- `DAILY_MASTER_PAIRING_MISMATCH`
- `NO_TRADE_OR_SUSPENSION_CANDIDATE`
- `SECURITY_TYPE_NOT_ALLOWED`
- `BELOW_MIN_MARKET_CAP`
- `BELOW_MIN_TRADING_VALUE`
- `BELOW_MIN_VOLUME`
- `UNSUPPORTED_SOURCE_STATE` (defensive guard for a source state outside accepted P2-06 semantics)

For every decision, persisted evidence records the exact dataset pin, source capture/artifact identities where present, daily/master row hashes, listing date, opaque security label, daily market cap/value/volume, and trade/tradability state. Missing one side is represented as missing evidence, not inferred eligibility.

## Survivorship and lookahead protection

Only exact-date snapshots participate in decisions. Older or future snapshots in the same replayed dataset do not supply membership rows for the requested date. An after-as-of listing is explicitly excluded; current-universe lists and historical backfills from today's listings are not inputs. Daily/Master set mismatches preserve observed codes as exclusions instead of silently dropping them.

The Universe SHA-256 covers the contract version, logical Universe ID/version, exact dataset ID/version and manifest digest, source materialization SHA, as-of date, selected markets, exact rule version/configuration, and every sorted included and excluded decision. Input row ordering does not affect the identity. Adding a future snapshot leaves past membership statuses and reasons unchanged; a newly published dataset pin has a different identity because the source pin is part of the semantic contract.

## Persistence and ResearchRun pinning

Migration `0005_phase3_universe` adds:

- `universe_snapshots`, keyed by Universe ID/version/as-of and bound to a P2 dataset version and manifest digest;
- `universe_membership_decisions`, with included/excluded state, reason codes, deterministic decision hash, and canonical evidence bytes;
- `research_run_input_pins`, binding a ResearchRun UUID to the exact dataset/manifest, Universe version/hash, code Git SHA, and research config version/hash.

Universe writes use a draft-to-published transaction. Exact retries replay current rights and are idempotent. A conflicting retry at the same Universe ID/version/as-of fails closed. Database triggers prevent mutation after publication; ResearchRun input pins are append-only. Pinning a ResearchRun replays current source authority and confirms that it reproduces the exact persisted Universe before writing the run pin.

`RESEARCH_RUN_PINNING=PASS` records an immutable exact dataset/manifest, Universe, code and configuration input pin. Together with P2-10 exact replay and the `BOUNDED_RESEARCH` grade, this satisfies `P2_RESEARCH_DATASET_READY=YES` only for the accepted synthetic/evidence fixture with restrictions and known gaps explicit. It does not establish `BACKTEST_GRADE` or PIT dataset readiness. Phase 2 remains synthetic/evidence-fixture scoped, uses temporary raw storage, and retains PIT, withdrawal, calendar, provider-coverage, and rights evidence debts.

## Scope boundary and validation

This package does not add Factors, normalization, Ranking, a backtest engine, portfolio construction, strategy logic, broker/KIS integration, PAPER/LIVE, real provider transport, real provider payload acquisition, or current-universe historical backfill. Market Data readiness and trading gates remain closed.

Local validation covers exact pins and aliases, exact as-of selection, future listing defense, market and no-trade exclusions, missing/pairing evidence, opaque security labels, explicit thresholds, deterministic hashes, input-order invariance, future snapshot isolation, changed rule/pin identity, and duplicate-decision rejection. The disposable PostgreSQL integration test covers exact replay, idempotent/conflicting retries, immutable snapshot/decision/run records, ResearchRun pinning, and rights revocation. It ran in Foundation CI Run #105 against the workflow's disposable PostgreSQL service.

Final CI on implementation HEAD `e77e135df096c5c833b284474bcc0f3d78a69b06` reported 508 passed and no skipped database tests. Backend and frontend Foundation jobs passed, including migration 0005 upgrade, Alembic check, wheel/sdist build, installed-wheel smoke, and dependency audits. The earlier local run reported 394 passed and 114 skipped because no local disposable `TEST_DATABASE_URL` was configured.
