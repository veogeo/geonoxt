"""Regression tests for permission-aware /uploaded media delivery."""

from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from django.http import Http404
from django.test import RequestFactory, SimpleTestCase, override_settings
from django.urls import resolve
from django.contrib.auth.models import AnonymousUser

from geonoxt.media import uploaded_media
from geonoxt.urls_gsxt_overlay import _uploaded_media_patterns


class UploadedMediaServingTests(SimpleTestCase):
    def test_both_modes_register_the_same_protected_uploaded_route(self):
        for mode in ("nginx", "django"):
            patterns = _uploaded_media_patterns(mode)
            match = resolve("/uploaded/thumbs/probe.jpg", urlconf=tuple(patterns))
            self.assertEqual(match.url_name, "geonoxt_media_file")
            self.assertIs(match.func, uploaded_media)

    @patch("geonoxt.media.serve")
    @patch("geonoxt.media.permissions_registry.user_has_perm", return_value=False)
    @patch("geonoxt.media.get_object_or_404")
    def test_private_thumbnail_is_not_served_without_view_permission(
        self, mock_get_resource, mock_has_perm, mock_serve
    ):
        resource = object()
        mock_get_resource.return_value = resource
        request = RequestFactory().get("/uploaded/thumbs/probe.jpg")
        request.user = AnonymousUser()

        with self.assertRaises(Http404):
            uploaded_media(request, "thumbs/probe.jpg")

        mock_has_perm.assert_called_once_with(request.user, resource, "view_resourcebase")
        mock_serve.assert_not_called()

    @patch("geonoxt.media.permissions_registry.user_has_perm", return_value=True)
    @patch("geonoxt.media.get_object_or_404")
    def test_authorized_request_reads_file_from_media_root_even_when_debug_is_false(
        self, mock_get_resource, mock_has_perm
    ):
        with TemporaryDirectory() as media_root:
            fixture = Path(media_root, "thumbs", "probe.jpg")
            fixture.parent.mkdir()
            fixture.write_bytes(b"media fixture")
            resource = type("Resource", (), {"get_self_resource": lambda self: self})()
            mock_get_resource.return_value = resource

            with override_settings(MEDIA_ROOT=media_root, DEBUG=False):
                path = "/uploaded/thumbs/probe.jpg"
                request = RequestFactory().get(path)
                request.user = AnonymousUser()
                match = resolve(path, urlconf=tuple(_uploaded_media_patterns("django")))
                response = match.func(request, **match.kwargs)

            self.assertEqual(match.url_name, "geonoxt_media_file")
            self.assertEqual(response.status_code, 200)
            self.assertEqual(b"".join(response.streaming_content), b"media fixture")
            self.assertEqual(response["Cache-Control"], "private, no-store")
            mock_has_perm.assert_called_once_with(request.user, resource, "view_resourcebase")

    @patch("geonoxt.media.get_object_or_404", side_effect=Http404)
    def test_unregistered_uploaded_file_is_not_served(self, _mock_get_resource):
        request = RequestFactory().get("/uploaded/private/file.zip")
        request.user = AnonymousUser()

        with self.assertRaises(Http404):
            uploaded_media(request, "private/file.zip")
