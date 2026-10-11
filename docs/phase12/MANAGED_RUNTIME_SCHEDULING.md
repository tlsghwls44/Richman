# Phase 12C managed runtime scheduling

```text
PHASE_12C=COMPLETE
PHASE_12C_IMPLEMENTATION=COMPLETE
PHASE_12C_ACCEPTANCE=PASS
PHASE_12_COMPLETE=NO
```

Implementation baseline: `eab916fb3f10f367638287f4cd1f69ec62345aec`. This package exercises
installed disabled processes under actual systemd in disposable Foundation CI.
Windows tests and package builds do not establish actual systemd or PG17 acceptance.
Acceptance requires the exact candidate SHA in both push and PR CI, followed by
exact-main post-merge acceptance. Local implementation does not authorize a merge.

## Accepted integration and exact-main evidence

[PR #63](https://github.com/tlsghwls44/Richman/pull/63) was squash-merged as
[accepted main `c270084bdb2c223ff042ba814b1af149f85dc7a6`](https://github.com/tlsghwls44/Richman/commit/c270084bdb2c223ff042ba814b1af149f85dc7a6).
Push and PR CI passed on approved implementation head
`3da199118669a49fc10251d751f2b6a3039311a1`; exact-main CI then passed on the
accepted integration SHA. The current acceptance record is:

```text
PR=#63
MERGE_METHOD=SQUASH
ACCEPTED_MAIN_SHA=c270084bdb2c223ff042ba814b1af149f85dc7a6

PUSH_CI=#243 PASS
PR_CI=#244 PASS
EXACT_MAIN_CI=#245 PASS
EXACT_MAIN_RUN_ID=38119284599
EXACT_MAIN_EVIDENCE_ARTIFACT=11695735033

LINUX_GATE_A_B_C=PASS
SYSTEMD_LIFECYCLE=21/21 PASS
GUARD_RECORDS=23/23 PASS (exact-main)
FORBIDDEN_CALLS=0
AUTHORITY_39_TABLES=PASS
UNKNOWN_PRESERVATION=PASS
CLEANUP=10/10 PASS
CANONICAL_EVIDENCE=8 FILES PASS
```

| Acceptance stage | Authoritative link | Result |
| --- | --- | --- |
| Approved push candidate | [Foundation CI #243](https://github.com/tlsghwls44/Richman/actions/runs/38115394409) | PASS |
| PR candidate | [Foundation CI #244](https://github.com/tlsghwls44/Richman/actions/runs/38117791011) | PASS |
| Exact accepted main | [Foundation CI #245](https://github.com/tlsghwls44/Richman/actions/runs/38119284599) | PASS |
| Exact-main canonical evidence | [Artifact 11695735033](https://github.com/tlsghwls44/Richman/actions/runs/38119284599/artifacts/11695735033) | Eight files PASS |

Guard record count 23/23 belongs to exact-main CI #245. Historical candidate
counts and failures below retain their original scope. This completes Phase 12C
implementation and acceptance only; `PHASE_12_COMPLETE=NO`, PAPER/LIVE remain
disabled, and the next implementation scope has not been selected.

## Frozen boundaries

Migration head remains `0013_phase12a_worker_operations`. ReleaseManifestV1, the
fixed outer release members, receipt verification, offline install, and Worker
lease/generation semantics remain unchanged. Managed code and observer templates
are wheel members; this runbook is appended inside the existing RELEASE_RUNBOOK.md.
Historical source-rebuilt rollback candidates do not require this new runbook.

`TRADING_ENABLED=false`, `LIVE_TRADING_ENABLED=false`, `AUTO_RESUBMIT=FORBIDDEN`.
PAPER is only the existing disabled configuration label. No PAPER/LIVE execution,
credentials, production provisioning, sender fencing, market/research scheduler,
Web/API/UI changes, production DB, production recovery, or remote notification is
introduced.

## Installed dispatch and unit policy

For a protected release R, control directory C, and run-bound service name U:

```text
R/venv/bin/python -I -B -m core.managed_runtime.cli worker --profile C/U.json
R/venv/bin/python -I -B -m core.managed_runtime.cli observe-once --profile C/U.json
```

The root-owned, canonical V1 profile binds the candidate SHA, bundle/manifest/wheel/
receipt digests, release prefix, DB fingerprint/name, scope, host, unit, UID/GID,
and allowed paths. Validation checks the actual installed receipt and every installed
application file. The exact disabled environment is checked before existing CLI
dispatch in the same process. Unknown environment values, secrets, unsafe paths,
permissions, ownership, and mismatched identity fail closed without echoing values.
The existing Worker loop, DB lease, recovery and observer application are reused.

All service processes run as the freshly created non-root `richman-worker` account.
WorkingDirectory is an empty root-owned protected directory; EnvironmentFile is
mandatory, root-owned 0600. Profiles are root-owned 0440 with the service group.
The release is root-owned read-only. Only each invocation's explicit state directory
and, for the observer, metrics directory are writable. ProtectSystem=strict,
ProtectHome, NoNewPrivileges, restricted address families, loopback-only
IP policy, bind denial, umask and existing Worker hardening are retained.

Worker: Type=simple, Restart=on-failure, existing RestartPreventExitStatus=2 3,
existing restart rate limit, SIGTERM, KillMode=control-group, TimeoutStopSec=60s.
Systemd state, PID and cgroup are process facts only; DB-qualified evidence determines
Worker READY. A clean released lease may admit a new generation using existing rules.
An unreleased lease, including after crash and expiry, is never automatically taken
over. A duplicate cannot replace its owner.

Observer: Type=oneshot, Restart=no, RemainAfterExit=no, TimeoutStartSec=30s,
TimeoutStopSec=5s, SIGTERM and KillMode=control-group. It has no Requires/BindsTo
dependency on the Worker. It can observe an absent, failed, or degraded Worker.

**Exit 1 is not added to SuccessExitStatus.** Existing meanings stay 0 available,
1 degraded/unavailable, 2 configuration/identity rejection, 3 persistence failure.
The CI drill requires repeated exit-1 observations while the actual service remains
failed with Result=exit-code and ExecMainStatus=1; the Worker remains DEGRADED, never
promoted to READY. Timer continuation is a required assertion, not a local acceptance
claim. Managed lock conflict uses exit 4 and `INVOCATION_CONFLICT` before DB/metrics.

## Scheduling and exclusion

The monotonic timer has OnActiveSec=0, OnUnitInactiveSec=I, AccuracySec=100ms,
RandomizedDelaySec=0 and Persistent=false. I is a strictly typed integer between
1 and 60 seconds; the CI test profile uses 5. These bounds are a disposable Phase12C
profile, not a production cadence or SLA. Completion-to-next-start measurements use
monotonic time and a bounded 5-second CI scheduling tolerance. A slow invocation
delays the next invocation; there is no catch-up queue or burst. Stopping the timer
pauses future activation; restarting admits one immediate activation, then resumes
completion-relative scheduling.

Systemd's one active service rule is supplemented by secure nonblocking flock on a
distinct stable `invocation.lock`. It is acquired before DB/metrics access and held
through alerts, journal, retries and notification completion. The notification
`writer.lock` is unchanged. Conflict fails before side effects; no lock inode is
deleted or replaced as stale recovery. Kernel lock release after process death
permits another observation without granting any Worker DB authority.

The optional protected observer test gate is a bounded, 25-second CI checkpoint
before observation, after guard/lock acquisition. Only the owning root controller
can release it with the exact systemd invocation ID. It exercises slow invocation,
duplicate exclusion and crash lock release; it cannot affect Worker lease behavior.

Authorities remain separate: systemd manages processes; the DB lease governs the
Worker; observer flock excludes local invocation; trading single-sender fencing is
out of scope.

## Mandatory actual CI drill and ownership

Foundation CI retains existing backend/frontend/security, release and 12B3 PG17
recovery gates. `tools/drill_managed_runtime.py --preflight-only` requires Linux,
PID1 systemd, system bus, systemctl, unified cgroup, noninteractive sudo and a
root-owned bpftool supplied by linux-tools-generic. The actual root controller
validates effective unit properties and attached cgroup IP/bind BPF programs plus
NoNewPrivileges. Missing prerequisites or hardening support fail; they never skip.

The controller admits only the existing proven disposable postgres:17 CI service
and creates independently owned DBs. The second fixture preserves an UNKNOWN order.
Every DB has the existing process-bound recovery capability. Unit names bind CI run
and random nonce under /run/systemd/system; no /etc unit configuration is changed.
The account must not already exist. Registry entries bind creator PID, exact object,
path inode/device, unit fragment digest, effective fragment path, invocation PID,
process start identity and cgroup. Unrelated resources cannot be adopted.

Cleanup is mandatory, including on failure: timer stop, observer stop, Worker stop,
verify empty cgroups, verify zero DB sessions, revalidate ownership/capabilities,
drop only owned DBs, remove only owned units/paths/account, daemon-reload and verify
unit removal. No wildcard deletion, killall, unrelated reset-failed, stale adoption
or DROP FORCE is used. Incomplete cleanup cannot produce PASS.

## Safety and bounded metadata evidence

Managed invocations arm and durably record call guards before application dispatch.
Broker, KIS, provider acquisition, HTTP transport, order/retry construction, resubmit
and reconciliation mutation attempts are counted before denial. A separate isolated
probe exercises every hook. Missing, partial, unbound or incomplete invocation guard
evidence fails. An owned SIGKILL may leave ARMED evidence only when matched to the
recorded invocation/process and verified empty cgroup; it is not silently treated as
a completed invocation. No guard evidence is synthesized as zero.

CI first runs an independent installed-wheel guard probe using the same protected
profile, isolated Python, setpriv uid/gid/capability drop and exact guard targets.
It does not connect to a database or replace the required actual systemd drill. A
failure blocks the required full drill; CI enforces both results. In `result.json`,
failed probe evidence may add only a fixed stage
enum and a positive exit code bounded to 255. Child failure output, stderr,
tracebacks, environment values and credentials are never published. Without the
exact child failure marker, the stage remains UNKNOWN.

Artifact `phase12c-managed-runtime-evidence` contains exactly:

| File | V1 contents |
| --- | --- |
| runtime-identity.json | Run/candidate/CI identity, installed release and receipt hashes, Python/systemd/boot/PG image identity, owned DB fingerprints, migration head |
| unit-policy.json | Owned unit names, roles, fragment/profile/effective policy hashes, verified policy/cgroup flags, sandbox and exit-1 policy |
| lifecycle-results.json | Bounded named cases, expected/actual typed outcomes, monotonic durations, qualified state/generation/UNKNOWN observations |
| scheduling-results.json | Validated interval/tolerance, bounded invocation IDs/PIDs/times/exits, concurrency, conflict, slow/pause/degraded and journal/retry proofs |
| authority-summary.json | Exact 39-table canonical comparisons, catalog/ACL and scoped operations qualification, UNKNOWN counts/digests, exact external inventory digests |
| safety-summary.json | Explicit disabled switches, forbidden resubmit, eight guard counters, coverage digest/counts, completeness and probe/secret checks |
| result.json | PASS/FAIL and typed codes, six input member hashes, cleanup proof and UTC completion timestamp |
| SHA256SUMS.json | Seven member hashes, excluding itself to avoid a hash cycle |

All files require strict schema_version=1, unknown-field and duplicate-key rejection,
exact types, canonical sorted compact JSON with terminal newline, UTC timestamps,
exact SHA and cross-file run identity. Individual files are capped at 128 KiB and
the complete artifact at 512 KiB; arrays, strings and counters have explicit bounds.
The verifier requires the exact file allowlist and checks bytes/hashes and semantic
PASS prerequisites after owned cleanup. Never export DSNs, EnvironmentFile contents,
capabilities/tokens, raw PG rows, raw logs, payloads or credentials.

Authority comparison excludes only explicitly admitted fresh runtime scopes in the
three operations tables and validates those additions separately. All 39 canonical
tables, ACL/catalog, migration authority, existing UNKNOWN state and external raw
inventory must otherwise remain equal. Observer-only before/after comparison admits
no DB changes. A read-only transaction must reject writes. Existing journal lifecycle,
maximum three notification attempts and cooldown remain unchanged.

## Validation boundary

Local tests cover strict contract/evidence rejection, installed identity, effective
unit policy, secure invocation lock and process-death release, call guards, bounded
cadence, cleanup ownership and CI artifact policy. The required Linux drill adds
actual startup, clean restart, SIGTERM, crash, duplicate, expired unreleased lease,
degraded timer continuation, slow observer, pause/resume, config/secret/path/identity
rejection, read-only DB, canonical authority, UNKNOWN and cleanup evidence. Windows
PG tests retain the existing platform skip policy. Neither these skips nor mocked
unit policy tests are authoritative systemd/PG17 PASS.

## Integrated Guard closeout preflight

The required independent Linux fixture runs before full systemd acceptance. Gate A
witnesses CONFIG, SECRET, PATH and IDENTITY pre-start failures before later unit
admissions, after daemon-reload and after stop. Gate B uses one independently owned
PG17 UNKNOWN fixture and the installed applications for Worker stop/restart/SIGKILL,
Observer FINISHED/repetition/SIGKILL, timer activation and shared-state lock conflict.
It collects every registered service, checks non-overlap, exact 39-table/catalog/ACL
authority outside admitted operations scopes, UNKNOWN preservation and rejection of
copied unit/DB capabilities. Gate C checks Observer/timer policy, injects a duplicate
required timer property through the SHOW parser and requires complete owned cleanup.
Any gate failure blocks full acceptance. No gate writes acceptance or Guard records
on behalf of an application, and these fixtures do not mark Lifecycle cases PASS.

Each gate reports fixed gate/stage/predicate/unit-label enums. Initial pre-start
integrity failures retain their specific predicate; a later cleanup failure cannot
replace it. Full-drill integrity attribution stays in the existing result.json;
the evidence allowlist remains exactly eight files. Raw manager/journal output,
paths, PIDs, credentials and exception text are excluded from failure diagnostics.

A pre-start exclusion requires a proof captured during initial verification and
matching the current profile, fragment, invocation and zero main execution.
The first attempt must be witnessed at `NRestarts=0`; that initial observation
does not establish the final Terminal Closeout count. For each CONFIG, SECRET,
PATH and IDENTITY pre-start rejection, the role-specific contract is:

| Role | Witnessed failed pre-start attempts | Actually executed automatic retries | Final Terminal Closeout |
| --- | --- | --- | --- |
| Worker | 3 distinct attempts: initial attempt plus 2 retries | 2 | `NRestarts=3`, terminal `failed/failed` |
| Observer | 1 attempt | 0 | `NRestarts=0`, terminal `failed/failed` |

Worker `NRestarts` counts scheduled automatic restart jobs, not executed probes.
The third scheduled automatic restart job is rate-limited before a fourth
pre-start attempt; only two automatic retries actually execute. The proof must
witness all three failed attempts and the final terminal state before stop/reload.
All these rejection scenarios leave Main unexecuted, with no Guard records and
no Sandbox side effects. Queued or transitional states alone cannot establish
terminal rejection, and a later stop/reload cannot substitute for the initial
attempt witnesses or change the retained role-specific restart count.

Only a witnessed successful later reload permits the exact cleared
ExecStartPre tuple. Lock-conflict exclusion separately requires witnessed successful
pre-start, exact main exit 4, matching journal metadata/result and a retained
invocation proof. Completed ExecStart/ExecStartPre status may clear after reload,
while the main status remains bound to the proof. This distinction follows
[systemd 255.4 serialization](https://github.com/systemd/systemd-stable/blob/v255.4/src/core/service.c).
Stop alone does not authorize a different rejection state or discarded status.

Collection binds each filename to its invocation and each shared record to the
registered profile using that same state. Tracked PIDs cannot be rebound by a record.
All terminal records, including ARMED SIGKILL records, require corresponding main
process journal metadata. Managed dispatch emits only the fixed MANAGED_GUARD=ARMED
marker; metadata supplies identity. Owned SIGKILL additionally requires a prior
ARMED record, exact process/start binding, a kill time no earlier than guard arming,
and an empty terminal cgroup. FINISHED evidence cannot substitute for an owned kill.
Collection checks remaining units after failure, preserves the first error and
publishes aggregate safety metadata only when every service passes. Resource removal
requires the stop/empty-cgroup witness and rechecks cgroups before any deletion.

## Historical pre-acceptance audit (CI #235–#242)

CI #235–#242 all failed before the accepted CI #243/#244 candidate and exact-main
CI #245. The FAIL/PENDING observations and diagnostic limits in this section
describe those historical candidates; they do not override the current COMPLETE
status above. Existing failure diagnoses are retained without assigning an
unproven cause to runs whose logs did not establish one.

| Historical CI | Stored run | Result |
| --- | --- | --- |
| #235 | [38043873263](https://github.com/tlsghwls44/Richman/actions/runs/38043873263) | FAIL |
| #236 | [38045652482](https://github.com/tlsghwls44/Richman/actions/runs/38045652482) | FAIL |
| #237 | [38050450768](https://github.com/tlsghwls44/Richman/actions/runs/38050450768) | FAIL |
| #238 | [38094552371](https://github.com/tlsghwls44/Richman/actions/runs/38094552371) | FAIL |
| #239 | [38098735356](https://github.com/tlsghwls44/Richman/actions/runs/38098735356) | FAIL |
| #240 | [38107502502](https://github.com/tlsghwls44/Richman/actions/runs/38107502502) | FAIL |
| #241 | [38109420964](https://github.com/tlsghwls44/Richman/actions/runs/38109420964) | FAIL |
| #242 | [38112337571](https://github.com/tlsghwls44/Richman/actions/runs/38112337571) | FAIL |

### CI #236 independent fixture audit

CI #236 failed in the independent fixture with unattributed INTEGRITY_MISMATCH and
did not run full acceptance. Its stored log does not identify the first predicate.
Initial rejection, final closeout, sandbox absence, timer target and injected-policy
checks have been audited, but no historical failing predicate is claimed as proven.
The rejection assertions remain strict. Windows Python 3.12 regressions and MyPy
with --platform linux establish local readiness only; actual Gate A/B/C and Linux
MyPy run on the existing ubuntu-24.04 Actions runner. At that audit point, Phase
12C remained incomplete pending real Linux acceptance and exact-candidate
eight-file evidence. CI #243/#244 and exact-main CI #245 subsequently passed.

### CI #241 DEGRADED qualification audit

CI #241 (`38109420964`, candidate `273a03f4c4380d475a3a8beb1a0b7507f533aaed`)
passed Gate A and failed Gate B at `WORKER_DEGRADED_QUALIFICATION` with both code
and category UNKNOWN. Gate C and actual systemd acceptance were not reached. The
stored log cannot identify the internal checkpoint or exception; no particular
parser, database or process race is established as its root cause.

The qualification now records these checkpoints before executing their operations:
`SETTINGS_AND_STORE`, `SYSTEMD_STATE`, `DATABASE_STATUS`,
`DEGRADED_RECOVERY_WITNESS`, `INVOCATION_BIND`, `JOURNAL_FETCH`, `JOURNAL_PARSE`,
`RECOVERY_BLOCKED_CORRELATION`, `FINAL_STATUS_RECHECK`, `NO_READY_TRANSITION`.
Polling failure retains the last attempted checkpoint and its latest available
observations. The first exception snapshots that checkpoint independently of
cleanup. No extra manager, process, database or journal probes are introduced.

`WORKER_QUALIFICATION` is a bounded console diagnostic, separate from acceptance
evidence. It emits only fixed checkpoint/predicate/category/code enums, allowlisted
systemd and Worker states, exact booleans and bounded UNKNOWN/event counts. It
excludes exception text, notes, tracebacks, identities, PIDs, paths, database URLs
and journal payloads. Existing managed/recovery codes are retained. An exception
without a known code reports `COMMAND_FAILED`; an unlisted exact exception type
still reports category UNKNOWN and fails closed. Cleanup cannot replace the
primary qualification code, category, checkpoint or observations. The evidence
file allowlist and schemas remain unchanged at exactly eight files.

The journal command retains its owned unit/invocation/PID filters, 64-entry bound
and existing command byte/time bounds. Parsing behavior and qualification
predicates are unchanged. Source audit and focused reproduction show that malformed
outer or MESSAGE JSON raises `JSONDecodeError`, which the former exact-type map
did not recognize despite its ValueError superclass. Non-object envelope/MESSAGE
JSON can raise `AttributeError`. Missing MESSAGE raises `KeyError`; a non-string
MESSAGE raises `TypeError`; invalid Worker events raise Pydantic `ValidationError`;
foreign journal metadata or deployment SHA raises `INTEGRITY_MISMATCH`. Invalid
encoding/deep nesting can raise `UnicodeDecodeError`/`RecursionError`. These types
now have fixed categories. Empty journal output, invalid JSON, invalid event
shape, foreign metadata/deployment identity, and generation/instance or blocked
event correlation failures have distinct predicates. JSON decoding remains Python's
existing permissive decoder for duplicate keys/nonfinite literals; this change
does not introduce a new parser policy or infer that such data occurred in CI.

The completed unsafe recovery witness requires exactly one UNKNOWN, an unsafe
recovery summary even when complete is set for checking, and UTC timestamps ordered
completed-check <= progress <= database observation. The product non-ready hold
clears `complete` but preserves the completed-check timestamp. Fresh valid lease
ownership, instance/generation correlation, a current DEGRADED `RECOVERY_BLOCKED`
event, final status requalification and the read-only generation-scoped READY audit
remain mandatory. Invalid lease, stale heartbeat, incomplete checks, foreign
generation and any READY transition remain failures.

Historical CI #235 (`38043873263`, candidate
`71058a53e045f53a2daccfecb0e7db8c19cfcf63`) has an eight-file full-drill artifact
with matched `UNKNOWN_PRESERVATION`, state DEGRADED and unknown_count=1. Its overall
result is FAIL with `GUARD_EVIDENCE_INCOMPLETE`; that individual case is not full
Phase 12C acceptance. Its `worker_ready()` body is identical to CI #241's. The
full scenario starts `unknown-worker` in the second owned database after the safe
Worker lifecycle, rejection scenarios and guard probe. Independent Gate B starts
`worker` in its own freshly migrated/seeded UNKNOWN database after Gate A, then
tests restart/stop/SIGKILL and Observer collection. Different labels, preceding
work and timing do not prove an exception cause.

`start()` binds the running invocation, `worker_ready()` binds it internally, and
Gate B binds it again after qualification. Each call revalidates owned effective
policy, PID, invocation and manager/process cgroup identity before retaining the
same invocation mapping. Repeated binding is redundant validation for a stable
invocation, and disappearance/restart between reads can raise an error; it is not
demonstrated defective. The later fixture binding was not reached in CI #241.
The `/proc` parsing path can also raise unclassified IndexError/decoding errors;
these now receive fixed categories without changing binding or suppressing errors.

This remediation changes drill attribution only. Worker/Recovery/Lease behavior,
Guard authority, UNKNOWN preservation, sandbox policy, lifecycle gates, templates,
database schema and trading switches remain unchanged. Local Windows Python 3.12
tests and Linux-target MyPy established local readiness only. At that remediation
point, actual Linux CI remained pending; Phase 12C and Phase 12 were not complete.
Phase 12C subsequently passed CI #243/#244 and exact-main CI #245; Phase 12
remains incomplete.

### CI #242 journal marker parser remediation

CI #242 (`38112337571`, candidate `af264386a34f5a70b8fd2439bccd5c83e9dc9650`)
passed Gate A and failed Gate B at `JOURNAL_PARSE`, predicate `INVALID_JSON`,
category `JSON_DECODE_ERROR`. Its bounded diagnostic recorded DEGRADED, valid
ownership, fresh heartbeat, exactly one UNKNOWN and a completed unsafe check.
The offending journal MESSAGE was not published. A deterministic reproduction
with the exact Guard marker followed by a valid `RECOVERY_BLOCKED` event fails
in the old parser with that same JSON decoding signature. This establishes a
source-level incompatibility consistent with CI, not the identity of its missing
payload.

Managed `cli.invoke()` flushes `MANAGED_GUARD=ARMED` after Guard arming and before
calling the Worker in the same process. The rendered Worker service retains
`StandardOutput=journal` and `StandardError=journal` and runs that managed entry
point. The owned-unit, invocation and main-PID journal filters therefore admit
the marker. With these matching output settings,
[systemd 255.4 duplicates stdout to stderr](https://github.com/systemd/systemd-stable/blob/v255.4/src/core/exec-invoke.c#L450-L524),
supporting marker-before-event ordering in the shared stream. Historical CI #235
(`38043873263`, candidate `71058a53e045f53a2daccfecb0e7db8c19cfcf63`) has a matched
`UNKNOWN_PRESERVATION` case, DEGRADED with unknown_count=1, in its eight-file
artifact. Its source did not emit the marker; the later fixed-marker contract
made the old all-MESSAGE JSON assumption incompatible. CI #235's overall result
was still FAIL with `GUARD_EVIDENCE_INCOMPLETE`.

Only the harness parser changes. Each envelope must match the queried unit,
invocation and PID before MESSAGE classification. Only the exact fixed marker
is excluded from Worker events, before MESSAGE JSON decoding. Every other
MESSAGE must be a strict JSON `LogRecord` with the Worker component, no extra
fields, no scalar coercion, unique JSON keys and the exact candidate deployment
SHA. Unknown text, altered or JSON-wrapped markers, malformed events and foreign
identity fail closed. An observed marker must be unique and precede Worker
events. The query retains its 64-entry tail, 65536-byte and 60-second command
bounds, and rejects responses exceeding 64 entries. An absent marker is not a
coverage claim: a tail can omit it. Guard-file and terminal journal metadata
checks remain mandatory and unchanged.

The marker cannot supply `RECOVERY_BLOCKED` correlation. Qualification still
requires a current DEGRADED event for the exact instance/generation at or after
the completed unsafe check, final status requalification and the generation-scoped
read-only READY audit. Regressions cover the marker/event pair, bounded windows,
marker count/order, spoofed markers and metadata, foreign SHA, strict event
schema, missing blocked events, foreign instance/generation and forbidden READY.
Existing secret-safe diagnostics, primary failure attribution, cleanup safety,
zero-call Guard checks and the exact eight-file evidence contract are retained.
Product Worker/Observer/Recovery/Lease code, the emitted marker, templates,
database migrations, CI YAML, Guard authority and seccomp/BPF policy are unchanged.
Local Windows validation established readiness only; at that remediation point,
actual Linux acceptance remained pending and Phase 12C and Phase 12 were
incomplete. Phase 12C subsequently passed CI #243/#244 and exact-main CI #245;
Phase 12 remains incomplete.

Historical validation on Windows Python 3.12.13: managed-runtime tests 1138 passed / 4
skipped; full pytest 2669 passed / 239 skipped. Skips require Linux or disposable
PostgreSQL/PG17. Ruff, formatting (296 files), MyPy `--platform linux` (123 source
files), repository guard and diff whitespace checks passed. These results do
not establish Linux Gate A/B/C or actual managed-runtime acceptance.
