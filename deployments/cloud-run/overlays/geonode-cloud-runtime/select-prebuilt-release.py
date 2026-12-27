#!/usr/bin/env python3
"""Select a locally built release only when its source matches the merged code."""
import argparse
import copy
import json
import re
import subprocess
import sys

LOCK = "deployments/cloud-run/overlays/geonode-cloud-runtime/environment.lock.json"
BUNDLE_LOCK = "veogeo/cloud-automation/" + LOCK
PROFILE_PINS = {
    "veogeo/cloud-automation/overlays/veogeo-geonode-storages/local-storage.env.example": (
        "NOXT_GEOSERVER_CLOUD_TAG", "NOXT_GEOSERVER_CLOUD_CONFIG_IMAGE", "NOXT_GEOSERVER_CLOUD_GATEWAY_IMAGE"),
    "veogeo/cloud-automation/deployments/cloud-run/deployment-profile.tfvars": (
        "geoserver_cloud_image_tag", "geoserver_cloud_base_image_tag", "capacity_profile", "geonode_image_tag"),
}
REGISTRY = "us-central1-docker.pkg.dev/geonoxt-dev-1/geonoxt-dev-images/geonoxt"
# Release metadata and workflow changes do not alter the application runtime.
RELEASE_METADATA = {
    LOCK,
    *PROFILE_PINS,
    "veogeo/cloud-automation/deployments/cloud-run/overlays/geonode-cloud-runtime/environment.lock.json",
    "veogeo/cloud-automation/deployments/cloud-run/overlays/geonode-cloud-runtime/anonymous-permission-cache.md",
    "deployments/cloud-run/verification/verify-wms-browser.mjs",
    "deployments/cloud-run/verification/viewer-proof.mjs",
    "deployments/cloud-run/overlays/geonode-cloud-runtime/select-prebuilt-release.py",
    "deployments/cloud-run/overlays/geonode-cloud-runtime/test_select_prebuilt_release.py",
    ".github/workflows/cloud-run-on-merge.yml",
    "reports/ISSUE-TRACKING.md",
    "veogeo/cloud-automation/ISSUE-TRACKING.md",
    "deployments/cloud-run/content-lab/verify-exports.py",
    "deployments/cloud-run/sizing/profiles.json",
    "deployments/cloud-run/sizing/promote-wfs-pool.py",
    "deployments/cloud-run/sizing/test_wfs_pool.py",
    "deployments/cloud-run/content-lab/verify-print.py",
    "deployments/cloud-run/content-lab/verify-wfs-startup.py",
    ".github/workflows/content-lab.yml",
    "deployments/cloud-run/content-lab/README.md",
    "deployments/cloud-run/content-lab/resource_sequence.py",
    "deployments/cloud-run/content-lab/preflight-resource-sequence.py",
    "deployments/cloud-run/content-lab/repair-resource-sequence.py",
    "deployments/cloud-run/content-lab/test_resource_sequence.py",
    "deployments/cloud-run/content-lab/verify-resource-sequence.py",
    "deployments/cloud-run/content-lab/catalogue-diagnostic.mjs",
    "deployments/cloud-run/verification/catalogue-diagnostic.mjs",
}


def validate_release(lock):
    build = lock["build"]
    source = build["source_commit"]
    image = build["prebuilt_image"]
    if not re.fullmatch(r"[0-9a-f]{40}", source):
        raise ValueError("Invalid prebuilt source commit")
    match = re.fullmatch(re.escape(REGISTRY) + r"@(sha256:[0-9a-f]{64})", image)
    if not match:
        raise ValueError("Invalid prebuilt image reference")
    digest = match.group(1)
    for profile in lock["profiles"].values():
        if profile["geonode_image_tag"] != "git-" + source or profile["geonode_image_digest"] != digest:
            raise ValueError("Prebuilt image differs from the release profiles")
    return source, image, digest


