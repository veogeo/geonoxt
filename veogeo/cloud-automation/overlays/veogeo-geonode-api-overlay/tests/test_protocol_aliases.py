"""Check protocol aliases and the GeoNoXT-owned request-rules endpoint."""

from importlib.util import find_spec
from types import SimpleNamespace

from django.test import RequestFactory, SimpleTestCase
from django.urls import resolve

from veogeo_geonode_api.request_rules import RequestRulesView


class ProtocolAliasTests(SimpleTestCase):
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
