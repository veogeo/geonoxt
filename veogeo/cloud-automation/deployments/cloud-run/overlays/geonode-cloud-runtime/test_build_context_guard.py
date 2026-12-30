import tempfile
import unittest
from pathlib import Path

from prepare_context import validate_api_v4_composition, validate_api_v4_settings_selection
from validate_build_context import validate_build_context


class BuildContextGuardTests(unittest.TestCase):
    def test_api_v4_uses_injected_settings_and_url_modules(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            geonoxt = root / "geonoxt"
            geonoxt.mkdir()
            (geonoxt / "settings_gsxt_overlay.py").write_text(
                'ROOT_URLCONF = "geonoxt.urls_gsxt_overlay"\n'
            )
            (geonoxt / "settings_gsxt_api_v4_overlay.py").write_text(
                "from geonoxt.settings_gsxt_overlay import *\n"
                'API_V4_APPS = ("drf_spectacular", "veogeo_geonode_api.apps.VeoGeoGeoNodeApiConfig")\n'
                'ROOT_URLCONF = "geonoxt.urls_gsxt_api_v4_overlay"\n'
            )
            (geonoxt / "urls_gsxt_api_v4_overlay.py").write_text("urlpatterns = []\n")
            (geonoxt / "urls_gsxt_overlay.py").write_text("urlpatterns = []\n")
            apps_file = root / "api-overlay" / "packages" / "host" / "src" / "veogeo_geonode_api" / "apps.py"
            apps_file.parent.mkdir(parents=True)
            apps_file.write_text("class VeoGeoGeoNodeApiConfig(AppConfig):\n    pass\n")

            validate_api_v4_composition(root, root / "api-overlay")

    def test_api_v4_guard_rejects_wiring_in_shared_settings(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            geonoxt = root / "geonoxt"
            geonoxt.mkdir()
            (geonoxt / "settings_gsxt_overlay.py").write_text(
                'ROOT_URLCONF = "geonoxt.urls_gsxt_overlay"\n'
                'INSTALLED_APPS += ["veogeo_geonode_api"]\n'
            )
            (geonoxt / "settings_gsxt_api_v4_overlay.py").write_text("")
            (geonoxt / "urls_gsxt_api_v4_overlay.py").write_text("urlpatterns = []\n")
            (geonoxt / "urls_gsxt_overlay.py").write_text("urlpatterns = []\n")

            with self.assertRaisesRegex(RuntimeError, "outside the shared"):
                validate_api_v4_composition(root, root / "api-overlay")

    def test_api_v4_module_is_selected_for_build_ci_and_cloud_run(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            overlay = root / "runtime-overlay"
            overlay.mkdir()
            (overlay / "Dockerfile").write_text(
                "DJANGO_SETTINGS_MODULE=geonoxt.settings_gsxt_api_v4_overlay\n"
            )
            terraform_dir = root / "deployments" / "cloud-run"
            terraform_dir.mkdir(parents=True)
            (terraform_dir / "main.tf").write_text(
                'DJANGO_SETTINGS_MODULE              = "geonoxt.settings_gsxt_api_v4_overlay"\n'
            )
            workflow_dir = root / ".github" / "workflows"
            workflow_dir.mkdir(parents=True)
            (workflow_dir / "cloud-run-on-merge.yml").write_text(
                "--env DJANGO_SETTINGS_MODULE=geonoxt.settings_gsxt_api_v4_overlay\n"
                "gcloud run jobs update geonoxt-content-lab --update-env-vars=DJANGO_SETTINGS_MODULE=geonoxt.settings_gsxt_api_v4_overlay\n"
                "gcloud run services update geonoxt-dev-geonode --update-env-vars=DJANGO_SETTINGS_MODULE=geonoxt.settings_gsxt_api_v4_overlay\n"
            )

            validate_api_v4_settings_selection(root, overlay)

    def test_clean_context(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "config.json").write_text('{"name": "example"}')
            validate_build_context(root)

    def test_rejects_credentials_without_printing_values(self):
        for name, content in (
            (".env.production", "test-only"),
            ("secrets/key", "test-only"),
            ("private.pem", "test-only"),
            ("other.json", '{"type":"service_account","private_key":"test-only"}'),
        ):
            with self.subTest(name=name), tempfile.TemporaryDirectory() as directory:
                root = Path(directory)
                path = root / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(content)
                with self.assertRaises(RuntimeError) as error:
                    validate_build_context(root)
                self.assertNotIn("test-only", str(error.exception))


if __name__ == "__main__":
    unittest.main()
