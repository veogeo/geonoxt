#!/usr/bin/env python3
"""Validate release inputs and optionally the materialized application."""
import argparse
import ast
import json
import hashlib
import re
import subprocess
from pathlib import Path

here = Path(__file__).resolve().parent
root = here.parents[3]
parser = argparse.ArgumentParser()
parser.add_argument("--context", type=Path)
args = parser.parse_args()
lock = json.loads((here / "environment.lock.json").read_text())
def require(condition, message):
    if not condition:
        raise SystemExit(message)
require(lock["schema_version"] == 1, "Unsupported lock schema")
sha = lambda x: bool(re.fullmatch(r"[0-9a-f]{40}", x))
# Accept fully qualified, digest-pinned image references used by this release.
registry = r"[a-z0-9]+(?:[.-][a-z0-9]+)*(?::[0-9]+)?"
component = r"[a-z0-9]+(?:(?:[._]|__|-+)[a-z0-9]+)*"
image_pattern = rf"{registry}(?:/{component})+@sha256:[0-9a-f]{{64}}"
def digest(value):
    return isinstance(value, str) and bool(re.fullmatch(image_pattern, value))
if "python_constraints" in lock["build"]:
    constraints = root / lock["build"]["python_constraints"]
    require(hashlib.sha256(constraints.read_bytes()).hexdigest() == lock["build"]["python_constraints_sha256"],
            "Python constraints differ from the release lock")
require(lock["build"]["platform"] in {"linux/amd64", "linux/arm64"}, "Unsupported build platform")
gs = lock["geoserver_cloud"]
require(sha(lock["geonoxt"]["base_commit"]) and sha(lock["geonoxt"]["overlay_commit"])
        and sha(gs["commit"]) and sha(lock["mapstore"]["commit"]), "Invalid source commit")
require(gs["tag"] == "cn-vg-" + gs["commit"], "GeoServer tag differs from commit")
require(set(gs["images"]) == set("gateway gwc rest wcs webui wfs wms wps".split()), "Incomplete GeoServer image set")
require(all(digest(v) for v in gs["images"].values()), "Unpinned GeoServer image")
require(digest(lock["build"]["base_image"]) and digest(lock["profiles"]["cloud_run"]["acl_image"]), "Unpinned base or ACL")
require(re.fullmatch(r"[0-9a-f]{64}", lock["mapstore"]["sha256"]), "Invalid wheel checksum")
require(all(p["geoserver_cloud_tag"] == gs["tag"] for p in lock["profiles"].values()), "Local and Cloud Run GeoServer tags differ")
require(lock["profiles"]["local"]["geonode_image_tag"]
        == lock["profiles"]["cloud_run"]["geonode_image_tag"], "Local and Cloud Run GeoNode image tags differ")
image_digest = r"sha256:[0-9a-f]{64}"
require(all(re.fullmatch(image_digest, p["geonode_image_digest"])
            for p in lock["profiles"].values()), "Invalid GeoNode image digest")
require(lock["profiles"]["local"]["geonode_image_digest"]
        == lock["profiles"]["cloud_run"]["geonode_image_digest"],
        "Local and Cloud Run GeoNode image digests differ")
subprocess.run(["git", "merge-base", "--is-ancestor", lock["geonoxt"]["base_commit"], "HEAD"], cwd=root, check=True)
subprocess.run(["git", "merge-base", "--is-ancestor", lock["geonoxt"]["overlay_commit"], "HEAD"], cwd=root, check=True)
if args.context:
    settings = ast.parse((args.context / "geonode/settings.py").read_text())
    installed = [
        node.value for node in settings.body
        if isinstance(node, ast.Assign)
        and any(isinstance(target, ast.Name) and target.id == "INSTALLED_APPS" for target in node.targets)
    ]
    require(len(installed) == 1 and isinstance(installed[0], (ast.Tuple, ast.List)),
            "Unexpected INSTALLED_APPS definition")
    app_names = [item.value for item in installed[0].elts if isinstance(item, ast.Constant) and isinstance(item.value, str)]
    require(len(app_names) == len(set(app_names)), "Duplicate INSTALLED_APPS in materialized settings")
    require(app_names.count("django.contrib.postgres") == 1, "Postgres app must be registered once")
    project = (args.context / "pyproject.toml").read_text()
    require('"google-cloud-storage==3.18.1"' in project, "GCS storage dependency missing")
    wheel = lock["mapstore"]["wheel"] + "#sha256=" + lock["mapstore"]["sha256"]
    # The published wheel declares Django <5.3. Install it separately with
    # --no-deps so pip does not downgrade the application framework.
    require(not re.search(r"django[_-]geonode[_-]mapstore[_-]client", project, re.I),
            "MapStore must be installed separately from project dependencies")
    dockerfile = (args.context / "Dockerfile").read_text()
    require("python manage.py collectstatic --noinput" in dockerfile, "Cloud Run static build missing")
    require("COMPRESS_STATIC_FILES=True" in dockerfile, "Cloud Run static compression missing")
    cloud_profile = (root / "deployments/cloud-run/main.tf").read_text()
    require('staticfiles = { BACKEND = "whitenoise.storage.CompressedStaticFilesStorage" }' in cloud_profile,
            "Cloud Run static backend differs from build")
    references = [line for line in dockerfile.splitlines() if "django_geonode_mapstore_client @" in line]
    require(len(references) == 1 and wheel in references[0], "Dockerfile MapStore release differs from lock")
    require("pip install --no-cache-dir --no-deps" in dockerfile,
            "MapStore installation must not resolve its Django dependency")
    files = (args.context / "veogeo_geonode_storage_overlay").rglob("*.py")
    require(any("_translate_to_verified_cog" in f.read_text() for f in files), "COG conversion missing")
print("Release lock valid" + ("; materialized COG and MapStore verified" if args.context else ""))
