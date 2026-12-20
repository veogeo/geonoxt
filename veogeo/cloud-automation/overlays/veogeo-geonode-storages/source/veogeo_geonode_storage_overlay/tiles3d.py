"""Persist referenced 3D Tiles files through Django storage during upload."""
import json
from pathlib import Path, PurePosixPath
from urllib.parse import unquote, urlsplit

from veogeo_geonode_storages import StorageRef, storage_access
from .location import from_location, to_location


def collect_tileset_content(tileset_file):
    """Find local tileset dependencies within the entry directory."""
    entry = Path(tileset_file).resolve()
    root = entry.parent
    pending = [entry]
    visited = set()
    while pending:
        source = pending.pop()
        if source in visited:
            continue
        if not source.is_relative_to(root):
            raise ValueError("3D Tiles content outside upload directory")
        if not source.is_file():
            raise FileNotFoundError(source)
        visited.add(source)
        if source.suffix.lower() != ".json":
            continue
        data = json.loads(source.read_text(encoding="utf-8"))
        if "root" not in data:
            continue
        nodes = [data["root"]]
        while nodes:
            node = nodes.pop()
            nodes.extend(node.get("children", []))
            for content in [node.get("content", {}), *node.get("contents", [])]:
                uri = content.get("uri") or content.get("url")
                if not uri:
                    continue
                parsed = urlsplit(uri)
                if parsed.scheme or parsed.netloc:
                    continue
                target = (source.parent / unquote(parsed.path)).resolve()
                if not target.is_relative_to(root):
                    raise ValueError("3D Tiles content outside upload directory")
                pending.append(target)
    return sorted(visited)


def persist_tileset_content(asset, tileset_file):
    """Copy referenced content from upload staging, retaining relative names."""
    entry = Path(tileset_file).resolve()
    root = entry.parent
    first = from_location(asset.location[0])
    prefix = PurePosixPath(first.name).parent
    locations = list(asset.location)
    created = []
    try:
        for source in collect_tileset_content(entry):
            if source == entry:
                continue
            relative = source.relative_to(root).as_posix()
            ref = StorageRef(first.storage, (prefix / relative).as_posix())
            with source.open("rb") as stream:
                stored = storage_access.save(ref, stream)
            if stored.name != ref.name:
                storage_access.delete(stored)
                raise ValueError("Storage changed a referenced 3D Tiles filename")
            created.append(stored)
            locations.append(to_location(stored))
        asset.location = locations
        asset.save(update_fields=["location"])
    except Exception:
        for ref in created:
            storage_access.delete(ref)
        raise
