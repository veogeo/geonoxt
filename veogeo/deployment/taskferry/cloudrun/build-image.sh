#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../../../.." && pwd)"
: "${GCLOUD_CONFIGURATION:?Set the isolated gcloud configuration name}"
: "${GCP_PROJECT_ID:?Set the Google Cloud project ID}"
: "${GCP_REGION:?Set the Artifact Registry region}"
: "${GEONODE_TASKFERRY_IMAGE_TAG:?Set a new immutable image tag}"

REPOSITORY="${GEONODE_ARTIFACT_REPOSITORY:-geonoxt-dev-images}"
IMAGE="${GCP_REGION}-docker.pkg.dev/${GCP_PROJECT_ID}/${REPOSITORY}/geonoxt:${GEONODE_TASKFERRY_IMAGE_TAG}"
DOCKER_ENDPOINT="$(docker context inspect --format='{{.Endpoints.docker.Host}}' "$(docker context show)")"
SOURCE="$ROOT/veogeo/target/taskferry-cloudrun/source"
BUILD_CONTEXT="$(mktemp -d "$ROOT/veogeo/target/taskferry-cloudrun/build-context.XXXXXX")"
DOCKER_AUTH_PATH="$(mktemp -d "${TMPDIR:-/tmp}/geonoxt-docker-auth.XXXXXX")"
trap 'rm -rf "$BUILD_CONTEXT" "$DOCKER_AUTH_PATH"' EXIT

python3 "$ROOT/veogeo/deployment/materialize_overlay.py" \
  --repo-root "$ROOT" \
  --output "$SOURCE" \
  --exclude-local-env-files

python3 - "$SOURCE" "$BUILD_CONTEXT" <<'PY'
from pathlib import Path
import shutil
import sys

source, destination = map(Path, sys.argv[1:])
shutil.copytree(source, destination, symlinks=True, dirs_exist_ok=True)
excluded = []
for path in destination.rglob("*"):
    if not path.is_symlink():
        continue
    try:
        path.resolve(strict=True).relative_to(destination.resolve())
    except (OSError, ValueError):
        excluded.append(path.relative_to(destination).as_posix())
        path.unlink()
for name in excluded:
    print(f"Excluded build-context symlink outside the source tree: {name}")
PY

gcloud --configuration="$GCLOUD_CONFIGURATION" auth print-access-token \
  | docker --config="$DOCKER_AUTH_PATH" login \
      --username=oauth2accesstoken \
      --password-stdin "https://${GCP_REGION}-docker.pkg.dev"

mkdir -p "$DOCKER_AUTH_PATH/cli-plugins"
ln -s "$HOME/.docker/cli-plugins/docker-buildx" "$DOCKER_AUTH_PATH/cli-plugins/docker-buildx"

DOCKER_HOST="$DOCKER_ENDPOINT" docker --config="$DOCKER_AUTH_PATH" buildx build \
  --platform=linux/amd64 \
  --tag="$IMAGE" \
  --push \
  "$BUILD_CONTEXT"

printf 'Built GeoNode Taskferry image: %s\n' "$IMAGE"
