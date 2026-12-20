#!/usr/bin/env python3
"""Verify the canonical release lock against the shared runtime profile."""
import argparse
import json
import hashlib
import re
import subprocess
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
BUNDLE = ROOT / "veogeo/cloud-automation/deployments/cloud-run/overlays/geonode-cloud-runtime"
parser = argparse.ArgumentParser()
parser.add_argument("--context", type=Path)
args = parser.parse_args()
lock = json.loads((HERE / "environment.lock.json").read_text())
runtime = json.loads((BUNDLE / "environment.lock.json").read_text())


def require(condition, message):
    if not condition:
        raise SystemExit("Release lock mismatch: " + message)


require(lock["schema_version"] == 1, "schema")
constraints = ROOT / lock["build"]["python_constraints"]
require(hashlib.sha256(constraints.read_bytes()).hexdigest() ==
        lock["build"]["python_constraints_sha256"], "Python constraints")
require(lock["mapstore"]["commit"] == runtime["mapstore"]["commit"]
        and lock["mapstore"]["sha256"] == runtime["mapstore"]["sha256"], "MapStore")
require(lock["build"]["base_image"] == runtime["geonode_base"]["image"] + "@" + runtime["geonode_base"]["digest"],
        "GeoNode base")
cloud = runtime["geoserver_cloud"]
require(lock["geoserver_cloud"]["commit"] == cloud["source_commit"], "GeoServer source")
for profile in lock["profiles"].values():
    require(profile["geoserver_cloud_tag"] == cloud["compose_tag"], "GeoServer profile tag")
    require(re.fullmatch(r"sha256:[0-9a-f]{64}", profile["geonode_image_digest"]), "GeoNode digest")
require(lock["profiles"]["local"]["geonode_image_digest"] ==
        lock["profiles"]["cloud_run"]["geonode_image_digest"], "GeoNode profile digests")
for key, image in lock["profiles"]["cloud_run"]["geoserver_images"].items():
    require(image == lock["geoserver_cloud"]["images"][key], "GeoServer image " + key)
    require(image.endswith("@" + cloud["artifact_registry_image_digests"]["geoserver-cloud-" + key]),
            "runtime digest " + key)
require(set(lock["profiles"]["cloud_run"]["geoserver_images"]) == {
    k.removeprefix("geoserver-cloud-") for k in cloud["artifact_registry_image_digests"]
}, "GeoServer image set")
subprocess.run(["python3", str(BUNDLE / "verify-environment.py")], check=True)
if args.context:
    subprocess.run(["python3", str(BUNDLE / "validate_build_context.py"), str(args.context)], check=True)
print("Canonical release lock and shared runtime profile verified")
