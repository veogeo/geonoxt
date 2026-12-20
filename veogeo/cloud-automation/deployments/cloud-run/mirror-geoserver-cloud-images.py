#!/usr/bin/env python3
"""Copy linux/amd64 GeoServer Cloud images from public GHCR to Artifact Registry."""

from __future__ import annotations

import base64
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path


IMAGES = (
    "geoserver-cloud-rest",
    "geoserver-cloud-webui",
    "geoserver-cloud-wfs",
    "geoserver-cloud-wms",
    "geoserver-cloud-wcs",
    "geoserver-cloud-wps",
    "geoserver-cloud-gwc",
    "geoserver-cloud-gateway",
)
TAG = os.environ.get("GEOSERVER_CLOUD_IMAGE_TAG", "")
SOURCE_NAMESPACE = os.environ.get("GEOSERVER_CLOUD_IMAGE_NAMESPACE", "veogeo").removeprefix("ghcr.io/").strip("/")
PROJECT = os.environ.get("GCP_PROJECT_ID", "geonoxt-dev-1")
REGION = os.environ.get("GCP_REGION", "us-central1")
REPOSITORY = os.environ.get("ARTIFACT_REPOSITORY", "geonoxt-dev-images")
REGISTRY = f"{REGION}-docker.pkg.dev"
TIMEOUT = 900


def request(url, method="GET", headers=None, data=None):
    req = urllib.request.Request(url, data=data, headers=headers or {}, method=method)
    try:
        return urllib.request.urlopen(req, timeout=TIMEOUT)
    except urllib.error.HTTPError as error:
        return error


def json_response(response, context):
    body = response.read()
    if response.status != 200:
        raise RuntimeError(f"{context}: HTTP {response.status}: {body[:500]!r}")
    return json.loads(body)


def ghcr_auth(repo):
    challenge = request(
        f"https://ghcr.io/v2/{repo}/manifests/{TAG}",
        headers={"Accept": "application/vnd.oci.image.index.v1+json"},
    )
    if challenge.status != 401:
        raise RuntimeError(f"Expected GHCR auth challenge for {repo}, got HTTP {challenge.status}")
    params = dict(re.findall(r'(\w+)="([^\"]*)"', challenge.headers.get("WWW-Authenticate", "")))
    query = urllib.parse.urlencode(
        {"service": params.get("service", "ghcr.io"), "scope": f"repository:{repo}:pull"}
    )
    auth = json_response(request(f'{params.get("realm", "https://ghcr.io/token")}?{query}'), "GHCR token")
    return auth.get("token") or auth["access_token"]


def ghcr_manifest(repo, reference, token, accept):
    response = request(
        f"https://ghcr.io/v2/{repo}/manifests/{reference}",
        headers={"Accept": accept, "Authorization": f"Bearer {token}"},
    )
    body = response.read()
    if response.status != 200:
        raise RuntimeError(f"GHCR manifest {repo}:{reference}: HTTP {response.status}: {body[:500]!r}")
    digest = "sha256:" + hashlib.sha256(body).hexdigest()
    return response.headers.get("Content-Type", "").split(";", 1)[0], digest, body


def gcp_authorization():
    result = subprocess.run(
        ["gcloud", "auth", "print-access-token", "--quiet"],
        check=True,
        capture_output=True,
        text=True,
    )
    token = result.stdout.strip()
    if not token:
        raise RuntimeError("gcloud returned an empty Artifact Registry access token")
    return "Basic " + base64.b64encode(f"oauth2accesstoken:{token}".encode()).decode()


def download_blob(repo, digest, size, token):
    response = request(
        f"https://ghcr.io/v2/{repo}/blobs/{digest}",
        headers={"Authorization": f"Bearer {token}"},
    )
    if response.status != 200:
        raise RuntimeError(f"GHCR blob {digest}: HTTP {response.status}: {response.read(500)!r}")

    fd, path = tempfile.mkstemp(prefix="geoserver-cloud-layer-")
    total = 0
    last_report = time.monotonic()
    hasher = hashlib.sha256()
    try:
        with os.fdopen(fd, "wb") as output:
            while True:
                chunk = response.read(4 * 1024 * 1024)
                if not chunk:
                    break
                output.write(chunk)
                hasher.update(chunk)
                total += len(chunk)
                if total < size and time.monotonic() - last_report >= 15:
                    print(f"    downloaded {total}/{size} bytes", flush=True)
                    last_report = time.monotonic()
        if total != size or f"sha256:{hasher.hexdigest()}" != digest:
            raise RuntimeError(f"GHCR blob validation failed for {digest}: {total}/{size} bytes")
        return Path(path)
    except BaseException:
        Path(path).unlink(missing_ok=True)
        raise


