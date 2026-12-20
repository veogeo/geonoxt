from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

from django.contrib.auth.models import AnonymousUser
from django.http import HttpResponse
from django.test import RequestFactory, TestCase, override_settings
from django.urls import resolve
from oauth2_provider.models import get_application_model
from oauth2_provider.views import AuthorizationView

from geonoxt.oidc_authorize import CloudAuthorizationView


@override_settings(NOXT_GEOSERVER_CLOUD_ENABLED=True, ALLOWED_HOSTS=["testserver"])
class SilentAuthorizationTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.application = get_application_model().objects.create(
            name="OIDC regression test",
            client_type="public",
            authorization_grant_type="authorization-code",
            redirect_uris="https://client.example/callback",
        )

    def parameters(self, **changes):
        values = {
            "client_id": self.application.client_id,
            "redirect_uri": "https://client.example/callback",
            "response_type": "code",
            "scope": "openid",
            "prompt": "none",
            "state": "abc & xyz",
            "code_challenge": "a" * 43,
            "code_challenge_method": "S256",
        }
        values.update(changes)
        return values

    def request(self, parameters):
        request = RequestFactory().get("/o/authorize/", parameters, secure=True)
        request.user = AnonymousUser()
        return request

    def authorize(self, parameters):
        return CloudAuthorizationView.as_view()(self.request(parameters))

    def test_route_and_silent_login(self):
        self.assertIs(resolve("/o/authorize/").func.view_class, CloudAuthorizationView)
        response = self.authorize(self.parameters())
        location = urlsplit(response["Location"])
        self.assertEqual(response.status_code, 302)
        self.assertEqual(location.netloc, "client.example")
        self.assertEqual(location.path, "/callback")
        self.assertEqual(parse_qs(location.query)["error"], ["login_required"])
        self.assertEqual(parse_qs(location.query)["state"], ["abc & xyz"])
        self.assertIn("no-store", response["Cache-Control"])

    def test_invalid_client_or_redirect_never_redirects(self):
        for changes in (
            {"client_id": "unknown-client"},
            {"redirect_uri": "https://invalid.example/callback"},
        ):
            with self.subTest(changes=changes):
                response = self.authorize(self.parameters(**changes))
                self.assertEqual(response.status_code, 400)
                self.assertFalse(response.has_header("Location"))

    def test_interactive_request_uses_toolkit(self):
        values = self.parameters()
        values.pop("prompt")
        sentinel = HttpResponse(status=204)
        with patch.object(AuthorizationView, "dispatch", return_value=sentinel) as parent:
            self.assertIs(self.authorize(values), sentinel)
            parent.assert_called_once()

    def test_authenticated_and_non_cloud_requests_use_toolkit(self):
        request = self.request(self.parameters())
        request.user = type("Authenticated", (), {"is_authenticated": True})()
        sentinel = HttpResponse(status=204)
        with patch.object(AuthorizationView, "dispatch", return_value=sentinel) as parent:
            self.assertIs(CloudAuthorizationView.as_view()(request), sentinel)
            parent.assert_called_once()
        with override_settings(NOXT_GEOSERVER_CLOUD_ENABLED=False):
            with patch.object(AuthorizationView, "dispatch", return_value=sentinel) as parent:
                self.assertIs(self.authorize(self.parameters()), sentinel)
                parent.assert_called_once()
