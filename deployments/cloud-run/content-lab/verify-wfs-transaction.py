"""Verify WFS-T authorization and QName handling without modifying a feature."""
import secrets
import xml.etree.ElementTree as ET
from xml.sax.saxutils import quoteattr

import requests
from django.conf import settings
from django.contrib.auth import get_user_model
from django.test import RequestFactory
from geonoxt.oauth import geonode_cloud_access_token_generator

request = RequestFactory().get("/")
request.user = get_user_model().objects.get(username="admin", is_active=True)
headers = {"Authorization": "Bearer " + geonode_cloud_access_token_generator(request)}
url = settings.GEOSERVER_PUBLIC_LOCATION.rstrip("/") + "/wfs"
schema = requests.get(url, headers=headers, params={"service": "WFS", "version": "1.1.0",
    "request": "DescribeFeatureType", "typeName": "geonode:lab_cdmx_zonas"}, timeout=180)
schema.raise_for_status()
namespace = ET.fromstring(schema.content).attrib["targetNamespace"]
feature = "lab_cdmx_zonas.noxt-probe-" + secrets.token_hex(16)
body = (
    '<wfs:Transaction service="WFS" version="1.1.0" xmlns:wfs="http://www.opengis.net/wfs" '
    'xmlns:ogc="http://www.opengis.net/ogc" xmlns:geonode=' + quoteattr(namespace) + ' '
    'xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance" '
    'xsi:schemaLocation="http://www.opengis.net/wfs http://schemas.opengis.net/wfs/1.1.0/wfs.xsd">'
    '<wfs:Update typeName="geonode:lab_cdmx_zonas"><wfs:Property><wfs:Name>nivel</wfs:Name>'
    '<wfs:Value>0</wfs:Value></wfs:Property><ogc:Filter><ogc:FeatureId fid=' + quoteattr(feature) +
    '/></ogc:Filter></wfs:Update></wfs:Transaction>'
)
response = requests.post(url, data=body.encode(), headers={**headers, "Content-Type": "text/xml"},
                         timeout=180, allow_redirects=False)
assert response.status_code == 200, ("WFS-T", response.status_code)
root = ET.fromstring(response.content)
counts = [el.text for el in root.iter() if el.tag.rsplit("}", 1)[-1] == "totalUpdated"]
assert counts == ["0"], ("WFS-T result", counts, root.tag)
denied = requests.post(url, data=body.encode(), headers={"Authorization": "Bearer invalid", "Content-Type": "text/xml"},
                       timeout=180, allow_redirects=False)
assert denied.status_code in (401, 403), ("Invalid JWT", denied.status_code)
print("Verified WFS-T QName, schema and authorization using a nonexistent feature", flush=True)
