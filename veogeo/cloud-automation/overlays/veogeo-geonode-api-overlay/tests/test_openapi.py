from django.test import SimpleTestCase, override_settings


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

    def test_swagger_and_redoc_pages_link_to_the_openapi_document(self):
        swagger = self.get_api("/api/v4/swagger/")
        redoc = self.get_api("/api/v4/redoc/")

        self.assertEqual(swagger.status_code, 200)
        self.assertIn("swagger-ui-bundle.js", swagger.content.decode())
        self.assertIn("swagger-ui-standalone-preset.js", swagger.content.decode())
        self.assertIn("/api/v4/openapi.json", swagger.content.decode())
        self.assertEqual(redoc.status_code, 200)
        self.assertIn("redoc.standalone.js", redoc.content.decode())
        self.assertIn("/api/v4/openapi.json", redoc.content.decode())

    @override_settings(API_LOCKDOWN=True)
    def test_openapi_and_browsable_docs_obey_api_lockdown(self):
        for path in (
            "/api/v4/openapi.json",
            "/api/v4/swagger/",
            "/api/v4/redoc/",
        ):
            with self.subTest(path=path):
                response = self.get_api(path)
                self.assertEqual(response.status_code, 403)
