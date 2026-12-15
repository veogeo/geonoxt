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
digest = lambda x: bool(re.fullmatch(r".+@sha256:[0-9a-f]{64}", x))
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
    require(wheel in project, "MapStore release missing from materialized dependencies")
    files = list((args.context / "veogeo_geonode_storage_overlay").rglob("*.py"))
    require(any("_translate_to_verified_cog" in f.read_text() for f in files), "COG conversion missing")
print("Release lock valid" + ("; materialized COG and MapStore verified" if args.context else ""))
