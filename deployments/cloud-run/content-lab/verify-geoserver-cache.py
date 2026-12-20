"""Verify conditional GWC responses through the deployed, authorized gateway."""
import requests
from django.conf import settings
from django.contrib.auth import get_user_model
from django.test import RequestFactory
from geonoxt.oauth import geonode_cloud_access_token_generator

request = RequestFactory().get("/")
request.user = get_user_model().objects.get(username="admin", is_active=True)
headers = {"Authorization": "Bearer " + geonode_cloud_access_token_generator(request)}
url = settings.GEOSERVER_PUBLIC_LOCATION.rstrip("/") + "/gwc/service/wms"
params = {"service": "WMS", "version": "1.1.1", "request": "GetMap", "layers": "geonode:lab_cdmx_zonas",
          "styles": "", "srs": "EPSG:3857", "bbox": "-20037508.342789244,-20037508.342789244,20037508.342789244,20037508.342789244",
          "width": 256, "height": 256, "format": "image/png", "tiled": "true"}
response = requests.get(url, params=params, headers=headers, timeout=180, allow_redirects=False)
assert response.status_code == 200 and response.content.startswith(bytes([137, 80, 78, 71])), ("tile", response.status_code, response.headers.get("Content-Type"))
etag = response.headers.get("ETag")
cache = response.headers.get("Cache-Control", "").lower()
assert etag and "private" in cache and "no-cache" in cache and "no-store" not in cache, ("cache", bool(etag), cache)
conditional = requests.get(url, params=params, headers={**headers, "If-None-Match": etag}, timeout=180, allow_redirects=False)
assert conditional.status_code == 304 and not conditional.content, ("conditional", conditional.status_code)
denied = requests.get(url, params=params, headers={"Authorization": "Bearer invalid", "If-None-Match": etag}, timeout=120, allow_redirects=False)
assert denied.status_code in (401, 403), ("invalid token", denied.status_code)
print("Verified authorized GWC image, private cache, 304 and denied invalid JWT", flush=True)
