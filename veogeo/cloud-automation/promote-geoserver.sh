#!/usr/bin/env bash
set -euo pipefail
bundle="$(cd "$(dirname "$0")" && pwd)"
lock="$bundle/deployments/cloud-run/overlays/geonode-cloud-runtime/environment.lock.json"
previous="${1:?previous lock path required}"
read_pin() {
  python3 - "$1" "$2" <<'PY'
import json,sys
print(json.load(open(sys.argv[1]))['geoserver_cloud'][sys.argv[2]])
PY
}
tag=$(read_pin "$lock" compose_tag)
acl=$(read_pin "$lock" cloud_run_acl_image)
old_tag=$(read_pin "$previous" compose_tag)
old_acl=$(read_pin "$previous" cloud_run_acl_image)
if [[ "$tag" == "$old_tag" && "$acl" == "$old_acl" ]]; then
  echo "GeoServer pins unchanged"
  exit 0
fi
[[ "$tag" =~ ^(cn-vg|apiv4)-[0-9a-f]{40}$ ]] || { echo "Invalid GeoServer tag"; exit 1; }
project=geonoxt-dev-1
region=us-central1
registry=us-central1-docker.pkg.dev/geonoxt-dev-1/geonoxt-dev-images
if [[ "$tag" != "$old_tag" ]]; then
  GEOSERVER_CLOUD_IMAGE_TAG="$tag" python3 "$bundle/deployments/cloud-run/mirror-geoserver-cloud-images.py"
fi
services=()
images=()
if [[ "$acl" != "$old_acl" ]]; then
  services+=(geonoxt-dev-geoserver-acl)
  images+=("$acl")
fi
if [[ "$tag" != "$old_tag" ]]; then
  services+=(geonoxt-dev-geoserver-restconfig geonoxt-dev-geoserver-webui geonoxt-dev-geoserver-wfs geonoxt-dev-geoserver-wms geonoxt-dev-geoserver-wcs geonoxt-dev-geoserver-wps geonoxt-dev-geoserver-gwc geonoxt-dev-geoserver)
  for component in rest webui wfs wms wcs wps gwc gateway; do
    images+=("$registry/geoserver-cloud-$component:$tag")
  done
fi
previous_images=()
for service in "${services[@]}"; do
  previous_images+=("$(gcloud run services describe "$service" --project="$project" --region="$region" --format='value(spec.template.spec.containers[0].image)')")
  [[ -n "${previous_images[-1]}" ]] || exit 1
done
completed=0
rollback() {
  code=$?
  if (( code != 0 )); then
    for ((i=completed-1; i>=0; i--)); do
      gcloud run services update "${services[i]}" --project="$project" --region="$region" --image="${previous_images[i]}" --quiet || echo "Rollback failed: ${services[i]}" >&2
    done
  fi
}
trap rollback EXIT
for i in "${!services[@]}"; do
  image="${images[i]}"
  digest=$(gcloud artifacts docker images describe "$image" --project="$project" --format='value(image_summary.digest)')
  [[ "$digest" == sha256:* ]] || exit 1
  if [[ "$image" == "$registry/geoserver-cloud-"* ]]; then
    component="${image##*/}"
    component="${component%%:*}"
    expected=$(python3 - "$lock" "$component" <<'PY'
import json, sys
print(json.load(open(sys.argv[1]))["geoserver_cloud"]["artifact_registry_image_digests"][sys.argv[2]])
PY
)
    [[ "$digest" == "$expected" ]] || { echo "Unexpected digest for $component" >&2; exit 1; }
  fi
  pinned="${image%:*}@$digest"
  gcloud run services update "${services[i]}" --project="$project" --region="$region" --image="$pinned" --quiet
  completed=$((i+1))
  echo "Updated ${services[i]} to $pinned"
done
