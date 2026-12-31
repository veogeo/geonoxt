import os

import requests

GS = "http://gateway:8080"
GS_USER = "admin"
GS_PASSWORD = "fixture-gsc-admin"
API = "http://api:8000/api/v4"
PASSWORD = "fixture-local-only-v4"
ADMIN = "v4_fixture_admin"
MEMBER = "v4_fixture_member"
OUTSIDER = "v4_fixture_outsider"
WORKSPACE = "geonode"
BROWSER_GROUP_DESCRIPTION = "Disposable API v4 browser fixture"
# GeoNode derives the GeoServer store name from the configured datastore
# database name when it publishes an uploaded dataset.
STORE = "spatial_v4_it"


def ensure_isolated(settings):
    if os.environ.get("V4_IT_DISPOSABLE") != "1":
        raise SystemExit("Run this under the disposable integration Compose project.")
    for alias, name in (("default", "geonode_v4_it"), ("datastore", "spatial_v4_it"), ("geoserver_catalog", "geoserver_v4_it")):
        config = settings.DATABASES[alias]
        if config["HOST"] != "postgis" or config["NAME"] != name:
            raise SystemExit("Unexpected database; refusing to run writes.")
    if os.environ.get("GEOSERVER_LOCATION") != GS + "/":
        raise SystemExit("Unexpected GeoServer; refusing to run writes.")


def geoserver():
    session = requests.Session()
    session.auth = (GS_USER, GS_PASSWORD)
    return session
