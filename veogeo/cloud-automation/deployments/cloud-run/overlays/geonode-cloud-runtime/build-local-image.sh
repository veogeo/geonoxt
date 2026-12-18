#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="${NOXT_GEONODE_REPO_ROOT:?Set NOXT_GEONODE_REPO_ROOT to the active GeoNoXT checkout}"
DEFAULT_IMAGE="$(python3 -c 'import json, sys; print(json.load(open(sys.argv[1]))["geoxt_runtime_image"]["local_default_tag"])' "$SCRIPT_DIR/environment.lock.json")"
IMAGE="${IMAGE:-$DEFAULT_IMAGE}"
MAPSTORE_SOURCE_REPO_ROOT="${MAPSTORE_SOURCE_REPO_ROOT:-/Users/nijisaeba/PycharmProjects/geonoxt-mapstore-client}"
MAPSTORE_CLIENT_WHEEL_FILENAME="$(python3 -c 'import json, pathlib; print(json.loads(pathlib.Path("'"$SCRIPT_DIR"'/environment.lock.json").read_text())["mapstore"]["wheel_filename"])')"
MAPSTORE_CLIENT_WHEEL_PATH="${MAPSTORE_CLIENT_WHEEL_PATH:-$MAPSTORE_SOURCE_REPO_ROOT/dist/$MAPSTORE_CLIENT_WHEEL_FILENAME}"
export MAPSTORE_SOURCE_REPO_ROOT MAPSTORE_CLIENT_WHEEL_PATH
DOCKER_BUILD_NETWORK="${DOCKER_BUILD_NETWORK:-default}"
BUILD_DIR="$(mktemp -d "${TMPDIR:-/tmp}/geonoxt-shared-image.XXXXXX")"
trap 'rm -rf "$BUILD_DIR"' EXIT

python3 "$SCRIPT_DIR/verify-environment.py"

python3 "$SCRIPT_DIR/prepare_context.py" \
  --repo-root "$REPO_ROOT" \
  --output "$BUILD_DIR/context"

cp "$MAPSTORE_CLIENT_WHEEL_PATH" "$BUILD_DIR/context/$MAPSTORE_CLIENT_WHEEL_FILENAME"

docker build \
  --network "$DOCKER_BUILD_NETWORK" \
  --platform linux/amd64 \
  --no-cache \
  --tag "$IMAGE" \
  --file "$BUILD_DIR/context/Dockerfile" \
  "$BUILD_DIR/context"

printf 'Built shared local image: %s\n' "$IMAGE"
