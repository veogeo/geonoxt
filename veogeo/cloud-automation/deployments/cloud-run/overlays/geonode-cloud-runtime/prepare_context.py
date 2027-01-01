#!/usr/bin/env python3
"""Materialize the canonical Compose source plus Cloud Run runtime overlays."""

from __future__ import annotations

import argparse
import ast
import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

from validate_build_context import validate_build_context


def apply_patch(tree: Path, patch: Path) -> None:
    # Some pinned GeoNoXT sources already contain storage integration patches.
    if patch.parent.name == "patches" and patch.name.startswith("geonoxt-"):
        reverse = subprocess.run(
            ["git", "apply", "--recount", "--reverse", "--check", str(patch)],
            cwd=tree, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
        if reverse.returncode == 0:
            print(f"Already present {patch.name}")
            return
    recount = [] if patch.name == "api-v4-profile-consumers.patch" else ["--recount"]
    subprocess.run(["git", "apply", *recount, "--check", str(patch)], cwd=tree, check=True)
    subprocess.run(["git", "apply", *recount, str(patch)], cwd=tree, check=True)


def validate_api_v4_composition(tree: Path, api_v4_overlay: Path) -> None:
    base_settings = (tree / "geonoxt" / "settings_gsxt_overlay.py").read_text()
    if "veogeo_geonode_api" in base_settings:
        raise RuntimeError("API v4 settings must stay outside the shared GeoNoXT settings module.")

    settings_module = tree / "geonoxt" / "settings_gsxt_api_v4_overlay.py"
    if not settings_module.is_file():
        raise RuntimeError("The injected API v4 settings module is missing.")
    settings = settings_module.read_text()
    if "from geonoxt.settings_gsxt_overlay import *" not in settings:
        raise RuntimeError("The API v4 settings module must extend the shared GeoNoXT settings.")
    expected_setting = 'ROOT_URLCONF = "geonoxt.urls_gsxt_api_v4_overlay"'
    if expected_setting not in settings:
        raise RuntimeError("Cloud Run settings do not select the injected API v4 URLConf.")

    module = ast.parse(settings)
    configured_apps = next(
        (
            ast.literal_eval(node.value)
            for node in module.body
            if isinstance(node, ast.Assign)
            and any(isinstance(target, ast.Name) and target.id == "API_V4_APPS" for target in node.targets)
        ),
        None,
    )
    if not isinstance(configured_apps, (list, tuple)):
        raise RuntimeError("The injected API v4 settings module must declare API_V4_APPS.")
    for app in configured_apps:
        if app == "drf_spectacular":
            continue
        app_module, app_config = app.rsplit(".", 1)
        if not app_module.endswith(".apps"):
            raise RuntimeError(f"Invalid API v4 AppConfig reference: {app}")
        package_module = app_module.rsplit(".", 1)[0]
        app_files = list(api_v4_overlay.glob(f"packages/*/src/{package_module}/apps.py"))
        if len(app_files) != 1 or f"class {app_config}(" not in app_files[0].read_text():
            raise RuntimeError(f"API v4 AppConfig does not match an installed plugin: {app}")

    composition = tree / "geonoxt" / "urls_gsxt_api_v4_overlay.py"
    if not composition.is_file():
        raise RuntimeError("The injected API v4 composition URLConf is missing.")

    legacy_urlconf = (tree / "geonoxt" / "urls_gsxt_overlay.py").read_text()
    if "veogeo_geonode_api.urls" in legacy_urlconf:
        raise RuntimeError("API v4 routes must be mounted by the injected URLConf.")


def validate_v4_group_consumers(tree: Path) -> None:
    expected = {
        "geonode/templates/search/search_scripts.html": (
            "GROUP_CATEGORIES_ENDPOINT = '/api/v4/group-categories/'",
            "GROUPS_ENDPOINT = '/api/v4/groups/'",
        ),
        "geonode/groups/templates/groups/category_list.html": (
            "SEARCH_URL = '/api/v4/group-categories/'",
        ),
        "geonode/groups/templates/groups/group_list.html": (
            "SEARCH_URL = '/api/v4/groups/'",
        ),
        "geonode/groups/models.py": (
            "def logo_url(self):",
            "_configured_group_logo_url = settings.GROUP_LOGO_URL",
            "_configured_group_logo_url = _configured_group_logo_url.removeprefix(settings.STATIC_URL).lstrip(\"/\")",
            "_default_group_logo_url = static(_configured_group_logo_url)",
            "settings.STATIC_URL.rstrip('/')",
        ),
        "geonode/groups/templates/groups/groupcategory_detail.html": (
            "'/api/v4/groups/?filter[category]='",
        ),
        "geonode/static/geonode/js/search/search.js": (
            "function v4GroupParams",
            "function loadV4Page",
            "requestParams['page[size]'] = 100;",
            "if (pageNumber < pageCount)",
            "result['filter[category-slugs]'] = categorySlugs.join(',');",
            "function normalizeV4GroupResource",
            "member_count: profile.member_count",
            "logo_url: profile.logo_url",
            "$scope.total_counts = page.total || 0;",
        ),
    }
    for relative, markers in expected.items():
        path = tree / relative
        if not path.is_file():
            raise RuntimeError(f"Missing v4 group consumer file: {relative}")
        content = path.read_text()
        if relative == "geonode/groups/models.py" and "_default_group_logo_url = static(settings.GROUP_LOGO_URL)" in content:
            raise RuntimeError("Group logo URL must normalize its static path before rendering group details.")
        if relative == "geonode/groups/models.py" and "_default_group_logo_url = static(_configured_group_logo_url)" not in content:
            raise RuntimeError("Group logo URL must guard static storage resolution before returning its fallback.")
        missing = [marker for marker in markers if marker not in content]
        if missing:
            raise RuntimeError(f"V4 group consumer overlay is incomplete in {relative}: {missing}")


def validate_v4_profile_consumer(tree: Path) -> None:
    expected = {
        "geonode/people/templates/people/profile_detail.html": (
            "SEARCH_URL = '/api/v4/resources/?filter[owner]=",
            "|urlencode }}';",
        ),
        "geonode/static/geonode/js/search/search.js": (
            "function v4ResourceParams",
            "var legacySearchKeys = ['title__icontains', 'abstract__icontains', 'purpose__icontains']",
            "source.f_method === 'or'",
            "include: 'owner,category,group'",
            "function normalizeV4Resource",
            "ownerAttributes['full-name']",
            "store_type: resourceType === 'dataset'",
            "dirty_state: !!attributes['dirty-state']",
            "$scope.total_counts = page.total || 0;",
            "var resourceRequestSequence = 0;",
            "var hasLoadedV4CollectionPage = false;",
            "var resourceRetryTimer = null;",
            "var RESOURCE_REQUEST_TIMEOUT_MS = 5000;",
            "timeout: RESOURCE_REQUEST_TIMEOUT_MS",
            "var retryDelays = [250, 1000];",
            "retryCount < retryDelays.length",
            "status === 0 || status === -1",
            "status >= 500 && status <= 599",
            "error.xhrStatus === 'timeout'",
            "clearTimeout(resourceRetryTimer);",
            "$scope.$on('$destroy'",
            "$scope.query_loading = true;",
            "$scope.numpages = $scope.numpages || 1;",
            "$scope.retry_resource_query = function ()",
            "$scope.query_error = true;",
            "if ((usesV4Collection && !hasLoadedV4CollectionPage) || $scope.query_error)",
            "Math.max(1, Math.round((totalCount / $scope.query.limit) + 0.49))",
        ),
        "geonode/base/templates/base/_resourcebase_snippet.html": (
            "ng-if=\"query_error\"",
            "ng-if=\"query_loading\"",
            "ng-if=\"results.length == 0 && !query_error && !query_loading\"",
            "Loading resources...",
            "Resources could not be loaded.",
            "ng-click=\"retry_resource_query()\"",
            "{% trans \"Try again\" %}",
        ),
    }
    for relative, markers in expected.items():
        path = tree / relative
        if not path.is_file():
            raise RuntimeError(f"Missing v4 profile consumer file: {relative}")
        content = path.read_text()
        missing = [marker for marker in markers if marker not in content]
        if missing:
            raise RuntimeError(f"V4 profile consumer overlay is incomplete in {relative}: {missing}")
    profile_template = (tree / "geonode/people/templates/people/profile_detail.html").read_text()
    if "resource_name='base'" in profile_template or "/api/base/?owner__username" in profile_template:
        raise RuntimeError("The profile resource list still points at the legacy base API.")


def validate_api_v4_settings_selection(repo_root: Path, overlay_dir: Path) -> None:
    setting_module = "geonoxt.settings_gsxt_api_v4_overlay"
    dockerfile = (overlay_dir / "Dockerfile").read_text()
    if f"DJANGO_SETTINGS_MODULE={setting_module}" not in dockerfile:
        raise RuntimeError("The image build must collect assets with the API v4 settings module.")

    terraform = (repo_root / "deployments" / "cloud-run" / "main.tf").read_text()
    if f'DJANGO_SETTINGS_MODULE              = "{setting_module}"' not in terraform:
        raise RuntimeError("Cloud Run Terraform must select the API v4 settings module.")

    workflow = (repo_root / ".github" / "workflows" / "cloud-run-on-merge.yml").read_text()
    if f"--env DJANGO_SETTINGS_MODULE={setting_module}" not in workflow:
        raise RuntimeError("The built-image API v4 contract suite must use the API v4 settings module.")
    for resource in ("jobs update geonoxt-content-lab", "services update geonoxt-dev-geonode"):
        update = next((line for line in workflow.splitlines() if resource in line), "")
        if f"--update-env-vars=DJANGO_SETTINGS_MODULE={setting_module}" not in update:
            raise RuntimeError(f"Cloud Run {resource} must select the API v4 settings module.")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--repo-root", type=Path, required=True)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()

    root = args.repo_root.resolve()
    overlay_dir = Path(__file__).resolve().parent
    workspace_root = Path(__file__).resolve().parents[4]
    output = args.output.resolve() if args.output else Path(
        tempfile.mkdtemp(prefix="geonoxt-shared-runtime-context-")
    )
    output.mkdir(parents=True, exist_ok=True)
    source = output / "source"
    if source.exists():
        shutil.rmtree(source)

    source_base_override = os.environ.get("NOXT_GEONODE_SOURCE_BASE")
    base_source = (
        Path(source_base_override).resolve()
        if source_base_override
        else root / "veogeo" / "target" / "shared-runtime-build" / "source-base"
    )
    materializer = root / "veogeo" / "deployment" / "materialize_overlay.py"
    subprocess.run(
        [
            "python3",
            str(materializer),
            "--repo-root",
            str(root),
            "--output",
            str(base_source),
            "--exclude-local-env-files",
        ],
        check=True,
    )

    staging = Path(tempfile.mkdtemp(prefix="geonoxt-shared-runtime-source-"))
    taskferry_overlay = workspace_root / "overlays" / "geonode-taskferry-overlay"
    api_v4_overlay = workspace_root / "overlays" / "veogeo-geonode-api-overlay"
    storage_overlay = workspace_root / "overlays" / "veogeo-geonode-storages"
    geoserver_runtime_overlay = workspace_root / "overlays" / "geoserver-cloud-runtime-overlay"
    try:
        shutil.copytree(base_source, staging, dirs_exist_ok=True, symlinks=True)

        shutil.copytree(
            taskferry_overlay / "source" / "geonode_taskferry_media",
            staging / "geonode_taskferry_media",
            dirs_exist_ok=True,
            ignore=shutil.ignore_patterns("__pycache__", "*.pyc"),
        )
        shutil.copytree(
            geoserver_runtime_overlay / "source" / "geonoxt",
            staging / "geonoxt",
            dirs_exist_ok=True,
            ignore=shutil.ignore_patterns("__pycache__", "*.pyc"),
        )
        storage_source = storage_overlay / "source" / "veogeo_geonode_storage_overlay"
        shutil.copytree(
            storage_source,
            staging / "veogeo_geonode_storage_overlay",
            dirs_exist_ok=True,
            ignore=shutil.ignore_patterns("__pycache__", "*.pyc"),
        )
        shutil.copytree(
            storage_overlay / "source" / "geonode",
            staging / "geonode",
            dirs_exist_ok=True,
            ignore=shutil.ignore_patterns("__pycache__", "*.pyc"),
        )

        apply_patch(staging, overlay_dir / "gsxt-print-info-anonymous.patch")
        apply_patch(staging, overlay_dir / "geoserver-datastore-pool-limits.patch")

        apply_patch(
            staging,
            overlay_dir / "taskferry-media-routes.patch",
        )
        # The shared runtime replaces Celery with Taskferry, so its storage
        # integration must patch that existing worker wrapper rather than use
        # the generic Celery-based GeoNoXT patch.
        apply_patch(staging, storage_overlay / "patches" / "geonoxt-cloud-taskferry-payload.patch")
        # The pinned GeoNoXT source already contains the storage, COG and
        # thumbnail error integrations. Fail if that baseline changes.
        for relative, marker in (
            ("geonode/assets/admin.py", "veogeo_geonode_storage_overlay.assets"),
            ("geonode/base/models.py", "storage_ref = StorageRef"),
            ("geonode/upload/publisher.py", 'store_type'),
            ("geonode/base/models.py", "Preserve the last known good link"),
            ("geonoxt/media.py", "def resource_thumbnail"),
        ):
            if marker not in (staging / relative).read_text():
                raise RuntimeError(f"Missing integrated storage behavior: {relative}: {marker}")
        apply_patch(staging, overlay_dir / "storage-current-source.patch")

        extra_source = overlay_dir / "extra_source"
        if extra_source.exists():
            shutil.copytree(
                extra_source,
                staging,
                dirs_exist_ok=True,
                symlinks=True,
                ignore=shutil.ignore_patterns("__pycache__", "*.pyc"),
            )

        apply_patch(staging, overlay_dir / "tileset-zip-routing.patch")
        apply_patch(staging, overlay_dir / "tileset-content-staging.patch")
        apply_patch(staging, overlay_dir / "acl-test-compat.patch")
        apply_patch(staging, overlay_dir / "anonymous-permission-cache.patch")
        apply_patch(staging, overlay_dir / "api-v4-group-consumers.patch")
        apply_patch(staging, overlay_dir / "api-v4-profile-consumers.patch")

        validate_api_v4_composition(staging, api_v4_overlay)
        validate_v4_group_consumers(staging)
        validate_v4_profile_consumer(staging)
        validate_api_v4_settings_selection(root, overlay_dir)

        shutil.rmtree(staging / "docker" / "geoserver-cloud-config", ignore_errors=True)
        shutil.copy2(root / "veogeo" / "src" / "seed-cloud-demo.sh", staging)

        for path in list(staging.rglob(".env*")):
            if path.is_file() or path.is_symlink():
                path.unlink()
        shutil.rmtree(staging / ".git", ignore_errors=True)

        shutil.copytree(staging, source, dirs_exist_ok=True, symlinks=True)

        api_v4_packages = output / "api-v4-packages"
        if api_v4_packages.exists():
            shutil.rmtree(api_v4_packages)
        api_v4_packages.mkdir()
        for package in sorted((api_v4_overlay / "packages").iterdir()):
            if package.name == "veogeo-geonode-api-oidc":
                continue
            shutil.copytree(
                package,
                api_v4_packages / package.name,
                ignore=shutil.ignore_patterns(
                    "build", "*.egg-info", "__pycache__", "*.pyc", ".pytest_cache", ".ruff_cache"
                ),
            )

        storage_packages = output / "veogeo-storage-packages"
        if storage_packages.exists():
            shutil.rmtree(storage_packages)
        storage_packages.mkdir()
        shutil.copytree(
            storage_overlay / "packages" / "veogeo-geonode-storages",
            storage_packages / "veogeo-geonode-storages",
            ignore=shutil.ignore_patterns(
                "build", "*.egg-info", "__pycache__", "*.pyc", ".pytest_cache", ".ruff_cache"
            ),
        )

        shutil.copy2(overlay_dir / "Dockerfile", output / "Dockerfile")
        shutil.copy2(taskferry_overlay / "requirements.txt", output / "requirements.txt")
        shutil.copy2(
            taskferry_overlay / "requirements-cloudtasks.txt",
            output / "taskferry-requirements.txt",
        )
        shutil.copy2(
            taskferry_overlay / "requirements-celery.txt",
            output / "taskferry-celery-requirements.txt",
        )
        shutil.copy2(storage_overlay / "requirements-gcs.txt", output / "veogeo-gcs-requirements.txt")
        shutil.copy2(root / "deployments/cloud-run/overlays/geonode-cloud-runtime/python-constraints.txt", output / "python-constraints.txt")
        validate_build_context(output)
        print(f"Clean shared runtime context ready: {output}")
        print(
            "Materialized application source size: "
            f"{sum(p.stat().st_size for p in source.rglob('*') if p.is_file())} bytes"
        )
    finally:
        shutil.rmtree(staging, ignore_errors=True)


if __name__ == "__main__":
    main()
