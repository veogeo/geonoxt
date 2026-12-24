from datetime import datetime, timedelta
from types import SimpleNamespace
from unittest.mock import patch

from django.core.exceptions import ImproperlyConfigured
from django.test import SimpleTestCase, override_settings
from django.utils import timezone

from geonoxt.mapstore_auth import GeoServerBearerRuleHandler


class GeoServerBearerRuleHandlerTests(SimpleTestCase):
    @override_settings(
        NOXT_MAPSTORE_GEOSERVER_BEARER_ENABLED=True,
        GEOSERVER_PUBLIC_LOCATION="https://geoserver.example.test/",
        ACCESS_TOKEN_EXPIRE_SECONDS=600,
    )
    @patch("geonoxt.oauth.geonode_cloud_access_token_generator")
    def test_rule_scopes_security_token_placeholder_to_exact_geoserver_origin(self, generate):
        request = SimpleNamespace(user=SimpleNamespace(is_authenticated=True))
        before = timezone.now() + timedelta(seconds=590)

        [rule] = GeoServerBearerRuleHandler().get_rules(request)

        self.assertEqual(
            rule["urlPattern"],
            r"^https://geoserver\.example\.test(?:/|$).*",
        )
        self.assertEqual(rule["headers"], {"Authorization": "Bearer ${securityToken}"})
        self.assertGreaterEqual(datetime.fromisoformat(rule["expires"]), before)
        generate.assert_not_called()

    @override_settings(
        NOXT_MAPSTORE_GEOSERVER_BEARER_ENABLED=False,
        GEOSERVER_PUBLIC_LOCATION="https://geoserver.example.test/",
    )
    def test_disabled_rule_issues_no_token(self):
        request = SimpleNamespace(user=SimpleNamespace(is_authenticated=True))

        self.assertEqual(GeoServerBearerRuleHandler().get_rules(request), [])

    @override_settings(
        NOXT_MAPSTORE_GEOSERVER_BEARER_ENABLED=True,
        GEOSERVER_PUBLIC_LOCATION="https://geoserver.example.test/",
    )
    def test_anonymous_request_gets_no_bearer_rule(self):
        request = SimpleNamespace(user=SimpleNamespace(is_authenticated=False))

        self.assertEqual(GeoServerBearerRuleHandler().get_rules(request), [])

    @override_settings(
        NOXT_MAPSTORE_GEOSERVER_BEARER_ENABLED=True,
        GEOSERVER_PUBLIC_LOCATION="https://user:password@geoserver.example.test/",
    )
    def test_embedded_geoserver_credentials_are_rejected(self):
        request = SimpleNamespace(user=SimpleNamespace(is_authenticated=True))

        with self.assertRaisesMessage(ImproperlyConfigured, "must not contain embedded credentials"):
            GeoServerBearerRuleHandler().get_rules(request)