def copy_blob(repo, digest, size, ghcr_token, registry_auth):
    target_repo = f"{PROJECT}/{REPOSITORY}/{repo.rsplit('/', 1)[-1]}"
    blobs_url = f"https://{REGISTRY}/v2/{target_repo}/blobs"
    head = request(f"{blobs_url}/{digest}", method="HEAD", headers={"Authorization": registry_auth})
    if head.status == 200:
        print(f"  exists {digest}", flush=True)
        return
    if head.status != 404:
        raise RuntimeError(f"Artifact Registry HEAD {digest}: HTTP {head.status}")

    start = request(f"{blobs_url}/uploads/", method="POST", headers={"Authorization": registry_auth})
    if start.status != 202:
        raise RuntimeError(f"Artifact Registry start upload {digest}: HTTP {start.status}: {start.read(500)!r}")
    location = urllib.parse.urljoin(start.geturl(), start.headers["Location"])
    layer_path = download_blob(repo, digest, size, ghcr_token)
    print(f"  uploading {digest} ({size} bytes) monolithically", flush=True)
    parts = urllib.parse.urlsplit(location)
    query = urllib.parse.parse_qs(parts.query)
    query["digest"] = [digest]
    commit_url = urllib.parse.urlunsplit(
        (parts.scheme, parts.netloc, parts.path, urllib.parse.urlencode(query, doseq=True), parts.fragment)
    )
    try:
        with layer_path.open("rb") as body:
            committed = request(
                commit_url,
                method="PUT",
                headers={
                    "Authorization": registry_auth,
                    "Content-Type": "application/octet-stream",
                    "Content-Length": str(size),
                },
                data=body,
            )
        if committed.status != 201:
            raise RuntimeError(
                f"Artifact Registry monolithic upload {digest}: HTTP {committed.status}: {committed.read(500)!r}"
            )
    finally:
        layer_path.unlink(missing_ok=True)


def copy_image(image, registry_auth):
    repo = f"{SOURCE_NAMESPACE}/{image}"
    print(f"Copying {repo}:{TAG}", flush=True)
    ghcr_token = ghcr_auth(repo)
    _, _, index_bytes = ghcr_manifest(
        repo,
        TAG,
        ghcr_token,
        "application/vnd.oci.image.index.v1+json, application/vnd.docker.distribution.manifest.list.v2+json",
    )
    index = json.loads(index_bytes)
    amd64 = next(
        (
            descriptor
            for descriptor in index["manifests"]
            if descriptor.get("platform", {}).get("os") == "linux"
            and descriptor.get("platform", {}).get("architecture") == "amd64"
        ),
        None,
    )
    if amd64 is None:
        raise RuntimeError(f"No linux/amd64 manifest in {repo}:{TAG}")

    media, source_digest, manifest_bytes = ghcr_manifest(
        repo,
        amd64["digest"],
        ghcr_token,
        "application/vnd.oci.image.manifest.v1+json, application/vnd.docker.distribution.manifest.v2+json",
    )
    if source_digest != amd64["digest"]:
        raise RuntimeError(f"GHCR manifest digest mismatch for {repo}: {source_digest}")
    manifest = json.loads(manifest_bytes)
    for blob in [manifest["config"], *manifest["layers"]]:
        copy_blob(repo, blob["digest"], blob["size"], ghcr_token, registry_auth)

    target_repo = f"{PROJECT}/{REPOSITORY}/{image}"
    target_url = f"https://{REGISTRY}/v2/{target_repo}/manifests/{TAG}"
    published = request(
        target_url,
        method="PUT",
        headers={
            "Authorization": registry_auth,
            "Content-Type": media,
            "Content-Length": str(len(manifest_bytes)),
        },
        data=manifest_bytes,
    )
    if published.status != 201:
        raise RuntimeError(f"Artifact Registry manifest publish {image}: HTTP {published.status}: {published.read(500)!r}")
    verified = request(
        target_url,
        headers={"Authorization": registry_auth, "Accept": media},
    )
    target_manifest = json_response(verified, f"Artifact Registry manifest {image}:{TAG}")
    if target_manifest.get("config", {}).get("digest") != manifest["config"]["digest"]:
        raise RuntimeError(f"Destination config digest mismatch for {image}")
    print(f"Verified linux/amd64 {image}:{TAG} {amd64['digest']}", flush=True)


def main():
    if not TAG:
        raise SystemExit("Set GEOSERVER_CLOUD_IMAGE_TAG to the immutable build tag")
    unknown = set(sys.argv[1:]) - set(IMAGES)
    if unknown:
        raise SystemExit(f"Unknown image names: {', '.join(sorted(unknown))}")
    selected = sys.argv[1:] or IMAGES
    registry_auth = gcp_authorization()
    for image in selected:
        copy_image(image, registry_auth)


if __name__ == "__main__":
    main()
