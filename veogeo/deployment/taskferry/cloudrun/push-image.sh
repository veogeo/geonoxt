#!/usr/bin/env bash
set -euo pipefail

: "${GCLOUD_CONFIGURATION:?Set the isolated gcloud configuration name}"
: "${GCP_PROJECT_ID:?Set the Google Cloud project ID}"
: "${GCP_REGION:?Set the Artifact Registry region}"
: "${GEONODE_TASKFERRY_IMAGE_TAG:?Set the immutable image tag that passed Compose}"

REPOSITORY="${GEONODE_ARTIFACT_REPOSITORY:-geonoxt-dev-images}"
IMAGE="${GEONODE_TASKFERRY_IMAGE:-${GCP_REGION}-docker.pkg.dev/${GCP_PROJECT_ID}/${REPOSITORY}/geonoxt:${GEONODE_TASKFERRY_IMAGE_TAG}}"
if ! docker image inspect "$IMAGE" >/dev/null 2>&1; then
  echo "Local image not found: $IMAGE. Build and verify it with Compose first." >&2
  exit 1
fi

DOCKER_ENDPOINT="$(docker context inspect --format='{{.Endpoints.docker.Host}}' "$(docker context show)")"
DOCKER_AUTH_PATH="$(mktemp -d "${TMPDIR:-/tmp}/geonoxt-docker-auth.XXXXXX")"
trap 'rm -rf "$DOCKER_AUTH_PATH"' EXIT

gcloud --configuration="$GCLOUD_CONFIGURATION" auth print-access-token \
  | docker --config="$DOCKER_AUTH_PATH" login \
      --username=oauth2accesstoken \
      --password-stdin "https://${GCP_REGION}-docker.pkg.dev"

DOCKER_HOST="$DOCKER_ENDPOINT" docker --config="$DOCKER_AUTH_PATH" push "$IMAGE"
