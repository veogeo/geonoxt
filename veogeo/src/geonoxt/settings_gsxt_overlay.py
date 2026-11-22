"""Runtime settings wrapper for the isolated GSXT REST overlay."""

import os

from django.core.exceptions import ImproperlyConfigured

from geonode.settings import *  # noqa: F401,F403


if not NOXT_GEOSERVER_CLOUD_ENABLED:
    raise ImproperlyConfigured("The GSXT REST overlay requires GeoServer Cloud Bearer authentication.")

ROOT_URLCONF = "geonoxt.urls_gsxt_overlay"
GSXT_PRINT_UPSTREAM_URL = os.getenv("GSXT_PRINT_UPSTREAM_URL") or None
GSXT_PRINT_ALLOWED_HOSTS = tuple(
    host.strip()
    for host in os.getenv(
        "GSXT_PRINT_ALLOWED_HOSTS",
        "tile.openstreetmap.org,*.tile.openstreetmap.org",
    ).split(",")
    if host.strip()
)
GSXT_PRINT_MAX_REQUEST_BYTES = int(os.getenv("GSXT_PRINT_MAX_REQUEST_BYTES", str(5 * 1024 * 1024)))
