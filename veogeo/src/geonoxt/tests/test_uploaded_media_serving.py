"""Regression tests for thumbnails served through the Django Storage adapter."""

from io import BytesIO
from unittest.mock import patch

from django.contrib.auth.models import AnonymousUser
from django.http import Http404, HttpResponse
from django.test import RequestFactory, SimpleTestCase
from django.urls import resolve

from geonode.base.models import ResourceBase
from geonoxt.media import resource_thumbnail, uploaded_media
from geonoxt.urls_gsxt_overlay import _uploaded_media_patterns, urlpatterns
from veogeo_geonode_storages import StorageObjectNotFound, StorageRef


class UploadedMediaServingTests(SimpleTestCase):
    @patch("geonoxt.media._serve_thumbnail", return_value=HttpResponse(b"thumbnail"))
    @patch("geonoxt.media.get_object_or_404")
    def test_resource_thumbnail_route_uses_media_storage_key(self, get_resource, serve):
        resource = type("Resource", (), {"thumbnail_path": "thumbs/probe.jpg"})()
        get_resource.return_value = resource
        request = RequestFactory().get("/api/v2/resources/5/thumbnail")
        match = resolve(request.path, urlconf=tuple(urlpatterns))

        self.assertEqual(match.url_name, "geonoxt_resource_thumbnail")
        self.assertEqual(match.func(request, **match.kwargs).status_code, 200)
        get_resource.assert_called_once_with(ResourceBase, pk="5")
        serve.assert_called_once_with(request, resource, StorageRef("media", "thumbs/probe.jpg"))

    def test_both_serving_modes_register_the_protected_uploaded_route(self):
        for mode in ("nginx", "django"):
            match = resolve("/uploaded/thumbs/probe.jpg", urlconf=tuple(_uploaded_media_patterns(mode)))
            self.assertEqual(match.url_name, "geonoxt_media_file")
            self.assertIs(match.func, uploaded_media)

    @patch("geonoxt.media.storage_access.open")
    @patch("geonoxt.media.get_object_or_404")
    def test_resource_rejects_filesystem_paths_and_urls(self, get_resource, open_storage):
        request = RequestFactory().get("/api/v2/resources/5/thumbnail")
        for value in ("/mnt/media/thumbs/a.jpg", "https://example.com/thumbs/a.jpg", "thumbs/../a.jpg"):
            get_resource.return_value = type("Resource", (), {"thumbnail_path": value})()
            with self.assertRaises(Http404):
                resource_thumbnail(request, "5")
        open_storage.assert_not_called()

    @patch("geonoxt.media.storage_access.open", return_value=BytesIO(b"thumbnail"))
    @patch("geonoxt.media.permissions_registry.user_has_perm", return_value=True)
    @patch("geonoxt.media.get_object_or_404")
    def test_authorized_thumbnail_is_read_from_storage(self, get_resource, has_perm, open_storage):
        resource = type("Resource", (), {"thumbnail_path": "thumbs/probe.jpg"})()
        get_resource.return_value = resource
        request = RequestFactory().get("/api/v2/resources/5/thumbnail")
        request.user = AnonymousUser()

        response = resource_thumbnail(request, "5")

        self.assertEqual(b"".join(response.streaming_content), b"thumbnail")
        self.assertEqual(response["Content-Type"], "image/jpeg")
        self.assertEqual(response["Cache-Control"], "private, no-cache")
        self.assertIn("ETag", response)
        self.assertIn("Cookie", response["Vary"])
        response.close()
        has_perm.assert_called_once_with(request.user, resource, "view_resourcebase")
        open_storage.assert_called_once_with(StorageRef("media", "thumbs/probe.jpg"), "rb")

    @patch("geonoxt.media.storage_access.open")
    @patch("geonoxt.media.permissions_registry.user_has_perm", return_value=True)
    @patch("geonoxt.media.get_object_or_404")
    def test_conditional_thumbnail_checks_permissions_and_content(self, get_resource, has_perm, open_storage):
        resource = type("Resource", (), {"thumbnail_path": "thumbs/probe.jpg"})()
        get_resource.return_value = resource
        factory = RequestFactory()

        def request(etag=None):
            headers = {"HTTP_IF_NONE_MATCH": etag} if etag else {}
            result = factory.get("/api/v2/resources/5/thumbnail", **headers)
            result.user = AnonymousUser()
            return result

        open_storage.side_effect = lambda *args: BytesIO(b"original")
        first = resource_thumbnail(request(), "5")
        etag = first["ETag"]
        first.close()
        unchanged = resource_thumbnail(request(etag), "5")
        self.assertEqual(unchanged.status_code, 304)
        self.assertEqual(unchanged["ETag"], etag)
        self.assertEqual(unchanged["Cache-Control"], "private, no-cache")

        open_storage.side_effect = lambda *args: BytesIO(b"replacement")
        changed = resource_thumbnail(request(etag), "5")
        self.assertEqual(changed.status_code, 200)
        self.assertNotEqual(changed["ETag"], etag)
        changed.close()

        has_perm.return_value = False
        open_storage.reset_mock()
        with self.assertRaises(Http404):
            resource_thumbnail(request(etag), "5")
        open_storage.assert_not_called()

    @patch("geonoxt.media.storage_access.open")
    @patch("geonoxt.media.permissions_registry.user_has_perm", return_value=False)
    @patch("geonoxt.media.get_object_or_404")
    def test_private_thumbnail_is_not_read(self, get_resource, has_perm, open_storage):
        resource = type("Resource", (), {"thumbnail_path": "thumbs/probe.jpg"})()
        get_resource.return_value = resource
        request = RequestFactory().get("/api/v2/resources/5/thumbnail")
        request.user = AnonymousUser()

        with self.assertRaises(Http404):
            resource_thumbnail(request, "5")
        has_perm.assert_called_once_with(request.user, resource, "view_resourcebase")
        open_storage.assert_not_called()

    @patch("geonoxt.media.storage_access.open", side_effect=StorageObjectNotFound("missing"))
    @patch("geonoxt.media.permissions_registry.user_has_perm", return_value=True)
    @patch("geonoxt.media.get_object_or_404")
    def test_missing_storage_object_returns_404(self, get_resource, _has_perm, _open_storage):
        get_resource.return_value = type("Resource", (), {"thumbnail_path": "thumbs/missing.jpg"})()
        request = RequestFactory().get("/api/v2/resources/5/thumbnail")
        request.user = AnonymousUser()
        with self.assertRaises(Http404):
            resource_thumbnail(request, "5")
