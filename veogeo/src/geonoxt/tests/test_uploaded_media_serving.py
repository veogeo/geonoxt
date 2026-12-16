"""Regression tests for permission-aware /uploaded media delivery."""

from io import BytesIO
from unittest.mock import patch

from django.http import Http404, HttpResponse
from django.test import RequestFactory, SimpleTestCase
from django.urls import resolve
from django.contrib.auth.models import AnonymousUser

from geonode.base.models import ResourceBase
from geonoxt.media import resource_thumbnail, uploaded_media
from geonoxt.urls_gsxt_overlay import _uploaded_media_patterns, urlpatterns
from veogeo_geonode_storages import StorageObjectNotFound, StorageRef


class UploadedMediaServingTests(SimpleTestCase):
    @patch("geonoxt.media._serve_thumbnail", return_value=HttpResponse(b"thumbnail"))
    @patch("geonoxt.media.get_object_or_404")
    def test_resource_thumbnail_api_route_serves_its_thumbnail(
        self, mock_get_resource, mock_serve_thumbnail
    ):
        resource = type("Resource", (), {"thumbnail_path": "thumbs/probe.jpg"})()
        mock_get_resource.return_value = resource
        request = RequestFactory().get("/api/v2/resources/5/thumbnail?v=cache-key")
        match = resolve(
            "/api/v2/resources/5/thumbnail",
            urlconf=tuple(urlpatterns),
        )

        self.assertEqual(match.url_name, "geonoxt_resource_thumbnail")
        response = match.func(request, **match.kwargs)
        self.assertEqual(response.status_code, 200)
        mock_get_resource.assert_called_once_with(ResourceBase, pk="5")
        mock_serve_thumbnail.assert_called_once_with(request, resource, "thumbs/probe.jpg")

    def test_both_modes_register_the_same_protected_uploaded_route(self):
        for mode in ("nginx", "django"):
            patterns = _uploaded_media_patterns(mode)
            match = resolve("/uploaded/thumbs/probe.jpg", urlconf=tuple(patterns))
            self.assertEqual(match.url_name, "geonoxt_media_file")
            self.assertIs(match.func, uploaded_media)

    @patch("geonoxt.media.storage_access.open", return_value=BytesIO(b"legacy thumbnail"))
    @patch("geonoxt.media.permissions_registry.user_has_perm", return_value=True)
    @patch("geonoxt.media.get_object_or_404")
    def test_resource_thumbnail_resolves_legacy_storage_url(
        self, mock_get_resource, _mock_has_perm, mock_open
    ):
        resource = type("Resource", (), {
            "thumbnail_path": "https://storage.googleapis.com/bucket/uploaded/thumbs//dataset/a.jpg"
        })()
        mock_get_resource.return_value = resource
        request = RequestFactory().get("/api/v2/resources/5/thumbnail")
        request.user = AnonymousUser()

        response = resource_thumbnail(request, "5")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Content-Type"], "image/jpeg")
        self.assertEqual(b"".join(response.streaming_content), b"legacy thumbnail")
        mock_open.assert_called_once_with(StorageRef("media", "thumbs/dataset/a.jpg"), "rb")

    @patch("geonoxt.media.storage_access.open")
    @patch("geonoxt.media.permissions_registry.user_has_perm", return_value=True)
    @patch("geonoxt.media.get_object_or_404")
    def test_resource_thumbnail_rejects_legacy_path_traversal(
        self, mock_get_resource, _mock_has_perm, mock_open
    ):
        resource = type("Resource", (), {"thumbnail_path": "legacy/../thumbs/private.jpg"})()
        mock_get_resource.return_value = resource
        request = RequestFactory().get("/api/v2/resources/5/thumbnail")
        request.user = AnonymousUser()

        with self.assertRaises(Http404):
            resource_thumbnail(request, "5")
        mock_open.assert_not_called()

    @patch("geonoxt.media.storage_access.open")
    @patch("geonoxt.media.permissions_registry.user_has_perm", return_value=False)
    @patch("geonoxt.media.get_object_or_404")
    def test_private_thumbnail_is_not_served_without_view_permission(
        self, mock_get_resource, mock_has_perm, mock_open
    ):
        resource = object()
        mock_get_resource.return_value = resource
        request = RequestFactory().get("/uploaded/thumbs/probe.jpg")
        request.user = AnonymousUser()

        with self.assertRaises(Http404):
            uploaded_media(request, "thumbs/probe.jpg")

        mock_has_perm.assert_called_once_with(request.user, resource, "view_resourcebase")
        mock_open.assert_not_called()

    @patch("geonoxt.media.permissions_registry.user_has_perm", return_value=True)
    @patch("geonoxt.media.storage_access.open", return_value=BytesIO(b"media fixture"))
    @patch("geonoxt.media.get_object_or_404")
    def test_authorized_request_reads_file_from_media_storage(
        self, mock_get_resource, mock_open, mock_has_perm
    ):
        resource = type("Resource", (), {"get_self_resource": lambda self: self})()
        mock_get_resource.return_value = resource
        path = "/uploaded/thumbs/probe.jpg"
        request = RequestFactory().get(path)
        request.user = AnonymousUser()
        match = resolve(path, urlconf=tuple(_uploaded_media_patterns("django")))
        response = match.func(request, **match.kwargs)

        self.assertEqual(match.url_name, "geonoxt_media_file")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(b"".join(response.streaming_content), b"media fixture")
        self.assertEqual(response["Content-Type"], "image/jpeg")
        self.assertEqual(response["Cache-Control"], "private, no-store")
        mock_has_perm.assert_called_once_with(request.user, resource, "view_resourcebase")
        mock_open.assert_called_once_with(StorageRef("media", "thumbs/probe.jpg"), "rb")

    @patch("geonoxt.media.permissions_registry.user_has_perm", return_value=True)
    @patch("geonoxt.media.storage_access.open", side_effect=StorageObjectNotFound("missing"))
    @patch("geonoxt.media.get_object_or_404")
    def test_missing_storage_object_returns_404(
        self, mock_get_resource, _mock_open, _mock_has_perm
    ):
        resource = type("Resource", (), {"get_self_resource": lambda self: self})()
        mock_get_resource.return_value = resource
        request = RequestFactory().get("/uploaded/thumbs/missing.jpg")
        request.user = AnonymousUser()

        with self.assertRaises(Http404):
            uploaded_media(request, "thumbs/missing.jpg")

    @patch("geonoxt.media.get_object_or_404", side_effect=Http404)
    def test_unregistered_uploaded_file_is_not_served(self, _mock_get_resource):
        request = RequestFactory().get("/uploaded/private/file.zip")
        request.user = AnonymousUser()

        with self.assertRaises(Http404):
            uploaded_media(request, "private/file.zip")
