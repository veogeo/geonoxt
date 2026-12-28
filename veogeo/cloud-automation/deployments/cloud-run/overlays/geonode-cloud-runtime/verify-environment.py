#!/usr/bin/env python3
"""Reject accidental changes to GeoNoXT's pinned build and runtime profile."""

from __future__ import annotations

import json
import os
import re
import subprocess
from pathlib import Path


HERE = Path(__file__).resolve().parent
WORKSPACE = HERE.parents[3]
LOCK = json.loads((HERE / "environment.lock.json").read_text())


def require(condition: bool, message: str) -> None:
    if not condition:
        raise SystemExit(f"ENVIRONMENT CHECK FAILED: {message}")


def read(relative: str) -> str:
    return (WORKSPACE / relative).read_text()


dockerfile = (HERE / "Dockerfile").read_text()
storage_env = read("overlays/veogeo-geonode-storages/local-storage.env.example")
storage_compose = read(
    "overlays/veogeo-geonode-storages/docker-compose.local-storage.override.yml"
)
terraform = read("deployments/cloud-run/deployment-profile.tfvars")

base = LOCK["geonode_base"]
require(
    f"FROM {base['image']}@{base['digest']}" in dockerfile,
    "the GeoNode base image must match the exact pinned OCI digest in environment.lock.json",
)
mapstore = LOCK["mapstore"]
require(f"COPY {mapstore['wheel_filename']} /tmp/{mapstore['wheel_filename']}" in dockerfile,
        "Dockerfile must install the locally built MapStore wheel")
require(f"ARG MAPSTORE_CLIENT_WHEEL_SHA256={mapstore['sha256']}" in dockerfile,
        "MapStore wheel checksum differs from the lock")
build_tools = LOCK["build"]["python_build_tools"]
for package in ("pip", "setuptools", "wheel"):
    require(
        f'"{package}=={build_tools[package]}"' in dockerfile,
        f"{package} pin in Dockerfile differs from environment.lock.json",
    )
for package, version in LOCK["build"]["apt_packages"]["packages"].items():
    require(
        f"{package}={version}" in dockerfile,
        f"Ubuntu package pin for {package} differs from environment.lock.json",
    )

cloud = LOCK["geoserver_cloud"]
rolling_repository = "ghcr.io/veogeo"
rolling_tag = "apiv4-latest"
for key, value in (
    ("NOXT_GEOSERVER_CLOUD_REPOSITORY", rolling_repository),
    ("NOXT_GEOSERVER_CLOUD_TAG", rolling_tag),
    ("NOXT_GEOSERVER_CLOUD_CONFIG_IMAGE", f"{rolling_repository}/geoserver-cloud-config:{rolling_tag}"),
    ("NOXT_GEOSERVER_CLOUD_GATEWAY_IMAGE", f"{rolling_repository}/geoserver-cloud-gateway:{rolling_tag}"),
    ("NOXT_GEOSERVER_CLOUD_ACL_IMAGE", cloud["cloud_run_acl_image"]),
):
    require(re.search(rf"^{key}={re.escape(value)}$", storage_env, re.MULTILINE) is not None,
            f"{key} in local-storage.env.example differs from the lock")
require("NOXT_GEOSERVER_CLOUD_CONFIG_IMAGE" in storage_compose,
        "the storage profile must use the configured GeoServer Cloud Config image")
require(cloud["cloud_run_acl_image"] in storage_compose or "NOXT_GEOSERVER_CLOUD_ACL_IMAGE" in storage_compose,
        "the storage profile must use the pinned GeoServer Cloud ACL image")
require("geonode/geoserver" not in storage_compose and "kartoza/geoserver" not in storage_compose,
        "classic GeoServer image found in the selected storage Compose profile")
require("GEONODE_TASKFERRY_ENABLED: \"true\"" in storage_compose,
        "the selected storage profile must route dispatch through Taskferry")

runtime = LOCK["geoxt_runtime_image"]
require(
    re.search(rf'^geonode_image_tag\s*=\s*"{re.escape(runtime["cloud_run_current_tag"])}"$', terraform, re.MULTILINE)
    is not None,
    "terraform.auto.tfvars runtime tag differs from the lock",
)
for variable in ("geoserver_cloud_image_tag", "geoserver_cloud_base_image_tag"):
    require(
        re.search(rf'^{variable}\s*=\s*"{rolling_tag}"$', terraform, re.MULTILINE)
        is not None,
        f"{variable} in deployment-profile.tfvars must use the rolling GeoServer Cloud tag",
    )
