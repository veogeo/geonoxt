"""Reject common credential files in the materialized image build context."""

import json
from pathlib import Path


def validate_build_context(root: Path) -> None:
    violations = []
    for path in root.rglob("*"):
        name = path.name.lower()
        relative = path.relative_to(root)
        sensitive = (
            name.startswith(".env")
            or name in {".git", "secrets", "credentials.json", "application_default_credentials.json"}
            or name.endswith((".key", ".pem", ".p12", ".pfx"))
            or (name.endswith(".json") and name.startswith(("service-account", "service_account")))
        )
        if not sensitive and not path.is_symlink() and path.is_file() and name.endswith(".json"):
            if path.stat().st_size <= 1_048_576:
                try:
                    data = json.loads(path.read_text(encoding="utf-8"))
                    sensitive = isinstance(data, dict) and data.get("type") == "service_account" and "private_key" in data
                except (UnicodeError, json.JSONDecodeError):
                    pass
        if sensitive:
            violations.append(relative.as_posix())
    if violations:
        raise RuntimeError("Credential files in build context: " + ", ".join(sorted(violations)))


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser()
    parser.add_argument("context", type=Path)
    validate_build_context(parser.parse_args().context.resolve())
