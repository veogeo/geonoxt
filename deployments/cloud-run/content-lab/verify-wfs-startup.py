"""Wait for WFS schema and actual feature reads after a clean Cloud Run rollout."""
import time
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
import requests
from django.conf import settings
from django.contrib.auth import get_user_model
from django.test import RequestFactory
from geonoxt.oauth import geonode_cloud_access_token_generator

request = RequestFactory().get("/")
request.user = get_user_model().objects.get(username="admin", is_active=True)
headers = {"Authorization": "Bearer " + geonode_cloud_access_token_generator(request)}
url = settings.GEOSERVER_PUBLIC_LOCATION.rstrip("/") + "/wfs"
deadline = time.monotonic() + 300

def probe(params, feature=False):
    try:
        with requests.get(url, params=params, headers=headers, timeout=(10, 45), allow_redirects=False) as response:
            status = response.status_code
            if status in (401, 403):
                raise RuntimeError("WFS readiness authorization failed: " + str(status))
            if status in (500, 502, 503, 504):
                return False
            if status != 200:
                raise RuntimeError("Unexpected WFS readiness status: " + str(status))
            if feature:
                try:
                    data = response.json()
                    return data.get("type") == "FeatureCollection" and bool(data.get("features"))
                except (ValueError, AttributeError):
                    return False
            try:
                root = ET.fromstring(response.content)
                return root.tag == "{http://www.w3.org/2001/XMLSchema}schema" and bool(root.get("targetNamespace"))
            except ET.ParseError:
                return False
    except (requests.ConnectionError, requests.Timeout) as exc:
        print("WFS_READINESS", type(exc).__name__, flush=True)
        return False

schema = {"service": "WFS", "version": "1.1.0", "request": "DescribeFeatureType",
          "typeName": "geonode:lab_cdmx_zonas"}
features = {"service": "WFS", "version": "2.0.0", "request": "GetFeature",
            "typeNames": "geonode:lab_cdmx_zonas", "count": 1, "outputFormat": "application/geo+json"}
consecutive = 0
delay = 2
with ThreadPoolExecutor(max_workers=3) as pool:
    while time.monotonic() < deadline:
        schema_ok = probe(schema)
        reads = list(pool.map(lambda _: probe(features, True), range(3))) if schema_ok else []
        consecutive = consecutive + 1 if schema_ok and len(reads) == 3 and all(reads) else 0
        print("WFS_READINESS", "schema", schema_ok, "feature_reads", sum(reads),
              "consecutive", consecutive, flush=True)
        if consecutive >= 3:
            break
        time.sleep(min(delay, max(0, deadline - time.monotonic())))
        delay = min(delay * 2, 10)
    else:
        raise RuntimeError("WFS schema and feature reads did not stabilize within the startup budget")
print("WFS_READINESS_COMPLETE", flush=True)
