#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
ENV_FILE="$ROOT/.env.geoserver-cloud"
RENDERED_DIR="$ROOT/veogeo/target/geonode-cloud"
RENDERED_COMPOSE="$RENDERED_DIR/docker-compose.yml"
OVERLAY_SOURCE="$ROOT/veogeo/target/reimplementation/source"
SOURCE_COMPOSE="$OVERLAY_SOURCE/docker-compose.yml"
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

# Resolve source locations before materializing the local Compose copies.
export NOXT_GEONODE_REPO_PATH="${NOXT_GEONODE_REPO_PATH:-$ROOT}"
DEFAULT_CLOUD_REPO="$(dirname "$ROOT")/geoserver-cloud"
export NOXT_GEOSERVER_CLOUD_REPO_PATH="${NOXT_GEOSERVER_CLOUD_REPO_PATH:-$DEFAULT_CLOUD_REPO}"

# Materialize GeoServer Cloud Compose sources locally, then adapt only these
# ignored copies to use GeoNode's existing PostgreSQL service. Upstream files
# remain untouched.
CLOUD_COMPOSE_DIR="$NOXT_GEOSERVER_CLOUD_REPO_PATH/compose"
CLOUD_COMPOSE_COPY="$RENDERED_DIR/geoserver-cloud-compose"
mkdir -p "$CLOUD_COMPOSE_COPY"
cp "$CLOUD_COMPOSE_DIR/compose.yml" "$CLOUD_COMPOSE_COPY/compose.yml"
cp "$CLOUD_COMPOSE_DIR/infra.yml" "$CLOUD_COMPOSE_COPY/infra.yml"
cp "$CLOUD_COMPOSE_DIR/catalog-pgconfig.yml" "$CLOUD_COMPOSE_COPY/catalog-pgconfig.yml"
cp "$CLOUD_COMPOSE_DIR/templates.yml" "$CLOUD_COMPOSE_COPY/templates.yml"
python3 - "$CLOUD_COMPOSE_COPY" <<'PYPG'
from pathlib import Path
import re
import sys

folder = Path(sys.argv[1])
compose = folder / 'compose.yml'
text = compose.read_text()
if text.count('geodatabase') != 3:
    raise SystemExit('Unexpected GeoServer Cloud compose.yml geodatabase references; refusing to patch')
text = text.replace('geodatabase', 'db')
if text.count('  - ./infra.yml') != 1:
    raise SystemExit('Expected one nested infra.yml include in GeoServer Cloud compose.yml')
text = text.replace('  - ./infra.yml', f'  - {(folder / "infra.yml").resolve()}')
compose.write_text(text)

catalog = folder / 'catalog-pgconfig.yml'
text = catalog.read_text()
if text.count('geodatabase') != 1:
    raise SystemExit('Unexpected catalog-pgconfig.yml geodatabase references; refusing to patch')
catalog.write_text(text.replace('geodatabase', 'db'))

infra = folder / 'infra.yml'
lines = infra.read_text().splitlines(keepends=True)
volume_start = next((i for i, line in enumerate(lines) if line.rstrip('\r\n') == 'volumes:'), None)
services_start = next((i for i, line in enumerate(lines) if line.rstrip('\r\n') == 'services:'), None)
if volume_start is None or services_start is None or services_start <= volume_start:
    raise SystemExit('Unexpected infra.yml top-level sections; refusing to patch')
volume_block = ''.join(lines[volume_start + 1:services_start])
if re.findall(r'^  ([A-Za-z0-9_-]+):\s*$', volume_block, re.M) != ['geodatabase_data']:
    raise SystemExit('Unexpected infra.yml volumes; refusing to remove database volume')
del lines[volume_start:services_start]
service_start = next((i for i, line in enumerate(lines) if line.rstrip('\r\n') == '  geodatabase:'), None)
if service_start is None:
    raise SystemExit('Could not find the GeoServer Cloud geodatabase service')
service_end = next((i for i in range(service_start + 1, len(lines)) if re.match(r'^  [A-Za-z0-9_-]+:\s*$', lines[i])), len(lines))
del lines[service_start:service_end]
infra.write_text(''.join(lines))
PYPG

export NOXT_GEONODE_STACK_COMPOSE_PATH="$RENDERED_COMPOSE"
export NOXT_GEONODE_OVERLAY_SOURCE_PATH="${NOXT_GEONODE_OVERLAY_SOURCE_PATH:-$OVERLAY_SOURCE}"
export NOXT_GEOSERVER_SLD_SERVICE_LIBS="${NOXT_GEOSERVER_SLD_SERVICE_LIBS:-$NOXT_GEOSERVER_CLOUD_REPO_PATH/veogeo/target/sldservice-libs}"

if [[ "${1:-}" == "up" && "$OVERLAY_UPDATED" == "1" ]]; then
  shift
  set -- up --force-recreate "$@"
fi

if [[ "${1:-}" == "up" || "${1:-}" == "create" ]]; then
  "$NOXT_GEOSERVER_CLOUD_REPO_PATH/veogeo/build-sldservice-libs.sh" "$NOXT_GEOSERVER_SLD_SERVICE_LIBS"
fi

COMPOSE_ARGS=(--env-file "$ENV_FILE" --project-directory "$ROOT" -f "$STACK")
if [[ -n "${NOXT_GEONODE_VM_IMAGE_OVERRIDE_PATH:-}" ]]; then
  if [[ ! -f "$NOXT_GEONODE_VM_IMAGE_OVERRIDE_PATH" ]]; then
    echo "Missing VM image override: $NOXT_GEONODE_VM_IMAGE_OVERRIDE_PATH" >&2
    exit 2
  fi
  COMPOSE_ARGS+=(-f "$NOXT_GEONODE_VM_IMAGE_OVERRIDE_PATH")
fi

exec docker compose "${COMPOSE_ARGS[@]}" "$@"
