"""GeoNoXT Cloud acceptance probes for an isolated Cloud Run job.

Transaction tests require NOXT_AUDIT_TRANSACTION_TESTS=1. They create only
synthetic resources, roll back database writes, and remove their own media.
GWC requests may populate its tile cache. See README.md for usage.
"""

"""GeoNoXT Cloud acceptance probes. Run with manage.py shell in an isolated Cloud Run job.

Read-only by default. Set NOXT_AUDIT_TRANSACTION_TESTS=1 to enable temporary
database and media writes. The tests roll back database changes and remove their
own generated media. Never use an existing resource as a write target.
"""
import base64
import hashlib
import json
import os
import secrets
import time
import traceback
import uuid
from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
from urllib.parse import parse_qs, quote, urlsplit
import jwt
import requests
from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.models import AnonymousUser
from django.contrib.contenttypes.models import ContentType
from django.db import router, transaction
from django.http import Http404
from django.test import Client, RequestFactory, override_settings
from geonode.base.models import ResourceBase
from geonode.layers.models import Dataset
from geonoxt.media import resource_thumbnail
from geonoxt.oauth import geonode_cloud_access_token_generator
from oauth2_provider.models import get_application_model
from veogeo_geonode_storages import StorageRef, storage_access

def out(name, value):
    print('ISSUE_AUDIT', name, json.dumps(value, default=str), flush=True)

def run(name, fn):
    try:
        out(name, fn())
    except Exception as exc:
        out(name, {'error': type(exc).__name__})
user = get_user_model().objects.get(username=os.getenv('NOXT_AUDIT_USER', 'admin'))
rf = RequestFactory()
req = rf.get('/')
req.user = user
token = geonode_cloud_access_token_generator(req)
headers = {'Authorization': 'Bearer ' + token}

def oidc():
    model = get_application_model()
    assert router.db_for_write(model) in (None, 'default')
    with transaction.atomic():
        try:
            with override_settings(ALLOWED_HOSTS=['testserver']):
                app = model.objects.create(name='Temporary audit ' + uuid.uuid4().hex, user=user, client_type='public', authorization_grant_type='authorization-code', algorithm='RS256', redirect_uris='https://client.example/callback', skip_authorization=True)
                c = Client()
                c.force_login(user)
                verifier = secrets.token_urlsafe(48)
                challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b'=').decode()
                params = {'client_id': app.client_id, 'redirect_uri': 'https://client.example/callback', 'response_type': 'code', 'scope': 'openid read', 'state': 'audit', 'code_challenge': challenge, 'code_challenge_method': 'S256'}
                auth = c.get('/o/authorize/', params, secure=True)
                code = parse_qs(urlsplit(auth.get('Location', '')).query).get('code', [None])[0]
                if not code:
                    return {'authorization': auth.status_code, 'code': False}
                token = c.post('/o/token/', {'grant_type': 'authorization_code', 'client_id': app.client_id, 'redirect_uri': params['redirect_uri'], 'code': code, 'code_verifier': verifier}, secure=True)
                data = token.json()
                refresh = data.get('refresh_token')
                if not refresh:
                    return {'token': token.status_code, 'refresh_present': False, 'keys': sorted(data)}
                renewal = c.post('/o/token/', {'grant_type': 'refresh_token', 'client_id': app.client_id, 'refresh_token': refresh}, secure=True)
                new = renewal.json()
                reuse = c.post('/o/token/', {'grant_type': 'refresh_token', 'client_id': app.client_id, 'refresh_token': refresh}, secure=True)
                return {'authorization': auth.status_code, 'exchange': token.status_code, 'refresh': renewal.status_code, 'new_access': bool(new.get('access_token')) and new.get('access_token') != data.get('access_token'), 'rotated': bool(new.get('refresh_token')) and new.get('refresh_token') != refresh, 'old_rejected': reuse.status_code in (400, 401), 'old_status': reuse.status_code}
        finally:
            transaction.set_rollback(True)

