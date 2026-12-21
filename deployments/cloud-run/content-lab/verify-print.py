"""Verify a real MapFish PDF response through the deployed GeoNoXT route."""
import requests
import time
from django.conf import settings
from django.contrib.auth import get_user_model
from django.test import RequestFactory
from geonoxt.oauth import geonode_cloud_access_token_generator

request = RequestFactory().get("/")
request.user = get_user_model().objects.get(username="admin", is_active=True)
headers = {"Authorization": "Bearer " + geonode_cloud_access_token_generator(request)}
root = settings.SITEURL.rstrip("/") + "/gsxt/pdf"
# Cloud Run can accept requests before the restarted printing service is ready.
# Retry only transient gateway failures and connection errors, within a budget.
deadline = time.monotonic() + 300
delay = 3
while True:
    try:
        response = requests.get(root + "/info.json", headers=headers, timeout=(10, 45))
    except (requests.ConnectionError, requests.Timeout):
        if time.monotonic() >= deadline:
            raise
    else:
        if response.status_code not in (502, 503, 504):
            with response:
                response.raise_for_status()
                layouts = response.json()["layouts"]
            break
        status = response.status_code
        response.close()
        if time.monotonic() >= deadline:
            raise RuntimeError("Printing service not ready: HTTP " + str(status))
        print("Printing service warming up", status, flush=True)
    time.sleep(min(delay, max(0, deadline - time.monotonic())))
    delay = min(delay * 2, 20)
assert layouts, "No printing layouts"
for layout in layouts:
    spec = {
        "mapTitle": "Prueba de impresión", "comment": "Datos sintéticos",
        "layout": layout["name"], "srs": "EPSG:4326", "units": "degrees", "dpi": 75,
        "pages": [{"center": [-99.15, 19.4], "scale": 100000, "rotation": 0,
                   "mapTitle": "Prueba de impresión", "comment": "Datos sintéticos"}],
        "data": [{"id": 1, "name": "Punto de prueba", "nameBackgroundColor": "#ffffff",
                  "nameBorderColor": "#237b85", "icon": "point"}],
        "layers": [{"type": "Vector", "styles": {"1": {"fillColor": "#237b85"}},
                    "styleProperty": "_style", "geoJson": {"type": "FeatureCollection",
                    "features": [{"type": "Feature", "geometry": {"type": "Point",
                    "coordinates": [-99.15, 19.4]}, "properties": {"_style": 1}}]}}],
    }
    with requests.post(root + "/print.pdf", json=spec, headers=headers, timeout=(10, 180),
                       allow_redirects=False, stream=True) as response:
        first = next(response.iter_content(16), b"")
        assert response.status_code == 200, ("print status", response.status_code)
        assert response.headers.get("Content-Type", "").split(";")[0] == "application/pdf"
        assert first.startswith(b"%PDF"), "Response is not a PDF"
    print("Verified PDF layout", layout["name"], flush=True)
