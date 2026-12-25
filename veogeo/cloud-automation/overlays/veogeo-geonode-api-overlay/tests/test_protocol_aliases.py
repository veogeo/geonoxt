"""Check protocol aliases and the GeoNoXT-owned request-rules endpoint."""

import json
from importlib.util import find_spec
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from django.apps import apps
from django.contrib.auth.models import AnonymousUser
from django.http import HttpResponse, HttpResponseNotFound
from django.middleware.common import CommonMiddleware
from django.test import RequestFactory, SimpleTestCase, override_settings
from django.urls import resolve
from rest_framework.response import Response as DRFResponse
from rest_framework.views import APIView

from veogeo_geonode_api.http import JSONAPIErrorMixin, JSONAPIRenderer
from veogeo_geonode_api.request_rules import RequestRulesView


class _JSONAPIProbeView(JSONAPIErrorMixin, APIView):
    renderer_classes = [JSONAPIRenderer]

    def get(self, request):
        return DRFResponse({"jsonapi": {"version": "1.1"}, "data": []})


class ProtocolAliasTests(SimpleTestCase):
    @override_settings(TEMPLATES=[{
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "APP_DIRS": True,
        "OPTIONS": {"context_processors": []},
    }])
    def test_jsonapi_views_offer_browsable_api_without_changing_jsonapi(self):
        view = _JSONAPIProbeView.as_view()

        html_response = view(RequestFactory().get("/api/v4/example/", HTTP_ACCEPT="text/html"))
        html_response.render()
        self.assertEqual(html_response.status_code, 200)
        self.assertEqual(html_response["Content-Type"].split(";")[0], "text/html")
        self.assertIn(b"Django REST framework", html_response.content)

        json_response = view(RequestFactory().get(
            "/api/v4/example/", HTTP_ACCEPT="application/vnd.api+json"
        ))
        json_response.render()
        self.assertEqual(json_response.status_code, 200)
        self.assertEqual(
            json_response["Content-Type"].split(";")[0], "application/vnd.api+json"
        )
        self.assertEqual(json_response.data, {"jsonapi": {"version": "1.1"}, "data": []})

    @override_settings(TEMPLATES=[{
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "APP_DIRS": True,
        "OPTIONS": {"context_processors": []},
    }])
    def test_request_rules_support_browsable_api(self):
        request = RequestFactory().get("/api/v4/reqrules/", HTTP_ACCEPT="text/html")
        request.user = AnonymousUser()
        response = RequestRulesView.as_view()(request)
        response.render()

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Content-Type"].split(";")[0], "text/html")
        self.assertIn(b"Django REST framework", response.content)

    def test_oauth_provider_aliases_keep_the_same_handler(self):
        for suffix in (
            "token/", "revoke_token/", "introspect/",
            ".well-known/openid-configuration/", ".well-known/jwks.json", "userinfo/",
        ):
            with self.subTest(suffix=suffix):
                original = resolve(f"/o/{suffix}").func
                alias = resolve(f"/api/v4/o/{suffix}").func
                self.assertIs(original.view_class, alias.view_class)
                self.assertEqual(original.view_initkwargs, alias.view_initkwargs)

    def test_authorize_rejects_put_only_on_v4(self):
        original = resolve("/o/authorize/").func.view_class
        alias = resolve("/api/v4/o/authorize/").func
        self.assertTrue(issubclass(alias.view_class, original))
        self.assertIn("put", original.http_method_names)
        self.assertNotIn("put", alias.view_class.http_method_names)
        self.assertIn("get", alias.view_class.http_method_names)
        self.assertIn("post", alias.view_class.http_method_names)

        request = RequestFactory().put("/api/v4/o/authorize/")
        request.user = SimpleNamespace(is_authenticated=True)
        response = alias(request)
        self.assertEqual(response.status_code, 405)
        self.assertIn("GET", response["Allow"])
        self.assertIn("POST", response["Allow"])
        self.assertNotIn("PUT", response["Allow"])

    def test_cloud_run_oidc_handlers_are_aliased_when_installed(self):
        if find_spec("geonoxt") is None or find_spec("geonoxt.oidc_logout") is None:
            self.skipTest("Cloud Run OIDC module is not installed")
        for suffix in (".well-known/openid-configuration/", "logout/"):
            with self.subTest(suffix=suffix):
                old = resolve(f"/o/{suffix}").func
                new = resolve(f"/api/v4/o/{suffix}").func
                self.assertIs(old.view_class, new.view_class)
        discovery = resolve("/api/v4/o/.well-known/openid-configuration/").func
        self.assertTrue(issubclass(discovery.view_class, APIView))

    @override_settings(SITEURL="https://geonoxt.example", APPEND_SLASH=True)
    def test_cloud_run_oidc_discovery_returns_drf_json_and_preserves_protocol_document(self):
        if find_spec("geonoxt") is None or find_spec("geonoxt.oidc_logout") is None:
            self.skipTest("Cloud Run OIDC module is not installed")

        from geonoxt.oidc_logout import GeoNodeOIDCDiscoveryView

        document = {
            "issuer": "https://geonoxt.example/o/",
            "authorization_endpoint": "https://geonoxt.example/o/authorize/",
            "token_endpoint": "https://geonoxt.example/o/token/",
        }
        provider_response = HttpResponse(
            json.dumps(document), status=200, content_type="application/json"
        )
        provider_response["Access-Control-Allow-Origin"] = "https://client.example"
        request = RequestFactory().get("/api/v4/o/.well-known/openid-configuration/")

        with patch(
            "geonoxt.oidc_logout.ConnectDiscoveryInfoView.as_view",
            return_value=lambda _request: provider_response,
        ):
            response = GeoNodeOIDCDiscoveryView.as_view()(request)

        self.assertIsInstance(response, DRFResponse)
        response.render()
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Content-Type"].split(";")[0], "application/json")
        self.assertEqual(response["Access-Control-Allow-Origin"], "https://client.example")
        self.assertEqual(
            json.loads(response.content),
            {**document, "end_session_endpoint": "https://geonoxt.example/o/logout/"},
        )

    def test_v4_special_oidc_routes_without_slash_redirect_to_canonical_routes(self):
        if find_spec("geonoxt") is None or find_spec("geonoxt.oidc_logout") is None:
            self.skipTest("Cloud Run OIDC module is not installed")
        for path in (
            "/api/v4/o/.well-known/openid-configuration",
            "/api/v4/o/logout",
        ):
            with self.subTest(path=path):
                request = RequestFactory().get(path)
                response = CommonMiddleware(
                    lambda _request: HttpResponseNotFound()
                ).process_response(request, HttpResponseNotFound())

                self.assertIn(response.status_code, (301, 308))
                self.assertEqual(response["Location"], f"{path}/")

    def test_installed_v4_packages_do_not_use_django_jsonresponse(self):
        violations = []
        for app_config in apps.get_app_configs():
            if not app_config.name.startswith("veogeo_geonode_api"):
                continue
            v4_source = Path(app_config.path) / "api" / "v4"
            if not v4_source.is_dir():
                continue
            for path in v4_source.rglob("*.py"):
                if "JsonResponse" in path.read_text(encoding="utf-8"):
                    violations.append(str(path))

        self.assertEqual(violations, [])

    def test_session_and_mapstore_aliases_keep_the_same_handler(self):
        for previous, current in (
            ("/api/v2/api-auth/login/", "/api/v4/api-auth/login/"),
            ("/api/v2/api-auth/logout/", "/api/v4/api-auth/logout/"),
            ("/api/v2/oidc/config", "/api/v4/oidc/config"),
        ):
            with self.subTest(previous=previous):
                old = resolve(previous).func
                new = resolve(current).func
                self.assertIs(old.view_class, new.view_class)

    def test_request_rules_v4_is_owned_by_geonoxt(self):
        legacy = resolve("/api/v2/reqrules").func
        current = resolve("/api/v4/reqrules/").func

        self.assertIs(current.view_class, RequestRulesView)
        self.assertIsNot(legacy.view_class, current.view_class)