def sld():
    ds = Dataset.objects.filter(name='lab_cdmx_zonas').first()
    if not ds:
        return {'sample': False}
    layer = ds.alternate or ds.name
    root = settings.SITEURL.rstrip('/') + '/gsxt/datasets/' + str(ds.pk) + '/rest/sldservice/'
    url = root + quote(layer, safe=':') + '/classify.json'
    r = requests.get(url, params={'attribute': 'nivel', 'intervals': 3, 'fullSLD': 'true'}, headers={**headers, 'Accept': 'application/json'}, timeout=180, allow_redirects=False)
    body = r.content
    try:
        parsed = r.json()
        structured = isinstance(parsed, (dict, list))
    except Exception:
        structured = False
    result = {'status': r.status_code, 'content_type': r.headers.get('Content-Type', '').split(';')[0], 'structured': structured, 'classify_output': b'StyledLayerDescriptor' in body or b'Rules' in body, 'class_error': b'NoClassDefFoundError' in body or b'Exception' in body}
    r.close()
    return result

def direct():
    from google.auth.transport.requests import Request
    from google.oauth2.id_token import fetch_id_token
    base = 'https://geonoxt-dev-geoserver-{}-346buzolaa-uc.a.run.app'
    cases = {'wms': ('/wms', {'service': 'WMS', 'request': 'GetCapabilities', 'version': '1.1.1'}), 'wfs': ('/wfs', {'service': 'WFS', 'request': 'GetCapabilities', 'version': '2.0.0'}), 'wcs': ('/wcs', {'service': 'WCS', 'request': 'GetCapabilities', 'version': '2.0.1'}), 'wps': ('/wps', {'service': 'WPS', 'request': 'GetCapabilities', 'version': '1.0.0'}), 'gwc': ('/gwc/service/wms', {'service': 'WMS', 'request': 'GetCapabilities', 'version': '1.1.1'}), 'restconfig': ('/rest/about/version.json', {})}

    def check(item):
        name, (path, params) = item
        root = base.format(name)
        try:
            iam = fetch_id_token(Request(), root)
            result = {}
            for label, credential in (('valid', token), ('invalid', 'invalid.jwt.token')):
                with requests.get(root + path, params=params, headers={'X-Serverless-Authorization': 'Bearer ' + iam, 'Authorization': 'Bearer ' + credential}, timeout=(10, 90), stream=True, allow_redirects=False) as r:
                    first = next(r.iter_content(512), b'')
                    result[label] = [r.status_code, r.headers.get('Content-Type', '').split(';')[0], b'ExceptionReport' in first or b'ServiceException' in first]
            return (name, result)
        except Exception as e:
            return (name, {'error': type(e).__name__})
    with ThreadPoolExecutor(max_workers=6) as pool:
        return dict(pool.map(check, cases.items()))

def placement():
    from geonode.upload.handlers.tiles3d.handler import Tiles3DFileHandler
    from geonode.upload.handlers.tiles3d.exceptions import Invalid3DTilesException
    cases = {'local': {'sphere': [1, 2, 3, 10]}, 'region': {'region': [-1, 0.5, -0.9, 0.6, 0, 100]}, 'ecef': {'sphere': [6378137, 0, 0, 10]}, 'transformed': {'box': [0, 0, 0, 10, 0, 0, 0, 10, 0, 0, 0, 10]}}
    result = {}
    for name, volume in cases.items():
        root = {'boundingVolume': volume, 'geometricError': 0}
        if name == 'transformed':
            root['transform'] = [1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, 6378137, 0, 0, 1]
        try:
            Tiles3DFileHandler.validate_3dtile_payload({'asset': {'version': '1.1'}, 'geometricError': 1, 'root': root})
            result[name] = 'accepted'
        except Invalid3DTilesException:
            result[name] = 'rejected'
    return result

