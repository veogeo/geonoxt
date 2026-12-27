import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from veogeo_geonode_storages import StorageRef
from .tiles3d import persist_tileset_content


class TilesetContentTests(unittest.TestCase):
    def test_nested_content_is_stored_with_relative_names(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "nested").mkdir()
            (root / "tileset.json").write_text(json.dumps({
                "root": {"content": {"uri": "nested/sub.json"}}
            }))
            (root / "nested/sub.json").write_text(json.dumps({
                "root": {"content": {"uri": "tile.glb"}}
            }))
            (root / "nested/tile.glb").write_bytes(b"glTF")
            asset = SimpleNamespace(location=["storage://datasets/assets/test/tileset.json"], save=lambda **kw: None)
            with patch("veogeo_geonode_storage_overlay.tiles3d.storage_access.save",
                       side_effect=lambda ref, stream: ref) as save:
                persist_tileset_content(asset, root / "tileset.json")
            self.assertEqual(save.call_count, 2)
            self.assertIn("storage://datasets/assets/test/nested/tile.glb", asset.location)

    def test_rejects_content_outside_upload(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "tileset.json").write_text(json.dumps({
                "root": {"content": {"uri": "../private.glb"}}
            }))
            asset = SimpleNamespace(location=["storage://datasets/assets/test/tileset.json"])
            with self.assertRaises(ValueError):
                persist_tileset_content(asset, root / "tileset.json")
