#!/usr/bin/env bash
set -euo pipefail

: "${GCLOUD_CONFIGURATION:?Set the isolated gcloud configuration name}"
: "${GCP_PROJECT_ID:?Set the Google Cloud project ID}"
: "${GCP_REGION:?Set the Cloud Run and Cloud Tasks region}"
: "${GEONODE_RUN_SERVICE:?Set the existing GeoNode Cloud Run service name}"
: "${GEONODE_BOOTSTRAP_JOB:=${GEONODE_RUN_SERVICE}-bootstrap}"
: "${GEONODE_RUNTIME_SERVICE_ACCOUNT:?Set the existing GeoNode runtime service account email}"
: "${GEONODE_TASKFERRY_QUEUE:?Set the Cloud Tasks queue name}"
: "${GEONODE_TASKFERRY_IMAGE:?Set the immutable GeoNode Taskferry image URI}"

SERVICE_URL="$(gcloud --configuration="$GCLOUD_CONFIGURATION" run services describe \
  "$GEONODE_RUN_SERVICE" \
  --project="$GCP_PROJECT_ID" \
  --region="$GCP_REGION" \
  --format='value(status.url)')"

if [[ -z "$SERVICE_URL" ]]; then
  echo "Could not resolve the GeoNode Cloud Run URL." >&2
  exit 1
fi

TASKFERRY_CONFIG="$(python3 - "$GCP_PROJECT_ID" "$GCP_REGION" "$GEONODE_TASKFERRY_QUEUE" \
  "$SERVICE_URL" "$GEONODE_RUNTIME_SERVICE_ACCOUNT" <<'PY'
import json
import sys

project, region, queue, service_url, service_account = sys.argv[1:]
print(json.dumps({
    "backends": {
        "geonode-cloud": {
            "factory": "cloudtasks",
            "options": {
                "project": project,
                "location": region,
                "queue": queue,
                "url": f"{service_url}/_taskferry/execute",
                "service_account_email": service_account,
                "audience": service_url,
            },
        },
    },
    "routes": [{"kind": "task", "queue": queue, "backend": "geonode-cloud"}],
    "defaults": {"task": "geonode-cloud"},
}, separators=(",", ":")))
PY
)"

TASKFERRY_ENV_VARS="^~^GEONODE_TASKFERRY_ENABLED=true~GEONODE_TASKFERRY_CLOUD_QUEUE=${GEONODE_TASKFERRY_QUEUE}~GEONODE_TASKFERRY_AUDIENCE=${SERVICE_URL}~GEONODE_TASKFERRY_SERVICE_ACCOUNT=${GEONODE_RUNTIME_SERVICE_ACCOUNT}~TASKFERRY_CONFIG=${TASKFERRY_CONFIG}~STATIC_ROOT=/usr/src/geonode/staticfiles/~NOXT_STATIC_COLLECT_MODE=image"

gcloud --configuration="$GCLOUD_CONFIGURATION" run services update "$GEONODE_RUN_SERVICE" \
  --project="$GCP_PROJECT_ID" \
  --region="$GCP_REGION" \
  --image="$GEONODE_TASKFERRY_IMAGE" \
  --timeout=600s \
  --update-env-vars="$TASKFERRY_ENV_VARS"

# The migration job must load the same settings as the web service; otherwise
# the conditional Taskferry app is absent when `invoke migrations` runs.
gcloud --configuration="$GCLOUD_CONFIGURATION" run jobs update "$GEONODE_BOOTSTRAP_JOB" \
  --project="$GCP_PROJECT_ID" \
  --region="$GCP_REGION" \
  --image="$GEONODE_TASKFERRY_IMAGE" \
  --update-env-vars="$TASKFERRY_ENV_VARS"
