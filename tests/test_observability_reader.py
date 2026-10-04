"""Reader timeouts, coherent transaction, compatibility and sanitized failure contracts."""

from datetime import timedelta
from unittest.mock import MagicMock

import pytest
from sqlalchemy.exc import OperationalError, ProgrammingError

from core.observability.contracts import Availability
from core.observability.contracts import ObservationReason as R
from core.observability.reader import ObservationReader, observer_engine
from core.operations.contracts import EXPECTED_REVISION
from tests.observability_support import NOW, Clock
from tests.test_worker_runtime import configured


def fake_reader(*, versions=None, database=None, monotonic=None, utc_now=None):
    settings = configured()
    engine, connection = MagicMock(), MagicMock()
    engine.connect.return_value.execution_options.return_value.__enter__.return_value = connection

    def query(sql):
        value = MagicMock()
        if sql == "SELECT statement_timestamp(), current_database()":
            value.one.return_value = (NOW, database or settings.worker_database_name)
        elif sql == "SELECT version_num FROM public.alembic_version":
            value.scalars.return_value.all.return_value = (
                [EXPECTED_REVISION] if versions is None else versions
            )
        return value

    connection.exec_driver_sql.side_effect = query
    connection.execute.return_value.mappings.return_value.one_or_none.return_value = None
    connection.execute.return_value.scalar_one.return_value = None
    clock = Clock()
    return (
        ObservationReader(
            engine,
            settings,
            monotonic=monotonic or clock.monotonic,
            utc_now=utc_now or (lambda: NOW),
        ),
        engine,
        connection,
    )


def test_reader_select_only_repeatable_read_read_only_and_timeout():
    reader, engine, connection = fake_reader()
    s = reader.observe()
    assert s.db_success and s.worker_availability == Availability.AVAILABLE
    assert s.owner_status == "NONE" and s.counts is None
    engine.connect.return_value.execution_options.assert_called_once_with(
        isolation_level="REPEATABLE READ"
    )
    commands = [c.args[0] for c in connection.exec_driver_sql.call_args_list]
    assert commands[:2] == ["SET TRANSACTION READ ONLY", "SET LOCAL statement_timeout = 3000"]
    assert all(sql.startswith(("SELECT", "SET")) for sql in commands)
    assert all(str(call.args[0]).startswith("SELECT") for call in connection.execute.call_args_list)


@pytest.mark.parametrize(
    "versions,database",
    [
        ([], None),
        (["0012_phase10_kis_paper_adapter"], None),
        (["0014_future"], None),
        (None, "wrong"),
    ],
)
def test_schema_database_rejection_keeps_select_success(versions, database):
    reader, _, _ = fake_reader(versions=versions, database=database)
    s = reader.observe()
    assert s.db_success is True and not s.binding_checked
    assert s.reason == R.SCHEMA_OR_BINDING_INCOMPATIBLE


def test_missing_schema_table_after_successful_select():
    reader, _, c = fake_reader()
    original = c.exec_driver_sql.side_effect

    def execute(sql):
        if "alembic_version" in sql:
            raise ProgrammingError("SECRET_CANARY_SQL", {}, Exception("SECRET_CANARY_PASSWORD"))
        return original(sql)

    c.exec_driver_sql.side_effect = execute
    s = reader.observe()
    assert s.db_success is True and s.reason == R.SCHEMA_OR_BINDING_INCOMPATIBLE
    assert b"SECRET_CANARY" not in s.to_bytes()


@pytest.mark.parametrize(
    "failure", ["connection", "statement_timeout", "budget", "monotonic", "utc", "future_db"]
)
def test_bounded_failure_and_clock_rejection_do_not_leak(failure):
    reader, engine, c = fake_reader()
    expected = R.DB_UNAVAILABLE
    if failure == "connection":
        engine.connect.side_effect = OperationalError(
            "SECRET_CANARY_SQL", {}, Exception("SECRET_CANARY_DSN")
        )
    elif failure == "statement_timeout":

        class Timeout(Exception):
            sqlstate = "57014"

        c.execute.side_effect = OperationalError("SECRET_CANARY_SQL", {}, Timeout("SECRET_CANARY"))
        expected = R.DB_TIMEOUT
    elif failure in {"budget", "monotonic"}:
        values = iter([100.0, 110.0, 110.0] if failure == "budget" else [100.0, 99.0, 99.0])
        reader.monotonic = lambda: next(values)
        expected = R.BUDGET_EXCEEDED if failure == "budget" else R.CLOCK_INVALID
    elif failure == "utc":
        values = iter([NOW, NOW - timedelta(seconds=1)])
        reader.utc_now = lambda: next(values)
        expected = R.CLOCK_INVALID
    else:
        reader.utc_now = lambda: NOW - timedelta(seconds=1)
        expected = R.CLOCK_INVALID
    s = reader.observe()
    assert s.reason == expected and not s.binding_checked
    assert b"SECRET_CANARY" not in s.to_bytes()


def test_observer_engine_connect_and_statement_timeout_settings(monkeypatch):
    settings = configured()
    create = MagicMock()
    monkeypatch.setattr("core.observability.reader.create_engine", create)
    observer_engine(settings)
    kwargs = create.call_args.kwargs
    assert create.call_args.args[0].drivername == "postgresql+psycopg"
    assert kwargs["hide_parameters"] is True
    assert kwargs["connect_args"]["connect_timeout"] == 3
    assert "statement_timeout=3000" in kwargs["connect_args"]["options"]
    assert "default_transaction_read_only=on" in kwargs["connect_args"]["options"]
