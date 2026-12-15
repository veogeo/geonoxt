#!/usr/bin/env python3
"""Validate release inputs and optionally the materialized application."""
import argparse
import json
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
require(lock["build"]["platform"] in {"linux/amd64", "linux/arm64"}, "Unsupported build platform")
gs = lock["geoserver_cloud"]
require(sha(lock["geonoxt"]["base_commit"]) and sha(gs["commit"]) and sha(lock["mapstore"]["commit"]), "Invalid source commit")
require(gs["tag"] == "cn-vg-" + gs["commit"], "GeoServer tag differs from commit")
require(set(gs["images"]) == set("gateway gwc rest wcs webui wfs wms wps".split()), "Incomplete GeoServer image set")
require(all(digest(v) for v in gs["images"].values()), "Unpinned GeoServer image")
require(digest(lock["build"]["base_image"]) and digest(lock["profiles"]["cloud_run"]["acl_image"]), "Unpinned base or ACL")
require(re.fullmatch(r"[0-9a-f]{64}", lock["mapstore"]["sha256"]), "Invalid wheel checksum")
require(all(p["geoserver_cloud_tag"] == gs["tag"] for p in lock["profiles"].values()), "Local and Cloud Run tags differ")
subprocess.run(["git", "merge-base", "--is-ancestor", lock["geonoxt"]["base_commit"], "HEAD"], cwd=root, check=True)
if args.context:
    project = (args.context / "pyproject.toml").read_text()
    wheel = lock["mapstore"]["wheel"] + "#sha256=" + lock["mapstore"]["sha256"]
    # The published wheel declares Django <5.3. Install it separately with
    # --no-deps so pip does not downgrade the application framework.
    require(not re.search(r"django[_-]geonode[_-]mapstore[_-]client", project, re.I),
            "MapStore must be installed separately from project dependencies")
    dockerfile = (args.context / "Dockerfile").read_text()
    references = [line for line in dockerfile.splitlines() if "django_geonode_mapstore_client @" in line]
    require(len(references) == 1 and wheel in references[0], "Dockerfile MapStore release differs from lock")
    require("pip install --no-cache-dir --no-deps" in dockerfile,
            "MapStore installation must not resolve its Django dependency")
    files = (args.context / "veogeo_geonode_storage_overlay").rglob("*.py")
    require(any("_translate_to_verified_cog" in f.read_text() for f in files), "COG conversion missing")
print("Release lock valid" + ("; materialized COG and MapStore verified" if args.context else ""))
