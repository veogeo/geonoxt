"""The v4 transition URLs dispatch to the existing protocol handlers."""

from importlib.util import find_spec

from django.test import SimpleTestCase
from django.urls import resolve


class ProtocolAliasTests(SimpleTestCase):
    def test_oauth_provider_aliases_keep_the_same_handler(self):
        for suffix in (
            "authorize/", "token/", "revoke_token/", "introspect/",
            ".well-known/openid-configuration/", ".well-known/jwks.json", "userinfo/",
        ):
            with self.subTest(suffix=suffix):
                original = resolve(f"/o/{suffix}").func
                alias = resolve(f"/api/v4/o/{suffix}").func
                self.assertIs(original.view_class, alias.view_class)
                self.assertEqual(original.view_initkwargs, alias.view_initkwargs)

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
            ("/api/v2/reqrules", "/api/v4/reqrules"),
            ("/api/v2/oidc/config", "/api/v4/oidc/config"),
        ):
            with self.subTest(previous=previous):
                old = resolve(previous).func
                new = resolve(current).func
                self.assertIs(old.view_class, new.view_class)
