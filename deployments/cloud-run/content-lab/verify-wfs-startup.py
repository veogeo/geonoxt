"""Wait for the deployed WFS schema after a clean Cloud Run revision starts."""
import time
import xml.etree.ElementTree as ET
import requests
from django.conf import settings
from django.contrib.auth import get_user_model
from django.test import RequestFactory
from geonoxt.oauth import geonode_cloud_access_token_generator

request = RequestFactory().get('/')
request.user = get_user_model().objects.get(username='admin', is_active=True)
headers = {'Authorization': 'Bearer ' + geonode_cloud_access_token_generator(request)}
url = settings.GEOSERVER_PUBLIC_LOCATION.rstrip('/') + '/wfs'
params = {'service': 'WFS', 'version': '1.1.0', 'request': 'DescribeFeatureType',
          'typeName': 'geonode:lab_cdmx_zonas'}
deadline = time.monotonic() + 300
consecutive = 0
delay = 2
while time.monotonic() < deadline:
    try:
        with requests.get(url, params=params, headers=headers, timeout=(10, 45), allow_redirects=False) as response:
            status = response.status_code
            if status in (401, 403):
                response.raise_for_status()
            if status == 200:
                try:
                    root = ET.fromstring(response.content)
                    valid = root.tag == '{http://www.w3.org/2001/XMLSchema}schema' and bool(root.get('targetNamespace'))
                except ET.ParseError:
                    valid = False
                consecutive = consecutive + 1 if valid else 0
            elif status in (500, 502, 503, 504):
                consecutive = 0
            else:
                raise RuntimeError('Unexpected WFS readiness status ' + str(status))
            print('WFS_READINESS', status, 'consecutive', consecutive, flush=True)
            if consecutive >= 3:
                break
    except (requests.ConnectionError, requests.Timeout) as exc:
        consecutive = 0
        print('WFS_READINESS', type(exc).__name__, flush=True)
    time.sleep(min(delay, max(0, deadline - time.monotonic())))
    delay = min(delay * 2, 10)
else:
    raise RuntimeError('WFS schema did not stabilize within the startup budget')
print('WFS_READINESS_COMPLETE', flush=True)
