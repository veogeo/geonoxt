"""Regression tests for permission-checked document previews."""

from types import SimpleNamespace
from unittest.mock import patch

from django.http import HttpResponse
from django.template import Context
from django.template.loader import get_template
from django.test import RequestFactory, SimpleTestCase

from geonode.documents.utils import get_download_response


class DocumentPreviewTests(SimpleTestCase):
    def setUp(self):
        self.request = RequestFactory().get("/documents/1/link")
        self.request.user = SimpleNamespace(has_perm=lambda *args, **kwargs: True)
        self.document = SimpleNamespace(
            title="Example", extension="pdf", get_self_resource=lambda: object()
        )

    @patch("geonode.documents.utils.get_default_asset")
    @patch("geonode.documents.utils.asset_handler_registry.get_handler")
    @patch("geonode.documents.utils.get_object_or_404")
    def test_pdf_is_inline_only_after_permission(self, get_document, get_handler, get_asset):
        get_document.return_value = self.document
        handler = get_handler.return_value.get_download_handler.return_value
        handler.create_response.return_value = HttpResponse(b"%PDF-1.4", content_type="application/octet-stream")
        response = get_download_response(self.request, 1)
        self.assertEqual(response["Content-Type"], "application/pdf")
        self.assertTrue(response["Content-Disposition"].startswith("inline;"))
        self.assertEqual(response["X-Content-Type-Options"], "nosniff")
        self.assertEqual(response.content, b"%PDF-1.4")

    @patch("geonode.documents.utils.loader.render_to_string", return_value="Access denied")
    @patch("geonode.documents.utils.get_default_asset")
    @patch("geonode.documents.utils.get_object_or_404")
    def test_denied_preview_never_reads_asset(self, get_document, get_asset, render_error):
        get_document.return_value = self.document
        self.request.user.has_perm = lambda *args, **kwargs: False
        self.assertEqual(get_download_response(self.request, 1).status_code, 401)
        get_asset.assert_not_called()

    def test_template_embeds_pdf_and_links_other_formats(self):
        template = get_template("documents/document_embed.html").template
        html = template.render(Context({"is_pdf": True, "document_link": "/documents/1/link"}))
        self.assertIn('<iframe src="/documents/1/link"', html)
        html = template.render(Context({"document_link": "/documents/1/link"}))
        self.assertNotIn("<iframe", html)
        self.assertIn('href="/documents/1/link"', html)
