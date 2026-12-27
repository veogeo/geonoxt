#!/usr/bin/env bash
set -euo pipefail

overlay_root="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
target_repo="${1:-}"

if [[ -z "$target_repo" ]] || ! git -C "$target_repo" rev-parse --show-toplevel >/dev/null 2>&1; then
  echo "Usage: $0 /path/to/geonoxt-checkout" >&2
  exit 2
fi

target_repo="$(cd "$target_repo" && pwd)"
patch_file="$overlay_root/patches/geonoxt-storage-integration.patch"

if git -C "$target_repo" apply --recount --reverse --check "$patch_file" >/dev/null 2>&1; then
  echo "GeoNoXT patch already applied"
else
  git -C "$target_repo" apply --recount --check "$patch_file"
  git -C "$target_repo" apply --recount "$patch_file"
  echo "Applied GeoNoXT patch"
fi

thumbnail_patch="$overlay_root/patches/geonoxt-thumbnail-storage.patch"
if git -C "$target_repo" apply --recount --reverse --check "$thumbnail_patch" >/dev/null 2>&1; then
  echo "GeoNoXT thumbnail storage patch already applied"
else
  git -C "$target_repo" apply --recount --check "$thumbnail_patch"
  git -C "$target_repo" apply --recount "$thumbnail_patch"
  echo "Applied GeoNoXT thumbnail storage patch"
fi

copy_tree() {
  local source="$1"
  local destination="$2"
  # A cn-vg checkout exposes these packages through compatibility links.
  # Materialize the target package instead of writing through a link into
  # the maintained overlay source (or copying a directory onto itself).
  if [[ -L "$destination" ]]; then
    rm -- "$destination"
  fi
  mkdir -p "$destination"
  cp -R "$source"/. "$destination"/
}

copy_tree \
  "$overlay_root/packages/veogeo-geonode-storages/src/veogeo_geonode_storages" \
  "$target_repo/veogeo_geonode_storages"
copy_tree \
  "$overlay_root/source/veogeo_geonode_storage_overlay" \
  "$target_repo/veogeo_geonode_storage_overlay"
mkdir -p "$target_repo/geonode/assets/management/commands"
cp "$overlay_root/source/geonode/assets/management/commands/migrate_asset_storage.py" \
  "$target_repo/geonode/assets/management/commands/migrate_asset_storage.py"
cp "$overlay_root/source/geonode/assets/management/commands/migrate_file_to_assets.py" \
  "$target_repo/geonode/assets/management/commands/migrate_file_to_assets.py"
cp "$overlay_root/source/geonode/assets/management/commands/check_veogeo_storage.py" \
  "$target_repo/geonode/assets/management/commands/check_veogeo_storage.py"
cp "$overlay_root/requirements-gcs.txt" "$target_repo/veogeo-storage-requirements-gcs.txt"

echo "Copied adapter package, GeoNoXT integration module, and management commands"
echo "For the GCS profile, install -r veogeo-storage-requirements-gcs.txt when building the image."
