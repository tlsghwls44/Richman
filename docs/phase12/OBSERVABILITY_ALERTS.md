# Phase 12B2 observability and alert foundation

Status: `PHASE_12B2=COMPLETE`. [PR #60](https://github.com/tlsghwls44/Richman/pull/60)
merged as `ef7ac3e1fb2a7c12325d819771cde0814fff4730`; exact-merge
[Foundation CI #205](https://github.com/tlsghwls44/Richman/actions/runs/37191143420)
PASS; release artifact ID `11298813108`.
`PHASE_12B_COMPLETE=NO`, `PHASE_12_COMPLETE=NO`.
Scope: `DISABLED_SYNTHETIC_FOUNDATION`, LOCAL or DEVELOPMENT only.

Accepted baseline: `origin/main@dcc694e63f9d4a9fffb09f2f5339de36321886b0`,
[PR #59](https://github.com/tlsghwls44/Richman/pull/59) merged,
[Foundation CI #202](https://github.com/tlsghwls44/Richman/actions/runs/37181222762)
PASS on that exact SHA, `phase12b1-release-bundle` artifact ID `11295311586`.
`PHASE_11_COMPLETE=YES`, `PHASE_12A=COMPLETE`, `PHASE_12B1=COMPLETE`.
Historical release drill failures in CI #197 and #199 are retained in the release
runbook; they were superseded by this accepted baseline.

## One local observation

The installed CLI performs one DB observation and passes that same frozen snapshot
to both the metrics and alert branches:

```sh
richman-observe once --metrics-directory /srv/richman/metrics --state-directory /srv/richman/observe
```

The parent `/srv/richman` must already exist. The command creates only the final
metrics/state directories when absent. Use distinct directories owned by the observer
user. This CLI does not install or start a service or timer. The separate
[Phase 12C managed runtime](MANAGED_RUNTIME_SCHEDULING.md) adds a protected oneshot,
monotonic timer and whole-invocation lock. Its 5-second CI profile is bounded test
configuration, not a production cadence or SLA. Exit 1 retains degraded semantics
and is not promoted through SuccessExitStatus. The notification writer lock and
retry/cooldown behavior remain unchanged.
`PHASE_12C=IMPLEMENTATION_PENDING_AUTHORITATIVE_ACCEPTANCE`; `PHASE_12_COMPLETE=NO`.

Configuration uses the existing disabled Worker binding: `APP_ENV`, `DATABASE_URL`,
`WORKER_DATABASE_NAME`, `WORKER_RUNTIME_SCOPE`, `WORKER_HOST_REFERENCE`, `GIT_SHA`,
`WORKER_EXPECTED_GIT_SHA`, and the existing Worker heartbeat threshold (default 15s).
An installed accepted release obtains source identity through its embedded identity
and verified installation receipt. Development uses an explicit exact SHA binding.
All trading and transport switches stay false; broker credentials are rejected.
Do not place credentials in CLI arguments. Configuration values, paths and DB errors
are never echoed. No Git command or source checkout is required by the installed CLI.

Stdout contains one allowlisted JSON result. Stderr contains only typed local JSON
events. Exit codes: 0 successful available READY/DISABLED observation and local
persistence; 1 unavailable/degraded observation with successful local persistence;
2 rejected configuration or actual installed identity/receipt rejection; 3 local
metrics/journal persistence failure. A successfully delivered critical alert still
does not authorize trading or any Worker action. Argument errors are structured;
there is no daemon, HTTP listener, remote operational API or network notification.

## Snapshot and authority

`ObservationSnapshot` schema 1 is frozen, strictly typed, extra-forbid and revalidated
at serialization boundaries, including unchecked model copies. UTC is mandatory.
Maximum serialized size is 16 KiB; rejection never truncates a safety object.
Nullable values represent unknowns. No missing count is replaced by zero.

| Level | Required evidence | Consequence |
| --- | --- | --- |
| W | Bounded DB SELECTs, exact schema 0013, database and deployment/foundation binding | Qualified Worker state, or explicitly confirmed absence of a lease |
| P | Progress matches the current lease instance and generation, valid UTC ordering | Measurable DB-time heartbeat age, even when stale |
| C | Current valid lease and fresh P, acquired <= completed == progress <= DB time, full replay/membership and authority/budget qualification | Completed count/timestamp metrics |

Safe READY and completed-marker-preserved DEGRADED unsafe summaries can supply C.
DEGRADED UNKNOWN holds intentionally retain counts with `complete=false`.
RECOVERING defaults, incomplete inspections, old generations, other instances,
released/expired leases, stale checkpoints and invalid chronology supply no C.
The observer never replays orders, reconstructs authority or calls RecoveryInspector.
FAILED state alone does not manufacture an authority error count of 1.

The independent reader uses a coherent REPEATABLE READ, READ ONLY transaction for
lease, progress and bounded aggregate audit facts. DB SELECT success is distinct from
compatible Worker evidence: schema or binding rejection can have `db_success=true`
with unavailable Worker state. The dedicated engine uses a 3-second connect timeout,
3-second statement timeout and no connection pool wait. A 10-second monotonic budget
is checked between statements and after the read. An in-flight statement remains
bounded by its own timeout; DNS/driver/OS behavior is not an OS hard deadline claim.
No raw SQL, DSN, exception text or arbitrary DB payload enters results.

Lease absence, confirmed release, stale progress and expired unreleased ownership
remain distinct. A stale heartbeat does not imply lease expiry or a dead OS process.
Future DB/progress/audit timestamps, time reversal and invalid ordering reject
qualification with bounded clock evidence. NTP status always remains NOT_VERIFIED.
Scope and owner epoch fingerprints fence internal evidence; they never become metric
labels or notification bodies. Hashes do not authorize a different database/scope.

## Prometheus textfile contract

Exactly these 17 families exist, all Gauge, in this order. The only common label is
`environment="LOCAL"|"DEVELOPMENT"`; only `state` adds a `state` label.

| Family (prefix `richman_worker_`) | Availability/meaning |
| --- | --- |
| observation_timestamp_seconds | UTC observation time as a value |
| observation_available | Available current state evidence, 0/1 |
| db_check_success | Actual bounded attempted DB check, omitted when not attempted |
| db_check_duration_seconds | Monotonic attempt duration, omitted when not attempted |
| state | Seven one-hot states only when state evidence is AVAILABLE |
| heartbeat_age_seconds | Qualified P age, including measurable stale age |
| heartbeat_fresh | P age below the existing Worker threshold, 0/1 |
| ownership_valid | Durable unreleased/unexpired lease evidence, 0/1 |
| lease_generation | Qualified lease generation as a value |
| recovery_complete | Persisted flag for current fresh P, not trading readiness |
| recovery_summary_available | Qualified C exists, 0/1 |
| recovery_summary_timestamp_seconds | Completed C checkpoint only |
| recovery_order_count | C only |
| recovery_event_count | C only |
| unknown_order_count | C only |
| submitting_order_count | C only |
| authority_error_count | C only; never inferred from FAILED |

State ordering is DISABLED, STARTING, RECOVERING, READY, DEGRADED, STOPPING, FAILED.
UNAVAILABLE or STALE state omits the entire state family; seven zeros are forbidden.
Unavailable C omits count/timestamp families; an available real zero is emitted as 0.
`richman_worker_up` is deliberately absent. Existing `MetricObservation.worker_up`
remains compatible but is not exporter input; ownership plus heartbeat does not
prove process, host, systemd or Broker liveness. No order/account/symbol, UUID,
scope, generation, Git/release SHA or broker-reference labels are allowed.

The renderer uses fixed HELP/TYPE text, family/label/state ordering, deterministic
numeric formatting, UTF-8, LF, final newline and no sample timestamp column.
Identical snapshots produce identical bytes. Output above 64 KiB is rejected.
Snapshot/textfile freshness is 30 seconds, separate from the 15-second default Worker
heartbeat. Consumers must check observation timestamp and file freshness: an old
file cannot establish current health. No collector or Prometheus server is installed.

## Local file safety

Metrics directory mode is 0750, `richman.prom` mode 0640. Private state/lock and
notification directory mode is 0700; journal, lock and notification files are 0600.
New directories/files receive explicit modes independent of umask. Existing wrong
modes are rejected rather than silently changing another owner's files.

On Linux, descriptor-relative traversal rejects symlinks, non-directories, writable
ancestors (except sticky shared ancestors such as `/tmp`), wrong-owner final
directories, symlink/reparse targets, non-regular files and hardlinks. Opened directory
descriptors pin the destination during publication; path identity changes fail.
State/notification writers hold independent nonblocking OS filesystem locks; lock
inodes are never unlinked while another process might hold them. A single directory
must bind to one environment/runtime scope/database fingerprint.

Publication exclusively creates a same-directory random `.tmp` file, never a `.prom`
temporary; writes all bytes, sets explicit mode, fsyncs the file, atomically replaces
the target and fsyncs the directory. Before replacement, failures preserve the prior
complete file. After replacement, directory-fsync failure means the complete new
file may already be visible and durability is uncertain; it is reported as failure
without claiming that the old file remains. Partial `.prom` files are never published.
Windows development rejects reparse paths and uses atomic replacement but cannot
claim POSIX mode/ACL enforcement or directory-fsync durability; supported deployment
and those acceptance gates remain Linux.

## Alert decisions

Each rule yields ACTIVE, CLEAR or UNKNOWN. UNKNOWN never clears an incident.
Evidence older than the incident cannot resolve it. Stale/invalid observations do
not resolve domain incidents. Inactive Broker/KIS status has no alert rule.

| Reason | Severity | Authority and clearance |
| --- | --- | --- |
| UNKNOWN_PRESENT | CRITICAL | Qualified C unknown count > 0; clear only from newer qualified safe recovery |
| RECOVERY_UNSAFE | CRITICAL | Qualified C submitting/unfinished/consumed-ready/inconsistency/reconciliation blockers; newer safe recovery clears |
| RECOVERY_AUTHORITY_UNAVAILABLE | CRITICAL | Explicit current progress flag; newer safe recovery clears |
| LEASE_CONFLICT | CRITICAL | Actual scope conflict audit within 300s; confirmed bounded query without recent conflict clears |
| OWNERSHIP_LOST | CRITICAL | Unreleased expired lease or exact-owner renewal failure; confirmed later release or later acquire plus qualified recovery clears |
| HEARTBEAT_STALE | ERROR | Unreleased exact P age >= Worker threshold; same valid owner fresh progress or confirmed clean release clears; new-owner clearance requires later acquired safe recovery |
| DB_UNAVAILABLE | ERROR | Actual failed/timed-out bounded attempt; successful later check clears |
| RECOVERY_INCOMPLETE | ERROR | Authoritative budget-exceeded or completed blocked/incomplete evidence; not temporary RECOVERING; newer safe recovery clears |
| WORKER_FAILED | ERROR | Persisted FAILED or qualified exact-owner FAILED audit; subsequent verified recovery clears |
| SCHEMA_OR_BINDING_INCOMPATIBLE | ERROR | Actual compatibility rejection; successful binding check clears |
| RELEASE_IDENTITY_INVALID | ERROR | Actual installed identity/receipt rejection; verified later identity check clears |
| METRICS_EXPORT_FAILED | ERROR | Local publication failure; successful later publication clears |
| OBSERVATION_STALE | WARNING | Observation age >= 30s; valid fresh observation clears |
| CLOCK_INVALID | WARNING | Invalid UTC/monotonic chronology; valid subsequent chronology clears |

A current-owner durable READY milestone may clear an older incident when its ordered
READY state/completion audit is newer than the incident, current exact progress is
fresh and safe (including an exact RECOVERING reset), and no later unsafe audit
exists. This accepted 12B1 timing contract never reconstructs missing count metrics.
Clean release, no lease, reset zero and missing evidence cannot clear UNKNOWN.
Contender null-generation conflicts are never treated as current owner generations.

## Events, lifecycle and delivery

Immutable `AlertEvent` schema 1 is at most 4 KiB: opaque event ID, fixed component,
environment/scope, reason and summary enums, severity, OPEN/REMINDER/RESOLVED,
UTC first/latest occurrence, occurrence count, resolved flag, dedup key and cooldown
deadline. No arbitrary message, exception, account/order ID, worker UUID or release
identity is permitted. Canonical dedup basis is exactly
`component|environment|scope_category|reason_code`.

Occurrence count means distinct qualifying observations, not orders or DB rows.
The observation UTC high-water mark prevents replay of the same or older snapshot;
audit evidence fingerprints prevent counting a repeated audit. During the default
60-second cooldown, unique qualifying observations aggregate without another event.
At most one outstanding reminder per key is queued. CLEAR queues one RESOLVED,
bypasses reminder cooldown, and preserves order behind any pending OPEN/reminder.
New ACTIVE evidence after resolution creates a new lifecycle and new event ID.

`NotificationAdapter.deliver(DeliveryRequest) -> DeliveryResult` keeps attempts
separate from the immutable event. Only InMemory and LocalFile adapters exist.
There is no provider selection or network call. Each event has at most 3 attempts:
after failed attempt 1, next due >= 1s; after failed attempt 2, next due >= 2s;
third failure is terminal. `once` never sleeps. Subsequent invocations handle due
work. Live monotonic deadlines supplement persisted UTC deadlines where possible.
UTC rollback or monotonic reversal emits CLOCK_INVALID and forbids early dispatch
or unsafe clearance. Across restarts, UTC deadlines persist; NTP is not verified.

Before each adapter call, the pending immutable event and consumed attempt are
durably stored with AMBIGUOUS result. A crash around dispatch conservatively consumes
that attempt; remaining attempts may deliver a duplicate. EXACTLY_ONCE_DELIVERY_CLAIM=NO.
Delivery is bounded best-effort. Terminal results are retained per reason. Delivery
failure emits only local evidence and never recursively creates a delivery alert.

## Journal and bounded notification retention

Journal schema 1 retains scope binding, current/prior epoch fence, active lifecycles,
resolution history, cooldown, pending events and attempt/result state. File cap is
256 KiB, reason capacity 16, pending capacity 32. Overflow rejects without silently
evicting live safety events. Corruption, unknown schema, scope mismatch, invalid
chronology, old generation/changed same-generation owner, write failure or lock
conflict fails the notification branch closed. Never delete/reset a journal to hide
an incident or retry count. Metrics continue independently where possible.
Persisted JSON must match the complete canonical encoding produced by the writer;
missing fields, duplicate JSON keys or manual reformatting are rejected, not repaired.

LocalFile retains at most 64 records AND 256 KiB in canonical safe JSON. Same event
ID plus identical bytes is idempotent success; same ID plus different bytes rejects.
The sink does not automatically rotate or evict records when full: it rejects new
delivery, which remains subject to the same three-attempt cap. Operational retention
and a real receiver belong to later deployment work; this local bounded sink is not
an external alerting service. All persistence uses the same guarded atomic protocol.

Local observer taxonomy is exactly METRICS_EXPORT_STARTED, METRICS_EXPORT_COMPLETED,
METRICS_EXPORT_FAILED, ALERT_EVALUATED, ALERT_DELIVERY_ATTEMPTED,
ALERT_DELIVERY_SUCCEEDED, ALERT_DELIVERY_FAILED, ALERT_RESOLVED,
ALERT_JOURNAL_FAILED, CLOCK_INVALID. These are local structured events, never inserted
into `operations.worker_audit` or its CHECK enum.

## Release and phase boundaries

The wheel includes `core/observability`, `core/notifications`, `services/observability`
and the installed `richman-observe` entrypoint. This runbook is appended to the
existing release runbook payload. Manifest schema 1, trusted verifier, offline
installation/receipt, unchanged 0013 migration head and original release drill remain
acceptance gates. Installed observer smoke runs outside the checkout without Git,
including safe DB-unavailable output, local notification persistence and canary
redaction. No systemd template change or new observer service/timer is included.

Neither exporter nor alerts mutate financial tables, lease/progress/audit, Worker
state, Trading/OMS, reconciliation or order construction. UNKNOWN != NOT_SUBMITTED;
AUTO_RESUBMIT=FORBIDDEN; Broker calls, order submission/mutation and retry construction
are zero. Trading/live remain false. No UI/API/listener changes are included.

External scheduling, collectors/node_exporter, Prometheus/Grafana, log shipping,
real receivers, VM/systemd deployment, firewall/TLS, NTP, production DB roles,
secret store, artifact repository and encrypted backup storage remain external debt.
They do not change observer scope. The source-only synthetic backup/restore/logical
rollback/quarantine drill is implemented separately in [12B3](RECOVERY_DRILL.md),
with authoritative acceptance pending (`PHASE_12B3=NOT_COMPLETE`). Operational deployment/scheduling
belongs to 12C. Actual KIS connectivity, PAPER and LIVE readiness remain NO.

Next work: `PHASE_12B3_BACKUP_RESTORE_ROLLBACK_FOUNDATION_ACCEPTANCE`.
