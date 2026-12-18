import importlib.util
import unittest
from pathlib import Path
from types import SimpleNamespace

spec = importlib.util.spec_from_file_location(
    "static_cache", Path(__file__).resolve().parents[1] / "src/geonoxt/static_cache.py"
)
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


class StaticCacheTests(unittest.TestCase):
    def response(self, path, query, status=200, policy="max-age=31536000, public", method="GET"):
        request = SimpleNamespace(path_info=path, META={"QUERY_STRING": query}, method=method)
        response = SimpleNamespace(status_code=status)
        class Headers(dict):
            pass
        headers = Headers({"Cache-Control": policy})
        headers.status_code = response.status_code
        return module.VersionedStaticCacheMiddleware(lambda request: headers)(request)

    def test_versioned_entry_is_immutable(self):
        result = self.response("/static/mapstore/dist/js/gn-catalogue.js",
                               "geonode-mapstore-client-vmaster-" + "a" * 40)
        self.assertIn("immutable", result["Cache-Control"])

    def test_unversioned_private_dynamic_and_errors_unchanged(self):
        version = "geonode-mapstore-client-vmaster-" + "a" * 40
        for path, query, options in [
            ("/static/mapstore/dist/js/gn-catalogue.js", "", {}),
            ("/api/example.js", version, {}),
            ("/static/mapstore/file.js", version, {"policy": "private"}),
            ("/static/mapstore/file.js", version, {"status": 404}),
            ("/static/mapstore/file.js", version, {"method": "POST"}),
        ]:
            with self.subTest(path=path, options=options):
                self.assertNotIn("immutable", self.response(path, query, **options)["Cache-Control"])


if __name__ == "__main__":
    unittest.main()
