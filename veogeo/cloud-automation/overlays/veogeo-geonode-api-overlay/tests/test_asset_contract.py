"""Public asset representations must expose API links, not storage internals."""

from types import SimpleNamespace
from unittest.mock import patch

from django.test import RequestFactory, SimpleTestCase, override_settings
from django.urls import NoReverseMatch

from veogeo_geonode_api_assets.api.v4 import views as asset_views


@override_settings(ALLOWED_HOSTS=["testserver"])
class AssetRepresentationTests(SimpleTestCase):
    def setUp(self):
        self.request = RequestFactory().get("/api/v4/assets/39/")

        class LocalAsset:
            location = ["storage://datasets/assets/private/file.pdf"]

        self.local_asset = LocalAsset()
        self.asset = SimpleNamespace(
            pk=39,
            title="Example PDF",
            description="A document asset",
            type="pdf",
            created="2026-12-19T18:30:24.953901Z",
            owner_id=1000,
            get_real_instance=lambda: self.local_asset,
        )

    def test_local_asset_uses_jsonapi_owner_link_without_storage_location(self):
        paths = {
            "veogeo_users_v4:user-detail": "/api/v4/users/1000/",
            "veogeo_assets_v4:asset-detail": "/api/v4/assets/39/",
            "veogeo_assets_v4:asset-download": "/api/v4/assets/39/download",
            "veogeo_assets_v4:asset-link": "/api/v4/assets/39/link",
        }

        with (
            patch.object(asset_views, "reverse", side_effect=lambda name, **_: paths[name]),
            patch.object(asset_views, "is_asset_deletable", return_value=True),
        ):
            data = asset_views._serialize(self.request, self.asset)

        self.assertEqual(data["attributes"]["asset-type"], "LocalAsset")
        self.assertNotIn("location", data["attributes"])
        self.assertNotIn("storage://datasets/assets/private/file.pdf", repr(data))
        self.assertEqual(
            data["relationships"]["owner"]["data"],
            {"type": "users", "id": "1000"},
        )
        self.assertEqual(
            data["relationships"]["owner"]["links"]["related"],
            "http://testserver/api/v4/users/1000/",
        )

    def test_owner_link_is_optional_when_users_plugin_is_not_installed(self):
        paths = {
            "veogeo_assets_v4:asset-detail": "/api/v4/assets/39/",
            "veogeo_assets_v4:asset-download": "/api/v4/assets/39/download",
            "veogeo_assets_v4:asset-link": "/api/v4/assets/39/link",
        }

        def reverse(name, **kwargs):
            if name == "veogeo_users_v4:user-detail":
                raise NoReverseMatch(name)
            return paths[name]

        with (
            patch.object(asset_views, "reverse", side_effect=reverse),
            patch.object(asset_views, "is_asset_deletable", return_value=True),
        ):
            data = asset_views._serialize(self.request, self.asset)

        self.assertEqual(data["relationships"]["owner"]["data"]["id"], "1000")
        self.assertNotIn("links", data["relationships"]["owner"])
