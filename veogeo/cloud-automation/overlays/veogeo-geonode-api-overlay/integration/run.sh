#!/usr/bin/env bash
set -euo pipefail
here="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
workspace="$(cd -- "$here/../../.." && pwd)"
repo="${V4_IT_GEONODE_REPO:-$HOME/PycharmProjects/geonoxt}"
mapstore_repo="${V4_IT_MAPSTORE_REPO:-$HOME/PycharmProjects/geonoxt-mapstore-client}"
project="veogeo-v4-it-$(date -u +%Y%m%d%H%M%S)-$$"
scratch="$(mktemp -d "${TMPDIR:-/tmp}/veogeo-v4-cloud.XXXXXXXX")"
trap 'rm -rf -- "$scratch"' EXIT

export V4_IT_GSC_REGISTRY="${V4_IT_GSC_REGISTRY:-ghcr.io/veogeo}"
export V4_IT_GSC_BASE_TAG="${V4_IT_GSC_BASE_TAG:-cn-vg-b102b49a5be83411565df76a6ab3aaaaae535aa4}"
export V4_IT_GSC_TAG="${V4_IT_GSC_TAG:-$V4_IT_GSC_BASE_TAG}"
acl_image_override="${V4_IT_GSC_ACL_IMAGE:-}"
export V4_IT_GSC_ACL_IMAGE="${acl_image_override:-${project}-geoserver-cloud-acl:local}"
export V4_IT_GEONODE_IMAGE="${V4_IT_GEONODE_IMAGE:-us-central1-docker.pkg.dev/geonoxt-dev-1/geonoxt-dev-images/geonoxt:cloudrun-api-v4-mapstore-51ad3c3-bearer-20261130}"
export V4_IT_GEONODE_CONTEXT="$scratch"
export V4_IT_IMAGE="$project:local"

printf 'GeoNoXT revision: %s\n' "$(git -C "$repo" rev-parse HEAD)"
python3 "$workspace/deployments/cloud-run/overlays/geonode-cloud-runtime/prepare_context.py" \
  --repo-root "$repo" --mapstore-root "$mapstore_repo" --output "$scratch"
grep -Fq '"django-autocomplete-light==5.0.0"' "$scratch/source/pyproject.toml"
grep -Fxq 'django-autocomplete-light==5.0.0' "$scratch/requirements.txt"
grep -Fq 'Group.objects.select_for_update().get(pk=self.group_id)' "$scratch/source/geonode/groups/models.py"
grep -Fq 'return self.group.delete(*args, **kwargs)' "$scratch/source/geonode/groups/models.py"
grep -Fq 'user_model.objects.filter(permission__codename__in=implicit_perms).order_by()' \
  "$scratch/source/geonode/security/models.py"

compose=(docker compose --project-name "$project" --file "$here/compose.yml")
printf 'Project: %s\n' "$project"
"${compose[@]}" --profile check config --format json | python3 "$here/check_stack.py"
if [[ "${1:-}" == "--preflight" ]]; then
  printf 'GeoNoXT Cloud Run context and Compose validated. No containers started.\n'
  exit 0
fi
resolved="$(mktemp "${TMPDIR:-/tmp}/$project.XXXXXXXX")"
if [[ -z "$acl_image_override" ]]; then
  acl_source="$scratch/acl-source"
  acl_patch="$workspace/deployments/cloud-run/overlays/geoserver-cloud/acl-pubsub.patch"
  git clone --depth 1 --branch "${V4_IT_ACL_SOURCE_REF:-3.0.5}" \
    https://github.com/geoserver/geoserver-acl.git "$acl_source"
  git -C "$acl_source" apply --check "$acl_patch"
  git -C "$acl_source" apply "$acl_patch"
  printf 'GeoServer ACL source revision: %s\n' "$(git -C "$acl_source" rev-parse HEAD)"
  docker run --rm -v "$acl_source:/workspace" -w /workspace \
    maven:3.9.11-eclipse-temurin-25 \
    mvn -ntp -T2 -pl :gs-acl-app -am -DskipTests package
  docker build -t "$V4_IT_GSC_ACL_IMAGE" \
    -f "$acl_source/src/infrastructure/app-main/Dockerfile" \
    "$acl_source/src/infrastructure/app-main"
fi
"${compose[@]}" --profile check config > "$resolved"
printf 'Logs: docker compose -p %q -f %q logs init api worker postgis acl restconfig webui wfs wms wcs wps gwc gateway pubsub redis\n' "$project" "$resolved"
printf 'Cleanup: docker compose -p %q -f %q down --volumes\n' "$project" "$resolved"
"${compose[@]}" up -d --build --wait --wait-timeout 420 api worker gateway
"${compose[@]}" --profile check run --rm --no-deps verify
