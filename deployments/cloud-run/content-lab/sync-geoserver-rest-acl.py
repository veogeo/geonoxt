"""Extend the existing local ADMIN REST rules to the reserved GeoNode admin role."""
import time

import requests
from django.conf import settings
from django.contrib.auth import get_user_model
from django.test import RequestFactory

from geonoxt.oauth import geonode_cloud_access_token_generator


def synchronize():
    config = settings.OGC_SERVER["default"]
    basic = (config["USER"], config["PASSWORD"])
    root = settings.GEOSERVER_PUBLIC_LOCATION.rstrip("/")
    url = root + "/rest/security/acl/rest.json"
    response = requests.get(url, auth=basic, timeout=60)
    response.raise_for_status()
    original = response.json()
    keys = ("/**:GET,HEAD", "/**:POST,DELETE,PUT")
    if not isinstance(original, dict):
        raise ValueError("Unexpected GeoServer REST ACL")
    updated = dict(original)
    for key in keys:
        roles = [role.strip() for role in original.get(key, "").split(",") if role.strip()]
        if "ADMIN" not in roles:
            raise ValueError("Expected local ADMIN REST rule is missing")
        if "ROLE_ADMINISTRATOR" not in roles:
            updated[key] = ",".join([*roles, "ROLE_ADMINISTRATOR"])

    changed = updated != original
    if changed:
        response = requests.put(url, auth=basic, json=updated, timeout=60)
        response.raise_for_status()
    try:
        request = RequestFactory().get("/")
        request.user = get_user_model().objects.get(username="admin", is_superuser=True, is_active=True)
        token = geonode_cloud_access_token_generator(request)
        for attempt in range(5):
            response = requests.get(
                root + "/rest/workspaces.json", headers={"Authorization": "Bearer " + token}, timeout=60
            )
            if response.status_code == 200:
                break
            if attempt < 4:
                time.sleep(3)
        if response.status_code != 200:
            raise RuntimeError("GeoServer administrative JWT was denied")
    except Exception:
        if changed:
            response = requests.put(url, auth=basic, json=original, timeout=60)
            response.raise_for_status()
        raise
    print("Verified GeoServer REST ACL for the reserved administrative JWT", flush=True)


synchronize()
