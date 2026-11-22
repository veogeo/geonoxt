#!/usr/bin/env bash
set -euo pipefail
repo_root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
output="${1:-$repo_root/veogeo/target/reimplementation/source}"
exec python3 "$repo_root/veogeo/deployment/materialize_overlay.py" --repo-root "$repo_root" --output "$output"
