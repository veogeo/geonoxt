#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
ENV_FILE="$ROOT/.env.geoserver-cloud"
SOURCE_COMPOSE="$ROOT/veogeo/target/geonode-cloud/source/docker-compose.yml"
RENDERED_DIR="$ROOT/veogeo/target/geonode-cloud"
RENDERED_COMPOSE="$RENDERED_DIR/docker-compose.yml"
OVERLAY_SOURCE="$RENDERED_DIR/source"
STACK="$ROOT/veogeo/deployment/docker-compose.geoserver-cloud-stack.yml"

if [[ ! -f "$ENV_FILE" ]]; then
  echo "Missing $ENV_FILE; create it from the local GeoNode/Cloud settings first." >&2
  exit 2
fi

mkdir -p "$RENDERED_DIR"
OVERLAY_RESULT="$("$ROOT/veogeo/apply-overlay.sh" "$OVERLAY_SOURCE")"
printf '%s\n' "$OVERLAY_RESULT"
OVERLAY_UPDATED="$(printf '%s\n' "$OVERLAY_RESULT" | sed -n 's/^OVERLAY_UPDATED=//p')"
python3 - "$SOURCE_COMPOSE" "$RENDERED_COMPOSE" <<'PYGEN'
from pathlib import Path
import re
import sys
source, destination = map(Path, sys.argv[1:])
lines = source.read_text().splitlines(keepends=True)
service = [i for i, line in enumerate(lines) if re.match(r"^  (?:legacy-)?geoserver:\s*$", line.rstrip("\r\n"))]
if len(service) != 1:
    raise SystemExit("Expected exactly one top-level GeoServer service (geoserver or legacy-geoserver) to isolate")
start = service[0]
end = next((i for i in range(start + 1, len(lines)) if re.match(r"^  [A-Za-z0-9_-]+:\s*$", lines[i])), len(lines))
del lines[start:end]
volumes = next((i for i, line in enumerate(lines) if line.rstrip("\r\n") == "volumes:"), None)
if volumes is None:
    raise SystemExit("Could not locate the upstream top-level volumes section")
legacy_volume = next((i for i in range(volumes + 1, len(lines)) if lines[i].rstrip("\r\n") == "  geoserver-data-dir:"), None)
if legacy_volume is not None:
    volume_end = next((i for i in range(legacy_volume + 1, len(lines)) if re.match(r"^  [A-Za-z0-9_-]+:\s*$", lines[i])), len(lines))
    del lines[legacy_volume:volume_end]
destination.write_text("".join(lines))
PYGEN

export NOXT_GEONODE_REPO_PATH="${NOXT_GEONODE_REPO_PATH:-$ROOT}"
DEFAULT_CLOUD_REPO="$(dirname "$ROOT")/geoserver-cloud"
export NOXT_GEOSERVER_CLOUD_REPO_PATH="${NOXT_GEOSERVER_CLOUD_REPO_PATH:-$DEFAULT_CLOUD_REPO}"
export NOXT_GEONODE_STACK_COMPOSE_PATH="$RENDERED_COMPOSE"
export NOXT_GEONODE_OVERLAY_SOURCE_PATH="$OVERLAY_SOURCE"

if [[ "${1:-}" == "up" && "$OVERLAY_UPDATED" == "1" ]]; then
  shift
  set -- up --force-recreate "$@"
fi

exec docker compose --env-file "$ENV_FILE" --project-directory "$ROOT" -f "$STACK" "$@"
