# Phase 12B1 release and delivery foundation

The [Phase 12C managed runtime](MANAGED_RUNTIME_SCHEDULING.md) adds application code
and observer unit templates inside the existing wheel, protected by the same bundle,
wheel, receipt and installed-file verification. ReleaseManifestV1, fixed outer bundle
member names and migration head 0013 are unchanged. Its runbook is included in the
existing RELEASE_RUNBOOK.md payload. Status:
`PHASE_12C=IMPLEMENTATION_PENDING_AUTHORITATIVE_ACCEPTANCE`; `PHASE_12_COMPLETE=NO`.

Status: `PHASE_12B1=COMPLETE`. Corrective [PR #59](https://github.com/tlsghwls44/Richman/pull/59)
merged as `dcc694e63f9d4a9fffb09f2f5339de36321886b0`; exact-merge
[Foundation CI #202](https://github.com/tlsghwls44/Richman/actions/runs/37181222762)
PASS, including the installed release drill. Its `phase12b1-release-bundle`
artifact is ID `11295311586`. This is the accepted baseline for Phase 12B2.
Current accepted observer: `PHASE_12B2=COMPLETE`; [PR #60](https://github.com/tlsghwls44/Richman/pull/60)
merged as `ef7ac3e1fb2a7c12325d819771cde0814fff4730`; exact-merge
[CI #205](https://github.com/tlsghwls44/Richman/actions/runs/37191143420) PASS;
release artifact ID `11298813108`;
see [observability and alert runbook](OBSERVABILITY_ALERTS.md).
`PHASE_12B_COMPLETE=NO`, `PHASE_12_COMPLETE=NO`.

Historical failed acceptance, superseded by CI #202:
[PR #58](https://github.com/tlsghwls44/Richman/pull/58) merged as
`449de885bbe26ad2b29ad098c03fd223ad668b99`, but exact-merge
[Foundation CI #197](https://github.com/tlsghwls44/Richman/actions/runs/37169133884)
FAILED on attempts 1 and 2 in the disposable release drill. A forward
observer correction was required. Before its final stabilization, PR #59 exact-head
[Foundation CI #199](https://github.com/tlsghwls44/Richman/actions/runs/37177674210)
FAILED at the first READY observation despite push CI #198 passing. The failed
traceback did not render its existing safe observer evidence; it does not establish
the exact failed predicate or the READY timing race as that run's sole cause.
These failures remain historical evidence; they do not describe the accepted #202 baseline.

Phase 12A is COMPLETE: [PR #57](https://github.com/tlsghwls44/Richman/pull/57)
merged as `9519bb5e3a3c872f3f6d8b8a3bd2f2d2b1e95282`; exact-merge
[Foundation CI #193](https://github.com/tlsghwls44/Richman/actions/runs/37091628868)
PASS. `PHASE_11_COMPLETE=YES`, `PHASE_12A=COMPLETE`.

## Candidate contract and trust

`RICHMAN_RELEASE_TAR_V1`, schema 1, delivers a
`DISABLED_FOUNDATION_RELEASE_CANDIDATE` with operational scope
`DISABLED_SYNTHETIC_FOUNDATION`. The supported runtime is Linux, glibc >= 2.28,
x86_64, CPython 3.12, ABI cp312, platform manylinux_2_28_x86_64. Windows is a
development/cross-build environment only; no Windows runtime, ARM or other Python
support is claimed. Manifest target describes that compatibility contract; observation
records the actual builder Python/OS/architecture and receipt records the actual
installed runtime. CI builds and installs on Linux CPython 3.12.

The uncompressed tar contains the exact Richman application wheel, runtime-only
hash lock, binary dependency wheelhouse, migration versions 0001 through 0013,
unchanged env.py/script.py.mako, bundle-relative alembic.ini, systemd template,
this runbook, manifest.json and SHA256SUMS. It excludes checkout metadata, .env,
developer tools/caches, application tests and runtime credentials. Some third-party
wheels include their own upstream tests/resources; accepted upstream bytes are
retained to preserve their exact locked hashes.

The manifest includes exact source SHA, application version, build inputs/identity,
target, wheel/lock/wheelhouse hashes, migration head/inventory, full payload
inventory, scope and constrained CI/build observations. Every payload entry has a
normalized relative path, size and SHA256. The two envelope files cannot inventory
themselves recursively: manifest.json inventories **every payload file**, SHA256SUMS
covers **every payload file and manifest.json**, and the trusted external bundle
digest covers **every archive byte including both envelope files**. The verifier
requires this exact envelope and rejects any extra member.

Build input digest is SHA256 of UTF-8 JSON with sorted keys, compact separators and
ASCII escaping, containing source_git_sha, application_version, runtime_lock_sha256,
target, migration_inventory_digest, migration_head, operational_scope and
artifact_format. Migration digest is SHA256 of the canonical sorted migration
inventory (including bundle alembic.ini). `build_id = "richman-" + build_input_digest`.
Embedded JSON is generated in a temporary exact-commit build tree. It is never a
manually maintained source file. Build UTC/CI observations do not change build ID.
`ARTIFACT_REPRODUCIBILITY_CLAIM=IDENTITY_REPRODUCIBILITY_ONLY`; byte-identical rebuilds
are not claimed. The archive has fixed member metadata and sorted order.

Bundle self-checks do not establish provenance. Obtain source SHA and bundle digest
from independently trusted, exact-head CI evidence. Treat acceptance-inputs.json
as transport of that evidence only after authenticating its CI origin. Never derive
your approval digest from an untrusted downloaded bundle. Run the verifier from an
independently reviewed tooling checkout; do not execute downloaded bundle code to
decide whether that bundle is trusted. Verification uses only the standard library
and no DB, network or Broker access.

## Build and verify

Use the accepted locked development environment (Python 3.12). Builder reads
`git archive <exact SHA>`, never the working tree; local uncommitted edits cannot
enter the artifact. Download is confined to the build phase. Runtime lock versions
are constrained to requirements.lock; no dependency upgrade is part of 12B1.

```sh
python tools/release.py build --source-sha "$SOURCE_SHA" --output /tmp/richman-candidate
python tools/release.py verify /tmp/richman-candidate/release.tar \
  --expected-source-sha "$SOURCE_SHA" --expected-bundle-digest "$TRUSTED_BUNDLE_SHA256"
```

An optional prepopulated `--wheelhouse` is checked against the exact runtime lock,
target tags and full inventory before inclusion. All packages must have matching
binary wheels; no sdist or package resolution is allowed at install time. Hash
checking and binary-only installation follow [pip secure installation guidance](https://pip.pypa.io/en/stable/topics/secure-installs/).
Cross-platform verification checks target metadata/tags without claiming a runnable
local install; `verify --require-host` also checks the actual installation platform.

## Offline installation and installed identity

Prepare an empty parent directory outside the source checkout. Use the exact
manifest build ID as the new release directory name; it must not exist, be a
symlink, or pass through a symlink. No current symlink is switched.

```sh
python tools/release.py install /tmp/richman-candidate/release.tar \
  --expected-source-sha "$SOURCE_SHA" --expected-bundle-digest "$TRUSTED_BUNDLE_SHA256" \
  --release "/opt/richman/releases/$BUILD_ID"
"/opt/richman/releases/$BUILD_ID/venv/bin/richman-worker" version
```

Verifier completes before the directory is created. The venv is created at its final
path and never moved. Installation uses only the bundled wheelhouse with --no-index,
--require-hashes, --only-binary :all:, --no-deps and disabled cache/config/index
inheritance. Every pip subprocess has socket/DNS instrumentation; a network attempt
fails acceptance even if pip catches its error. Then pip check, exact installed
application file comparison, version and bounded unavailable-DB status smokes run.
No DB connection/migration/service activation occurs during installation.

installation-receipt.json is created exclusively and made read-only. It records
bundle/manifest/wheel digests, build ID/source SHA, migration expectation, final path,
installation UTC, runtime observations, verification status and scope. It contains
no credentials and grants no trading authority. Installed version/status expose this
identity; installed modules are checked against the wheel. Local unbuilt development
returns UNKNOWN/UNAVAILABLE/UNVERIFIED. An embedded wheel without a verified receipt
is UNVERIFIED and cannot run. Supplied GIT_SHA/WORKER_EXPECTED_GIT_SHA must match the
embedded SHA; mismatch fails closed. Git and PYTHONPATH/source checkout are unnecessary.

Failed installation leaves INSTALLATION_INCOMPLETE in the newly created directory
for inspection. Re-entry fails; the operator must inspect and separately dispose of
that exact failed directory. Tooling never deletes unrelated files, overwrites a
verified release, activates an artifact or implements automatic rollback.

## Migration delivery and compatibility

`MIGRATION_CHANGE_REQUIRED=NO`; head remains 0013_phase12a_worker_operations.
No 0014 or historical migration change. Installer never calls alembic upgrade.
From outside the repository, supply only an explicitly approved synthetic disposable
database to the migrator environment and run the installed Alembic executable:

```sh
"$RELEASE/venv/bin/alembic" -c "$RELEASE/alembic.ini" current
# Explicit operator action, separate from installation:
"$RELEASE/venv/bin/alembic" -c "$RELEASE/alembic.ini" upgrade 0013_phase12a_worker_operations
"$RELEASE/venv/bin/python" -I -m core.release.cli database-check
```

The bundle config has no prepend_sys_path: migration imports resolve against the
installed wheel. Read-only classifier returns COMPATIBLE for exact 0013,
UPGRADE_REQUIRED for exact 0012_phase10_kis_paper_adapter, INCOMPATIBLE for missing,
multiple, unknown/future revisions. The Worker already blocks ownership/startup
unless the actual DB revision is exact 0013. supported_db_revisions is exactly
["0013_phase12a_worker_operations"]. `N_MINUS_1_COMPATIBILITY=NOT_VERIFIED`; a future
N/N-1 claim requires both accepted installed application versions tested against
the forward schema. No historical release/rollback drill is claimed.

## systemd template and disposable drill

Render using `python -I -m core.release.cli systemd-render` with absolute release,
external state and EnvironmentFile paths. Template-only policy uses a dedicated
non-root user/group, exact installed executable, external working directory,
read-only release and writable designated state, journal stdout/stderr, SIGTERM,
control-group kill and 60s stop timeout. Restart=on-failure, RestartSec=5s,
StartLimitBurst=3 within 300s; RestartPreventExitStatus=2 3 prevents auto-restart of
FAILED and DEGRADED/unsafe exits. No inline trading/Broker variables/listener.
Restart prevention follows the [systemd service contract](https://raw.githubusercontent.com/systemd/systemd/main/man/systemd.service.xml).
SocketBindDeny=any prevents binding and IP policy permits only loopback disposable
PostgreSQL. Static policy tests and systemd-analyze verify do not establish actual
service runtime acceptance. No systemctl, service installation/start or VM occurs.

```sh
python tools/drill_release.py --bundle /tmp/richman-candidate/release.tar \
  --expected-source-sha "$SOURCE_SHA" --expected-bundle-digest "$TRUSTED_BUNDLE_SHA256"
```

TEST_DATABASE_URL must refer to disposable loopback PostgreSQL with permission to
create a disposable generated database. The drill explicitly migrates that fresh DB,
publishes an accepted synthetic fixture, launches only the installed Worker, checks
version/status/recovery, observes bounded collision/restart, sends SIGTERM, introduces
accepted UNKNOWN fixture evidence and proves UNKNOWN stays UNKNOWN with no resubmit.
Snapshot every durable table except operations.worker_leases/progress/audit before
and after, including Research/Portfolio/Trading/OMS/reconciliation/KIS fake authority.
Drill classification is DISPOSABLE_LOCAL_RELEASE_DRILL. Without local test DB,
POSTGRES_LOCAL_INTEGRATION=SKIPPED; Linux/PostgreSQL CI evidence remains authoritative.

The 15-second observer uses state-specific acceptance. A sampled READY still requires
complete safe recovery with zero UNKNOWN. UNKNOWN/DEGRADED requires `complete=false`, the exact
expected UNKNOWN count, complete replay counts and no authority/budget/availability
or other recovery blockers. Both require current valid ownership, a fresh heartbeat,
verified receipt and disabled PAPER/LIVE trading flags. UNKNOWN acceptance never
accepts RECOVERING.
The independent installed guard still requires the inspector's in-memory completed
summary; the durable non-ready hold intentionally clears only its complete flag.

Before each child launch, status must show no current owner. The observer records
the DB timestamp and previous generation/instance. Acceptance requires the next
generation and a different instance. A completed sampled checkpoint also requires
`last_completed_check_at == progress_at`
strictly after the baseline DB timestamp and no later than the status DB timestamp.
Acquisition resets recovery evidence; each RECOVERING renewal clears the completed
timestamp, completed renewal sets both timestamps together, and mark_non_ready
preserves those timestamps and counts. This binds the hold to this restart's
completed UNKNOWN inspection without a new persistence field or audit query.

READY is also a durable milestone for the current generation. The accepted Worker
removes READY before the next inspection. With the drill's unchanged 0.5-second
heartbeat interval, a check lasting at least that interval leaves only the run
loop's 0.01-second minimum yield before the next recovery; unchanged 0.1-second
polling can miss every READY window. Deterministic tests execute the actual run
loop with virtual time to prove this relationship, without scheduler assumptions.

When READY is missed, the drill reads one aggregate from append-only
operations.worker_audit in a read-only repeatable snapshot. It filters exact
environment/runtime_scope/instance/generation and DB timestamps after the launch
baseline. Ordered LEASE_ACQUIRED, STATE_CHANGED to READY and RECOVERY_COMPLETED
prove successful ownership renewal and complete safe recovery; later unsafe audit
evidence invalidates the milestone. No audit rows are changed and no migration
or Worker/domain behavior changes.

After the audit snapshot, status is read again. Only a safe sampled READY or the
same current/fresh instance/generation in RECOVERING may pass. RECOVERING must
carry the reset summary and null completed-check timestamp of the next bounded
inspection, with progress after the READY milestone and status DB time after the
audit snapshot. DEGRADED/FAILED/STOPPING/DISABLED, stale/expired ownership, stale
heartbeat, unverified receipt and unsafe trading flags are rejected. The child
must still be alive before collision and SIGTERM validation. This acknowledges a
past safe recovery without treating an in-progress inspection as complete.

Run-child stdout/stderr go to disk-backed temporary files, closed and removed on
success and failure. Reads after exit are bounded to the final 64 KiB per stream;
the final stdout JSON and at most 16 recognized lifecycle event names are inspected.
Known drill failures retain allowlisted codes and bounded enum/bool/count observer
evidence. Raw child output, exception messages, environment values and identifiers
never enter failure JSON. Unexpected failures remain sanitized. DrillObservationError
renders the same canonical allowlisted JSON in pytest tracebacks and standalone
CLI output, including current-owner and READY milestone predicate booleans.

## Boundaries and next acceptance

CI uploads nonempty phase12b1-release-bundle with manifest, tar, checksums and external
identity observations. PR artifacts are exact PR-head candidates; push/main artifacts
are exact-commit candidates. Neither is deployment or release acceptance. Financial
runtime CI secrets are NONE; only disposable PostgreSQL test configuration is used.
Canaries are fake, with explicit absence checks over bundle, manifest, inventory,
receipt, CLI logs/errors and rendered template.

The Phase 12B2 package adds local read-only metrics and bounded local notifications.
Its modules and installed `richman-observe` entrypoint are carried in the application
wheel. The observer runbook is appended to the existing `RELEASE_RUNBOOK.md` payload;
manifest schema 1, payload names, verifier trust model, migrations and systemd template
remain unchanged. The separate [12B3 source-only synthetic recovery drill](RECOVERY_DRILL.md)
reuses the trusted release builder/installer for source-rebuilt N and exact candidate N+1;
authoritative acceptance is pending (`PHASE_12B3=NOT_COMPLETE`). No production backup
CLI, real artifact storage/Secrets, systemd/VM deployment or 12C PAPER work is added. Web/API contracts
and product frontend remain unchanged.
NO_AUTH_LOCAL_ONLY=YES; WEB_SERVER_BINDING=LOOPBACK_ONLY;
REMOTE_DASHBOARD_SECURITY_GATE=CLOSED. UNKNOWN != NOT_SUBMITTED;
AUTO_RESUBMIT=FORBIDDEN; TRADING_ENABLED=false; LIVE_TRADING_ENABLED=false.
REAL_KIS_CALLS=0; BROKER_CALLS=0; ORDER_SUBMISSION=0; ORDER_MUTATION=0.
BOUNDED_TRADING_CORE_READY=YES; TRADING_CORE_READY=NO; BACKTEST_GRADE_READY=NO;
PIT_DATASET_READY=NO; P2_PIT_DATASET_READY=NO; P2_BOUNDED_INGEST_READY=NO;
MARKET_DATA_GATE=NO_GO; REAL_KIS_CONNECTIVITY_VERIFIED=NO; PAPER_READY=NO; LIVE_READY=NO.
Next: PHASE_12B3_BACKUP_RESTORE_ROLLBACK_FOUNDATION_ACCEPTANCE.

## Historical post-merge observer rework local validation

READY milestone stabilization after PR CI #199: Windows development validation
passed 1,255 pytest / 137 skipped / 3 warnings; targeted release/drill tests passed
173 / 4 skipped. The skips are 135 PostgreSQL tests and two Linux-only
installed-release/systemd tests. `POSTGRES_LOCAL_INTEGRATION=SKIPPED`. Ruff, format,
MyPy (90 files), strict pip-audit (no known vulnerabilities), wheel/sdist,
repository secret guard and git diff check passed. New coverage includes the
actual Worker timing relationship, READY missed by every poll, read-only audit
scope/instance/generation/time filters, current-state revalidation, no-milestone
rejection, redacted canonical pytest tracebacks, and a deterministic PostgreSQL
milestone/next-RECOVERING integration test for remote CI. Timeout, heartbeat and
polling intervals are unchanged. Worker/domain, migration, workflow and frontend
source remained unchanged. This checkpoint recorded rework readiness before the
subsequent PR merge and exact-merge CI #202 completed Phase 12B1.

Windows development: 1,208 pytest passed / 136 skipped / 3 warnings; targeted
observer/release tests: 126 passed / 3 skipped. The skips remain 134 PostgreSQL
tests and two Linux-only installed-release/systemd tests.
`POSTGRES_LOCAL_INTEGRATION=SKIPPED`; no local PostgreSQL or Linux runtime PASS
is claimed. Ruff, format, MyPy (90 files), strict pip-audit (no known
vulnerabilities), wheel/sdist, repository secret guard and git diff check passed.
Deterministic tests cover missed transient complete=true states, recurring
RECOVERING/DEGRADED samples, unsafe/old checkpoints, timeout-boundary rejection,
safe known failure codes and a finite child writing over 1 MiB to each stream
while polling and orderly shutdown continue. The new branch is added only to the
existing CI push filter; all backend/frontend acceptance steps remain required.

## Local implementation validation checkpoint

Windows development validation after the CI #194 query correction: 1,125 pytest
passed / 136 skipped / 3 warnings.
The 136 skips are 134 PostgreSQL-dependent tests (including the new release drill)
and two Linux-only installed release/systemd acceptance tests. The new release
package contributes 43 local passes and 3 skips. Ruff, format check, MyPy, strict
pip-audit, wheel/sdist, development installed-wheel Worker version/status/rejection
smoke, genuine target wheelhouse and exact-source bundle/embedded identity verification,
secret canaries, hostile inputs, static systemd policy and semantic build identity
reproducibility passed. No Windows release-runtime acceptance is claimed.

Frontend product source changed: NO. npm ci, 65 unit tests, ESLint, TypeScript,
Next production build, client-secret isolation, production server smoke and retained
four-viewport browser regression passed; npm audit found 0 vulnerabilities. Local
PostgreSQL and Linux installed release/systemd acceptance remain SKIPPED; exact-head
Linux CI is authoritative. Candidate testing before the single feature commit uses
a disposable fixture repository, never an intermediate commit in this feature branch.

Exact-head [Foundation CI #194](https://github.com/tlsghwls44/Richman/actions/runs/37165872717)
on `c8069f8b1b729080c5fcc23c1bd5711f0b6443ce` passed Frontend foundation and
1,259 backend tests, including Linux offline install/identity and systemd analysis.
One PostgreSQL release drill failed because a literal SQL LIKE wildcard reached
psycopg's parameter parser. The snapshot query now binds that pattern through
SQLAlchemy; a regression exercises actual psycopg query adaptation without a DB.
PM explicitly authorized one additional corrective commit and one normal push
because the original single push was already used. CI #194 has no successful
deployment-drill or uploaded release-artifact evidence; acceptance requires a
successful exact-head corrective CI run.
