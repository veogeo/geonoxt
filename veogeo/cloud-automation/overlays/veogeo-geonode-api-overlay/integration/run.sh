#!/usr/bin/env bash
set -euo pipefail
here="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
workspace="$(cd -- "$here/../../.." && pwd)"
repo="${V4_IT_GEONODE_REPO:-$HOME/PycharmProjects/geonoxt}"
project="veogeo-v4-it-$(date -u +%Y%m%d%H%M%S)-$$"
scratch="$(mktemp -d "${TMPDIR:-/tmp}/veogeo-v4-cloud.XXXXXXXX")"
resolved=""
compose=()
cleanup() {
  if [[ -n "$resolved" && -f "$resolved" && ${#compose[@]} -gt 0 ]]; then
    "${compose[@]}" --file "$resolved" down --volumes --remove-orphans >/dev/null 2>&1 || true
  fi
  [[ -z "$resolved" ]] || rm -f -- "$resolved"
  rm -rf -- "$scratch"
}
trap cleanup EXIT

collect_browser_diagnostics() {
  "${compose[@]}" ps --all --no-trunc || true
  "${compose[@]}" logs --no-color --timestamps --tail=200 api gateway 2>&1 \
    | sed -E 's#(://[^:/@]+:)[^@/]+@#\1[redacted]@#g; s/((PASSWORD|SECRET|TOKEN)[[:alnum:]_]*[=:][[:space:]]*)[^[:space:],]+/\1[redacted]/Ig; s/(Authorization["=:[:space:]]*Bearer[[:space:]]+)[A-Za-z0-9._~+\/-]+/\1[redacted]/Ig' \
    || true
}

export V4_IT_GSC_REGISTRY="${V4_IT_GSC_REGISTRY:-ghcr.io/veogeo}"
runtime_lock="$workspace/deployments/cloud-run/overlays/geonode-cloud-runtime/environment.lock.json"
mapfile -t lock_values < <(python3 - "$runtime_lock" <<'PY'
import json, sys
lock = json.load(open(sys.argv[1]))
runtime = lock["geoxt_runtime_image"]
cloud = lock["geoserver_cloud"]
print(cloud["compose_tag"])
print(runtime["artifact_registry"] + "@" + runtime["artifact_registry_digest"])
print(cloud["cloud_run_acl_image"])
PY
)
export V4_IT_GSC_BASE_TAG="${V4_IT_GSC_BASE_TAG:-${lock_values[0]}}"
export V4_IT_GSC_TAG="${V4_IT_GSC_TAG:-$V4_IT_GSC_BASE_TAG}"
export V4_IT_GSC_ACL_IMAGE="${V4_IT_GSC_ACL_IMAGE:-${lock_values[2]}}"
export V4_IT_GEONODE_IMAGE="${V4_IT_GEONODE_IMAGE:-${lock_values[1]}}"
export V4_IT_GEONODE_CONTEXT="$scratch"
export V4_IT_IMAGE="$project:local"
export V4_IT_TOKEN="${V4_IT_TOKEN:-${project#veogeo-v4-it-}}"
export V4_IT_GROUP_SLUG="v4-browser-group-$V4_IT_TOKEN"
export V4_IT_GROUP_TITLE="V4 Browser Group $V4_IT_TOKEN"
export V4_IT_CATEGORY_SLUG="v4-browser-category-$V4_IT_TOKEN"
export V4_IT_CATEGORY_NAME="V4 Browser Category $V4_IT_TOKEN"
export V4_IT_PROFILE_TITLE="V4 Profile Resource $V4_IT_TOKEN"
export V4_IT_PROFILE_SEARCH_TERM="V4 Profile Purpose $V4_IT_TOKEN"

printf 'GeoNoXT revision: %s\n' "$(git -C "$repo" rev-parse HEAD)"
python3 "$workspace/deployments/cloud-run/overlays/geonode-cloud-runtime/prepare_context.py" \
  --repo-root "$repo" --output "$scratch"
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
"${compose[@]}" --profile check config > "$resolved"
printf 'Logs: docker compose -p %q -f %q logs init api worker postgis acl restconfig webui wfs wms wcs wps gwc gateway pubsub redis\n' "$project" "$resolved"
printf 'Cleanup: docker compose -p %q -f %q down --volumes\n' "$project" "$resolved"
set +e
"${compose[@]}" up -d --build --wait --wait-timeout 420 api worker gateway
compose_status=$?
set -e
if (( compose_status != 0 )); then
  printf 'Compose startup failed with status %s; collecting init diagnostics before cleanup.\n' "$compose_status" >&2
  "${compose[@]}" ps --all --no-trunc || true
  "${compose[@]}" logs --no-color --timestamps --tail=200 init 2>&1 \
    | sed -E 's#(://[^:/@]+:)[^@/]+@#\1[redacted]@#g; s/((PASSWORD|SECRET|TOKEN)[[:alnum:]_]*[=:][[:space:]]*)[^[:space:],]+/\1[redacted]/Ig' \
    || true
  exit "$compose_status"
fi
if ! "${compose[@]}" --profile check run --rm --no-deps verify; then
  printf 'Synthetic fixture verification failed; collecting API and worker diagnostics before cleanup.\n' >&2
  "${compose[@]}" ps --all --no-trunc || true
  "${compose[@]}" logs --no-color --timestamps --tail=400 api worker gateway wfs restconfig acl 2>&1 \
    | sed -E 's#(://[^:/@]+:)[^@/]+@#\1[redacted]@#g; s/((PASSWORD|SECRET|TOKEN)[[:alnum:]_]*[=:][[:space:]]*)[^[:space:],]+/\1[redacted]/Ig; s/(Authorization["=:[:space:]]*Bearer[[:space:]]+)[A-Za-z0-9._~+\/-]+/\1[redacted]/Ig' \
    || true
  exit 1
fi
api_container="$("${compose[@]}" ps --quiet api)"
if [[ -z "$api_container" ]]; then
  printf 'The API container has no running Compose container; collecting diagnostics.\n' >&2
  collect_browser_diagnostics
  exit 1
fi
api_address="$(docker inspect --format '{{range .NetworkSettings.Networks}}{{.IPAddress}}{{end}}' "$api_container")"
if [[ -z "$api_address" ]]; then
  printf 'The API container has no Compose network address; collecting diagnostics.\n' >&2
  collect_browser_diagnostics
  exit 1
fi
api_base="http://api:8000"
printf 'Browser API endpoint: %s\n' "$api_base"
if ! curl --fail --silent --show-error --max-time 5 --retry 30 --retry-connrefused \
  --retry-delay 1 --retry-max-time 45 --resolve "api:8000:${api_address}" "$api_base/api/v4/" >/dev/null; then
  printf 'The integration runner could not reach the API through its Compose alias; collecting diagnostics.\n' >&2
  collect_browser_diagnostics
  exit 1
fi
mapfile -t browser_credentials < <(python3 - "$here/fixtures.py" <<'PY'
import ast
import sys
from pathlib import Path

values = {}
for node in ast.parse(Path(sys.argv[1]).read_text()).body:
    if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
        name = node.targets[0].id
        if name in {"ADMIN", "PASSWORD", "BROWSER_GROUP_DESCRIPTION"}:
            values[name] = ast.literal_eval(node.value)
for name in ("ADMIN", "PASSWORD", "BROWSER_GROUP_DESCRIPTION"):
    print(values[name])
PY
)
if [[ ${#browser_credentials[@]} -ne 3 ]]; then
  printf 'The integration browser fixture is not configured.\n' >&2
  exit 1
fi
if ! V4_IT_API_BASE="$api_base" V4_IT_API_ADDRESS="$api_address" \
  V4_IT_BROWSER_USERNAME="${browser_credentials[0]}" \
  V4_IT_BROWSER_PASSWORD="${browser_credentials[1]}" \
  V4_IT_GROUP_DESCRIPTION="${browser_credentials[2]}" \
  V4_IT_PROFILE_USERNAME="${browser_credentials[0]}" \
  V4_IT_PROFILE_TITLE="$V4_IT_PROFILE_TITLE" \
  V4_IT_PROFILE_SEARCH_TERM="$V4_IT_PROFILE_SEARCH_TERM" \
  node "$here/group-browser-check.mjs"; then
  printf 'Profile/group browser verification failed; collecting API and gateway diagnostics.\n' >&2
  collect_browser_diagnostics
  exit 1
fi
