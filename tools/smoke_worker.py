"""Installed wheel CLI acceptance from an empty cwd, with no Git/PYTHONPATH."""

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path


def main() -> None:
    env = {k: v for k, v in os.environ.items() if not k.upper().startswith(("KIS_", "WORKER_"))}
    env.pop("PYTHONPATH", None)
    env.pop("DATABASE_URL", None)
    env.update(
        APP_ENV="DEVELOPMENT",
        TRADING_MODE="PAPER",
        TRADING_ENABLED="false",
        LIVE_TRADING_ENABLED="false",
        GIT_SHA=os.environ["GIT_SHA"],
        WORKER_EXPECTED_GIT_SHA=os.environ["GIT_SHA"],
    )
    entrypoint = Path(sys.executable).parent / (
        "richman-worker.exe" if os.name == "nt" else "richman-worker"
    )
    with tempfile.TemporaryDirectory(prefix="richman-worker-smoke-") as cwd:
        commands = ([str(entrypoint)], [sys.executable, "-I", "-m", "services.worker"])
        for command in commands:
            for subcommand, code in (("version", 0), ("status", 2), ("run", 2)):
                result = subprocess.run(
                    [*command, subcommand],
                    env=env,
                    cwd=cwd,
                    capture_output=True,
                    text=True,
                    timeout=10,
                    check=False,
                )
                assert result.returncode == code, result.stdout
                payload = json.loads(result.stdout)
                assert payload["deployment_sha"] == os.environ["GIT_SHA"]
                assert payload["trading_enabled"] is False
                assert payload["live_trading_enabled"] is False
                assert payload["expected_schema_revision"] == "0013_phase12a_worker_operations"
        env.update(TRADING_ENABLED="true", KIS_APP_SECRET="WORKER_SMOKE_SECRET_CANARY")
        rejected = subprocess.run(
            [str(entrypoint), "run"],
            env=env,
            cwd=cwd,
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
        assert rejected.returncode == 2
        assert "WORKER_SMOKE_SECRET_CANARY" not in rejected.stdout + rejected.stderr
        assert json.loads(rejected.stdout)["state"] == "FAILED"
    print("INSTALLED_WORKER_ENTRYPOINT=PASS VERSION=PASS SAFE_STATUS=PASS STARTUP_REJECTION=PASS")


if __name__ == "__main__":
    main()
