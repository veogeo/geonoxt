#!/usr/bin/env python3
"""Apply the WFS catalog pool from the tracked capacity profile."""
import argparse
import base64
import json
from pathlib import Path
import re
import subprocess

ROOT = Path(__file__).resolve().parents[3]
PROFILES = ROOT / "deployments/cloud-run/sizing/profiles.json"
BUNDLE = ROOT / "veogeo/cloud-automation"
PROFILE = BUNDLE / "deployments/cloud-run/deployment-profile.tfvars"
LOCK = ROOT / "deployments/cloud-run/overlays/geonode-cloud-runtime/environment.lock.json"
PROJECT = "geonoxt-dev-1"
REGION = "us-central1"
SERVICE = "geonoxt-dev-geoserver-wfs"
SQL_CHECK_JOB = "geonoxt-content-lab"


def validate(p):
    """Budget every process at the configured instance limits."""
    if p["pgconfig_wfs_max"] < 2 * p["geoserver_concurrency"]:
        raise ValueError("WFS needs two catalog connections per concurrent request")
    gs = p["geoserver_max_instances"] * (
        5 * p["pgconfig_max"] + p["pgconfig_wfs_max"] + p["pgconfig_rest_max"]
        + p["acl_max"] + 7 * p["active_datastores"] * p["datastore_max"])
    gn = p["geonode_max_instances"] * p["geonode_processes"] * p["geonode_threads"] * 2
    total = gs + gn + p["reserve_connections"]
    if total > p["sql_max_connections"]:
        raise ValueError(f"Connection budget exceeded: {total}/{p['sql_max_connections']}")
    return total


def selected_profile():
    profiles = json.loads(PROFILES.read_text())
    for name, profile in profiles.items():
        print("WFS_CAPACITY_PROFILE", name, validate(profile), "/", profile["sql_max_connections"])
    matches = re.findall(r'^capacity_profile\s*=\s*"([^"]+)"\s*$', PROFILE.read_text(), re.M)
    if len(matches) != 1 or matches[0] not in profiles:
        raise ValueError("Invalid deployment capacity profile")
    return profiles[matches[0]]


def gcloud(*args):
    return subprocess.check_output(["gcloud", *args, "--project=" + PROJECT, "--format=json"], text=True)


def service():
    return json.loads(gcloud("run", "services", "describe", SERVICE, "--region=" + REGION))


def verify_live_sql(budget):
    """Check the real database through the existing job's database connection."""
    code = (
        "from django.db import connection\n"
        "with connection.cursor() as cursor:\n"
        "    cursor.execute('SHOW max_connections')\n"
        "    limit = int(cursor.fetchone()[0])\n"
        f"    if limit < {int(budget)}: raise RuntimeError('SQL connection budget exceeds live limit')\n"
        "    print('WFS_SQL_BUDGET_OK', limit, flush=True)\n"
    )
    encoded = base64.b64encode(code.encode()).decode()
    args = "manage.py,shell,-c,exec(__import__('base64').b64decode('" + encoded + "'))"
    subprocess.run(["gcloud", "run", "jobs", "execute", SQL_CHECK_JOB,
                    "--project=" + PROJECT, "--region=" + REGION, "--args=" + args,
                    "--wait", "--quiet"], check=True)


def apply(profile):
    lock = json.loads(LOCK.read_text())
    expected_image = lock["profiles"]["cloud_run"]["geoserver_images"]["wfs"]
    current = service()
    template = current["spec"]["template"]
    container = template["spec"]["containers"][0]
    if container["image"] != expected_image:
        raise ValueError("WFS image differs from the locked image")
    scale = int(template["metadata"]["annotations"]["autoscaling.knative.dev/maxScale"])
    concurrency = int(template["spec"]["containerConcurrency"])
    if scale > profile["geoserver_max_instances"] or concurrency > profile["geoserver_concurrency"]:
        raise ValueError("Live WFS scale exceeds the selected profile")
    budget = validate(profile)
    verify_live_sql(budget)
    env = {entry["name"]: entry.get("value") for entry in container.get("env", [])}
    target = str(profile["pgconfig_wfs_max"])
    if env.get("PGCONFIG_MAXCONNECTIONS") != target:
        subprocess.run(["gcloud", "run", "services", "update", SERVICE,
                        "--project=" + PROJECT, "--region=" + REGION,
                        "--update-env-vars=PGCONFIG_MAXCONNECTIONS=" + target, "--quiet"], check=True)
    after = service()["spec"]["template"]["spec"]["containers"][0]
    actual = {entry["name"]: entry.get("value") for entry in after.get("env", [])}
    if after["image"] != expected_image or actual.get("PGCONFIG_MAXCONNECTIONS") != target:
        raise ValueError("WFS deployment did not retain the expected image and pool limit")
    print("WFS_CAPACITY_APPLIED", target, "SQL_BUDGET", budget)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true")
    mode.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    profile = selected_profile()
    if args.apply:
        apply(profile)
