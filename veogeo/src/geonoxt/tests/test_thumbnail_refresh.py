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

    @patch("geonode.thumbs.utils.getmap")
    def test_wms_image_is_read_once(self, getmap):
        from geonode.thumbs.utils import get_map

        getmap.return_value = BytesIO(b"image-content")
        with patch("geonode.geoserver.helpers.ogc_server_settings") as settings:
            settings.PUBLIC_LOCATION = "https://local.invalid/"
            settings.LOCATION = "https://local.invalid/"
            settings.TIMEOUT = 10
            result = get_map("https://example.invalid/wms", ["test"], bbox=[0, 1, 0, 1, "EPSG:4326"])
        self.assertEqual(result, b"image-content")
