from unittest.mock import patch

from django.test import SimpleTestCase, override_settings
from PIL import Image
from io import BytesIO
from types import SimpleNamespace

from geonoxt.thumbnail_refresh import extent_preview, schedule_thumbnail


class ThumbnailRefreshTests(SimpleTestCase):
    @override_settings(THUMBNAIL_SIZE={"width": 240, "height": 200})
    def test_extent_preview_uses_geographic_bounds(self):
        resource = SimpleNamespace(subtype="3dtiles", ll_bbox_polygon=True, ll_bbox=[-99, -98, 19, 20, "EPSG:4326"])
        with Image.open(BytesIO(extent_preview(resource))) as image:
            self.assertEqual(image.size, (240, 200))
            self.assertIn((23, 107, 105), image.getdata())

    @override_settings(THUMBNAIL_SIZE={"width": 240, "height": 200})
    def test_extent_preview_without_bounds(self):
        resource = SimpleNamespace(subtype="cog", ll_bbox_polygon=None)
        with Image.open(BytesIO(extent_preview(resource))) as image:
            self.assertEqual(image.size, (240, 200))

    @patch("django.db.transaction.on_commit")
    def test_dispatch_waits_for_commit(self, on_commit):
        schedule_thumbnail(42)
        on_commit.assert_called_once()
        self.assertTrue(on_commit.call_args.kwargs["robust"])
