"""Check the pinned Django compatibility overrides and active integrations."""
from importlib import import_module, metadata
import json
import re
from types import SimpleNamespace

from django.contrib.auth import get_user_model
from django.contrib.auth.models import AnonymousUser
from django.test import SimpleTestCase, override_settings
from django.urls import resolve
from packaging.requirements import Requirement
from packaging.version import Version
from dynamic_rest.serializers import DynamicModelSerializer
from drf_spectacular.generators import EndpointEnumerator
from rest_framework.test import APIRequestFactory, force_authenticate


class DependencyContractTests(SimpleTestCase):
    def test_declared_django_range(self):
        django = Version(metadata.version("Django"))
        for name in ("django-geonode-mapstore-client", "geonode-dynamic-rest", "geonode-pinax-notifications"):
            requirements = [Requirement(r) for r in metadata.requires(name) or []]
            django_requirements = [r for r in requirements if r.name.lower() == "django"]
            self.assertTrue(django_requirements, name)
            self.assertTrue(all(django in r.specifier for r in django_requirements), name)
            self.assertFalse(any(Version("6.2") in r.specifier for r in django_requirements), name)

    def test_dynamic_rest_serializes_a_user(self):
        class UserSerializer(DynamicModelSerializer):
            class Meta:
                model = get_user_model()
                fields = ("username",)

        self.assertEqual(UserSerializer(get_user_model()(username="audit")).data["username"], "audit")

    def test_notification_models_import(self):
        self.assertIsNotNone(import_module("pinax.notifications.models"))

    @override_settings(API_LOCKDOWN=True, VEOGEO_API_V4_IDENTITY_SERVICE_KEY="synthetic-test-only")
    def test_installed_v4_plugin_reference_covers_all_routes_under_lockdown(self):
        """Candidate-image gate before deployment: public contract, private data."""
        from veogeo_geonode_api.api_urls import urlpatterns

        # Exercise the real installed URLConf (including the pinned MapStore
        # wheel), not a hand-written list of public endpoints.
        factory = APIRequestFactory()

        def hit(path, user=None, method="get", **headers):
            request = getattr(factory, method)(path, secure=True, **headers)
            force_authenticate(request, user=user or AnonymousUser())
            match = resolve(path)
            if path.startswith("/api/v4/swagger") or path.startswith("/api/v4/redoc"):
                request.user = user or AnonymousUser()
            response = match.func(request, **match.kwargs)
            if hasattr(response, "render"):
                response.render()
            return response

        public = hit("/api/v4/openapi-public.json")
        self.assertEqual(public.status_code, 200)
        anonymous_schema = json.loads(public.content)
        authenticated = hit("/api/v4/openapi.json", SimpleNamespace(is_authenticated=True))
        self.assertEqual(authenticated.status_code, 200)
        full = json.loads(authenticated.content)

        def operations(schema):
            return {(path, method) for path, item in schema["paths"].items()
                    for method in item if method in {"get", "post", "put", "patch", "delete"}}

        def normalise(pairs):
            return {(re.sub(r"\{[^}]+\}", "{}", path), method.lower()) for path, method in pairs}

        expected = normalise((path, method) for path, _, method, _ in
                             EndpointEnumerator(patterns=urlpatterns).get_api_endpoints())
        actual = operations(anonymous_schema)
        self.assertEqual(normalise(actual), expected)
        self.assertEqual(actual, operations(full))
        self.assertGreaterEqual(len(anonymous_schema["paths"]), 105)
        self.assertGreaterEqual(len(actual), 173)
        request_rules_endpoints = [
            (path, method)
            for path, _, method, _ in EndpointEnumerator(patterns=urlpatterns).get_api_endpoints()
            if path.endswith("reqrules/")
        ]
        self.assertEqual(request_rules_endpoints, [("/reqrules/", "GET")])
        for path, method in (("/resources/", "post"), ("/identity/token-info/", "post"),
                             ("/management/jobs/", "get"), ("/reqrules/", "get"), ("/oidc/config/", "get")):
            self.assertIn((path, method), actual)
        self.assertIn("filter[ids]", str(anonymous_schema["paths"]["/resources/"]["get"]))
        self.assertEqual(anonymous_schema["servers"], [{"url": "/api/v4"}])
        self.assertIn("BearerAuth", anonymous_schema["components"]["securitySchemes"])
        self.assertTrue(anonymous_schema["paths"]["/userinfo/"]["get"]["security"])
        self.assertNotIn({}, anonymous_schema["paths"]["/userinfo/"]["get"]["security"])
        self.assertNotIn("synthetic-test-only", str(anonymous_schema))
        canonical = hit("/api/v4/openapi.json")
        self.assertEqual(canonical.status_code, 200)
        self.assertEqual(json.loads(canonical.content), anonymous_schema)
        self.assertIn(hit("/api/v4/userinfo/").status_code, (401, 403))
        self.assertIn(hit("/api/v4/identity/token-info/", method="post").status_code, (401, 403))
        self.assertIn(hit("/api/v4/resources/", method="post").status_code, (401, 403))

        for name in ("swagger", "redoc"):
            response = hit(f"/api/v4/{name}/")
            self.assertContains(response, "../openapi.json")
            self.assertIn("no-store", response["Cache-Control"])
            self.assertNotIn(b"data-csrf-token", response.content)

        signed_in = hit("/api/v4/swagger/", SimpleNamespace(is_authenticated=True))
        self.assertContains(signed_in, "../openapi.json")
        self.assertRegex(signed_in.content.decode(), r'data-csrf-token="[A-Za-z0-9]{64}"')
        print(f"GeoNoXT v4 public/full parity: {len(anonymous_schema['paths'])} paths / {len(actual)} operations; API access checks unchanged.", flush=True)

    @override_settings(
        NOXT_MAPSTORE_GEOSERVER_BEARER_ENABLED=True,
        NOXT_GEOSERVER_BEARER_ENABLED=True,
        NOXT_GEOSERVER_CLOUD_ENABLED=True,
        GEOSERVER_PUBLIC_LOCATION="https://geoserver.example.test/",
        ACCESS_TOKEN_EXPIRE_SECONDS=600,
        SITEURL="https://geonode.example.test/",
        REQUEST_CONFIGURATION_RULES_HANDLERS=[
            "geonoxt.mapstore_auth.GeoServerBearerRuleHandler",
        ],
    )
    def test_v2_legacy_and_v4_native_reqrules_use_their_own_api_scope(self):
        """The legacy client keeps v2 while the GeoNoXT v4 document targets v4."""
        factory = APIRequestFactory()
        user = SimpleNamespace(is_authenticated=True, access_token="must-not-be-serialized")
        rules_by_path = {}
        for path in ("/api/v2/reqrules", "/api/v4/reqrules/"):
            request = factory.get(path)
            force_authenticate(request, user=user)
            response = resolve(path).func(request)
            if hasattr(response, "render"):
                response.render()
            self.assertEqual(response.status_code, 200)
            rules = json.loads(response.content)["rules"]
            geoserver_rules = [
                candidate for candidate in rules
                if candidate["urlPattern"] == r"^https://geoserver\.example\.test(?:/|$).*"
            ]
            self.assertEqual(len(geoserver_rules), 1)
            self.assertEqual(geoserver_rules[0]["headers"], {"Authorization": "Bearer ${securityToken}"})
            self.assertIn("expires", geoserver_rules[0])
            rules_by_path[path] = rules
            self.assertNotIn("must-not-be-serialized", response.content.decode())

        legacy_patterns = [rule["urlPattern"] for rule in rules_by_path["/api/v2/reqrules"]]
        v4_patterns = [rule["urlPattern"] for rule in rules_by_path["/api/v4/reqrules/"]]
        self.assertTrue(any("/api/v2" in pattern for pattern in legacy_patterns))
        self.assertFalse(any("/api/v4" in pattern for pattern in legacy_patterns))
        self.assertTrue(any("/api/v4" in pattern for pattern in v4_patterns))
        self.assertFalse(any("/api/v2" in pattern for pattern in v4_patterns))
