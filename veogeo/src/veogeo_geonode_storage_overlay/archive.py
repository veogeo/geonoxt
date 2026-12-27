from __future__ import annotations

import hashlib
import json
import logging
from pathlib import Path, PurePosixPath

from geonode.assets.models import LocalAsset
from geonode.base.models import ResourceBase
from veogeo_geonode_storages import StorageRef, storage_access

from .location import from_location

MANIFEST_NAME = "veogeo-storage-objects.json"
logger = logging.getLogger(__name__)


def _digest(stream):
    digest = hashlib.sha256()
    for chunk in iter(lambda: stream.read(1024 * 1024), b""):
        digest.update(chunk)
    return digest.hexdigest()


def export_asset_objects(target_folder):
    root = Path(target_folder) / "veogeo-storage-objects"
    root.mkdir(parents=True, exist_ok=True)
    entries = {}
    references = []
    for asset in LocalAsset.objects.iterator():
        references.extend((location, "datasets", asset.pk) for location in asset.location or [])
    for resource in ResourceBase.objects.iterator():
        references.extend((location, "media", resource.pk) for location in getattr(resource, "files", []) or [])
        thumbnail = getattr(resource, "thumbnail_path", None)
        if thumbnail:
            references.append((thumbnail, "media", resource.pk))

    for location, default_storage, owner_id in references:
        try:
            ref = from_location(location, default_storage=default_storage)
        except Exception:
            logger.warning(
                "Skipping unmanaged legacy file location during storage backup",
                extra={"resource_id": owner_id},
            )
            continue
        key = (ref.storage, ref.name)
        if key in entries:
            continue
        destination = root / ref.storage / Path(*PurePosixPath(ref.name).parts)
        destination.parent.mkdir(parents=True, exist_ok=True)
        digest = hashlib.sha256()
        with storage_access.open(ref, "rb") as source, destination.open("wb") as output:
            for chunk in iter(lambda: source.read(1024 * 1024), b""):
                digest.update(chunk)
                output.write(chunk)
        entries[key] = {
            "storage": ref.storage,
            "name": ref.name,
            "archive_path": destination.relative_to(target_folder).as_posix(),
            "size": destination.stat().st_size,
            "sha256": digest.hexdigest(),
        }
    manifest = Path(target_folder) / MANIFEST_NAME
    manifest.write_text(json.dumps(list(entries.values()), indent=2, sort_keys=True), encoding="utf-8")
    return manifest


def restore_asset_objects(target_folder):
    manifest = Path(target_folder) / MANIFEST_NAME
    if not manifest.exists():
        return 0
    entries = json.loads(manifest.read_text(encoding="utf-8"))
    restored = 0
    for entry in entries:
        relative = PurePosixPath(entry["archive_path"])
        if relative.is_absolute() or ".." in relative.parts:
            raise ValueError("Storage backup manifest contains an unsafe archive path")
        source_path = Path(target_folder).joinpath(*relative.parts)
        ref = StorageRef(entry["storage"], entry["name"])
        if not source_path.is_file() or source_path.stat().st_size != entry["size"]:
            raise FileNotFoundError(f"Storage backup object is missing or truncated: {relative}")
        with source_path.open("rb") as source:
            if _digest(source) != entry["sha256"]:
                raise ValueError(f"Storage backup checksum mismatch: {relative}")
            source.seek(0)
            current_matches = False
            if storage_access.exists(ref):
                with storage_access.open(ref, "rb") as current:
                    current_matches = _digest(current) == entry["sha256"]
            if current_matches:
                continue
            storage_access.replace(ref, source)
        restored += 1
    return restored
