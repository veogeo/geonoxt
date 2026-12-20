#!/usr/bin/env python3
"""Synchronize only the GeoServer role settings on the deployed Cloud Run services."""
import argparse
import json
import subprocess

ADMIN = "__noxt_geoserver_admin__"
OLD = {"admin": "ADMIN", "authenticated": "ROLE_AUTHENTICATED", "private_readers": "ROLE_PRIVATE_READERS"}
NEW = {ADMIN: "ROLE_ADMINISTRATOR", "authenticated": "ROLE_AUTHENTICATED", "private_readers": "ROLE_PRIVATE_READERS"}
OLD_OIDC = "admin=ROLE_ADMINISTRATOR;authenticated=ROLE_AUTHENTICATED;private_readers=ROLE_PRIVATE_READERS"
NEW_OIDC = ADMIN + "=ROLE_ADMINISTRATOR;authenticated=ROLE_AUTHENTICATED;private_readers=ROLE_PRIVATE_READERS"
COMPONENTS = ("restconfig", "webui", "wfs", "wms", "wcs", "wps", "gwc")
BASE = ["gcloud", "run", "services"]
SCOPE = ["--project=geonoxt-dev-1", "--region=us-central1"]
BEARER = "GEOSERVER_EXTENSION_SECURITY_BEARER_AUTH_ROLES_CLAIM"
OIDC = "GEOSERVER_EXTENSION_SECURITY_OIDC_LOGIN_ROLE_CONVERTER"
OIDC_CLAIM = "GEOSERVER_EXTENSION_SECURITY_OIDC_LOGIN_ROLES_CLAIM"


def call(args):
    result = subprocess.run(BASE + args + SCOPE + ["--quiet"], text=True, capture_output=True)
    if result.returncode:
        raise RuntimeError("Cloud Run command failed")
    return result.stdout


def desired(env, webui):
    spring = json.loads(env["SPRING_APPLICATION_JSON"])
    auth = spring["geoserver"]["extension"]["security"]["bearer-auth"]
    if auth["role-mappings"] not in (OLD, NEW) or env.get(BEARER) not in ("groups", "roles"):
        raise ValueError("Unexpected bearer role configuration")
    auth["role-mappings"] = NEW
    result = {"SPRING_APPLICATION_JSON": json.dumps(spring, separators=(",", ":")), BEARER: "roles"}
    if webui:
        if env.get(OIDC) not in (OLD_OIDC, NEW_OIDC) or env.get(OIDC_CLAIM, "groups") not in ("groups", "geoserver_roles"):
            raise ValueError("Unexpected OIDC role configuration")
        result.update({OIDC: NEW_OIDC, OIDC_CLAIM: "geoserver_roles"})
    return result


def update(name, env):
    if any("~" in str(v) for v in env.values()):
        raise ValueError("Unsupported environment delimiter")
    value = "^~^" + "~".join(k + "=" + v for k, v in env.items())
    call(["update", name, "--update-env-vars=" + value])


def main(check_only):
    plans = []
    for component in COMPONENTS:
        name = "geonoxt-dev-geoserver-" + component
        service = json.loads(call(["describe", name, "--format=json"]))
        latest = service["status"]["latestReadyRevisionName"]
        if not any(t.get("revisionName") == latest and t.get("percent") == 100 for t in service["status"]["traffic"]):
            raise ValueError("Service traffic is not entirely on its latest ready revision: " + name)
        values = {e["name"]: e.get("value") for e in service["spec"]["template"]["spec"]["containers"][0]["env"]}
        new = desired(values, component == "webui")
        old = {k: values.get(k, "groups") for k in new}
        plans.append((name, old, new))
    if check_only:
        print("Validated role settings for seven GeoServer services")
        return
    changed = []
    try:
        for name, old, new in plans:
            if old == new:
                continue
            update(name, new)
            changed.append((name, old))
            print("Updated", name, flush=True)
    except Exception:
        for name, old in reversed(changed):
            try:
                update(name, old)
                print("Restored", name, flush=True)
            except Exception:
                print("Rollback failed for", name, flush=True)
        raise


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--check-only", action="store_true")
    main(parser.parse_args().check_only)