def only_geoserver_pins_changed(previous, current):
    """Ignore only external GeoServer references when comparing release locks."""
    def without_geoserver_pins(lock):
        result = copy.deepcopy(lock)
        result.pop("geoserver_cloud", None)
        for profile in result.get("profiles", {}).values():
            profile.pop("geoserver_cloud_tag", None)
            profile.pop("geoserver_images", None)
        return result

    return bool(previous) and without_geoserver_pins(previous) == without_geoserver_pins(current)


def only_bundle_geoserver_pins_changed(previous, current):
    """Keep the shared runtime configuration fixed when promoting GeoServer."""
    before, after = copy.deepcopy(previous), copy.deepcopy(current)
    before.pop("geoserver_cloud", None)
    after.pop("geoserver_cloud", None)
    return bool(previous) and before == after


def only_profile_pins_changed(previous, current, keys):
    """Allow only the named GeoServer pin values to change in a profile."""
    def without_pins(text):
        for key in keys:
            pattern = r"(?m)^(" + re.escape(key) + r"[ \t]*=[ \t]*)[^\n]*$"
            text, count = re.subn(pattern, r"\g<1><pinned>", text)
            if key == "capacity_profile" and count == 0:
                text += "\ncapacity_profile = <pinned>"
            elif count != 1:
                return None
        return text

    before, after = without_pins(previous), without_pins(current)
    return before is not None and before == after


def validate_profile_changes(before, head, paths):
    for path, keys in PROFILE_PINS.items():
        if path in paths and not only_profile_pins_changed(
                git("show", f"{before}:{path}"), git("show", f"{head}:{path}"), keys):
            raise ValueError("Prebuilt source differs in profile settings: " + path)


def validate_paths(paths):
    unexpected = sorted(set(paths) - RELEASE_METADATA)
    if unexpected:
        raise ValueError("Prebuilt source differs in application inputs: " + ", ".join(unexpected))


def git(*args):
    return subprocess.check_output(["git", *args], text=True).strip()


def read_lock(ref, path=LOCK):
    try:
        return json.loads(git("show", f"{ref}:{path}"))
    except subprocess.CalledProcessError:
        return {}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--before", required=True)
    parser.add_argument("--head", required=True)
    args = parser.parse_args()
    for ref in (args.before, args.head):
        if not re.fullmatch(r"[0-9a-f]{40}", ref):
            raise SystemExit("Invalid Git reference")
    current = read_lock(args.head)
    previous = read_lock(args.before)
    # A new GeoServer Cloud pin needs a fresh GeoNoXT image and runtime checks.
    # Reusing the previous image would leave the GeoNoXT build unpublished.
    if current.get("geoserver_cloud") != previous.get("geoserver_cloud"):
        print("prebuilt=false")
        return
    image = current.get("build", {}).get("prebuilt_image")
    if not image:
        print("prebuilt=false")
        return
    if image == previous.get("build", {}).get("prebuilt_image"):
        changed = git("diff", "--name-only", "--no-renames", args.before, args.head, "--").splitlines()
        if (not changed or not set(changed).issubset(RELEASE_METADATA)
                or (bool({LOCK, BUNDLE_LOCK}.intersection(changed)) and (
                    not only_geoserver_pins_changed(previous, current)
                    or not only_bundle_geoserver_pins_changed(
                        read_lock(args.before, BUNDLE_LOCK), read_lock(args.head, BUNDLE_LOCK))))):
            print("prebuilt=false")
            return
    source, image, digest = validate_release(current)
    subprocess.run(["git", "fetch", "--no-tags", "--depth=1", "origin", source], check=True)
    paths = git("diff", "--name-only", "--no-renames", source, args.head, "--").splitlines()
    try:
        validate_paths(paths)
        validate_profile_changes(source, args.head, paths)
    except ValueError:
        # A metadata-only merge can follow an application release newer than
        # the pinned prebuilt source. Build the current tree in that case.
        print("Prebuilt image source is stale; building current source", file=sys.stderr)
        print("prebuilt=false")
        return
    print("prebuilt=true")
    print("source=" + source)
    print("digest=" + digest)
    print("image=" + image)


if __name__ == "__main__":
    main()
