#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/../../../.." && pwd)"
PROFILE="$ROOT/deployments/cloud-run/overlays/geonode-cloud-runtime"
cd "$ROOT"
python3 "$PROFILE/verify-environment-lock.py"
if [[ -n "$(git status --porcelain --untracked-files=all -- veogeo/src veogeo/patches)" ]] || [[ -n "$(git ls-files --others --ignored --exclude-standard -- veogeo/src veogeo/patches)" ]]; then
  echo "Overlay inputs must be tracked and clean" >&2
  exit 1
fi
if ! git diff --quiet HEAD --; then
  echo "Commit tracked changes before building" >&2
  exit 1
fi
CONTEXT="$ROOT/veogeo/target/cloudrun-build-source"
python3 veogeo/deployment/materialize_overlay.py --repo-root "$ROOT" --output "$CONTEXT" --exclude-local-env-files
python3 "$PROFILE/verify-environment-lock.py" --context "$CONTEXT"
python3 - "$CONTEXT/Dockerfile" "$PROFILE/environment.lock.json" <<'PYCODE'
import json, sys
from pathlib import Path
dockerfile, lock = map(Path, sys.argv[1:])
text = dockerfile.read_text()
old = "FROM geonode/geonode-base:latest-ubuntu-26.04"
if text.count(old) != 1:
    raise SystemExit("Unexpected Dockerfile base")
dockerfile.write_text(text.replace(old, "FROM " + json.loads(lock.read_text())["build"]["base_image"]))
PYCODE
IMAGE="${1:?Pass the local image name and tag}"
PLATFORM="$(python3 -c 'import json, sys; print(json.load(open(sys.argv[1]))["build"]["platform"])' "$PROFILE/environment.lock.json")"
docker build --platform "$PLATFORM" --tag "$IMAGE" --file "$CONTEXT/Dockerfile" "$CONTEXT"
