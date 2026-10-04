"""Single-snapshot service orchestration and allowlisted CLI boundaries."""

import ast
import json
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from core.notifications.adapters import InMemoryNotificationAdapter
from core.notifications.engine import AlertEngine
from core.notifications.journal import AlertJournal
from core.observability.contracts import ObserverEventType
from core.observability.files import FileCode, LocalFileError
from services.observability import cli
from tests.observability_support import NOW, snapshot
from tests.test_worker_runtime import configured


def test_same_snapshot_metrics_and_alerts_without_dual_reads(tmp_path, monkeypatch, capsys):
    settings = configured()
    monkeypatch.setattr(cli, "_settings", lambda: settings)
    engine = MagicMock()
    monkeypatch.setattr(cli, "observer_engine", lambda _settings: engine)
    s = snapshot()
    reader = MagicMock()
    reader.observe.return_value = s
    monkeypatch.setattr(cli, "ObservationReader", lambda _engine, _settings: reader)
    identities = []
    original = cli.render
    monkeypatch.setattr(
        cli, "render", lambda value: identities.append(id(value)) or original(value)
    )
    monkeypatch.setattr(
        cli.AlertEngine, "once", lambda self, value, **kwargs: identities.append(id(value)) or True
    )
    code = cli.main(
        [
            "once",
            "--metrics-directory",
            str(tmp_path / "metrics"),
            "--state-directory",
            str(tmp_path / "state"),
        ]
    )
    assert code == 0 and identities == [id(s), id(s)]
    reader.observe.assert_called_once_with()
    engine.dispose.assert_called_once_with()
    output = capsys.readouterr()
    assert json.loads(output.out)["result"] == "OK"
    assert all(
        json.loads(line)["component"] == "richman-observe" for line in output.err.splitlines()
    )


@pytest.mark.parametrize(
    "args", [[], ["daemon"], ["once", "--unknown", "SECRET_CANARY"], ["--help"]]
)
def test_cli_parser_never_echoes_untrusted_args(args, capsys):
    assert cli.main(args) == 2
    output = capsys.readouterr()
    assert json.loads(output.out)["result"] == "CONFIG_REJECTED"
    assert "SECRET_CANARY" not in output.out + output.err
    assert output.err == ""


def test_configuration_failure_no_raw_values_no_db_connection(tmp_path, monkeypatch, capsys):
    def fail():
        raise ValueError("SECRET_CANARY_PASSWORD authorization account order payload")

    monkeypatch.setattr(cli, "_settings", fail)
    db = MagicMock()
    monkeypatch.setattr(cli, "observer_engine", db)
    assert (
        cli.main(
            [
                "once",
                "--metrics-directory",
                str(tmp_path / "metrics"),
                "--state-directory",
                str(tmp_path / "state"),
            ]
        )
        == 2
    )
    output = capsys.readouterr()
    assert "SECRET_CANARY" not in output.out + output.err
    db.assert_not_called()
    assert not (tmp_path / "state").exists()


def test_actual_receipt_rejection_creates_only_typed_identity_alert(tmp_path, monkeypatch, capsys):
    from core.operations.config import WorkerSettings
    from core.release.contract import ReleaseError

    settings = configured()
    monkeypatch.setattr(cli, "_settings", lambda: settings)

    def rejected(_settings):
        raise ReleaseError("INVALID_RECEIPT")

    monkeypatch.setattr(WorkerSettings, "identity", rejected)
    db = MagicMock()
    monkeypatch.setattr(cli, "observer_engine", db)
    assert (
        cli.main(
            [
                "once",
                "--metrics-directory",
                str(tmp_path / "metrics"),
                "--state-directory",
                str(tmp_path / "state"),
            ]
        )
        == 2
    )
    output = capsys.readouterr()
    assert json.loads(output.out)["result"] == "RELEASE_IDENTITY_INVALID"
    events = json.loads((tmp_path / "state/notifications.json").read_bytes())["events"]
    assert len(events) == 1 and events[0]["reason_code"] == "RELEASE_IDENTITY_INVALID"
    db.assert_not_called()


@pytest.mark.parametrize("post_replace", [False, True])
def test_export_failure_is_safe_and_alerts_independent(tmp_path, monkeypatch, post_replace):
    events = []
    adapter = InMemoryNotificationAdapter()
    alerts = AlertEngine(AlertJournal(tmp_path / "state"), adapter, emit=events.append)

    def failed(*args, **kwargs):
        raise LocalFileError(
            FileCode.DURABILITY_UNCERTAIN if post_replace else FileCode.WRITE_FAILED
        )

    monkeypatch.setattr(cli, "atomic_publish", failed)
    s = snapshot()
    before = s.to_bytes()
    assert (
        cli.publish_once(
            s,
            metrics_directory=tmp_path / "metrics",
            alert_engine=alerts,
            now=NOW,
            emit=events.append,
        )
        == 3
    )
    assert s.to_bytes() == before
    assert adapter.requests[0].event.reason_code == "METRICS_EXPORT_FAILED"
    failure = next(e for e in events if e.event == ObserverEventType.METRICS_EXPORT_FAILED)
    assert failure.durability_uncertain is post_replace


def test_observer_dependency_boundary_has_no_mutation_or_financial_imports():
    root = Path(__file__).resolve().parents[1]
    forbidden = (
        "core.trading",
        "core.broker",
        "core.kis",
        "core.operations.runtime",
        "core.operations.recovery",
        "core.operations.store",
    )
    for directory in (
        root / "core/observability",
        root / "core/notifications",
        root / "services/observability",
    ):
        for path in directory.glob("*.py"):
            tree = ast.parse(path.read_text())
            for node in ast.walk(tree):
                if isinstance(node, ast.ImportFrom):
                    assert not (node.module or "").startswith(forbidden)
                if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
                    assert node.func.attr not in {
                        "acquire",
                        "renew",
                        "release",
                        "mark_non_ready",
                        "audit",
                        "submit_order",
                        "build_retry",
                    }
