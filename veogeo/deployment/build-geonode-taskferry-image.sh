#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
SOURCE="$ROOT/veogeo/target/taskferry-image/source"
IMAGE="${1:-geonode/geonode:taskferry-overlay-local}"

python3 "$ROOT/veogeo/deployment/materialize_overlay.py" \
  --repo-root "$ROOT" \
  --output "$SOURCE" \
  --exclude-local-env-files

docker build --file "$SOURCE/Dockerfile" --tag "$IMAGE" "$SOURCE"
printf 'Built local GeoNode Taskferry image: %s\n' "$IMAGE"
printf 'Set NOXT_GEONODE_CLOUD_IMAGE=%s in .env.geoserver-cloud before Compose uses it.\n' "$IMAGE"
