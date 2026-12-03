#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../../../.." && pwd)"
: "${GCP_PROJECT_ID:?Set the Google Cloud project ID}"
: "${GCP_REGION:?Set the Artifact Registry region}"
: "${GEONODE_TASKFERRY_IMAGE_TAG:?Set a new immutable image tag}"

REPOSITORY="${GEONODE_ARTIFACT_REPOSITORY:-geonoxt-dev-images}"
IMAGE="${GEONODE_TASKFERRY_IMAGE:-${GCP_REGION}-docker.pkg.dev/${GCP_PROJECT_ID}/${REPOSITORY}/geonoxt:${GEONODE_TASKFERRY_IMAGE_TAG}}"
SOURCE="$ROOT/veogeo/target/taskferry-cloudrun/source"
BUILD_CONTEXT="$(mktemp -d "$ROOT/veogeo/target/taskferry-cloudrun/build-context.XXXXXX")"
trap 'rm -rf "$BUILD_CONTEXT"' EXIT

python3 "$ROOT/veogeo/deployment/materialize_overlay.py" \
  --repo-root "$ROOT" \
  --output "$SOURCE" \
  --exclude-local-env-files

python3 - "$SOURCE" "$BUILD_CONTEXT" <<'PY_COPY'
from pathlib import Path
import shutil
import sys

source, destination = map(Path, sys.argv[1:])
shutil.copytree(source, destination, symlinks=True, dirs_exist_ok=True)
for path in list(destination.rglob("*")):
    if not path.is_symlink():
        continue
    try:
        path.resolve(strict=True).relative_to(destination.resolve())
    except (OSError, ValueError):
        path.unlink()
PY_COPY

# Static assets are collected into this image and served by WhiteNoise. The
# runtime never writes STATIC_ROOT to the Cloud Run GCSFuse mount.
cat >> "$BUILD_CONTEXT/Dockerfile" <<'DOCKERFILE'

RUN DATABASE_URL=postgresql://build:build@127.0.0.1:5432/geonode \
    GEODATABASE_URL=postgresql://build:build@127.0.0.1:5432/geonode_data \
    DJANGO_SETTINGS_MODULE=geonoxt.settings_gsxt_overlay \
    NOXT_GEOSERVER_CLOUD_ENABLED=True \
    GEOSERVER_CLOUD_ENABLED=True \
    NOXT_MEDIA_SERVING_MODE=django \
    NOXT_GEONODE_OIDC_PRIVATE_KEY=build-only-not-a-secret \
    SECRET_KEY=static-collection-build-only \
    STATIC_ROOT=/usr/src/geonode/staticfiles/ \
    python manage.py collectstatic --noinput
DOCKERFILE

docker buildx build \
  --platform=linux/amd64 \
  --load \
  --tag="$IMAGE" \
  "$BUILD_CONTEXT"

printf 'Built local GeoNode Cloud Run image: %s\n' "$IMAGE"
printf 'Test this local image with Compose before publishing it.\n'
