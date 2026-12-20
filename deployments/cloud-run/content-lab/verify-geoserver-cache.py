"""Verify tiled WMS and WMTS cache revalidation through the authorized gateway."""
import xml.etree.ElementTree as ET

import requests
from django.conf import settings
from django.contrib.auth import get_user_model
from django.test import RequestFactory
from geonoxt.oauth import geonode_cloud_access_token_generator

request = RequestFactory().get("/")
request.user = get_user_model().objects.get(username="admin", is_active=True)
headers = {"Authorization": "Bearer " + geonode_cloud_access_token_generator(request)}
root = settings.GEOSERVER_PUBLIC_LOCATION.rstrip("/")
signature = bytes([137, 80, 78, 71])


def verify(url, params, label):
    with requests.get(url, params=params, headers=headers, timeout=180, allow_redirects=False, stream=True) as response:
        assert response.status_code == 200, (label, response.status_code)
        assert next(response.iter_content(16), b"").startswith(signature), (label, "not PNG")
        etag = response.headers.get("ETag")
        cache = response.headers.get("Cache-Control", "").lower()
        assert etag and "private" in cache and "no-cache" in cache and "no-store" not in cache, (label, bool(etag), cache)
    with requests.get(url, params=params, headers={**headers, "If-None-Match": etag}, timeout=180, allow_redirects=False) as response:
        assert response.status_code == 304 and not response.content, (label, "conditional", response.status_code)
    with requests.get(url, params=params, headers={"Authorization": "Bearer invalid", "If-None-Match": etag},
                      timeout=120, allow_redirects=False) as response:
        assert response.status_code in (401, 403), (label, "invalid token", response.status_code)
    print("Verified", label, "200, 304 and denied invalid JWT", flush=True)


verify(root + "/ows", {"service": "WMS", "version": "1.1.1", "request": "GetMap",
       "layers": "geonode:lab_cdmx_zonas", "styles": "", "srs": "EPSG:3857",
       "bbox": "-20037508.342789244,-20037508.342789244,20037508.342789244,20037508.342789244",
       "width": 256, "height": 256, "format": "image/png", "tiled": "true"}, "WMS")


def child(element, tag):
    return next((x for x in element if x.tag.split("}")[-1] == tag), None)


def value(element, tag):
    item = child(element, tag)
    return item.text if item is not None else None


url = root + "/gwc/service/wmts"
with requests.get(url, params={"SERVICE": "WMTS", "REQUEST": "GetCapabilities", "VERSION": "1.0.0"},
                  headers=headers, timeout=90) as response:
    response.raise_for_status()
    contents = child(ET.fromstring(response.content), "Contents")
layer = next(x for x in contents if x.tag.split("}")[-1] == "Layer" and
             (value(x, "Identifier") or "").endswith("lab_cdmx_zonas"))
matrixset = value(child(layer, "TileMatrixSetLink"), "TileMatrixSet")
matrix = next(x for x in contents if x.tag.split("}")[-1] == "TileMatrixSet" and value(x, "Identifier") == matrixset)
verify(url, {"SERVICE": "WMTS", "REQUEST": "GetTile", "VERSION": "1.0.0", "LAYER": value(layer, "Identifier"),
             "STYLE": value(child(layer, "Style"), "Identifier") or "default", "FORMAT": value(layer, "Format") or "image/png",
             "TILEMATRIXSET": matrixset, "TILEMATRIX": value(child(matrix, "TileMatrix"), "Identifier"),
             "TILEROW": "0", "TILECOL": "0"}, "WMTS")
