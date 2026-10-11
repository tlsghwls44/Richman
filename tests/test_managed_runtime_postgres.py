"""Additional owned PG17 read-only/UNKNOWN regressions; real systemd is the required drill."""

from pathlib import Path
from uuid import UUID, uuid4

import pytest
from sqlalchemy.exc import DBAPIError

from core.managed_runtime.cli import expected_environment, invoke
from core.observability.reader import observer_engine
from core.operations.recovery import RecoveryInspector
from core.operations.runtime import Worker
from core.operations.store import OperationsStore
from core.recovery_drill.inventory import capture
from services.observability.cli import main as observe
from tests.managed_runtime_support import local_profile
from tests.test_recovery_postgres import recovery_source  # noqa: F401
from tools.drill_managed_runtime import settings

pytestmark = pytest.mark.integration


@pytest.fixture
def managed_source(request):
    return request.getfixturevalue("recovery_source")


def test_managed_once_preserves_owned_authority_unknown_and_journal(
    managed_source, tmp_path, monkeypatch
):
    harness, source, objects, backup = managed_source
    p = local_profile(tmp_path).model_copy(
        update={
            "database_name": source.name,
            "database_binding_sha256": source.fingerprint,
        }
    )
    cfg = settings(p, source)
    worker = Worker(cfg, OperationsStore(source.engine, cfg), RecoveryInspector(source.engine))
    try:
        worker.step()
        assert worker.state.value == "DEGRADED" and worker.recovery.unknown_order_count == 1
        before = capture(source.engine)
        env = expected_environment(p, source.url.render_as_string(hide_password=False))
        for key, value in env.items():
            monkeypatch.setenv(key, value)
        for _ in range(3):
            monkeypatch.setenv("INVOCATION_ID", uuid4().hex)
            result = invoke(
                p,
                lambda: pytest.fail("Observer must not call Worker"),
                lambda: observe(
                    [
                        "once",
                        "--metrics-directory",
                        p.metrics,
                        "--state-directory",
                        p.state,
                    ]
                ),
            )
            assert result == 1
            assert capture(source.engine).summary == before.summary
        assert (Path(p.state) / "invocation.lock").is_file()
        assert (Path(p.state) / "alerts.json").is_file()
        assert RecoveryInspector(source.engine).inspect().unknown_order_count == 1
    finally:
        assert worker.shutdown().value == "DISABLED"
        harness.validate(source)


def test_observer_session_rejects_write_to_owned_pg17(managed_source, tmp_path):
    harness, source, objects, backup = managed_source
    p = local_profile(tmp_path).model_copy(update={"database_name": source.name})
    before = capture(source.engine)
    engine = observer_engine(settings(p, source))
    try:
        with engine.connect() as connection:
            assert connection.exec_driver_sql("SHOW transaction_read_only").scalar_one() == "on"
            with pytest.raises(DBAPIError) as rejected:
                connection.exec_driver_sql("CREATE TABLE public.must_not_exist (value integer)")
            assert rejected.value.orig.sqlstate == "25006"
        assert capture(source.engine).summary == before.summary
        assert UUID(p.runtime_scope).version == 4
    finally:
        engine.dispose()
        harness.validate(source)
