#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../../../.." && pwd)"
CONTEXT="$ROOT/veogeo/deployment/cloudrun/geoserver-cloud-overlay"

: "${GCP_PROJECT:?Set GCP_PROJECT}"
: "${GCP_REGION:?Set GCP_REGION}"
: "${ARTIFACT_REPOSITORY:?Set ARTIFACT_REPOSITORY}"
: "${NOXT_GEOSERVER_CLOUD_TAG:?Set NOXT_GEOSERVER_CLOUD_TAG to cn-vg-<full SHA>}"

if [[ ! "$NOXT_GEOSERVER_CLOUD_TAG" =~ ^cn-vg-[0-9a-f]{40}$ ]]; then
  echo "NOXT_GEOSERVER_CLOUD_TAG must be an immutable cn-vg tag with a full commit SHA" >&2
  exit 2
fi

SOURCE_REPOSITORY="${GEOSERVER_CLOUD_SOURCE_REPOSITORY:-ghcr.io/veogeo}"
TARGET_REPOSITORY="${GCP_REGION}-docker.pkg.dev/${GCP_PROJECT}/${ARTIFACT_REPOSITORY}"
SERVICES=(rest webui wfs wms wcs wps gwc)
ALL_IMAGES=(rest webui wfs wms wcs wps gwc gateway)
TEMP_DIR="$(mktemp -d)"
cleanup() {
  find "$TEMP_DIR" -type f -delete
  rmdir "$TEMP_DIR"
}
trap cleanup EXIT

gcloud auth configure-docker "${GCP_REGION}-docker.pkg.dev" --quiet

# Mirror the complete matching release first, including the unmodified gateway.
for service in "${ALL_IMAGES[@]}"; do
  source_image="${SOURCE_REPOSITORY}/geoserver-cloud-${service}:${NOXT_GEOSERVER_CLOUD_TAG}"
  target_image="${TARGET_REPOSITORY}/geoserver-cloud-${service}:${NOXT_GEOSERVER_CLOUD_TAG}"
  docker pull --platform linux/amd64 "$source_image"
  docker tag "$source_image" "$target_image"
  docker push "$target_image"
done

# GeoNoXT-specific GWC settings are layered only in this deployment repository.
for service in "${SERVICES[@]}"; do
  source_image="${SOURCE_REPOSITORY}/geoserver-cloud-${service}:${NOXT_GEOSERVER_CLOUD_TAG}"
  target_image="${TARGET_REPOSITORY}/geoserver-cloud-${service}:${NOXT_GEOSERVER_CLOUD_TAG}"
  docker buildx build \
    --platform linux/amd64 \
    --pull \
    --build-arg "BASE_IMAGE=${source_image}" \
    --tag "$target_image" \
    --file "$CONTEXT/Dockerfile" \
    --push \
    "$CONTEXT"

  docker pull --platform linux/amd64 "$target_image"
  container="$(docker create "$target_image")"
  extracted="$TEMP_DIR/${service}-gwc-gs.xml"
  if ! docker cp "$container:/opt/app/data_directory/gwc-gs.xml" "$extracted"; then
    docker rm "$container" >/dev/null
    exit 1
  fi
  docker rm "$container" >/dev/null
  if ! cmp -s "$CONTEXT/data_directory/gwc-gs.xml" "$extracted"; then
    echo "GeoNoXT GWC config verification failed for ${service}" >&2
    exit 1
  fi
done

printf 'Published complete GeoNoXT Cloud Run image set: %s:%s\n' "$TARGET_REPOSITORY" "$NOXT_GEOSERVER_CLOUD_TAG"
