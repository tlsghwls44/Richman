# Phase 12B3 backup restore rollback foundation

Status: `PHASE_12B3=COMPLETE`, `PHASE_12B_COMPLETE=YES`.
The accepted read-only audit is closed. N is exact accepted
`ef7ac3e1fb2a7c12325d819771cde0814fff4730` (PR #60, exact-merge CI #205 PASS).
Phase 12B2 is COMPLETE. Phase 12B3 merged through PR #61 as
`d1aef4f7a98145ad726475861dcf6eb522f74994`; exact-merge Foundation CI #216 PASS.
Phase 12C is NOT_STARTED. No production recovery is claimed.

## Source-only interface and acceptance

```sh
python tools/drill_recovery.py synthetic-disposable-backup-restore-rollback \
  --candidate-bundle dist/phase12b1-release-bundle/release.tar \
  --expected-source-sha "$GIT_SHA" --expected-bundle-digest "$BUNDLE_DIGEST" \
  --baseline-checkout "$GITHUB_WORKSPACE/recovery-baseline" \
  --evidence-output "$GITHUB_WORKSPACE/dist/phase12b3-recovery-drill-evidence"
```

The only supported execution context is the current Linux GitHub Actions PG17
service container. No DSN argument, adoption, installed backup CLI, uploaded archive,
production deployment or external object storage is offered. `TEST_DATABASE_URL`
is used only to bootstrap the verified CI service. The harness creates both UUID
databases itself with `template0`; no existing database can become a source/target.
Missing tools/container/version/binding are failures, never SKIP/PASS. Local pytest
without the service may skip PG tests; this does not establish integration acceptance.
CI sets `RECOVERY_DRILL_REQUIRED=true`, so missing prerequisites fail the tests.

The candidate source SHA must equal actual checkout HEAD, differ from N, and match
the externally accepted candidate bundle digest and the installed release receipt.
CI separately checks out exact N, then rebuilds it with the existing trusted release
builder and candidate's verified runtime wheelhouse. This is explicitly
`SOURCE_REBUILT_ROLLBACK_DRILL`: N's new bundle/wheel/build identity is recorded;
it is never labelled the original accepted release artifact. Release manifest V1,
migrations, Web UI and API remain unchanged.

## Ownership and backup authority

An opaque current-process capability binds process PID/object identity, run UUID,
fresh DB name/OID/owner, random 256-bit token commitment, DB sentinel, CI container ID,
official postgres image digest, cluster system identifier and endpoint. An inside-container
psql query must prove the same cluster as the bootstrap endpoint. Name prefix, loopback,
LOCAL and `TEST_DATABASE_URL` alone confer no authority. Container image/DB/sentinel
binding is rechecked before use and before cleanup. A mismatch prevents DROP; cleanup
never forces connections or adopts a database. The whole capability set is validated
before cleanup begins. The bootstrap rejects remote, Supabase, PAPER and production
environments and libpq connection overrides.

Backup is one `pg_dump --format=custom --compress=none` file, using absolute PG17
client paths in that container, schema allowlist `market_data`, `operations`, `public`.
Actual server/client full versions and immutable official image digest enter evidence.
The complete authority is 35 Market Data tables, 3 operations tables, public Alembic
revision, normalized catalog and every DB-referenced synthetic raw object. An additional
unpublished raw object in the fixture proves published-lineage filtering is absent.

Source authority is frozen before dump; idle process connections are closed and active
source sessions rejected. Rows/catalog/raw inventory are compared again after dump.
No published-only or recent-row backup exists. Full object byte length/hash and DB
identity linkage are verified separately. Dump decoding and canonical bytea are scanned
for fake secret canaries before accepting the backup set.

## Independent frozen V1 contracts

| Contract | Binding |
| --- | --- |
| `BackupManifestV1` | Backup/run identity, source release/fixture SHA, PG versions/image, dump/custom-none, sorted full raw inventory, 39-table/catalog/revision summary |
| `RestoreReceiptV1` | Backup manifest/set digest, fresh target/root fingerprints, exact authority and external verification, quarantine digest, disabled recovery and zero-call results |
| `RestoreQuarantineReceiptV1` | Complete hashed original scope inventory, original operations digest, current harness isolation, quarantine independent of lease clock/state |
| `RollbackDrillReceiptV1` | Source-rebuilt N, exact candidate N+1, same forward revision, pre/post activation failure, stop/join, selection N, unchanged authority/operations/UNKNOWN |

Contracts are strict, frozen, extra-field/version rejecting, canonical sorted ASCII JSON
with UTC timestamps and chronological observations. Counters use exact integer zero;
disabled flags use exact booleans. Metadata is at most 256 KiB; inventory is bounded to
4,096 total rows, 16 MiB authority, 32 MiB dump, 64 MiB decoded SQL/set, 32 raw members,
1 MiB/member and 8 MiB raw total. Processes have output/deadline bounds. Over-limit
state fails closed; this foundation is not a generalized production backup tool.

`M = SHA256(canonical manifest)` excludes its own digest. `I` hashes canonical raw
inventory. `S` hashes an external canonical set envelope containing M, the dump member
and raw members; there is no recursive digest field. The accepting registry stores M/S
outside the set and requires the same current-process object. Editing metadata and
recomputing a member checksum cannot make an uploaded archive trusted.

## Restore verification and quarantine

Target is a distinct freshly owned `template0` database with sentinel only, and a new
external root. Preflight rejects extra schemas/relations/routines/types/default ACLs/
event triggers/extensions. Restore uses `--single-transaction --exit-on-error --no-owner
--no-tablespaces`. ACLs remain; no clean/create/parallel/trigger-disable path exists.
Process-owned roots use exclusive descriptor-relative I/O, no-follow opens, atomic
publications and complete file inventory. Traversal, symlink, hardlink, duplicate,
extra and oversized members are rejected before archive execution.

Before any recovery, one repeatable-read, SQL READ ONLY verifier compares all 39 tables:
every row/column, canonical bytea, lineage, original operations rows, revision, catalog
(columns/storage/collation/types/constraints/indexes/functions/triggers, including FK
integrity triggers/ACL/RLS/policies/extensions/default ACL),
and raw object identity/exact bytes. Typed normalization distinguishes numbers/text,
null/empty, exact decimals, array order and bytes. Only row order, OIDs, DB names and
controlled harness owner label are excluded/normalized; no business field is rewritten.
Existing SELECT-only research/backtest/portfolio/OMS/fake KIS authority verifiers are
reused. KRX reconstruction uses pure rules/normalizers and validates existing findings;
no validation writer, repair, publisher or replay publication is called during verification.

All restored operations scopes are quarantined: old, expired, fresh, future and released.
The sidecar is bound to restore/target/operations authority and checked before spawning.
An original/unapproved scope is rejected before Worker subprocess creation or DB write.
Only a new UUID absent from every restored operations table is approved. Original
lease/progress/audit rows are immutable throughout the drill; only approved new scopes
may create disabled recovery evidence. An approval permits one spawn only and cannot
be replayed. Quarantine is a harness gate, not a production
single-sender fencing mechanism or a change to the installed Worker CLI.

## Same-forward-DB rollback lane

On one restored database, the harness performs N disabled recovery; N+1 installed
disabled verification; PRE_ACTIVATION_FAILED injection keeping N selected; a separate
successful N+1 logical selection with a real guarded disabled Worker child;
ACTIVATION_SMOKE_FAILED injection; N+1 SIGTERM/stop/join; selection back to N; and N
recovery under another new UUID. A failed stop/join/compatibility/authority check cannot
produce an accepted rollback receipt. There is no DB downgrade, restore rollback,
operations deletion, ledger rewind or order resubmission.

UNKNOWN is seeded before backup and remains exactly one after restore, N, N+1 and N
rollback. All Market Data rows and original operations remain byte/row exact. The
installed guard forbids HTTP/broker transports, order/retry construction, submission,
execution events and reconciliation writes. Calls must remain zero; full authority
equality additionally proves no order mutation. Every Worker asserts both trading flags
false; `AUTO_RESUBMIT=FORBIDDEN`, `REAL_KIS_CALLS=0`, `BROKER_CALLS=0`.

## Required matrix and evidence

| Gate | Coverage |
| --- | --- |
| Contract/version/digest | Strict V1 rejection, complete sorted inventory, external M/S binding, metadata checker |
| Ownership | PID/object replay/forgery, OID/owner/token/binding/sentinel, no unproven DROP |
| File safety | Traversal, symlink/hardlink, duplicate/extra/size and tampered dump/manifest |
| Dump/restore | Failure, timeout, source mutation, nonempty target, real command failure/atomicity, revision/schema |
| Authority | All 39 rows/columns, canonical bytes, lineage/orphan rejection, ACL/RLS/trigger, missing/tampered raw bytes |
| Recovery/rollback | All restored states denied, new scopes only, UNKNOWN unchanged, N/N+1 forward compatibility, pre/post activation failures, stop/join |
| Regression | Existing release, Worker, observer, backend/frontend gates and secret isolation |

Authoritative acceptance is the Linux backend CI job and exact candidate drill; neither
tool absence nor local skips count as success. Evidence artifact:
`phase12b3-recovery-drill-evidence`, containing only `backup-manifest.json`,
`dump-digest.json`, `external-inventory.json`, `authority-summary.json`,
`quarantine-receipt.json`, `restore-receipt.json`, `rollback-receipt.json`, `result.json`
and `SHA256SUMS.json`. The checker rejects extra/missing/linked/oversized/noncanonical
metadata, wrong candidate identity, digest/cross-receipt mismatch and nonzero counters.
The upload allowlist never includes actual dump, raw payload, DSN or private token.
PASS is published only after successful owned DB and temporary payload cleanup.

Remaining external debt: licensed/durable encrypted backup storage, retention/purge,
production DB roles/TLS/credentials, real artifact repository, original accepted-artifact
rollback lane, operational deployments/single-sender fencing and scheduling. RPO/RTO
remain UNDEFINED; recorded durations are synthetic CI observations only. No Phase 12C
work or PAPER/LIVE/KIS activation is authorized by this package.

## Local validation before authoritative acceptance (2026-10-04)

Ruff check/format, mypy (114 source files), tracked secret guard, wheel/sdist build and
full pytest passed: 1,466 passed / 169 skipped / 3 existing warnings. Recovery unit/fault
tests: 62 passed. The 25 recovery PostgreSQL cases are among the skips and are unverified;
an explicit `RECOVERY_DRILL_REQUIRED=true` run failed with no skip when tools were absent.
Frontend lint/typecheck/65 unit tests/build/client-secret isolation/startup SHA smoke passed.
Browser acceptance is unverified because the local Chromium download was invalid.

Exact N source was rebuilt, verified, offline-installed and confirmed by installed Worker
version. Origin is SOURCE_REBUILT, build ID
`richman-fa7f8e370bf84fc000fd13fc3ac63da5392f2a7f768edda86348eac52861923a`,
bundle digest `c47bc2fd394461a2b425ebf54a27a6bff46686b304361f1f8ac58b1b22bef221`.
This verifies N artifact preparation only. Actual PG dump/restore, N/N+1 same-forward-DB
compatibility, UNKNOWN/operations equality and recovery/rollback receipts remain pending.
No success recovery evidence artifact exists yet. Feature commit/push and PR remain
withheld while the requested acceptance-before-commit condition is unsatisfied.

## CI #208 post-restore authority diagnostics (2026-10-05)

The reported CI #208 failure is after successful archive TOC verification and
`pg_restore`, at exact `AuthoritySummary` equality. Its differing collection/field
is not yet established by runtime evidence. This diagnostic change keeps that exact
comparison, all catalog queries, hashes, normalization and PG17 integration gates.

On mismatch, `DrillError(Failure.AUTHORITY)` carries boolean domain, operations,
catalog and revision match notes. Differing tables expose only fixed allowlisted
names, source/restored row counts and hash-match booleans. Differing catalog
collections expose only fixed collection names and SHA-256 digests of the same
`canonical(tagged(collection))` representation, including collection order and nulls.
Notes are limited to 64 entries, 256 UTF-8 bytes per entry and 16 KiB total including
newline separators. Truncation or serialization failure adds only
`AUTHORITY_DIAGNOSTIC_INCOMPLETE=true` and still raises `AUTHORITY_MISMATCH`.
Snapshot repr is disabled to prevent traceback argument rendering of raw authority.
The existing snapshot capture count/size limits still apply. No raw rows, SQL
definitions, database names, tokens, DSNs, payloads or canonical bytea are logged.

Read-only static audit:

| Area | Finding and disposition |
| --- | --- |
| `--no-owner`, owner labels | New objects belong to the restore connection role; this harness uses `richman` at both ends. Existing owner/ACL substitution is unchanged. `public` remains separately checked against its exact `pg_database_owner` baseline. |
| ACL representation and grantor | Migrations explicitly revoke PUBLIC schema/table privileges. PG17 generates ACL commands relative to default/initial ACLs. Explicit default ACL versus NULL is a candidate representation difference; collection digests must first locate the runtime mismatch. No ACL, grantor, ordering or NULL normalization is added. |
| Internal FK/integrity triggers | The query compares constraint/function names, firing type/enabled state and deferrability, not trigger OIDs or generated internal names. These fields and ordering remain intact. |
| `pg_get_*` definitions | Both captures set `search_path=pg_catalog` and use the same bound PG17 service. Expression/function/index/trigger definitions stay exact; no whitespace or qualification rewriting is introduced. |
| Types/composites | Names, kind/category, length/by-value flags, base/element type names, defaults, owner/ACL and ordered enum labels remain hashed. No selected type field is discarded. |
| `reloptions`, default ACL | Both remain in the catalog digest, including NULL and array order. Migrations contain no `ALTER DEFAULT PRIVILEGES`; no absent/default equivalence is assumed. |
| Column storage/collation | Storage, compression, locality, inheritance count, dimensions and collation names remain exact. PG17 dump handling of default storage/collation is not a reason to omit these fields. |
| RLS/policies, public revision table | Table RLS/force flags, policy definitions/roles and revision-table ACL remain included. Existing public Alembic ACL/policy round-trip tests are unchanged. |

No corrective catalog change is justified yet. The ACL representation candidate is
an inference from migrations and PG17 implementation, not the confirmed CI #208 root
cause. Windows local skips do not establish PG17 acceptance.

Audit references: [PG17 pg_restore ownership](https://www.postgresql.org/docs/17/app-pgrestore.html),
[PG17 dumpACL](https://github.com/postgres/postgres/blob/REL_17_STABLE/src/bin/pg_dump/pg_dump.c),
[PG17 ACL command generation](https://github.com/postgres/postgres/blob/REL_17_STABLE/src/bin/pg_dump/dumputils.c),
[trigger catalog](https://www.postgresql.org/docs/17/catalog-pg-trigger.html),
[type catalog](https://www.postgresql.org/docs/17/catalog-pg-type.html),
[column catalog](https://www.postgresql.org/docs/17/catalog-pg-attribute.html).

## CI #209 catalog field diagnostics (2026-10-05)

Reported CI #209 evidence narrows the mismatch to `schemas` and `tables`: domain,
operations and revision match, while catalog does not. No other collection mismatch
was reported. This change adds diagnostics only; field-level runtime evidence is pending.

Collection digest notes remain first. Additional row notes compare the already
normalized snapshots using only schema identities `market_data`, `operations`,
`public`, and the existing 39 `TABLES` identities. Field labels come from a fixed
allowlist matching the two catalog queries, sorted deterministically. No arbitrary
catalog key, identity or value can become a label. Missing/duplicate/malformed
identities retain the collection digest failure without guessing a row identity.

Nullable ACL/reloptions differences expose only source/restored null booleans;
owner differences expose only `owner_match=false`. ACL text, role/grantor names,
reloptions values and other field values are never emitted. Long shape details use
separate notes. Existing limits remain 64 notes, 256 bytes/note and 16 KiB total;
overflow still ends with the incomplete marker and `AUTHORITY_MISMATCH`.

Read-only ACL representation audit:

| Path | Static observation |
| --- | --- |
| Schema REVOKE | Migration 0003 creates `market_data`, then revokes PUBLIC privileges; 0013 does the same for `operations`. PG17 routes schema grants/revokes through `ExecGrant_common`: it substitutes an object default for NULL, then stores the merged ACL as a non-null catalog value. A revoke with no effective privilege change can therefore leave an explicit default-equivalent `nspacl`. |
| Table REVOKE | The migrations revoke PUBLIC table privileges. `ExecGrant_Relation` likewise substitutes a default for NULL and writes the merged ACL into `pg_class.relacl`. This can retain an explicit default-equivalent representation. |
| Dump/restore | `dumpACL` compares against initial privileges or object defaults. `buildACLCommands` emits only differences; `dumpACL` creates an ACL archive entry only for nonempty SQL. A default-equivalent explicit ACL can consequently have no ACL command to replay, leaving a freshly created object's default representation. |
| `--no-owner` and grantor | The archiver suppresses ownership-setting commands, but does not suppress ACL entries. ACL generation handles a non-owner grantor with session authorization commands. Both harness endpoints use `richman`; that does not justify equating arbitrary owner/grantor strings or NULL and explicit ACLs. |

These implementation paths support an ACL representation hypothesis, not a confirmed
field diagnosis for this run. No ACL sorting, normalization, catalog query, equality,
migration, restore option or post-restore GRANT/REVOKE is changed.

Sources: [PG17 schema/table ACL writes](https://github.com/postgres/postgres/blob/REL_17_STABLE/src/backend/catalog/aclchk.c),
[dumpACL](https://github.com/postgres/postgres/blob/REL_17_STABLE/src/bin/pg_dump/pg_dump.c),
[ACL difference/grantor handling](https://github.com/postgres/postgres/blob/REL_17_STABLE/src/bin/pg_dump/dumputils.c),
[restore ownership/ACL handling](https://github.com/postgres/postgres/blob/REL_17_STABLE/src/bin/pg_dump/pg_backup_archiver.c).

## CI #210 NULL ACL canonicalization (2026-10-05)

Reported CI #210 field evidence confirms only ACL representation differences:
`market_data`/`operations` schemas and their 38 tables have explicit source ACLs
and NULL restored ACLs. Domain, operations and revision match; no owner,
reloptions or other catalog field mismatch was reported.

The two catalog queries now replace NULL schema ACLs with
`pg_catalog.acldefault('n', n.nspowner)` and NULL table ACLs with
`pg_catalog.acldefault('r', c.relowner)`, before the existing text conversion and
controlled owner-label substitution. PostgreSQL supplies its hard-wired defaults;
there is no Python privilege list, ACL parser or new ACL sorting. The existing
39-table admission check still requires ordinary tables (`relkind='r'`). Explicit
ACLs remain unchanged, including empty ACLs and privilege, grant-option, grantor
and ordering differences. Owners are still independently compared.

ACLs remain inside `catalog_digest`, and exact summary equality still raises
`AUTHORITY_MISMATCH` on differences. Public schema owner/ACL baseline verification,
other catalog collections, migrations, security policy, dump scope, restore flags,
RLS/policy/trigger checks and the 39-table authority are unchanged. Diagnostics
compare the captured canonical ACLs; non-default differences still emit only
field names and null-shape booleans within the existing bounds.

PG17 regression tests inspect raw catalog ACLs and PostgreSQL defaults to prove
explicit-default source versus NULL restored equality for both application
schemas and all 39 tables. Negative cases cover PUBLIC SELECT, another existing
role, an empty explicit ACL, WITH GRANT OPTION, schema/table owners and schema
USAGE/CREATE. They require catalog digest differences, unchanged data/revision
authority and `AUTHORITY_MISMATCH`. The public Alembic custom ACL/policy/RLS
round-trip and atomic restore failure tests remain in place. These integration
tests require the existing Linux PG17 harness; Windows skips are not acceptance.

Semantic reference: [PG17 acldefault](https://www.postgresql.org/docs/17/functions-info.html).


## Authoritative acceptance (2026-10-05)

Phase 12B3 is accepted and complete. PR #61 merged candidate
`23da3da4ee6dd5efc12017451315df0084f30e86` into `main` as
`d1aef4f7a98145ad726475861dcf6eb522f74994`. Candidate push Foundation CI #214
and PR Foundation CI #215 both passed. Exact-merge Foundation CI #216 then passed on
the merge SHA with Frontend and Backend foundation jobs successful.

The authoritative Linux PG17 lane passed PostgreSQL migration tests, migration
validation, installed-wheel runtime checks, disabled Worker smoke, dependency audit,
exact-commit release construction, disposable release drill,
`SOURCE_REBUILT_ROLLBACK_DRILL`, the required synthetic backup/restore/rollback drill,
bounded evidence verification and metadata-only evidence upload.

The exact-merge recovery drill reported `SYNTHETIC_DISPOSABLE` /
`verification=PASS`. Release-drill safety counters remained
`broker_calls=0`, `retry_order_construction=0` and
`unknown_auto_resubmit_attempts=0`.

Exact-merge evidence artifact `phase12b3-recovery-drill-evidence` has artifact ID
`11326080680` and SHA-256 digest
`06d5b247b6d2b8288082aeec1446a19efab04959afbcf25b7d8962572b54a0fb`.
The verified upload contains exactly:

- `backup-manifest.json`
- `dump-digest.json`
- `external-inventory.json`
- `authority-summary.json`
- `quarantine-receipt.json`
- `restore-receipt.json`
- `rollback-receipt.json`
- `result.json`
- `SHA256SUMS.json`

This closes only the synthetic disposable backup/restore/quarantine/application
rollback foundation. Licensed durable storage, production credentials/TLS/roles,
operational deployment, scheduling, production recovery, RPO/RTO and PAPER/LIVE
readiness remain outside this acceptance. `PHASE_12_COMPLETE=NO` and
`PHASE_12C=NOT_STARTED`.
