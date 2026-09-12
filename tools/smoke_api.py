"""Exercise the installed wheel in a real server process, not just TestClient."""

import json
import os
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request


def main() -> None:
    with tempfile.TemporaryDirectory(prefix="richman-smoke-") as directory:
        process = subprocess.Popen(
            [
                sys.executable,
                "-m",
                "uvicorn",
                "services.api.main:app",
                "--host",
                "127.0.0.1",
                "--port",
                "8088",
                "--no-access-log",
            ],
            cwd=directory,
        )
        try:
            for _ in range(50):
                if process.poll() is not None:
                    raise RuntimeError("API process exited before readiness")
                try:
                    with urllib.request.urlopen(
                        "http://127.0.0.1:8088/health/live", timeout=1
                    ) as response:
                        assert json.load(response) == {"status": "alive"}
                    break
                except urllib.error.URLError:
                    time.sleep(0.2)
            else:
                raise RuntimeError("API startup timed out")
            with urllib.request.urlopen(
                "http://127.0.0.1:8088/health/ready", timeout=5
            ) as response:
                assert json.load(response) == {"status": "ready", "database": "connected"}
            with urllib.request.urlopen("http://127.0.0.1:8088/version", timeout=2) as response:
                version = json.load(response)
            assert version["git_sha"] == os.environ["GIT_SHA"]
            assert version["live_trading_enabled"] is False
            assert version["trading_enabled"] is False
            print("BACKEND_IMPORT=PASS HEALTH_LIVE=PASS HEALTH_READY=PASS VERSION_ENDPOINT=PASS")
        finally:
            process.terminate()
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=5)


if __name__ == "__main__":
    main()
