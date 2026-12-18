#!/usr/bin/env python3
"""Apply the additive v4 URL include to the audited GeoNoXT source revision."""

import argparse
import subprocess
from pathlib import Path

EXPECTED_REVISION = "3e6ffa003a21b340809e6723754f3655d605018e"
OVERLAY_ROOT = Path(__file__).resolve().parents[1]


def run_git(source: Path, *args: str) -> str:
    return subprocess.check_output(["git", *args], cwd=source, text=True).strip()


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("source", type=Path, help="staged GeoNoXT checkout to patch")
    source = parser.parse_args().source.resolve()

    revision = run_git(source, "rev-parse", "HEAD")
    if revision != EXPECTED_REVISION:
        raise SystemExit(f"Unsupported GeoNoXT revision {revision}; expected {EXPECTED_REVISION}.")

    target = source / "geonode" / "urls.py"
    contents = target.read_text()
    include = 're_path(r"^api/v4/", include("veogeo_geonode_api.urls"))'
    if include in contents:
        print("API v4 routing patch is already present.")
        return

    patch = OVERLAY_ROOT / "api-v4-routing.patch"
    run_git(source, "apply", "--check", str(patch))
    run_git(source, "apply", str(patch))
    print(f"Applied API v4 routing patch to {source}.")


if __name__ == "__main__":
    main()
