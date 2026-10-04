"""Installed observer CLI from an empty cwd, without Git or source imports."""

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path
from uuid import uuid4


def main() -> None:
    scripts = Path(sys.executable).parent
    entry = scripts / ("richman-observe.exe" if os.name == "nt" else "richman-observe")
    env = {k: v for k, v in os.environ.items() if not k.upper().startswith(("KIS_", "WORKER_"))}
    env.pop("PYTHONPATH", None)
    env.update(
        PATH=str(scripts),
        APP_ENV="DEVELOPMENT",
        TRADING_ENABLED="false",
        LIVE_TRADING_ENABLED="false",
        TRADING_MODE="PAPER",
        GIT_SHA=os.environ["GIT_SHA"],
        WORKER_EXPECTED_GIT_SHA=os.environ["GIT_SHA"],
        WORKER_RUNTIME_SCOPE=str(uuid4()),
        WORKER_HOST_REFERENCE=str(uuid4()),
        WORKER_DATABASE_NAME="observer_unavailable",
        DATABASE_URL="postgresql+psycopg://synthetic:OBSERVE_FAKE_DB_CANARY@127.0.0.1:1/observer_unavailable",
    )
    with tempfile.TemporaryDirectory(prefix="richman-observe-smoke-") as temporary:
        root = Path(temporary)
        for index, command in enumerate(
            ([str(entry)], [sys.executable, "-I", "-m", "services.observability"])
        ):
            args = [
                *command,
                "once",
                "--metrics-directory",
                str(root / f"metrics{index}"),
                "--state-directory",
                str(root / f"state{index}"),
            ]
            result = subprocess.run(
                args, cwd=root, env=env, capture_output=True, text=True, timeout=20, check=False
            )
            assert result.returncode == 1
            assert json.loads(result.stdout)["result"] == "OBSERVATION_DEGRADED"
            assert all(
                json.loads(line)["component"] == "richman-observe"
                for line in result.stderr.splitlines()
            )
            assert "OBSERVE_FAKE_DB_CANARY" not in result.stdout + result.stderr
            metrics = (root / f"metrics{index}/richman.prom").read_text()
            assert 'richman_worker_db_check_success{environment="DEVELOPMENT"} 0\n' in metrics
            assert "richman_worker_unknown_order_count{" not in metrics
            notifications = json.loads((root / f"state{index}/notifications.json").read_bytes())
            assert notifications["events"][0]["reason_code"] == "DB_UNAVAILABLE"
            for path in root.rglob("*"):
                if path.is_file():
                    assert b"OBSERVE_FAKE_DB_CANARY" not in path.read_bytes()
        env["KIS_APP_SECRET"] = "OBSERVE_FAKE_KIS_CANARY"
        rejected = subprocess.run(
            args, cwd=root, env=env, capture_output=True, text=True, timeout=10, check=False
        )
        assert (
            rejected.returncode == 2 and json.loads(rejected.stdout)["result"] == "CONFIG_REJECTED"
        )
        assert "OBSERVE_FAKE_KIS_CANARY" not in rejected.stdout + rejected.stderr
    print("INSTALLED_OBSERVE=PASS ONE_SHOT=PASS NO_GIT=PASS NO_CHECKOUT=PASS REDACTION=PASS")


if __name__ == "__main__":
    main()