acl_tag = cloud["cloud_run_acl_image"].rsplit(":", 1)[1]
require(
    re.search(rf'^geoserver_cloud_acl_image_tag\s*=\s*"{re.escape(acl_tag)}"$', terraform, re.MULTILINE)
    is not None,
    "GeoServer Cloud ACL tag in terraform.auto.tfvars differs from the lock",
)

repo_root = os.environ.get("NOXT_GEONODE_REPO_ROOT")
require(repo_root, "set NOXT_GEONODE_REPO_ROOT to the active GeoNoXT checkout")
repo = Path(repo_root).resolve()
origin = subprocess.run(
    ["git", "remote", "get-url", "origin"], cwd=repo, check=True, text=True, capture_output=True
).stdout.strip()
require(origin.rstrip("/").removesuffix(".git") == "https://github.com/veogeo/geonoxt",
        f"expected the existing veogeo/geonoxt checkout, got origin {origin!r}")
commit = subprocess.run(
    ["git", "rev-parse", "HEAD"], cwd=repo, check=True, text=True, capture_output=True
).stdout.strip()

mapstore_repo_root = os.environ.get("MAPSTORE_SOURCE_REPO_ROOT")
require(mapstore_repo_root, "set MAPSTORE_SOURCE_REPO_ROOT to the direct MapStore source checkout")
mapstore_repo = Path(mapstore_repo_root).resolve()
mapstore_origin = subprocess.run(
    ["git", "remote", "get-url", "origin"], cwd=mapstore_repo, check=True,
    text=True, capture_output=True
).stdout.strip()
require(mapstore_origin.rstrip("/").removesuffix(".git") == mapstore["repository"],
        f"MapStore repository differs from the lock: {mapstore_origin!r}")
mapstore_commit = subprocess.run(
    ["git", "rev-parse", "HEAD"], cwd=mapstore_repo, check=True,
    text=True, capture_output=True
).stdout.strip()
require(mapstore_commit == mapstore["commit"], "MapStore source commit differs from the lock")
mapstore2_repo = mapstore_repo / "geonode_mapstore_client/client/MapStore2"
# Verify the committed gitlink without initializing the protected submodule.
gitlink = subprocess.run(
    ["git", "ls-tree", "HEAD", "geonode_mapstore_client/client/MapStore2"],
    cwd=mapstore_repo, check=True, text=True, capture_output=True
).stdout.strip().split()
require(len(gitlink) >= 3 and gitlink[0] == "160000", "MapStore2 gitlink is missing")
mapstore2_commit = gitlink[2]
if (mapstore2_repo / ".git").exists():
    checked_out = subprocess.run(
        ["git", "rev-parse", "HEAD"], cwd=mapstore2_repo, check=True, text=True, capture_output=True
    ).stdout.strip()
    require(checked_out == mapstore2_commit, "MapStore2 checkout differs from its gitlink")
require(mapstore2_commit == mapstore["mapstore2_commit"], "MapStore2 submodule commit differs from the lock")
wheel_path = Path(os.environ.get("MAPSTORE_CLIENT_WHEEL_PATH", ""))
require(wheel_path.is_file(), f"built MapStore wheel not found: {wheel_path}")
wheel_sha = subprocess.run(
    ["shasum", "-a", "256", str(wheel_path)], check=True, text=True,
    capture_output=True
).stdout.split()[0]
require(wheel_sha == mapstore["sha256"], "built MapStore wheel SHA256 differs from the lock")

print("GeoNoXT environment lock: OK")
print(f"GeoNoXT source: {origin} @ {commit} (active checkout; no checkout or reset performed)")
print(f"GeoNode base: {base['image']}@{base['digest']}")
print(f"MapStore: {mapstore['package']}=={mapstore['version']} ({mapstore['repository']} commit {mapstore['commit']})")
print(f"MapStore2: {mapstore['mapstore2_repository']} @ {mapstore2_commit}")
print(f"MapStore wheel: {wheel_path} sha256={wheel_sha}")
print(f"GeoServer Cloud Compose: {cloud['compose_tag']}; ACL: {cloud['cloud_run_acl_image']}")
if not cloud["actions_run_to_image_mapping_verified"]:
    print(
        "GeoServer Cloud Actions run reference: "
        f"{cloud['user_supplied_actions_run']} (tag-to-run mapping not independently verified)"
    )
else:
    print(f"GeoServer Cloud verified Actions run: {cloud['actions_run']}")
print(f"Runtime image: local {runtime['local_default_tag']} -> Artifact Registry -> Cloud Run {runtime['cloud_run_current_tag']}")
print("Build mode: Docker on GitHub Actions or locally; classic GeoServer and Cloud Build are excluded")