def sld_gateway():
    import time
    ds = Dataset.objects.filter(name='lab_cdmx_zonas').first()
    root = settings.GEOSERVER_PUBLIC_LOCATION.rstrip('/')
    layer = quote(ds.alternate or ds.name, safe=':')
    result = {}
    for label, path, params in [('capabilities', '/rest/sldservice/capabilities.json', {}), ('classify', '/rest/sldservice/' + layer + '/classify.json', {'attribute': 'nivel', 'intervals': 3, 'fullSLD': 'true'})]:
        start = __import__('time').monotonic()
        try:
            with requests.get(root + path, params=params, headers={**headers, 'Accept': 'application/json'}, timeout=240, allow_redirects=False) as r:
                body = r.content
                try:
                    json.loads(body)
                    valid_json = True
                except Exception:
                    valid_json = False
                result[label] = {'status': r.status_code, 'json': valid_json, 'class_error': b'NoClassDefFoundError' in body, 'seconds': round(__import__('time').monotonic() - start, 1), 'size': len(body)}
        except Exception as e:
            result[label] = {'error': type(e).__name__}
    return result

def cors():
    root = settings.SITEURL.rstrip('/')
    r = requests.options(root + '/o/token/', headers={'Origin': root, 'Access-Control-Request-Method': 'POST', 'Access-Control-Request-Headers': 'content-type'}, timeout=30, allow_redirects=False)
    return {'status': r.status_code, 'same_origin': True, 'allow_origin_matches': r.headers.get('Access-Control-Allow-Origin') == root}

def jwt_matrix():
    from google.auth.transport.requests import Request
    from google.oauth2.id_token import fetch_id_token
    root = 'https://geonoxt-dev-geoserver-wms-346buzolaa-uc.a.run.app'
    iam = fetch_id_token(Request(), root)
    claims = jwt.decode(token, options={'verify_signature': False})
    key = settings.OAUTH2_PROVIDER['OIDC_RSA_PRIVATE_KEY']
    hdr = jwt.get_unverified_header(token)
    cases = {'at+jwt': token, 'JWT': jwt.encode(claims, key, algorithm='RS256', headers={**hdr, 'typ': 'JWT'}), 'issuer': jwt.encode({**claims, 'iss': 'https://invalid.example/'}, key, algorithm='RS256', headers=hdr), 'audience': jwt.encode({**claims, 'aud': 'invalid-audience'}, key, algorithm='RS256', headers=hdr), 'expired': jwt.encode({**claims, 'exp': int(time.time()) - 120}, key, algorithm='RS256', headers=hdr), 'not_before': jwt.encode({**claims, 'nbf': int(time.time()) + 600}, key, algorithm='RS256', headers=hdr), 'signature': '.'.join(token.split('.')[:2]) + '.' + ('A' if token.split('.')[2][0] != 'A' else 'B') + token.split('.')[2][1:]}

    def check(item):
        label, t = item
        try:
            with requests.get(root + '/wms', params={'service': 'WMS', 'request': 'GetCapabilities', 'version': '1.1.1'}, headers={'X-Serverless-Authorization': 'Bearer ' + iam, 'Authorization': 'Bearer ' + t}, timeout=(10, 60), stream=True, allow_redirects=False) as r:
                first = next(r.iter_content(512), b'')
                return (label, [r.status_code, b'Exception' in first])
        except Exception as e:
            return (label, [type(e).__name__])
    with ThreadPoolExecutor(max_workers=4) as pool:
        return dict(pool.map(check, cases.items()))

def gateway():
    url = settings.GEOSERVER_PUBLIC_LOCATION.rstrip('/') + '/rest/about/version.json'
    with requests.Session() as session:
        with session.get(url, headers=headers, timeout=(10, 120), stream=True, allow_redirects=False) as a:
            first = a.status_code
            cookie = bool(session.cookies)
        with session.get(url, timeout=(10, 120), stream=True, allow_redirects=False) as b:
            second = b.status_code
    with requests.get(url, timeout=(10, 120), stream=True, allow_redirects=False) as c:
        third = c.status_code
    return {'valid': first, 'session_only': second, 'fresh_anonymous': third, 'cookie': cookie}

