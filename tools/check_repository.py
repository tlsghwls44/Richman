"""Focused tracked-file guard; complements review and dependency audits."""

import re
import subprocess
from pathlib import Path

TOKEN = re.compile(
    r"(?:gh[pousr]_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{40,}"
    r"|-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----)"
)


def main() -> None:
    paths = subprocess.check_output(["git", "ls-files", "-z"]).decode().split("\0")
    for name in filter(None, paths):
        path = Path(name)
        if path.name == ".env" or (
            path.name.startswith(".env.") and path.name != ".env.example"
        ):
            raise RuntimeError(f"Environment file tracked: {name}")
        if path.suffix in {".pem", ".key", ".p12", ".pfx"}:
            raise RuntimeError(f"Credential file tracked: {name}")
        value = path.read_text(encoding="utf-8")
        if TOKEN.search(value):
            raise RuntimeError(f"Credential pattern found in {name}")
        if path.name == ".env.example":
            for line in value.splitlines():
                if not line or line.startswith("#") or "=" not in line:
                    continue
                key, content = line.split("=", 1)
                if re.search(r"SECRET|KEY|ACCOUNT|DATABASE_URL|SUPABASE_URL", key) and content:
                    raise RuntimeError(f"Nonempty credential template: {name}")
    result = subprocess.run(
        ["git", "check-ignore", ".env", ".env.local", "apps/web/.env.local"],
        check=False,
        capture_output=True,
        text=True,
    )
    if set(result.stdout.splitlines()) != {".env", ".env.local", "apps/web/.env.local"}:
        raise RuntimeError("Local environment ignore rules are incomplete")
    example = subprocess.run(["git", "check-ignore", ".env.example"], check=False)
    if example.returncode != 1:
        raise RuntimeError("Reviewed .env.example must remain trackable")
    print("SECRET_CHECK=PASS (tracked files, empty templates, common token patterns)")


if __name__ == "__main__":
    main()
