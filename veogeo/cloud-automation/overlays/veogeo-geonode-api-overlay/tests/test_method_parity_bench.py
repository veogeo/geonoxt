"""Executable route and method gate for the audited legacy-to-v4 crosswalk.

This is deliberately a contract gate, not proof of payload or effect parity.
The latter needs seeded users, resources, workers and external services.
"""

import csv
import re
from pathlib import Path

from django.contrib.auth.models import AnonymousUser
from django.test import RequestFactory, SimpleTestCase
from django.urls import resolve


ROWS = list(csv.DictReader((Path(__file__).resolve().parents[1] / "docs/method-parity.csv").open()))
BENCH = list(csv.DictReader((Path(__file__).resolve().parents[1] / "docs/compatibility-bench.csv").open()))
VALUES = {
    "pk": "1", "ids": "1,2", "q": "test", "sparsekey": "test", "key": "test",
    "resource_id": "1", "asset_id": "1", "command": "test", "facet": "test",
    "thesaurusid": "1", "execution_id": "00000000-0000-0000-0000-000000000001",
}
UUID = "00000000-0000-0000-0000-000000000001"
LEGACY_VALUES = {**VALUES, "resource_type": "map", "cmd_name": "test", "path": "test"}


def request_path(row, target):
    path = target.split(" ", 1)[1].split("?", 1)[0]
    # executionrequest uses an integer PK; the v4 execution detail uses a UUID.
    if row["ruta_anterior"].startswith("/api/v2/executionrequest/"):
        path = path.replace("{pk}", UUID)
    return re.sub(r"\{([^}]+)\}", lambda match: VALUES[match.group(1)], path)


def legacy_path(row):
    path = row["ruta_anterior"].replace("(?:/{pk})?", "/1").replace("[/{path}]", "/test")
    path = re.sub(r"\{([^}]+)\}", lambda match: LEGACY_VALUES.get(match.group(1), "1"), path)
    return re.sub(r"<([^>]+)>", lambda match: LEGACY_VALUES.get(match.group(1), "1"), path)


class MethodParityBenchTests(SimpleTestCase):
    def test_options_dispatch_advertises_v4_methods_without_credentials(self):
        factory = RequestFactory()
        for index, row in enumerate(ROWS, 1):
            for target in row["operaciones_v4"].split(" ; "):
                if not target:
                    continue
                method = target.split(" ", 1)[0]
                path = request_path(row, target)
                with self.subTest(case=index, target=target):
                    match = resolve(path)
                    request = factory.options(path, HTTP_HOST="localhost")
                    request.user = AnonymousUser()
                    response = match.func(request, **match.kwargs)
                    if path == "/api/v4/o/authorize/":
                        # The provider redirects anonymous OPTIONS to login.
                        self.assertEqual(response.status_code, 302)
                    else:
                        self.assertIn(response.status_code, (200, 401, 403))
                        self.assertIn(method, response.get("Allow", ""))

    def test_bench_table_tracks_every_operation_and_does_not_claim_functional_proof(self):
        self.assertEqual(len(BENCH), len(ROWS))
        for index, (row, case) in enumerate(zip(ROWS, BENCH), 1):
            with self.subTest(case=index):
                self.assertEqual(case["caso"], f"M{index:03d}")
                self.assertEqual(case["metodo_legacy"], row["metodo_anterior"])
                self.assertEqual(case["ruta_legacy"], row["ruta_anterior"])
                self.assertEqual(case["metodos_y_rutas_v4"], row["operaciones_v4"])
                self.assertEqual(case["resultado_ruta_y_verbo_local"], "PASS" if row["operaciones_v4"] else "N/A")
                self.assertNotEqual(case["resultado_funcional_en_revision_vigente"], "PASS")

    def test_inventory_is_complete_and_every_candidate_resolves_with_its_verb(self):
        self.assertEqual(len(ROWS), 306)
        targets = 0
        unsupported = []
        for index, row in enumerate(ROWS, 1):
            if not row["operaciones_v4"]:
                unsupported.append((row["metodo_anterior"], row["ruta_anterior"]))
                continue
            for target in row["operaciones_v4"].split(" ; "):
                method = target.split(" ", 1)[0].lower()
                path = request_path(row, target)
                with self.subTest(case=index, previous=row["ruta_anterior"], target=target):
                    self.assertTrue(path.startswith("/api/v4/"))
                    callback = resolve(path).func
                    if hasattr(callback, "actions"):
                        self.assertIn(method, callback.actions)
                    elif hasattr(callback, "view_class"):
                        cls = callback.view_class
                        self.assertIn(method, cls.http_method_names)
                        self.assertTrue(hasattr(cls, method))
                    else:
                        self.fail(f"No method metadata on v4 callback for {target}")
                targets += 1
        self.assertEqual(targets, 304)
        self.assertEqual(len(unsupported), 13)
        self.assertIn(("PUT", "/o/authorize/"), unsupported)

    def test_all_legacy_route_templates_still_resolve(self):
        for index, row in enumerate(ROWS, 1):
            with self.subTest(case=index, previous=row["ruta_anterior"]):
                callback = resolve(legacy_path(row)).func
                method = row["metodo_anterior"].lower()
                if hasattr(callback, "actions"):
                    self.assertIn(method, callback.actions)
                elif hasattr(callback, "view_class"):
                    cls = callback.view_class
                    self.assertIn(method, cls.http_method_names)
                    self.assertTrue(hasattr(cls, method))
                else:
                    # Plain Django function views have no reliable method declaration.
                    self.assertTrue(callable(callback))

    def test_explicit_migration_gaps_cannot_disappear_from_the_register(self):
        gaps = {(row["metodo_anterior"], row["ruta_anterior"]) for row in ROWS if not row["operaciones_v4"]}
        self.assertEqual(gaps, {
            ("PUT", "/o/authorize/"),
            ("DELETE", "/api/v2/resources/{pk}/extra_metadata/"),
            ("POST", "/api/v2/resources/{pk}/extra_metadata/"),
            ("GET", "/api/v2/resources/{pk}/data/"),
            ("GET", "/api/v2/datasets/{pk}/data/"),
            ("GET", "/api/v2/documents/{pk}/data/"),
            ("POST", "/api/v2/management/commands/"),
            ("POST", "/api/v2/management/commands/{cmd_name}/"),
            *(("POST", f"/api/v2/metadata/autocomplete/{kind}") for kind in
              ("users", "resources", "regions", "hkeywords", "groups")),
        })