def printing():
    from geonoxt.gsxt_rest import _print_service_url
    from urllib.parse import urlsplit
    urls = {'configured': _print_service_url('info.json'), 'gateway': settings.GEOSERVER_PUBLIC_LOCATION.rstrip('/') + '/pdf/info.json', 'proxy': settings.SITEURL.rstrip('/') + '/gsxt/pdf/info.json'}

    def check(item):
        label, url = item
        if not url:
            return (label, {'configured': False})
        start = time.monotonic()
        try:
            with requests.get(url, headers=headers, timeout=(10, 95), allow_redirects=False) as r:
                try:
                    data = r.json()
                    layout = isinstance(data, dict) and bool(data.get('layouts'))
                except Exception:
                    layout = False
                return (label, {'status': r.status_code, 'layouts': layout, 'seconds': round(time.monotonic() - start, 1)})
        except Exception as e:
            return (label, {'error': type(e).__name__, 'seconds': round(time.monotonic() - start, 1)})
    with ThreadPoolExecutor(max_workers=3) as pool:
        result = dict(pool.map(check, urls.items()))
    return result

def sequence():
    import re
    from django.db import connection
    with connection.cursor() as c:
        c.execute("SELECT pg_get_serial_sequence('base_resourcebase','id'), MAX(id) FROM base_resourcebase")
        seq, maximum = c.fetchone()
        if not seq or not re.fullmatch('[a-zA-Z0-9_.]+', seq):
            return {'sequence_found': bool(seq)}
        q = '.'.join((connection.ops.quote_name(x) for x in seq.split('.')))
        c.execute('SELECT last_value, is_called FROM ' + q)
        last, called = c.fetchone()
        return {'sequence_found': True, 'last_value': last, 'max_id': maximum, 'is_called': called, 'behind': last < maximum}

def thumbnails():
    from PIL import Image, ImageDraw
    key = uuid.uuid4().hex
    refs = []
    stage = 'begin'

    def picture(color):
        im = Image.new('RGB', (320, 180), 'white')
        ImageDraw.Draw(im).rectangle((10, 10, 300, 160), fill=color)
        b = BytesIO()
        im.save(b, format='PNG')
        return b.getvalue()

    def response(obj, who, etag=None):
        r = rf.get('/', **{'HTTP_IF_NONE_MATCH': etag} if etag else {})
        r.user = who
        try:
            res = resource_thumbnail(r, obj.pk)
            data = {'status': res.status_code, 'etag': res.get('ETag'), 'cache': res.get('Cache-Control'), 'vary': res.get('Vary')}
            if getattr(res, 'file_to_stream', None):
                res.file_to_stream.close()
            return data
        except Http404:
            return {'status': 404}
    try:
        with transaction.atomic():
            try:
                stage = 'create'
                obj = ResourceBase(title='Temporary audit ' + key, uuid=str(uuid.uuid4()), owner=user, resource_type='resourcebase', polymorphic_ctype=ContentType.objects.get_for_model(ResourceBase))
                ResourceBase.objects.bulk_create([obj])
                stage = 'first-save'
                obj.save_thumbnail('audit-' + key + '-a.png', picture('#216b72'))
                obj.refresh_from_db()
                if not obj.thumbnail_path:
                    return {'stage': stage, 'saved': False}
                refs.append(StorageRef('media', obj.thumbnail_path))
                stage = 'first-read'
                first = response(obj, user)
                cached = response(obj, user, first['etag'])
                denied = response(obj, AnonymousUser())
                stage = 'regenerate'
                obj.save_thumbnail('audit-' + key + '-b.png', picture('#d18545'))
                obj.refresh_from_db()
                if obj.thumbnail_path:
                    refs.append(StorageRef('media', obj.thumbnail_path))
                changed = response(obj, user, first.get('etag'))
                fresh = response(obj, user, changed.get('etag'))
                oldpath = obj.thumbnail_path
                stage = 'invalid'
                try:
                    obj.save_thumbnail('audit-' + key + '-bad.png', b'invalid image data')
                    failure_reported = False
                except Exception as exc:
                    failure_reported = True
                obj.refresh_from_db()
                return {'first': first['status'], 'conditional': cached['status'], 'anonymous': denied['status'], 'changed': changed['status'], 'etag_changed': first.get('etag') != changed.get('etag'), 'fresh': fresh['status'], 'cache': first.get('cache'), 'vary': first.get('vary'), 'failure_reported': failure_reported, 'failure_preserved_thumbnail': obj.thumbnail_path == oldpath and response(obj, user)['status'] == 200}
            except Exception as e:
                return {'stage': stage, 'error': type(e).__name__, 'sqlstate': getattr(e.__cause__, 'sqlstate', None), 'column': getattr(getattr(e.__cause__, 'diag', None), 'column_name', None), 'constraint': getattr(getattr(e.__cause__, 'diag', None), 'constraint_name', None), 'frames': [[os.path.basename(f.filename), f.name, f.lineno] for f in traceback.extract_tb(e.__traceback__)[-5:]]}
            finally:
                transaction.set_rollback(True)
    finally:
        for ref in refs:
            if 'audit-' + key in ref.name:
                try:
                    if storage_access.exists(ref):
                        storage_access.delete(ref)
                except Exception:
                    out('thumbnail-cleanup', {'failed': True})

