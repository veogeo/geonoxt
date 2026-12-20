#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/../../../.." && pwd)"
export NOXT_GEONODE_REPO_ROOT="$ROOT"
export MAPSTORE_SOURCE_REPO_ROOT="${MAPSTORE_SOURCE_REPO_ROOT:?Set the pinned MapStore source checkout}"
export MAPSTORE_CLIENT_WHEEL_PATH="${MAPSTORE_CLIENT_WHEEL_PATH:?Set the verified MapStore wheel path}"
export IMAGE="${1:?Pass the local image name and tag}"
python3 "$ROOT/deployments/cloud-run/overlays/geonode-cloud-runtime/verify-environment-lock.py"
exec bash "$ROOT/veogeo/cloud-automation/deployments/cloud-run/overlays/geonode-cloud-runtime/build-local-image.sh"
