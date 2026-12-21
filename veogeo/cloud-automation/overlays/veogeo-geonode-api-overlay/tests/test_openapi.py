from types import SimpleNamespace

from django.test import RequestFactory, SimpleTestCase, override_settings
from veogeo_geonode_api.public_docs import public_swagger


class OpenAPIDocumentationTests(SimpleTestCase):
    def get_api(self, path):
        return self.client.get(path, HTTP_HOST="api")

    def test_openapi_schema_describes_installed_dataset_and_style_routes(self):
        response = self.get_api("/api/v4/openapi.json")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.headers["Content-Type"].split(";")[0], "application/vnd.oai.openapi+json")
        schema = response.json()
        self.assertEqual(schema["openapi"], "3.1.0")
        self.assertEqual(schema["servers"][0]["url"], "/api/v4")
        self.assertIn("/datasets/", schema["paths"])
        self.assertIn("/styles/", schema["paths"])
        self.assertIn("/resources/{pk}/thumbnail/", schema["paths"])
        content = schema["paths"]["/datasets/"]["get"]["responses"]["200"]["content"]
        self.assertIn("application/vnd.api+json", content)

    def test_openapi_schema_accepts_application_json(self):
        response = self.client.get("/api/v4/openapi.json", HTTP_HOST="api", HTTP_ACCEPT="application/json")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.headers["Content-Type"].split(";")[0], "application/json")
        self.assertEqual(response.json()["openapi"], "3.1.0")

    def test_public_docs_pages_use_first_party_assets(self):
        for name, script in (("swagger", "swagger-ui-bundle.js"), ("redoc", "redoc.standalone.js")):
            with self.subTest(name=name):
                response = self.get_api(f"/api/v4/{name}/")
                self.assertContains(response, f"../docs-assets/{script}")
                self.assertIn("connect-src 'self'", response.headers["Content-Security-Policy"])
                asset = self.get_api(f"/api/v4/docs-assets/{script}")
                self.assertEqual(asset.status_code, 200)
                self.assertEqual(asset.headers["X-Content-Type-Options"], "nosniff")
        self.assertEqual(self.get_api("/api/v4/docs-assets/unlisted.js").status_code, 404)

    @override_settings(API_LOCKDOWN=True)
    def test_lockdown_preserves_full_schema_but_allows_public_docs(self):
        self.assertEqual(self.get_api("/api/v4/openapi.json").status_code, 403)
        for name in ("swagger/", "redoc/"):
            self.assertEqual(self.get_api(f"/api/v4/{name}").status_code, 200)
        public = self.get_api("/api/v4/openapi-public.json").json()
        self.assertEqual(public["openapi"], "3.1.0")
        self.assertIn("filter[ids]", str(public["paths"]["/resources/"]))
        self.assertNotIn("/identity/token-info/", public["paths"])
        self.assertNotIn("/management/jobs/", public["paths"])
        self.assertTrue(all(set(operations) == {"get"} for operations in public["paths"].values()))
        self.assertEqual(public["paths"]["/userinfo/"]["get"]["security"], [{"BearerAuth": []}])

    @override_settings(CSRF_COOKIE_HTTPONLY=True)
    def test_swagger_only_embeds_masked_csrf_in_signed_in_https_full_mode(self):
        cases = [(False, True, True, False), (True, False, True, False),
                 (True, True, False, False), (True, True, True, True)]
        for signed_in, full, secure, expected in cases:
            with self.subTest(signed_in=signed_in, full=full, secure=secure):
                path = "/api/v4/swagger/?" + ("schema=full" if full else "")
                request = RequestFactory().get(path, secure=secure)
                request.user = SimpleNamespace(is_authenticated=signed_in)
                response = public_swagger(request)
                self.assertIn("no-store", response["Cache-Control"])
                if expected:
                    self.assertRegex(response.content.decode(), r'data-csrf-token="[A-Za-z0-9]{64}"')
                    self.assertIn(b'data-csrf-header="X-CSRFTOKEN"', response.content)
                else:
                    self.assertNotIn(b"data-csrf-token", response.content)
                    self.assertNotIn(b"data-csrf-header", response.content)
