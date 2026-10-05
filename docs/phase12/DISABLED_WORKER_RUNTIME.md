# Phase 12A disabled Worker runtime foundation

The [Phase 12C managed runtime](MANAGED_RUNTIME_SCHEDULING.md) reuses this Worker
without changing lease/generation, recovery or readiness semantics. Its status is
`PHASE_12C=IMPLEMENTATION_PENDING_AUTHORITATIVE_ACCEPTANCE`; `PHASE_12_COMPLETE=NO`.
Actual systemd state does not confer Worker READY or stale-lease takeover authority.

Current delivery status: `PHASE_12B1=COMPLETE`. [PR #59](https://github.com/tlsghwls44/Richman/pull/59)
merged as `dcc694e63f9d4a9fffb09f2f5339de36321886b0`; exact-merge
[Foundation CI #202](https://github.com/tlsghwls44/Richman/actions/runs/37181222762)
PASS; `phase12b1-release-bundle` artifact ID `11295311586`.
The separate [12B2 observer](OBSERVABILITY_ALERTS.md) is
`PHASE_12B2=COMPLETE`: [PR #60](https://github.com/tlsghwls44/Richman/pull/60),
`ef7ac3e1fb2a7c12325d819771cde0814fff4730`, exact-merge
[CI #205](https://github.com/tlsghwls44/Richman/actions/runs/37191143420) PASS,
release artifact ID `11298813108`. Worker lease, heartbeat,
recovery and audit semantics below are unchanged. `PHASE_12B_COMPLETE=NO`;
`PHASE_12_COMPLETE=NO`.

Status: `PHASE_12A=COMPLETE`. [PR #57](https://github.com/tlsghwls44/Richman/pull/57)
merged as `9519bb5e3a3c872f3f6d8b8a3bd2f2d2b1e95282`; exact-merge
[Foundation CI #193](https://github.com/tlsghwls44/Richman/actions/runs/37091628868)
PASS (1,215 pytest passed / 0 skipped). `PHASE_12_COMPLETE=NO`.
Baseline: exact `origin/main@dd1109563c0aa84a94d69b9a5a3f0de441e6a9b0`.
[PR #56](https://github.com/tlsghwls44/Richman/pull/56) merged Phase 11E;
[post-merge Foundation CI #189](https://github.com/tlsghwls44/Richman/actions/runs/37029705069)
PASS on that exact merge SHA. `PHASE_11E=COMPLETE`, `PHASE_11_COMPLETE=YES`.

## Product and process contract

`DISABLED_SYNTHETIC_FOUNDATION` is an independent long-lived process in `services.worker`,
with infrastructure in `core.operations`. Web/Next.js, FastAPI, Worker and Research jobs
have separate lifecycles. No Worker HTTP server, API command channel, scheduler,
research execution, broker transport, order creation/submission/cancel/replace/retry,
synchronization mutation or PAPER/LIVE execution exists in this package.

All states have `trading_enabled=false` and `live_trading_enabled=false`.
Broker connectivity is `NOT_AVAILABLE`; no KIS read or execution transport is constructed.
Startup rejects enable flags, LIVE, PAPER read transport, real execution transport,
broker secrets, unsupported scope, malformed deployment identity or database binding.
It never silently overwrites an unsafe supplied configuration.

## Safe local invocation

Install the built wheel into an isolated environment. The installed console command and
`python -m services.worker` both support `run`, `status`, and `version`. Neither requires
Git, repository-relative source files or developer PYTHONPATH. No service starts on import.

Operator configuration must provide:

- `APP_ENV=LOCAL` or `DEVELOPMENT`; `TRADING_MODE=PAPER` or `BACKTEST` remains non-executing.
- `TRADING_ENABLED=false`, `LIVE_TRADING_ENABLED=false`, `KIS_PAPER_TRANSPORT_ENABLED=false`,
  `KIS_EXECUTION_TRANSPORT_ENABLED=false`, `KIS_LIVE_TRANSPORT_ENABLED=false`.
- `WORKER_SCOPE=DISABLED_SYNTHETIC_FOUNDATION`, `WORKER_TRANSPORT=UNAVAILABLE`.
- Exact lowercase 40-hex `GIT_SHA` and matching `WORKER_EXPECTED_GIT_SHA` from operator/CI
  deployment authority for local development. Phase 12B1 installed releases instead
  use embedded source identity and reject any supplied mismatching SHA. The verified
  installation receipt binds externally accepted bundle/manifest/wheel identity;
  it is provenance evidence and grants no trading authority.
- Opaque UUIDv4 `WORKER_RUNTIME_SCOPE` and `WORKER_HOST_REFERENCE`, never account/host secrets.
- An explicitly approved **synthetic non-production** PostgreSQL `DATABASE_URL`,
  `WORKER_DATABASE_NAME` equal to both its URL database and actual `current_database()`,
  and `WORKER_DATABASE_SCOPE=DISABLED_SYNTHETIC_FOUNDATION`.

The complete Trading/OMS contents of this dedicated bound database are the admitted
inventory. The runtime UUID scopes operational ownership, not a filter that hides
financial rows. Operator approval establishes synthetic database placement; the Worker
also verifies canonical bounded grades and admits only SYNTHETIC, KIS_PAPER_FAKE or
RECONCILIATION event sources. Current accepted Portfolio/source rights still apply.
Do not point this foundation at an external account database or place KIS credentials in
its environment or `.env`. The CLI checks legacy `KIS_*` placement too; no secret value
is included in diagnostics. Database credentials are used only by the private DB connection.

After configuring the environment:

```sh
richman-worker version
richman-worker status
richman-worker run
# Equivalent installed module invocation:
python -m services.worker version
```

`version` emits JSON application/package/environment/Git/schema identity. An unconfigured
local version explicitly reports deployment `UNKNOWN`; artifact build identity is
`UNAVAILABLE`. **Run and status require an exact configured identity.**
Verified Phase 12B1 installations additionally expose embedded source SHA/build ID,
manifest/bundle/wheel digests, migration expectation and receipt verification status.
Unbuilt development remains UNVERIFIED; an embedded release without a verified receipt
cannot run. Supplied environment SHA must match the embedded release identity.
`status` issues local read-only DB queries and returns allowlisted JSON. Exit 0 means
foundation READY; exit 3 means disabled/held/degraded/unavailable; exit 2 means rejected
configuration or incompatible schema. Version exits 0 for a valid config. Run exits 0
after clean shutdown, 2 after hard rejection/FAILED, 3 after unsafe-to-release degradation.
Argparse usage errors exit 2. Operational logs are JSON on stderr; status/version JSON is stdout.

## States and readiness

| State | Meaning |
| --- | --- |
| DISABLED | Execution unavailable; held or cleanly stopped |
| STARTING | Configuration, identity, DB and schema validation |
| RECOVERING | Complete persisted authority verification/replay |
| READY | Disabled foundation checks and current progress/ownership passed |
| DEGRADED | Alive safely, but ownership, dependency or recovery incomplete |
| STOPPING | Bounded shutdown; no further operational work |
| FAILED | Unsafe configuration/identity/schema or corrupt canonical authority |

READY requires exact compatible schema, valid binding, current ownership/fresh progress,
complete recovery and no UNKNOWN, SUBMITTING, unfinished/consumed-READY attempt,
attempt/reference inconsistency, reconciliation mismatch or integrity/budget blocker.
Historical non-MATCHED reconciliation findings conservatively hold readiness; no repair
is inferred. READY says nothing about PAPER readiness, broker connectivity, provider data
freshness, authentication, reconciliation of a real account or trading enable.

Ownership conflicts, stale owners, renewal failure, rights/unavailable authority,
read/decode/deadline overflow, DB outages and clock anomalies are DEGRADED.
Canonical/chain/cross-link corruption is FAILED. Configuration and exact schema mismatch
are hard rejection/FAILED. Error output never contains raw exception text.

## Lease, heartbeat and shutdown

The private `operations.worker_leases` row binds environment/runtime UUID, foundation
scope, instance UUID, opaque host UUID, deployment SHA, generation and DB timestamps.
Acquisition is one conditional INSERT/ON CONFLICT operation; only a cleanly released row
can admit a different instance, incrementing generation. Renew/release are exact conditional
updates. Conflicting live owners cannot be replaced. Wrong owner or generation never renews
or releases. Operational work stops before normal shutdown release.

**An expired, unclean lease never authorizes takeover.** A crash/restart gets a new UUID,
starts disabled, checks durable ownership and reruns recovery. It remains DEGRADED behind
the unreleased owner. This package supplies no operator force-release command. Stale sender
fencing and intervention require later approved evidence; `STALE_LEASE != SAFE_TAKEOVER`.
Restored unexpired-looking unreleased rows are also held and cannot be acquired as proof
of liveness. Any future restore must quarantine/revalidate lease scope with explicit
external sender evidence; 12A provides neither production restore nor sender fencing.

Defaults: heartbeat 5 seconds, stale threshold 15 seconds, lease TTL 30 seconds.
Configuration requires `heartbeat < stale < TTL`; these are operational defaults,
not a broker SLA, quota, production SLO or financial guarantee. PostgreSQL server time
controls expiry/progress timestamps; output timestamps are UTC. Local wall time is never
lease authority. Future DB timestamps/time reversal or stale progress prevent renewal.

Each loop validates schema/binding, revalidates ownership, inspects complete authority,
and records progress at explicit checkpoints. There is no blind renewing thread. A fresh
heartbeat means recent bounded operational progress only. The per-check deadline is
10 monotonic seconds with 3-second server statements; checks never renew across stale progress.
SIGINT/SIGTERM wakes the controlled wait; in-flight inspection stops at the next deadline
checkpoint. Shutdown has a fixed number of DB operations with existing connection/pool/
statement timeouts. A lost lease is left unclean. Test loops support finite iterations
and injected clocks without real interval sleeps.

A successful reconnect alone cannot restore READY. Every iteration revalidates exact
generation and performs full fresh recovery; expired/lost ownership remains held.
In-memory READY is never restart authority. The local status derives staleness from
server time, without changing persisted data or controlling the process.
Failure holds update only exact-owner non-ready state/completeness; they never extend
lease expiry or refresh progress timestamps. Unchecked configuration model copies are
revalidated at the runtime boundary with serializer input warnings suppressed.

## Recovery and persistence

Recovery uses one PostgreSQL READ ONLY / REPEATABLE READ snapshot, SELECT-only inventory,
accepted Phase 11E batch/order/reconciliation validators and Phase 11D Portfolio ancestry.
It inventories all batches, orders, events, runs, findings and Phase 10 attempts/references,
checks complete child membership/orphans, verifies canonical/materialized records and
replays complete event chains. Phase 10 codecs/column validators are reused after bounded
preflight; no provider state or real account ownership is inferred.

Bounds: 256 distinct replayed orders, 1024 events/order, 4096 distinct total events,
64 batch/run closures, existing Portfolio ancestry limits, scalar/aggregate canonical
byte and decode budgets, and the shared 128 MiB authority reservation. Overflow is
incomplete recovery; there is no successful truncation. Counts and blockers are persisted
in `operations.worker_progress`; the result never modifies Portfolio, Trading, OMS,
attempts, references, events or reconciliation records.

`UNKNOWN != NOT_SUBMITTED`, `AUTO_RESUBMIT=FORBIDDEN`. Restart never resets an Order or
turns uncertainty into retry. Duplicate observation and partial-fill semantics are unchanged.

Exactly one additive migration follows `0012_phase10_kis_paper_adapter`:
`0013_phase12a_worker_operations`. It creates leases/progress/audit in private `operations`,
revokes PUBLIC access and enables RLS without public policies, matching existing private
owner-role conventions. Append-only audit rejects UPDATE/DELETE/TRUNCATE; leases reject
DELETE/TRUNCATE. Downgrade refuses when any operations evidence exists. Phase 9/10 tables
and historical migrations are unchanged. Separate operator DB role/TLS/grant deployment
remains external debt; browser roles receive no operations access.

Worker checks actual Alembic revision and never runs migrations. Phase 12A packaged the
revision constant/runtime only. Phase 12B1 now delivers exact migration material with a
bundle-relative config, external digest verification, embedded build identity and an
offline installer/receipt; migration remains an explicit separate operator action.
See [release/delivery runbook](RELEASE_DELIVERY.md). API `/health/live`, `/health/ready`
and `/version` retain their API-process semantics.

## Observations and external evidence debt

Allowlisted stable lifecycle enums produce append-only audit and structured JSON logs.
No arbitrary exception/provider/credential payload can enter the log/status contract.
Typed provider-neutral metrics expose observed worker progress/state, heartbeat age,
ownership, recovery completeness/order count, UNKNOWN count and authority error count.
No instance/order identifier is a metric label. `METRIC_CONTRACT_IMPLEMENTED=YES`,
`METRICS_EXPORTER_IMPLEMENTED=YES`, `ALERT_DELIVERY_IMPLEMENTED=LOCAL_ONLY`
through the separate Phase 12B2 package. Existing `MetricObservation.worker_up`
compatibility remains; the qualified textfile exporter deliberately omits that family.

Deferred: real VM, Ubuntu 24.04/x86_64/Python 3.12 venv/systemd installation and process-manager
evidence, NTP evidence (`NOT_VERIFIED`), DB role/TLS deployment, secret store, artifact
repository, deployment approval/rollback drill, observability collection/scheduling,
alert receiver, encrypted backup storage, disposable restore drill, real KIS authentication,
real account/product confirmation, real single-sender fencing and PAPER submit transport.
No container/registry/Kubernetes, remote provisioning, production deployment, alert SaaS,
production backup/restore or Phase 12C package is implemented. The separate source-only
[12B3 synthetic recovery drill](RECOVERY_DRILL.md) awaits authoritative acceptance;
`PHASE_12B3=NOT_COMPLETE`. Phase 12B1 supplies
candidate delivery, systemd static policy and disposable local release drill only;
its accepted completion does not mean a production deployment. Phase 12B2 supplies
local observation and notifications only; real collectors and receivers remain deferred.

```text
BOUNDED_TRADING_CORE_READY=YES
TRADING_CORE_READY=NO
BACKTEST_GRADE_READY=NO
PIT_DATASET_READY=NO
P2_PIT_DATASET_READY=NO
P2_BOUNDED_INGEST_READY=NO
MARKET_DATA_GATE=NO_GO
PAPER_READY=NO
LIVE_READY=NO
REAL_KIS_CONNECTIVITY_VERIFIED=NO
NO_AUTH_LOCAL_ONLY=YES
WEB_SERVER_BINDING=LOOPBACK_ONLY
REMOTE_DASHBOARD_SECURITY_GATE=CLOSED
```

## Validation checkpoint

Historical Phase 12A local checkpoint: PostgreSQL integration was SKIPPED: TEST_DATABASE_URL and a local PostgreSQL service
are unavailable. Eight real PostgreSQL tests run against fresh generated disposable DBs
in Foundation CI, covering migration/security/downgrade, collision/generation/DB time,
stale progress/expiry/clock reversal, append-only evidence and persisted read-only recovery.
Foundation CI remains authoritative for PostgreSQL and exact feature-head acceptance.
Local verification: **1082 pytest passed / 133 skipped / 3 warnings** (71 new deterministic
Worker/recovery tests passed; 8 new PostgreSQL tests skipped). Ruff, formatting, mypy,
strict pip-audit (60-second registry timeout), offline Alembic upgrade SQL compilation,
wheel/sdist, fresh isolated installed-wheel Worker CLI and API import/health/version smokes, frontend npm ci, **65 tests**,
ESLint, TypeScript, Next build, client-secret isolation, production smoke and retained
four-viewport browser regression passed. Offline SQL compilation does not constitute a
PostgreSQL migration/constraint PASS. Runtime identity for local pre-commit smoke used
the exact verified baseline SHA; CI supplies the eventual feature commit SHA.

The baseline lint dependency path `@next/eslint-plugin-next -> fast-glob -> micromatch ->
braces` acquired a high-severity [unpatched advisory](https://github.com/advisories/GHSA-vfj7-8cjw-p6xm).
To retain the existing mandatory npm security gate, a scoped **dev-tool-only** override
replaces that plugin's `fast-glob` with locked `tinyglobby@0.2.17`, already used by the
repository's dev tools. The plugin uses its supported `globSync(pattern, {onlyDirectories})`
API. A compatibility test verifies default/literal/brace/array directory resolution in
the repository. `npm audit --audit-level=high` now reports **0 vulnerabilities**; no audit
suppression, Next version downgrade, runtime/UI source or product API change was made.

Next work: `PHASE_12B3_BACKUP_RESTORE_ROLLBACK_FOUNDATION_ACCEPTANCE`.
