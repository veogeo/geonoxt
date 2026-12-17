"""Runtime settings wrapper for the isolated GSXT REST overlay."""

import os
import re

from django.core.exceptions import ImproperlyConfigured

from geonode.settings import *  # noqa: F401,F403


if not NOXT_GEOSERVER_CLOUD_ENABLED:
    raise ImproperlyConfigured("The GSXT REST overlay requires GeoServer Cloud Bearer authentication.")

ROOT_URLCONF = "geonoxt.urls_gsxt_overlay"
NOXT_MEDIA_SERVING_MODE = os.getenv("NOXT_MEDIA_SERVING_MODE", "nginx").strip().lower()
if NOXT_MEDIA_SERVING_MODE not in {"nginx", "django"}:
    raise ImproperlyConfigured(
        "NOXT_MEDIA_SERVING_MODE must be either 'nginx' or 'django'."
    )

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

# Webpack content hashes in MapStore filenames make these assets immutable.
# All static files remain fresh for one year; hashed bundles remain immutable.
_MAPSTORE_HASHED_ASSET = re.compile(
    r"^/static/mapstore/dist/(?:js|css)/.*\.[0-9a-f]{8,64}\.(?:chunk\.)?(?:js|css)$"
)


def mapstore_immutable_asset(path, url):
    return bool(_MAPSTORE_HASHED_ASSET.fullmatch(url))


WHITENOISE_IMMUTABLE_FILE_TEST = mapstore_immutable_asset
WHITENOISE_MAX_AGE = 31536000

# WhiteNoise serves files before reaching inner middleware. Wrap it so versioned
# entry points receive the same immutable policy as content-hashed chunks.
_whitenoise = "whitenoise.middleware.WhiteNoiseMiddleware"
_middleware = list(MIDDLEWARE)
_middleware.insert(
    _middleware.index(_whitenoise),
    "geonoxt.static_cache.VersionedStaticCacheMiddleware",
)
MIDDLEWARE = tuple(_middleware)
