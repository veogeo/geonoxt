from __future__ import annotations

import os
from pathlib import Path, PurePosixPath

from django.conf import settings
from veogeo_geonode_storages import StorageRef
from veogeo_geonode_storages.exceptions import InvalidStorageRef


def from_location(value, *, default_storage="datasets") -> StorageRef:
    """Decode new refs and legacy paths that are contained in configured roots."""
    if isinstance(value, StorageRef):
        return value
    if isinstance(value, dict):
        return StorageRef.from_value(value)
    if not isinstance(value, str):
        raise InvalidStorageRef("Asset location must be a StorageRef, mapping, or string")
    if value.startswith("storage://"):
        return StorageRef.from_value(value)
    if os.path.isabs(value):
        for root, alias in (
            (
                getattr(settings, "ASSETS_ROOT", None),
                getattr(settings, "VEOGEO_LEGACY_ASSETS_STORAGE_ALIAS", "legacy_assets"),
            ),
            (getattr(settings, "MEDIA_ROOT", None), "media"),
        ):
            if not root:
                continue
            root = os.path.realpath(root)
            path = os.path.realpath(value)
            try:
                if os.path.commonpath((root, path)) == root:
                    relative = os.path.relpath(path, root).replace(os.sep, "/")
                    return StorageRef(alias, relative)
            except ValueError:
                continue
        raise InvalidStorageRef("Legacy absolute asset location is outside configured storage roots")
    return StorageRef(default_storage, value.replace(os.sep, "/"))


def to_location(ref: StorageRef) -> str:
    return ref.as_uri()


def location_basename(value) -> str:
    return PurePosixPath(from_location(value).name).name


def location_extension(value) -> str:
    return Path(location_basename(value)).suffix


def location_parent(value) -> str:
    return PurePosixPath(from_location(value).name).parent.as_posix()
