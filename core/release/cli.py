"""Installed, local-only read-only compatibility and template commands."""

import argparse
import json
from pathlib import Path

from core.release.contract import require


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("database-check")
    systemd = commands.add_parser("systemd-render")
    for name in ("template", "release", "state", "environment-file", "output"):
        systemd.add_argument("--" + name, type=Path, required=True)
    args = parser.parse_args()
    try:
        if args.command == "database-check":
            from core.config import load_settings
            from core.database import create_database_engine
            from core.release.database import inspect_database

            engine = create_database_engine(load_settings())
            require(engine is not None, "DATABASE_UNAVAILABLE")
            assert engine is not None
            try:
                state = inspect_database(engine)
            finally:
                engine.dispose()
            print(json.dumps({"database_compatibility": state}))
            return 0 if state == "COMPATIBLE" else 2
        from core.release.systemd import render

        value = render(
            args.template.read_text(encoding="utf-8"),
            args.release,
            args.state,
            args.environment_file,
        )
        with args.output.open("x", encoding="utf-8") as stream:
            stream.write(value)
        print('{"systemd_template":"STATIC_POLICY_PASS"}')
        return 0
    except Exception:
        print('{"release_inspection":"FAILED"}')
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
