"""Diagnóstico de estilos, teselas e impresión para la revisión Cloud Run."""
import json, time
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import quote
from django.conf import settings
from django.contrib.auth import get_user_model
from django.test import RequestFactory
from geonode.layers.models import Dataset
from geonoxt.oauth import geonode_cloud_access_token_generator
from google.auth.transport.requests import Request
from google.oauth2.id_token import fetch_id_token
import requests

def out(k, v):
    print('ISSUE_AUDIT', k, json.dumps(v, default=str), flush=True)
u = get_user_model().objects.get(username='admin')
req = RequestFactory().get('/')
req.user = u
token = geonode_cloud_access_token_generator(req)
h = {'Authorization': 'Bearer ' + token}
ds = Dataset.objects.get(name='lab_cdmx_zonas')

def styles():
    base = settings.SITEURL.rstrip('/') + '/gsxt/datasets/' + str(ds.pk) + '/rest/styles/' + quote(ds.default_style.name, safe=':')
    result = {}
    for suffix, accept in [('.sld', '*/*'), ('.sld', 'application/json'), ('.sld', 'application/vnd.ogc.sld+xml'), ('.xml', '*/*'), ('.json', 'application/json')]:
        try:
            with requests.get(base + suffix, headers={**h, 'Accept': accept}, timeout=90, allow_redirects=False) as r:
                result[suffix + ':' + accept] = {'status': r.status_code, 'sld': b'StyledLayerDescriptor' in r.content, 'type': r.headers.get('Content-Type', '').split(';')[0]}
        except Exception as e:
            result[suffix + ':' + accept] = {'error': type(e).__name__}
    return result

def gwc():
    root = 'https://geonoxt-dev-geoserver-gwc-346buzolaa-uc.a.run.app'
    iam = fetch_id_token(Request(), root)
    headers = {**h, 'X-Serverless-Authorization': 'Bearer ' + iam}
    params = {'service': 'WMS', 'version': '1.1.1', 'request': 'GetMap', 'layers': ds.alternate or ds.name, 'styles': '', 'srs': 'EPSG:3857', 'bbox': '-20037508.342789244,-20037508.342789244,20037508.342789244,20037508.342789244', 'width': 256, 'height': 256, 'format': 'image/png', 'tiled': 'true'}
    result = []
    for i in range(2):
        try:
            with requests.get(root + '/gwc/service/wms', params=params, headers=headers, timeout=120, stream=True, allow_redirects=False) as r:
                b = next(r.iter_content(256), b'')
                result.append({'status': r.status_code, 'png': b.startswith(b'\x89PNG'), 'etag': bool(r.headers.get('ETag')), 'cache': r.headers.get('Cache-Control'), 'gwc': r.headers.get('geowebcache-cache-result')})
        except Exception as e:
            result.append({'error': type(e).__name__})
    return result

def printing():
    from geonoxt.gsxt_rest import _print_service_url
    root = settings.SITEURL.rstrip('/') + '/gsxt/pdf/'
    spec = {'layout': 'A4 landscape', 'srs': 'EPSG:4326', 'units': 'degrees', 'dpi': 72, 'pages': [{'center': [-99.15, 19.4], 'scale': 100000, 'rotation': 0}], 'layers': [{'type': 'Vector', 'styles': {'1': {'fillColor': '#237b85'}}, 'styleProperty': '_style', 'geoJson': {'type': 'FeatureCollection', 'features': [{'type': 'Feature', 'geometry': {'type': 'Point', 'coordinates': [-99.15, 19.4]}, 'properties': {'_style': 1}}]}}]}
    results = {}
    for name, url in [('proxy', root + 'print.pdf'), ('upstream', _print_service_url('print.pdf'))]:
        try:
            with requests.post(url, json=spec, headers=h, timeout=(10, 150), allow_redirects=False, stream=True) as r:
                b = next(r.iter_content(256), b'')
                lower = b.lower()
                results[name] = {'status': r.status_code, 'pdf': b.startswith(b'%PDF'), 'not_found': b'not found' in lower, 'type': r.headers.get('Content-Type', '').split(';')[0]}
        except Exception as e:
            results[name] = {'error': type(e).__name__}
    return results
for name, fn in [('style-negotiation', styles), ('gwc-direct-tiles', gwc), ('print-pdf', printing)]:
    try:
        out(name, fn())
    except Exception as e:
        out(name, {'error': type(e).__name__})
out('done', True)
