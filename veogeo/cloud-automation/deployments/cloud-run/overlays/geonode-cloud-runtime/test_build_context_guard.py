import tempfile
import unittest
from pathlib import Path

from prepare_context import (
    validate_api_v4_composition,
    validate_api_v4_settings_selection,
    validate_v4_group_consumers,
    validate_v4_profile_consumer,
)
from validate_build_context import validate_build_context


MODEL_LOGO_URL = (
    "def logo_url(self):\n"
    "    _configured_group_logo_url = settings.GROUP_LOGO_URL\n"
    "    try:\n"
    "        _configured_group_logo_url = _configured_group_logo_url.removeprefix(settings.STATIC_URL).lstrip(\"/\")\n"
    "        _default_group_logo_url = static(_configured_group_logo_url)\n"
    "    except Exception as e:\n"
    "        logger.debug(e)\n"
    "        _default_group_logo_url = f\"{settings.STATIC_URL.rstrip('/')}\"\n"
)


class BuildContextGuardTests(unittest.TestCase):
    def test_v4_group_consumers_are_materialized(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            contents = {
                "geonode/templates/search/search_scripts.html": (
                    "GROUP_CATEGORIES_ENDPOINT = '/api/v4/group-categories/';\n"
                    "GROUPS_ENDPOINT = '/api/v4/groups/';\n"
                ),
                "geonode/groups/templates/groups/category_list.html": "SEARCH_URL = '/api/v4/group-categories/';\n",
                "geonode/groups/templates/groups/group_list.html": "SEARCH_URL = '/api/v4/groups/';\n",
                "geonode/groups/models.py": MODEL_LOGO_URL,
                "geonode/groups/templates/groups/groupcategory_detail.html": (
                    "SEARCH_URL = '/api/v4/groups/?filter[category]=';\n"
                ),
                "geonode/static/geonode/js/search/search.js": (
                    "function v4GroupParams() {}\n"
                    "function loadV4Page() {}\n"
                    "requestParams['page[size]'] = 100;\n"
                    "if (pageNumber < pageCount) {}\n"
                    "result['filter[category-slugs]'] = categorySlugs.join(',');\n"
                    "function normalizeV4GroupResource() {}\n"
                    "member_count: profile.member_count\n"
                    "logo_url: profile.logo_url\n"
                    "$scope.total_counts = page.total || 0;\n"
                ),
            }
            for relative, content in contents.items():
                path = root / relative
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(content)

            validate_v4_group_consumers(root)

            search = root / "geonode/static/geonode/js/search/search.js"
            valid_search = search.read_text()
            search.write_text(valid_search.replace("if (pageNumber < pageCount) {}\n", ""))
            with self.assertRaisesRegex(RuntimeError, "V4 group consumer overlay is incomplete in .*search.js"):
                validate_v4_group_consumers(root)
            search.write_text(valid_search)

            model = root / "geonode/groups/models.py"
            model.write_text(
                "def logo_url(self):\n"
                "    _default_group_logo_url = static(settings.GROUP_LOGO_URL)\n"
                "    try:\n"
                "        pass\n"
            )
            with self.assertRaisesRegex(RuntimeError, "Group logo URL must normalize its static path"):
                validate_v4_group_consumers(root)

    def test_v4_group_consumer_guard_rejects_missing_client_adapter(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            contents = {
                "geonode/templates/search/search_scripts.html": (
                    "GROUP_CATEGORIES_ENDPOINT = '/api/v4/group-categories/';\n"
                    "GROUPS_ENDPOINT = '/api/v4/groups/';\n"
                ),
                "geonode/groups/templates/groups/category_list.html": "SEARCH_URL = '/api/v4/group-categories/';\n",
                "geonode/groups/templates/groups/group_list.html": "SEARCH_URL = '/api/v4/groups/';\n",
                "geonode/groups/models.py": MODEL_LOGO_URL,
                "geonode/groups/templates/groups/groupcategory_detail.html": (
                    "SEARCH_URL = '/api/v4/groups/?filter[category]=';\n"
                ),
                "geonode/static/geonode/js/search/search.js": "function v4GroupParams() {}\n",
            }
            for relative, content in contents.items():
                path = root / relative
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(content)

            with self.assertRaisesRegex(RuntimeError, "V4 group consumer overlay is incomplete"):
                validate_v4_group_consumers(root)

    def test_v4_group_consumer_guard_rejects_legacy_group_list_endpoint(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            contents = {
                "geonode/templates/search/search_scripts.html": (
                    "GROUP_CATEGORIES_ENDPOINT = '/api/v4/group-categories/';\n"
                    "GROUPS_ENDPOINT = '/api/v4/groups/';\n"
                ),
                "geonode/groups/templates/groups/category_list.html": "SEARCH_URL = '/api/v4/group-categories/';\n",
                "geonode/groups/templates/groups/group_list.html": "SEARCH_URL = '/api/group_profile/';\n",
                "geonode/groups/models.py": MODEL_LOGO_URL,
                "geonode/groups/templates/groups/groupcategory_detail.html": (
                    "SEARCH_URL = '/api/v4/groups/?filter[category]=';\n"
                ),
                "geonode/static/geonode/js/search/search.js": (
                    "function v4GroupParams() {}\n"
                    "result['filter[category-slugs]'] = categorySlugs.join(',');\n"
                    "function normalizeV4GroupResource() {}\n"
                    "member_count: profile.member_count\n"
                    "logo_url: profile.logo_url\n"
                    "$scope.total_counts = page.total || 0;\n"
                ),
            }
            for relative, content in contents.items():
                path = root / relative
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(content)

            with self.assertRaisesRegex(RuntimeError, "group_list.html.*api/v4/groups"):
                validate_v4_group_consumers(root)

    def test_v4_profile_consumer_uses_resource_json_api(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            profile = root / "geonode/people/templates/people/profile_detail.html"
            profile.parent.mkdir(parents=True)
            profile.write_text(
                "SEARCH_URL = '/api/v4/resources/?filter[owner]={{ profile.username|urlencode }}';\n"
            )
            search = root / "geonode/static/geonode/js/search/search.js"
            search.parent.mkdir(parents=True)
            search.write_text(
                "function v4ResourceParams() {}\n"
                "var legacySearchKeys = ['title__icontains', 'abstract__icontains', 'purpose__icontains'];\n"
                "source.f_method === 'or'\n"
                "include: 'owner,category,group'\n"
                "function normalizeV4Resource() {}\n"
                "ownerAttributes['full-name']\n"
                "store_type: resourceType === 'dataset'\n"
                "dirty_state: !!attributes['dirty-state']\n"
                "$scope.total_counts = page.total || 0;\n"
                "var resourceRequestSequence = 0;\n"
                "var hasLoadedV4CollectionPage = false;\n"
                "var resourceRetryTimer = null;\n"
                "var RESOURCE_REQUEST_TIMEOUT_MS = 5000;\n"
                "timeout: RESOURCE_REQUEST_TIMEOUT_MS\n"
                "var retryDelays = [250, 1000];\n"
                "retryCount < retryDelays.length\n"
                "status === 0 || status === -1\n"
                "status >= 500 && status <= 599\n"
                "error.xhrStatus === 'timeout'\n"
                "clearTimeout(resourceRetryTimer);\n"
                "$scope.$on('$destroy'\n"
                "$scope.query_loading = true;\n"
                "$scope.numpages = $scope.numpages || 1;\n"
                "$scope.retry_resource_query = function ()\n"
                "$scope.query_error = true;\n"
                "if ((usesV4Collection && !hasLoadedV4CollectionPage) || $scope.query_error)\n"
                "Math.max(1, Math.round((totalCount / $scope.query.limit) + 0.49))\n"
            )
            snippet = root / "geonode/base/templates/base/_resourcebase_snippet.html"
            snippet.parent.mkdir(parents=True)
            snippet.write_text(
                "ng-if=\"query_error\"\n"
                "ng-if=\"query_loading\"\n"
                "ng-if=\"results.length == 0 && !query_error && !query_loading\"\n"
                "Loading resources...\n"
                "Resources could not be loaded.\n"
                "ng-click=\"retry_resource_query()\"\n"
                "{% trans \"Try again\" %}\n"
            )

            validate_v4_profile_consumer(root)

            profile.write_text(
                "SEARCH_URL = '/api/base/?owner__username=admin';\n"
            )
            with self.assertRaisesRegex(RuntimeError, "V4 profile consumer overlay is incomplete"):
                validate_v4_profile_consumer(root)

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
