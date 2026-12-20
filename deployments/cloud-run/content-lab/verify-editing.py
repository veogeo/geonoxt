"""Exercise WFS-T and scoped style editing on uniquely named synthetic data."""
import uuid
import xml.etree.ElementTree as ET
from xml.sax.saxutils import escape
import requests
from django.conf import settings
from django.contrib.auth import get_user_model
from django.test import RequestFactory
from geonode.layers.models import Dataset, Style
from geonoxt.oauth import geonode_cloud_access_token_generator

r = RequestFactory().get("/")
r.user = get_user_model().objects.get(username="admin", is_active=True)
headers = {"Authorization": "Bearer " + geonode_cloud_access_token_generator(r)}
base = settings.GEOSERVER_PUBLIC_LOCATION.rstrip("/")
wfs = base + "/wfs"
dataset = Dataset.objects.get(name="lab_cdmx_zonas")
site = settings.SITEURL.rstrip("/")
marker = "noxt-test-" + uuid.uuid4().hex
schema = requests.get(wfs, headers=headers, params={"service":"WFS","version":"1.1.0",
    "request":"DescribeFeatureType","typeName":"geonode:lab_cdmx_zonas"}, timeout=180)
schema.raise_for_status()
namespace = ET.fromstring(schema.content).attrib["targetNamespace"]
def query():
    res = requests.get(wfs, headers=headers, params={"service":"WFS","version":"1.1.0",
        "request":"GetFeature","typeName":"geonode:lab_cdmx_zonas","outputFormat":"application/json",
        "CQL_FILTER":"nombre = '" + marker + "'"}, timeout=180)
    res.raise_for_status()
    return res.json()["features"]
def transaction(operation, expected):
    body = ('<wfs:Transaction service="WFS" version="1.1.0" xmlns:wfs="http://www.opengis.net/wfs" '
        'xmlns:ogc="http://www.opengis.net/ogc" xmlns:geonode="' + escape(namespace) + '">' +
        operation + '</wfs:Transaction>')
    res = requests.post(wfs, data=body.encode(), headers={**headers,"Content-Type":"text/xml"}, timeout=180)
    res.raise_for_status()
    root = ET.fromstring(res.content)
    counts = [int(e.text) for e in root.iter() if e.tag.rsplit("}",1)[-1] == expected]
    assert counts == [1], ("WFS transaction", expected, counts, root.tag)
filter_xml = ('<ogc:Filter><ogc:PropertyIsEqualTo><ogc:PropertyName>nombre</ogc:PropertyName>'
    '<ogc:Literal>' + marker + '</ogc:Literal></ogc:PropertyIsEqualTo></ogc:Filter>')
assert not query(), "Test marker already exists"
print("EDIT_TEST_MARKER", marker, flush=True)
try:
    transaction('<wfs:Insert><geonode:lab_cdmx_zonas><geonode:nombre>' + marker +
        '</geonode:nombre><geonode:nivel>1</geonode:nivel><geonode:escenario>sintetico</geonode:escenario>'
        '</geonode:lab_cdmx_zonas></wfs:Insert>', "totalInserted")
    transaction('<wfs:Update typeName="geonode:lab_cdmx_zonas"><wfs:Property><wfs:Name>nivel</wfs:Name>'
        '<wfs:Value>2</wfs:Value></wfs:Property>' + filter_xml + '</wfs:Update>', "totalUpdated")
    found = query()
    assert len(found) == 1 and found[0]["properties"]["nivel"] == 2, "Updated feature not visible"
finally:
    if query():
        transaction('<wfs:Delete typeName="geonode:lab_cdmx_zonas">' + filter_xml + '</wfs:Delete>', "totalDeleted")
    assert not query(), "Temporary feature cleanup failed"
print("Verified WFS-T insert, update, read and deletion of one uniquely marked synthetic feature", flush=True)

name = "noxt_probe_ms_" + uuid.uuid4().hex
assert not Style.objects.filter(name=name).exists()
url = site + "/gsxt/datasets/" + str(dataset.pk) + "/rest/workspaces/" + dataset.workspace + "/styles"
sld = ('<?xml version="1.0" encoding="UTF-8"?><StyledLayerDescriptor version="1.0.0" '
    'xmlns="http://www.opengis.net/sld"><NamedLayer><Name>' + name + '</Name><UserStyle>'
    '<Title>Probe A</Title><FeatureTypeStyle><Rule><PolygonSymbolizer><Fill><CssParameter name="fill">'
    '#123456</CssParameter></Fill></PolygonSymbolizer></Rule></FeatureTypeStyle></UserStyle>'
    '</NamedLayer></StyledLayerDescriptor>')
h = {**headers, "Content-Type":"application/vnd.ogc.sld+xml"}
created = False
print("STYLE_TEST_MARKER", name, flush=True)
try:
    created = True
    res = requests.post(url, params={"name":name}, data=sld.encode(), headers=h, timeout=180)
    assert res.status_code in (200,201), ("Style create",res.status_code)
    item = url + "/" + name
    res = requests.get(item + ".sld", headers=headers, timeout=180)
    res.raise_for_status()
    assert b"Probe A" in res.content, "Created style missing"
    res = requests.put(item, data=sld.replace("Probe A","Probe B").encode(), headers=h, timeout=180)
    assert res.status_code in (200,201), ("Style update",res.status_code)
    res = requests.get(item + ".sld", headers=headers, timeout=180)
    res.raise_for_status()
    assert b"Probe B" in res.content, "Updated style missing"
finally:
    if created:
        res = requests.delete(url + "/" + name, headers=headers, timeout=180)
        assert res.status_code in (200,204,404), ("Style cleanup",res.status_code)
        Style.objects.filter(name=name, workspace=dataset.workspace).delete()
print("Verified scoped style creation, read, update and deletion through GSXT", flush=True)
