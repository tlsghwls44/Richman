"""Current-process database capabilities, bound to the current CI service only."""

from __future__ import annotations

import os
import re
import secrets
import selectors
import signal
import subprocess
import sys
import tempfile
import time
from collections.abc import Callable
from contextlib import ExitStack
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal
from uuid import UUID, uuid4

from sqlalchemy import Engine, create_engine, text
from sqlalchemy.engine import URL, make_url
from sqlalchemy.pool import NullPool

from core.recovery_drill.contracts import (
    DrillError,
    Failure,
    ToolVersions,
    canonical,
    digest,
    require,
)
from core.recovery_drill.inventory import CATALOG, require_public_schema_baseline


def bounded_command(
    argv: list[str],
    *,
    payload: bytes | None = None,
    maximum: int = 65536,
    timeout: float = 60,
    env: dict[str, str] | None = None,
    cwd: Path | None = None,
    failure_observer: Callable[[Literal["SPAWN", "EXIT"], int | None, bytes], None] | None = None,
) -> bytes:
    """Use bounded POSIX pipes; opt-in callers may inspect only a failed exit."""
    with ExitStack() as resources:
        # pg_restore --list may exit without consuming the archive's data section.
        # A complete, seekable source avoids pipe-writer/child-close races. On POSIX
        # TemporaryFile is anonymous or unlinked before any payload is written.
        try:
            source = (
                resources.enter_context(tempfile.TemporaryFile(mode="w+b"))
                if payload is not None
                else None
            )
            if source is not None:
                assert payload is not None
                require(source.write(payload) == len(payload), Failure.COMMAND)
                source.seek(0)  # Flush buffered bytes before the child inherits stdin.
        except (OSError, ValueError):
            raise DrillError(Failure.COMMAND) from None

        try:
            process = subprocess.Popen(
                argv,
                stdin=source if source is not None else subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                start_new_session=True,
                env=env,
                cwd=cwd,
            )
        except OSError:
            if failure_observer is not None:
                failure_observer("SPAWN", None, b"")
            raise
        assert process.stdout is not None and process.stderr is not None
        output = bytearray()
        error_size = 0
        deadline = time.monotonic() + timeout
        try:
            with selectors.DefaultSelector() as selector:
                selector.register(process.stdout, selectors.EVENT_READ, "stdout")
                selector.register(process.stderr, selectors.EVENT_READ, "stderr")
                while selector.get_map():
                    require(time.monotonic() < deadline, Failure.TIMEOUT)
                    for key, _ in selector.select(min(0.1, max(0, deadline - time.monotonic()))):
                        chunk = os.read(key.fd, 65536)
                        if not chunk:
                            selector.unregister(key.fileobj)
                        elif key.data == "stdout":
                            require(len(output) + len(chunk) <= maximum, Failure.LIMIT)
                            output.extend(chunk)
                        else:
                            error_size += len(chunk)
                            require(error_size <= 65536, Failure.LIMIT)
            remaining = deadline - time.monotonic()
            require(remaining > 0, Failure.TIMEOUT)
            status = process.wait(timeout=remaining)
            if status != 0:
                if failure_observer is not None:
                    failure_observer("EXIT", status, bytes(output))
                raise DrillError(Failure.COMMAND)
            return bytes(output)
        except subprocess.TimeoutExpired:
            raise DrillError(Failure.TIMEOUT) from None
        finally:
            try:
                # Descendants may still own the pipes even after the leader exits.
                try:
                    os.killpg(process.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
                process.wait(timeout=5)
            finally:
                process.stdout.close()
                process.stderr.close()


def bootstrap_url(value: str, environment: str) -> URL:
    require(not any(k.startswith("PG") for k in os.environ), Failure.PREFLIGHT)
    url = make_url(value)
    require(
        environment == "DEVELOPMENT"
        and url.drivername == "postgresql+psycopg"
        and url.host in {"127.0.0.1", "::1"}
        and url.port == 5432
        and url.database == "richman_test"
        and url.username == "richman"
        and url.password == "ci_disposable_only"
        and not url.query,
        Failure.PREFLIGHT,
    )
    return url


@dataclass(frozen=True, repr=False)
class OwnedDatabase:
    run_id: UUID
    pid: int
    name: str
    oid: int
    owner: str
    fingerprint: str
    commitment: str
    token: bytes = field(repr=False)
    engine: Engine = field(repr=False)
    url: URL = field(repr=False)
    binding_digest: str


class PostgresHarness:
    def __init__(self, url: URL, container: str, run_id: UUID) -> None:
        require(
            sys.platform == "linux" and not any(k.startswith("DOCKER_") for k in os.environ),
            Failure.PREFLIGHT,
        )
        require(os.environ.get("GITHUB_ACTIONS") == "true", Failure.PREFLIGHT)
        require(bool(re.fullmatch(r"[0-9a-f]{64}", container)), Failure.PREFLIGHT)
        require(os.environ.get("GITHUB_RUN_ID", "").isdecimal(), Failure.PREFLIGHT)
        require(
            os.environ.get("TRADING_ENABLED") == "false"
            and os.environ.get("LIVE_TRADING_ENABLED") == "false",
            Failure.PREFLIGHT,
        )
        self.url = bootstrap_url(
            url.render_as_string(hide_password=False), os.environ.get("APP_ENV", "")
        )
        self.container, self.run_id = container, run_id
        self.registry: dict[str, OwnedDatabase] = {}
        self.admin = create_engine(url, isolation_level="AUTOCOMMIT", hide_parameters=True)
        self.image_digest = self._container_binding()
        with self.admin.connect() as c:
            self.cluster = str(
                c.exec_driver_sql("SELECT system_identifier FROM pg_control_system()").scalar_one()
            )
            require(
                int(c.exec_driver_sql("SHOW server_version_num").scalar_one()) // 10000 == 17,
                Failure.PREFLIGHT,
            )
            server = str(c.exec_driver_sql("SELECT version()").scalar_one())
        inside_cluster = (
            bounded_command(
                [
                    "docker",
                    "--host=unix:///var/run/docker.sock",
                    "exec",
                    "-i",
                    self.container,
                    "/usr/lib/postgresql/17/bin/psql",
                    "-X",
                    "-A",
                    "-t",
                    "-U",
                    "richman",
                    "-h",
                    "/var/run/postgresql",
                    "-d",
                    "richman_test",
                    "-c",
                    "SELECT system_identifier FROM pg_control_system()",
                ]
            )
            .decode()
            .strip()
        )
        require(inside_cluster == self.cluster, Failure.OWNERSHIP)
        dump = self.client("pg_dump", ["--version"]).decode().strip()
        restore = self.client("pg_restore", ["--version"]).decode().strip()
        self.versions = ToolVersions(
            server=server, pg_dump=dump, pg_restore=restore, image_digest=self.image_digest
        )
        self.binding = digest(
            canonical(
                {
                    "container": container,
                    "cluster": self.cluster,
                    "endpoint": [url.host, url.port],
                    "image": self.image_digest,
                    "run": str(run_id),
                }
            )
        )

    def _container_binding(self) -> str:
        import json

        records = json.loads(
            bounded_command(
                ["docker", "--host=unix:///var/run/docker.sock", "inspect", self.container],
                maximum=65536,
            )
        )
        require(len(records) == 1, Failure.OWNERSHIP)
        record = records[0]
        require(
            record["Id"] == self.container and record["State"]["Running"] is True, Failure.OWNERSHIP
        )
        env = set(record["Config"]["Env"])
        # Official image metadata is harmless; libpq connection overrides are forbidden.
        require(
            not any(
                v.split("=", 1)[0].startswith("PG")
                and v.split("=", 1)[0] not in {"PG_MAJOR", "PG_VERSION", "PGDATA"}
                for v in env
            ),
            Failure.PREFLIGHT,
        )
        require("PG_MAJOR=17" in env, Failure.PREFLIGHT)
        require(
            {
                "POSTGRES_USER=richman",
                "POSTGRES_DB=richman_test",
                "POSTGRES_PASSWORD=ci_disposable_only",
            }
            <= env,
            Failure.OWNERSHIP,
        )
        ports = record["NetworkSettings"]["Ports"].get("5432/tcp", [])
        require(any(p["HostPort"] == "5432" for p in ports), Failure.OWNERSHIP)
        image = str(record["Image"])
        require(bool(re.fullmatch(r"sha256:[0-9a-f]{64}", image)), Failure.OWNERSHIP)
        require(record["Config"]["Image"] == "postgres:17", Failure.OWNERSHIP)
        images = json.loads(
            bounded_command(
                ["docker", "--host=unix:///var/run/docker.sock", "image", "inspect", image],
                maximum=65536,
            )
        )
        require(len(images) == 1 and images[0]["Id"] == image, Failure.OWNERSHIP)
        official = [
            v.split("@", 1)[1]
            for v in images[0]["RepoDigests"]
            if re.fullmatch(r"(?:docker.io/library/)?postgres@sha256:[0-9a-f]{64}", v)
        ]
        require(len(set(official)) == 1, Failure.OWNERSHIP)
        return str(official[0])

    def client(
        self,
        tool: str,
        args: list[str],
        *,
        payload: bytes | None = None,
        maximum: int = 65536,
        timeout: float = 60,
    ) -> bytes:
        require(tool in {"pg_dump", "pg_restore"}, Failure.PREFLIGHT)
        forbidden = (
            "--clean",
            "--create",
            "--jobs",
            "--disable-triggers",
            "--no-acl",
            "--no-privileges",
            "--schema-only",
            "--data-only",
            "--use-list",
        )
        require(
            not any(
                a.startswith(forbidden) or a.startswith("-j") or a in {"-c", "-C"} for a in args
            ),
            Failure.PREFLIGHT,
        )
        return bounded_command(
            [
                "docker",
                "--host=unix:///var/run/docker.sock",
                "exec",
                "-i",
                self.container,
                f"/usr/lib/postgresql/17/bin/{tool}",
                *args,
            ],
            payload=payload,
            maximum=maximum,
            timeout=timeout,
        )

    def create(self) -> OwnedDatabase:
        require(len(self.registry) < 2, Failure.LIMIT)
        name = "richman_recovery_" + uuid4().hex
        token = secrets.token_bytes(32)
        with self.admin.connect() as c:
            c.exec_driver_sql(f'CREATE DATABASE "{name}" WITH TEMPLATE template0')
            row = c.execute(
                text(
                    "SELECT d.oid, r.rolname FROM pg_database d JOIN pg_roles r "
                    "ON r.oid=d.datdba WHERE d.datname=:name"
                ),
                {"name": name},
            ).one()
        url = self.url.set(database=name)
        engine = create_engine(
            url,
            poolclass=NullPool,
            hide_parameters=True,
            connect_args={"options": "-c statement_timeout=3000"},
        )
        fingerprint = digest(
            canonical(
                {
                    "run": str(self.run_id),
                    "name": name,
                    "oid": row.oid,
                    "owner": row.rolname,
                    "binding": self.binding,
                }
            )
        )
        commitment = digest(token + fingerprint.encode())
        cap = OwnedDatabase(
            self.run_id,
            os.getpid(),
            name,
            row.oid,
            row.rolname,
            fingerprint,
            commitment,
            token,
            engine,
            url,
            self.binding,
        )
        self.registry[name] = cap
        with engine.begin() as c:
            c.exec_driver_sql("CREATE SCHEMA _richman_drill_control")
            c.exec_driver_sql(
                "CREATE TABLE _richman_drill_control.ownership "
                "(run_id uuid PRIMARY KEY, commitment text NOT NULL)"
            )
            c.execute(
                text("INSERT INTO _richman_drill_control.ownership VALUES (:run,:commitment)"),
                {"run": self.run_id, "commitment": commitment},
            )
        self.validate(cap)
        return cap

    def validate(self, cap: OwnedDatabase) -> None:
        require(
            self.registry.get(cap.name) is cap
            and cap.pid == os.getpid()
            and cap.run_id == self.run_id
            and cap.binding_digest == self.binding
            and digest(cap.token + cap.fingerprint.encode()) == cap.commitment,
            Failure.OWNERSHIP,
        )
        expected_fingerprint = digest(
            canonical(
                {
                    "run": str(self.run_id),
                    "name": cap.name,
                    "oid": cap.oid,
                    "owner": cap.owner,
                    "binding": self.binding,
                }
            )
        )
        require(
            expected_fingerprint == cap.fingerprint
            and cap.owner == "richman"
            and len(cap.token) == 32,
            Failure.OWNERSHIP,
        )
        require(self._container_binding() == self.image_digest, Failure.OWNERSHIP)
        with cap.engine.connect() as c:
            row = c.exec_driver_sql(
                "SELECT current_database(), d.oid, r.rolname, "
                "(SELECT system_identifier::text FROM pg_control_system()) "
                "FROM pg_database d JOIN pg_roles r ON r.oid=d.datdba "
                "WHERE d.datname=current_database()"
            ).one()
            sentinel = c.exec_driver_sql(
                "SELECT run_id,commitment FROM _richman_drill_control.ownership"
            ).all()
        require(
            tuple(row) == (cap.name, cap.oid, cap.owner, self.cluster)
            and [tuple(x) for x in sentinel] == [(self.run_id, cap.commitment)],
            Failure.OWNERSHIP,
        )

    def empty_target(self, cap: OwnedDatabase, source: OwnedDatabase) -> None:
        self.validate(cap)
        self.validate(source)
        require(cap is not source and cap.name != source.name, Failure.PREFLIGHT)
        with cap.engine.connect() as c:
            require_public_schema_baseline(
                [dict(row) for row in c.execute(text(CATALOG["schemas"])).mappings()]
            )
            # Compile literal percent signs for psycopg; keep the catalog predicates unchanged.
            relations = c.execute(
                text(
                    "SELECT n.nspname,c.relname FROM pg_class c "
                    "JOIN pg_namespace n ON n.oid=c.relnamespace "
                    "WHERE n.nspname NOT LIKE 'pg_%' "
                    "AND n.nspname<>'information_schema'"
                )
            ).all()
            extensions = c.exec_driver_sql("SELECT extname FROM pg_extension").scalars().all()
            namespaces = (
                c.execute(
                    text(
                        "SELECT nspname FROM pg_namespace WHERE nspname NOT LIKE 'pg_%' "
                        "AND nspname <> 'information_schema'"
                    )
                )
                .scalars()
                .all()
            )
            routines = c.execute(
                text(
                    "SELECT count(*) FROM pg_proc p JOIN pg_namespace n ON n.oid=p.pronamespace "
                    "WHERE n.nspname NOT LIKE 'pg_%' AND n.nspname <> 'information_schema'"
                )
            ).scalar_one()
            types = c.exec_driver_sql(
                "SELECT count(*) FROM pg_type t JOIN pg_namespace n ON n.oid=t.typnamespace "
                "WHERE n.nspname='public'"
            ).scalar_one()
            event_triggers = c.exec_driver_sql("SELECT count(*) FROM pg_event_trigger").scalar_one()
            defaults = c.exec_driver_sql("SELECT count(*) FROM pg_default_acl").scalar_one()
            collations = c.execute(
                text(
                    "SELECT count(*) FROM pg_collation c "
                    "JOIN pg_namespace n ON n.oid=c.collnamespace "
                    "WHERE n.nspname NOT LIKE 'pg_%' AND n.nspname <> 'information_schema'"
                )
            ).scalar_one()
        require(
            set(tuple(x) for x in relations)
            == {
                ("_richman_drill_control", "ownership"),
                ("_richman_drill_control", "ownership_pkey"),
            },
            Failure.PREFLIGHT,
        )
        require(extensions == ["plpgsql"], Failure.PREFLIGHT)
        require(
            set(namespaces) == {"public", "_richman_drill_control"}
            and routines == types == event_triggers == defaults == collations == 0,
            Failure.PREFLIGHT,
        )

    def cleanup(self, cap: OwnedDatabase) -> None:
        self.validate(cap)  # Ownership failure must never reach DROP.
        cap.engine.dispose()
        with self.admin.connect() as c:
            c.exec_driver_sql("SET statement_timeout=3000")
            c.exec_driver_sql(f'DROP DATABASE "{cap.name}"')
        del self.registry[cap.name]

    def quiescent(self, cap: OwnedDatabase) -> None:
        self.validate(cap)
        cap.engine.dispose()
        # A NullPool close may precede server-side session removal. Never ignore or terminate
        # a remaining session; sample fresh autocommit observations until the fixed deadline.
        deadline = time.monotonic() + 3
        while True:
            with self.admin.connect() as c:
                total, active, in_transaction = c.execute(
                    text(
                        "SELECT count(*), count(*) FILTER (WHERE state='active'), "
                        "count(*) FILTER (WHERE state IN "
                        "('idle in transaction','idle in transaction (aborted)')) "
                        "FROM pg_stat_activity WHERE datid=:oid"
                    ),
                    {"oid": cap.oid},
                ).one()
            remaining = deadline - time.monotonic()
            if total == 0 and remaining >= 0:
                return
            if remaining <= 0:
                error = DrillError(Failure.PREFLIGHT)
                error.add_note(
                    f"source_session_count={total}; active_session_count={active}; "
                    f"idle_in_transaction_session_count={in_transaction}; "
                    "quiescence_timeout_seconds=3"
                )
                raise error
            time.sleep(min(0.05, remaining))

    def close(self) -> None:
        # Prove the complete set before any destructive cleanup is attempted.
        for cap in tuple(self.registry.values()):
            self.validate(cap)
        for cap in tuple(self.registry.values()):
            self.cleanup(cap)
        self.admin.dispose()