def style():
    from geonode.layers.models import Dataset
    from urllib.parse import quote
    ds = Dataset.objects.filter(name='lab_cdmx_zonas').first()
    if not ds or not ds.default_style:
        return {'sample': False}
    url = settings.SITEURL.rstrip('/') + '/gsxt/datasets/' + str(ds.pk) + '/rest/styles/' + quote(ds.default_style.name, safe=':') + '.sld'
    with requests.get(url, headers={**headers, 'Accept': 'application/vnd.ogc.sld+xml'}, timeout=100, allow_redirects=False) as r:
        return {'status': r.status_code, 'sld': b'StyledLayerDescriptor' in r.content, 'type': r.headers.get('Content-Type', '').split(';')[0]}

def cache():
    from google.auth.transport.requests import Request
    from google.oauth2.id_token import fetch_id_token
    ds = Dataset.objects.filter(name='lab_cdmx_zonas').first()
    if not ds:
        return {'sample': False}
    root = 'https://geonoxt-dev-geoserver-gwc-346buzolaa-uc.a.run.app'
    iam = fetch_id_token(Request(), root)
    h = {**headers, 'X-Serverless-Authorization': 'Bearer ' + iam}
    params = {'service': 'WMS', 'version': '1.1.1', 'request': 'GetMap',
              'layers': ds.alternate or ds.name, 'styles': '', 'srs': 'EPSG:3857',
              'bbox': '-20037508.342789244,-20037508.342789244,20037508.342789244,20037508.342789244',
              'width': 256, 'height': 256, 'format': 'image/png', 'tiled': 'true'}
    result = []
    etag = None
    for i in range(2):
        request_headers = dict(h)
        if i and etag:
            request_headers['If-None-Match'] = etag
        with requests.get(root + '/gwc/service/wms', params=params, headers=request_headers,
                          timeout=120, allow_redirects=False, stream=True) as r:
            first = next(r.iter_content(32), b'')
            etag = r.headers.get('ETag')
            result.append({'status': r.status_code, 'png': first.startswith(b'\\x89PNG'),
                           'etag': bool(etag), 'cache': r.headers.get('Cache-Control'),
                           'gwc': r.headers.get('geowebcache-cache-result')})
    return result

def preflight():
    root = settings.GEOSERVER_PUBLIC_LOCATION.rstrip('/')
    with requests.options(root + '/wps', headers={'Origin': settings.SITEURL.rstrip('/'), 'Access-Control-Request-Method': 'POST', 'Access-Control-Request-Headers': 'authorization,content-type'}, timeout=60, allow_redirects=False) as r:
        return {'status': r.status_code, 'origin_allowed': r.headers.get('Access-Control-Allow-Origin') in ('*', settings.SITEURL.rstrip('/')), 'authorization_allowed': 'authorization' in r.headers.get('Access-Control-Allow-Headers', '').lower()}
if __name__ == '__main__':
    for name, fn in [('placement', placement), ('oidc-cors', cors), ('sld-gateway', sld_gateway), ('sld-classify', sld), ('direct-services', direct), ('jwt-matrix', jwt_matrix), ('gateway-session', gateway), ('print-diagnostic', printing), ('sequence-read-only', sequence), ('style-read', style), ('gwc-cache', cache), ('cors-wps', preflight)]:
        run(name, fn)
    if os.getenv('NOXT_AUDIT_TRANSACTION_TESTS') == '1':
        run('oidc-refresh', oidc)
        run('thumbnails', thumbnails)
    out('done', True)
