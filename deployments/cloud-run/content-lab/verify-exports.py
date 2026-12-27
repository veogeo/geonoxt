"""Exercise small exports of the synthetic lab layer inside Cloud Run."""
from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from xml.sax.saxutils import escape
import sqlite3
import time
import xml.etree.ElementTree as ET
import requests
from django.conf import settings
from django.contrib.auth import get_user_model
from django.test import RequestFactory
from geonoxt.oauth import geonode_cloud_access_token_generator

request=RequestFactory().get("/")
request.user=get_user_model().objects.get(username="admin")
headers={"Authorization":"Bearer "+geonode_cloud_access_token_generator(request)}
url=settings.GEOSERVER_PUBLIC_LOCATION.rstrip("/")+"/ows"
layer="geonode:lab_cdmx_zonas"

def exception_detail(data):
    """Return OGC exception text for classification, without logging response bodies."""
    try:
        root=ET.fromstring(data)
    except ET.ParseError:
        return ""
    return " ".join((node.text or "") for node in root.iter()
                    if node.tag.rsplit("}",1)[-1] in ("ExceptionText","ServiceException"))

def check_wfs(fmt):
    for attempt in range(1,4):
        try:
            response=requests.get(url,headers=headers,params={
                "service":"WFS","version":"2.0.0","request":"GetFeature",
                "typeNames":layer,"count":1,"outputFormat":fmt},
                timeout=240,allow_redirects=False)
            ct=response.headers.get("Content-Type","")
            data=response.content
            error=(b"ExceptionReport" in data[:1000] or b"ServiceException" in data[:1000])
            ok=response.status_code==200 and bool(data) and not error and "text/html" not in ct.lower()
            detail=exception_detail(data) if error or response.status_code!=200 else ""
            transient=(response.status_code in (502,503,504) or
                       (response.status_code in (200,400,500) and any(
                           marker in detail.lower() for marker in
                           ("jdbc", "hikaripool", "connection is not available",
                            "failed to obtain jdbc", "pgconfig"))))
            if not ok and transient and attempt<3:
                print("EXPORT_WFS_RETRY",fmt,"status",response.status_code,"attempt",attempt,flush=True)
                time.sleep(attempt)
                continue
            print("EXPORT_WFS",fmt,response.status_code,ct,len(data),"OK" if ok else "FAIL",
                  "attempts",attempt,"catalog_connection_error",
                  any(marker in detail.lower() for marker in ("jdbc","hikaripool","pgconfig")),flush=True)
            return ok
        except requests.RequestException as e:
            if attempt<3 and isinstance(e,(requests.Timeout,requests.ConnectionError)):
                print("EXPORT_WFS_RETRY",fmt,type(e).__name__,"attempt",attempt,flush=True)
                time.sleep(attempt)
                continue
            print("EXPORT_WFS",fmt,type(e).__name__,"FAIL",flush=True)
            return False

def check_gpkg():
    mime="application/geopackage+sqlite3"
    inputs={"layerName":layer,"outputFormat":mime,"resultFormat":mime}
    items="".join("<wps:Input><ows:Identifier>"+k+"</ows:Identifier><wps:Data><wps:LiteralData>"+
                  escape(v)+"</wps:LiteralData></wps:Data></wps:Input>" for k,v in inputs.items())
    body=('<?xml version="1.0" encoding="UTF-8"?>'
          '<wps:Execute service="WPS" version="1.0.0" xmlns:wps="http://www.opengis.net/wps/1.0.0" '
          'xmlns:ows="http://www.opengis.net/ows/1.1"><ows:Identifier>gs:Download</ows:Identifier>'
          '<wps:DataInputs>'+items+'</wps:DataInputs><wps:ResponseForm>'
          '<wps:RawDataOutput mimeType="'+mime+'"><ows:Identifier>result</ows:Identifier>'
          '</wps:RawDataOutput></wps:ResponseForm></wps:Execute>')
    try:
        response=requests.post(url,data=body.encode(),headers={**headers,"Content-Type":"text/xml"},
                               timeout=300,allow_redirects=False)
        data=response.content
        valid=response.status_code==200 and data.startswith(b"SQLite format 3\x00")
        if valid:
            with TemporaryDirectory() as tmp:
                path=Path(tmp)/"test.gpkg"
                path.write_bytes(data)
                with sqlite3.connect(path) as db:
                    tables=db.execute("SELECT table_name FROM gpkg_contents").fetchall()
                    valid=bool(tables)
        print("EXPORT_GPKG",response.status_code,response.headers.get("Content-Type",""),len(data),"OK" if valid else "FAIL",flush=True)
        return valid
    except (requests.RequestException, OSError, sqlite3.Error) as exc:
        print("EXPORT_GPKG",type(exc).__name__,"FAIL",flush=True)
        return False

formats=["application/geo+json","SHAPE-ZIP","csv","text/xml; subtype=gml/2.1.2","gml3","gml32",
         "DXF","DXF-ZIP","application/flatgeobuf","geoparquet",
         "application/vnd.apache.arrow.stream","application/vnd.ogc.fg+json","KMZ","excel","excel2007"]
with ThreadPoolExecutor(max_workers=3) as pool:
    results=list(pool.map(check_wfs,formats))
gpkg=check_gpkg()
if not all(results) or not gpkg:
    # Cloud Run task status exposes the process exit code even when the
    # deployment identity cannot read Cloud Logging. Encode the first failure.
    first_failure=next((index for index,ok in enumerate(results,1) if not ok),16)
    raise SystemExit(first_failure)
print("EXPORT_COMPLETE",flush=True)
