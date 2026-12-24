"""Tests for the GeoNoXT-owned request-rules API v4 endpoint."""

import json
import re
from datetime import datetime, timedelta
from inspect import getsourcefile
from pathlib import Path
from types import SimpleNamespace

from django.http import HttpResponseNotFound
from django.middleware.common import CommonMiddleware
from django.test import RequestFactory, SimpleTestCase, override_settings
from django.urls import resolve
from django.utils import timezone
from rest_framework.test import force_authenticate

from veogeo_geonode_api.request_rules import BaseRequestRulesHandler, RequestRulesView


class ExtraRequestRulesHandler(BaseRequestRulesHandler):
    def get_rules(self, request):
        return [{"urlPattern": r"^https://extensions\.example\.test/.*"}]


class RequestRulesTests(SimpleTestCase):
    def request(self, path="/api/v4/reqrules/", user=None):
        request = RequestFactory().get(path)
        force_authenticate(request, user=user or SimpleNamespace(is_authenticated=False))
        response = resolve(path).func(request)
        if hasattr(response, "render"):
            response.render()
        return response

    def test_canonical_v4_route_resolves_to_geo_noxt_view(self):
        callback = resolve("/api/v4/reqrules/").func

        self.assertIs(callback.view_class, RequestRulesView)
        self.assertNotIn("geonode_mapstore_client", callback.view_class.__module__)

    @override_settings(
        APPEND_SLASH=True,
    )
    def test_missing_trailing_slash_redirects_to_canonical_route(self):
        request = RequestFactory().get("/api/v4/reqrules")
        response = CommonMiddleware(lambda _request: HttpResponseNotFound()).process_response(
            request,
            HttpResponseNotFound(),
        )

        self.assertEqual(response.status_code, 301)
        self.assertEqual(response["Location"], "/api/v4/reqrules/")

    def test_anonymous_request_gets_empty_private_document(self):
        response = self.request()

        self.assertEqual(response.status_code, 200)
        self.assertEqual(json.loads(response.content), {"rules": []})
        self.assertIn("application/json", response["Content-Type"])
        self.assertIn("private", response["Cache-Control"])
        self.assertIn("no-store", response["Cache-Control"])

    @override_settings(
        NOXT_GEOSERVER_BEARER_ENABLED=True,
        NOXT_GEOSERVER_CLOUD_ENABLED=True,
        GEOSERVER_PUBLIC_LOCATION="https://geoserver.example.test/",
        OGC_SERVER={"default": {"PUBLIC_LOCATION": "https://geoserver.example.test"}},
        SITEURL="https://geonode.example.test/",
        ACCESS_TOKEN_EXPIRE_SECONDS=600,
        GEONODE_API_V4_REQUEST_RULE_HANDLERS=[],
    )
    def test_authenticated_document_scopes_bearer_and_targets_api_v4(self):
        user = SimpleNamespace(is_authenticated=True, access_token="must-not-be-serialized")
        before = timezone.now() + timedelta(seconds=590)
        response = self.request(user=user)

        self.assertEqual(response.status_code, 200)
        payload = json.loads(response.content)
        rules = payload["rules"]
        self.assertEqual(len(rules), 4)
        geoserver_rule, ogc_rule, api_rule, gsxt_rule = rules

        self.assertEqual(geoserver_rule["urlPattern"], r"^https://geoserver\.example\.test(?:/|$).*")
        self.assertEqual(geoserver_rule["headers"], {"Authorization": "Bearer ${securityToken}"})
        self.assertGreaterEqual(datetime.fromisoformat(geoserver_rule["expires"]), before)
        self.assertEqual(ogc_rule["headers"], {"Authorization": "Bearer ${securityToken}"})
        self.assertIn("(?:ows|wms|wfs|wcs|wps)", ogc_rule["urlPattern"])
        self.assertEqual(api_rule["urlPattern"], r"^(?:https://geonode\.example\.test)?/api/v4(?:/.*)?(?:[?#].*)?$")
        self.assertEqual(gsxt_rule["urlPattern"], r"^(?:https://geonode\.example\.test)?/gsxt(?:/.*)?(?:[?#].*)?$")
        self.assertTrue(re.match(api_rule["urlPattern"], "https://geonode.example.test/api/v4/resources/"))
        self.assertFalse(re.match(api_rule["urlPattern"], "https://geonode.example.test/api/v2/resources/"))
        self.assertFalse(re.match(geoserver_rule["urlPattern"], "https://other.example.test/ows"))
        self.assertNotIn("must-not-be-serialized", json.dumps(payload))

    @override_settings(
        NOXT_GEOSERVER_BEARER_ENABLED=False,
        NOXT_GEOSERVER_CLOUD_ENABLED=False,
        SITEURL="https://geonode.example.test/",
        GEONODE_API_V4_REQUEST_RULE_HANDLERS=[],
    )
    def test_disabled_geoserver_rules_leave_v4_api_and_gsxt_rules(self):
        payload = self.request(user=SimpleNamespace(is_authenticated=True)).data
        patterns = [rule["urlPattern"] for rule in payload["rules"]]

        self.assertEqual(len(patterns), 2)
        self.assertTrue(any("/api/v4" in pattern for pattern in patterns))
        self.assertTrue(any("/gsxt" in pattern for pattern in patterns))
        self.assertFalse(any("geoserver" in pattern for pattern in patterns))

    @override_settings(
        NOXT_GEOSERVER_BEARER_ENABLED=False,
        NOXT_GEOSERVER_CLOUD_ENABLED=False,
        SITEURL="https://geonode.example.test/",
        GEONODE_API_V4_REQUEST_RULE_HANDLERS=[ExtraRequestRulesHandler],
    )
    def test_geo_noxt_extension_rule_handlers_are_supported(self):
        payload = self.request(user=SimpleNamespace(is_authenticated=True)).data

        self.assertIn(
            {"urlPattern": r"^https://extensions\.example\.test/.*"},
            payload["rules"],
        )

    def test_implementation_module_has_no_mapstore_import(self):
        module = Path(getsourcefile(RequestRulesView))
        source = module.read_text(encoding="utf-8")
        self.assertNotIn("geonode_mapstore_client", source)
