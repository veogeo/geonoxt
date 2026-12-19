"""Idempotent synthetic CDMX resilience demonstration. Run in GeoNoXT Django."""
import json
import time
from copy import deepcopy
from django.conf import settings
from django.db import transaction
from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client
from django.urls import reverse
from geonode.layers.models import Dataset
from geonode.maps.models import Map, MapLayer
from geonode.geoapps.models import GeoApp
from geonode.documents.models import Document
from geonode.assets.utils import create_asset_and_link

owner = get_user_model().objects.get(username="admin")
client = Client()
client.force_login(owner)
prefix = "Laboratorio CDMX | "
description = "Ejemplo didáctico con datos sintéticos; no representa riesgos ni ubicaciones oficiales."

def log(*args):
    print("CONTENT_LAB", *args, flush=True)

def geojson(kind):
    features = []
    for i in range(6):
        x, y = -99.23 + (i % 3) * .055, 19.35 + (i // 3) * .06
        if kind == "zonas":
            geometry = {"type": "Polygon", "coordinates": [[[x,y],[x+.045,y],[x+.045,y+.05],[x,y+.05],[x,y]]]}
        else:
            geometry = {"type": "Point", "coordinates": [x+.022, y+.025]}
        features.append({"type":"Feature", "geometry":geometry, "properties":{
            "nombre": ("Zona " if kind == "zonas" else "Estación ") + str(i+1),
            "nivel": i % 3 + 1, "escenario": "sintetico"}})
    return json.dumps({"type":"FeatureCollection","features":features}).encode()

def sld(kind):
    symbol = ('<PolygonSymbolizer><Fill><CssParameter name="fill">#43a6a1</CssParameter></Fill>'
              '<Stroke><CssParameter name="stroke">#164b55</CssParameter></Stroke></PolygonSymbolizer>'
              if kind == "zonas" else
              '<PointSymbolizer><Graphic><Mark><WellKnownName>circle</WellKnownName><Fill>'
              '<CssParameter name="fill">#f5a623</CssParameter></Fill><Stroke>'
              '<CssParameter name="stroke">#573a0a</CssParameter></Stroke></Mark><Size>12</Size>'
              '</Graphic></PointSymbolizer>')
    return ('<?xml version="1.0"?><StyledLayerDescriptor version="1.0.0" '
            'xmlns="http://www.opengis.net/sld"><NamedLayer><Name>lab</Name><UserStyle>'
            '<Title>Laboratorio</Title><FeatureTypeStyle><Rule>'+symbol+
            '</Rule></FeatureTypeStyle></UserStyle></NamedLayer></StyledLayerDescriptor>').encode()

def dataset(kind):
    name = "lab_cdmx_" + kind
    found = Dataset.objects.filter(name=name).first()
    if found:
        log("dataset exists", name, found.pk)
        return found
    response = client.post(reverse("importer_upload"), {
        "base_file": SimpleUploadedFile(name+".geojson", geojson(kind), "application/geo+json"),
        "sld_file": SimpleUploadedFile(name+".sld", sld(kind), "application/xml"),
        "action": "upload", "skip_existing_layers": "true"})
    log("upload", name, response.status_code)
    if response.status_code != 201:
        raise RuntimeError("Upload failed: "+response.content[:500].decode(errors="replace"))
    for _ in range(180):
        found = Dataset.objects.filter(name=name).first()
        if found:
            log("dataset ready", name, found.pk)
            return found
        time.sleep(5)
    raise RuntimeError("Dataset not ready: "+name)

def pdf(lines):
    # Small standalone PDF with an embedded text page and correct xref offsets.
    def esc(s): return s.replace("\\","\\\\").replace("(","\\(").replace(")","\\)")
    stream = ("BT /F1 14 Tf 50 780 Td 20 TL " +
              " ".join(("T* " if i else "")+"("+esc(line)+") Tj" for i,line in enumerate(lines))+" ET").encode("latin1")
    objs = [b"<< /Type /Catalog /Pages 2 0 R >>",
            b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
            b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 842] /Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>",
            b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
            b"<< /Length "+str(len(stream)).encode()+b" >>\nstream\n"+stream+b"\nendstream"]
    out = b"%PDF-1.4\n"; offsets = [0]
    for i,obj in enumerate(objs,1):
        offsets.append(len(out)); out += str(i).encode()+b" 0 obj\n"+obj+b"\nendobj\n"
    pos=len(out); out+=b"xref\n0 6\n0000000000 65535 f \n"
    for off in offsets[1:]: out+=f"{off:010d} 00000 n \n".encode()
    return out+b"trailer\n<< /Size 6 /Root 1 0 R >>\nstartxref\n"+str(pos).encode()+b"\n%%EOF\n"

def document(title, lines):
    existing=Document.objects.filter(title=prefix+title,owner=owner).first()
    if existing: return existing
    with transaction.atomic():
        doc=Document.objects.create(title=prefix+title, owner=owner, abstract=description, extension="pdf")
        create_asset_and_link(doc,owner,[SimpleUploadedFile("lab-"+title.replace(" ","-")+".pdf",pdf(lines),"application/pdf")])
        doc.set_default_permissions()
    log("document",doc.pk)
    return doc

def make_map(zones, points):
    title=prefix+"Escenario de resiliencia"
    m=Map.objects.filter(title=title,owner=owner).first()
    if m:
        blob=deepcopy(m.blob)
        by_name={d.alternate:d for d in (zones,points)}
        for layer in blob.get("map",{}).get("layers",[]):
            if layer.get("type")=="wms" and layer.get("name") in by_name:
                d=by_name[layer["name"]]
                layer["url"]=settings.GEOSERVER_PUBLIC_LOCATION.rstrip("/")+"/ows"
                layer["style"]=d.default_style.name if d.default_style else ""
                MapLayer.objects.filter(map=m,dataset=d).update(current_style=layer["style"])
        m.blob=blob
        m.save(update_fields=["blob"])
        return m
    layers=[{"id":"osm","name":"mapnik","type":"osm","title":"OpenStreetMap","group":"background","visibility":True}]
    for idx,d in enumerate([zones,points]):
        style=d.default_style.name if d.default_style else ""
        layers.append({"id":"lab"+str(idx),"name":d.alternate,"type":"wms","title":d.title,
                       "url":d.ows_url or settings.GEOSERVER_PUBLIC_LOCATION.rstrip("/")+"/ows", "visibility":True,
                       "style":style,"group":"Default","format":"image/png","opacity":1})
    blob={"version":2,"map":{"center":{"x":-99.15,"y":19.405,"crs":"EPSG:4326"},
          "zoom":11,"projection":"EPSG:3857","layers":layers},"widgetsConfig":{"layouts":{"md":[],"xxs":[]}}}
    m=Map.objects.create(title=title,owner=owner,abstract=description,blob=blob)
    for i,d in enumerate([zones,points]):
        MapLayer.objects.create(map=m,dataset=d,name=d.alternate,local=True,order=i,
                                current_style=d.default_style.name if d.default_style else "",extra_params={"msId":"lab"+str(i)})
    m.set_default_permissions()
    log("map",m.pk)
    return m

def app(title, typ, blob):
    a=GeoApp.objects.filter(name=prefix+title,owner=owner,resource_type=typ).first()
    if a:
        a.blob=blob
        a.save(update_fields=["blob"])
        return a
    a=GeoApp.objects.create(name=prefix+title,title=prefix+title,owner=owner,resource_type=typ,
                            abstract=description,blob=blob)
    a.set_default_permissions()
    log(typ,a.pk)
    return a

def verify(docs,zones,points,m):
    import requests
    import xml.etree.ElementTree as ET
    from django.test import RequestFactory
    from geonoxt.oauth import geonode_cloud_access_token_generator
    for obj in [*docs,zones,points,m]:
        obj.refresh_from_db()
        log("verified record",obj.pk,obj.title)
    for d in docs:
        if not d.files:
            raise RuntimeError("Document has no linked file: "+str(d.pk))
    for d in (zones,points):
        if not d.default_style:
            raise RuntimeError("Dataset has no default style: "+str(d.pk))
    for typ in ("geostory","dashboard"):
        a=GeoApp.objects.get(name=prefix+("Recorrido de resiliencia" if typ=="geostory" else "Panel de resiliencia"),owner=owner,resource_type=typ)
        r=client.get(reverse("geoapps-detail",kwargs={"pk":a.pk}),{"include[]":"data"})
        log("api",typ,a.pk,r.status_code)
        if r.status_code!=200: raise RuntimeError("GeoApp API failed: "+typ)
    r=client.get(reverse("maps-detail",kwargs={"pk":m.pk}),{"include[]":"data"})
    log("api map",m.pk,r.status_code)
    if r.status_code!=200: raise RuntimeError("Map API failed")
    req=RequestFactory().get("/")
    req.user=owner
    token=geonode_cloud_access_token_generator(req)
    headers={"Authorization":"Bearer "+token}
    url=settings.GEOSERVER_PUBLIC_LOCATION.rstrip("/")+"/ows"
    for d in (zones,points):
        r=requests.get(url,headers=headers,params={"service":"WFS","version":"2.0.0","request":"DescribeFeatureType","typeNames":d.alternate},timeout=40,allow_redirects=False)
        log("direct WFS schema",d.alternate,r.status_code)
        r.raise_for_status()
        root=ET.fromstring(r.content)
        if "Exception" in root.tag or "schema" not in root.tag.lower():
            raise RuntimeError("Unexpected WFS schema response")
    r=requests.get(url,headers=headers,params={"service":"WPS","version":"1.0.0","request":"DescribeProcess","identifier":"gs:DownloadEstimator,gs:Download"},timeout=240,allow_redirects=False)
    log("direct WPS metadata",r.status_code)
    r.raise_for_status()
    root=ET.fromstring(r.content)
    if "Exception" in root.tag: raise RuntimeError("WPS returned an exception")
    formats=sorted({(e.text or "").strip() for e in root.iter() if (e.text or "").strip() and
                    any(x in (e.text or "").lower() for x in ("parquet","flatgeobuf","arrow","json-fg","gpkg","geopackage","netcdf","xlsx","kml","shapefile")) and len(e.text or "")<160})
    log("WPS metadata bytes",len(r.content),"formats",formats)
    r=requests.get(url,headers=headers,params={"service":"WMS","version":"1.1.1","request":"GetMap","layers":zones.alternate,"styles":"","srs":"EPSG:4326","bbox":"-99.25,19.33,-99.03,19.49","width":128,"height":128,"format":"image/png"},timeout=60,allow_redirects=False)
    log("direct WMS image",r.status_code,r.headers.get("content-type",""))
    r.raise_for_status()
    if not r.headers.get("content-type","").startswith("image/"):
        raise RuntimeError("WMS did not return an image")

def main():
    docs=[document("Guía de lectura",["Laboratorio CDMX - Guía de lectura","Datos sintéticos para explorar un escenario.",
         "Las zonas turquesa representan unidades de análisis.","Los círculos indican estaciones simuladas.",
         "No utilizar para decisiones de emergencia."]),
          document("Ficha metodológica",["Laboratorio CDMX - Ficha metodológica","Seis zonas y seis estaciones sintéticas.",
          "Nivel: categoría ordinal de 1 a 3, sin medición real.","Coordenadas ilustrativas en EPSG:4326."])]
    zones=dataset("zonas"); points=dataset("estaciones")
    m=make_map(zones,points)
    mapref={"id":"lab-map","type":"map","data":{"id":m.pk,"title":m.title,"map":deepcopy(m.blob["map"])}}
    def paragraph(ident, title, html):
        return {"id":ident,"type":"paragraph","title":title,"contents":[
            {"id":ident+"-column","type":"column","size":"full","align":"center","contents":[
                {"id":ident+"-text","type":"text","html":html}]}]}
    sections=[
      {"id":"cover","type":"title","title":"Resiliencia urbana","contents":[
          {"id":"cover-text","type":"text","html":"<h1>Resiliencia urbana en CDMX</h1><p>Un recorrido por un escenario sintético.</p>",
           "size":"large","align":"center","background":{"fit":"cover","size":"full","align":"center"}}]},
      paragraph("intro","Punto de partida","<h2>Seis zonas de análisis</h2><p>Explora las zonas y las estaciones simuladas. Los datos son didácticos y no representan riesgos oficiales.</p>"),
      {"id":"territorio","type":"immersive","title":"El territorio","contents":[
          {"id":"territorio-column","type":"column","size":"small","align":"left","title":"Mapa del escenario",
           "background":{"type":"map","resourceId":"lab-map","fit":"cover","size":"full","align":"center"},
           "contents":[{"id":"territorio-text","type":"text","html":"<h2>El territorio</h2><p>Los polígonos turquesa delimitan unidades; los círculos ámbar son estaciones simuladas.</p>"}]}]},
      paragraph("lectura","Cómo interpretar","<h2>Cómo interpretar</h2><p>El nivel es una categoría ordinal de 1 a 3. No expresa una medición real.</p>"),
      paragraph("cierre","Metodología","<h2>Metodología</h2><p>Seis unidades y seis puntos ilustrativos en EPSG:4326. Consulta los documentos del catálogo:</p>"+
        "".join('<p><a href="/catalogue/#/document/%s">%s</a></p>' % (d.pk,d.title) for d in docs))]
    app("Recorrido de resiliencia","geostory",{"type":"cascade","sections":sections,"resources":[mapref],"settings":{}})
    widgets=[
      {"id":"lab-text","widgetType":"text","title":"Guía del escenario",
       "text":"<h2>Resiliencia urbana</h2><p>6 zonas · 6 estaciones simuladas. Datos didácticos sin valor operativo.</p>"},
      {"id":"lab-map","widgetType":"map","title":"Mapa del escenario",
       "map":deepcopy(m.blob["map"]),"maps":[{"mapId":m.pk,**deepcopy(m.blob["map"])}],"selectedMapId":m.pk}]
    app("Panel de resiliencia","dashboard",{"widgets":widgets,"widgetsConfig":{"layouts":{
        "md":[{"i":"lab-text","x":0,"y":0,"w":4,"h":3},{"i":"lab-map","x":4,"y":0,"w":8,"h":7}],
        "xxs":[{"i":"lab-text","x":0,"y":0,"w":2,"h":3},{"i":"lab-map","x":0,"y":3,"w":2,"h":6}]}},
        "map":deepcopy(m.blob["map"]),"version":2})
    comparison=[
      {"id":"comparison-cover","type":"title","title":"Lectura de niveles","contents":[
          {"id":"comparison-title","type":"text","html":"<h1>Del mapa a la interpretación</h1><p>Una guía para comparar categorías en el escenario de CDMX.</p>","size":"large","align":"center"}]},
      paragraph("comparison-scale","La escala","<h2>Una escala de tres niveles</h2><p>El color de cada zona representa una categoría ordinal: 1, 2 o 3. Los tonos más oscuros indican categorías mayores en este ejercicio.</p>"),
      {"id":"comparison-map","type":"immersive","title":"Comparación espacial","contents":[
          {"id":"comparison-column","type":"column","size":"small","align":"left","title":"Mapa comparativo",
           "background":{"type":"map","resourceId":"lab-map","fit":"cover","size":"full","align":"center"},
           "contents":[{"id":"comparison-text","type":"text","html":"<h2>Compare las zonas</h2><p>Los círculos ámbar señalan estaciones simuladas. Seleccione una zona para consultar su nivel.</p>"}]}]},
      paragraph("comparison-limits","Límites","<h2>Alcance del ejercicio</h2><p>Las geometrías y los niveles son sintéticos. No permiten inferir exposición real ni recomendar intervenciones.</p>"),
      paragraph("comparison-sources","Fuentes","<h2>Documentación</h2>"+"".join(
          '<p><a href="/catalogue/#/document/%s">%s</a></p>' % (d.pk,d.title) for d in docs))]
    app("Lectura de niveles","geostory",{"type":"cascade","sections":comparison,"resources":[mapref],"settings":{}})
    guide_widgets=[
        {"id":"guide-text","widgetType":"text","title":"Escala de niveles",
         "text":"<h2>Guía de niveles</h2><p>1 · Bajo<br>2 · Medio<br>3 · Alto</p><p>Escala ordinal sintética. Los círculos representan estaciones simuladas.</p>"},
        {"id":"guide-map","widgetType":"map","title":"Distribución de niveles",
         "map":deepcopy(m.blob["map"]),"maps":[{"mapId":m.pk,**deepcopy(m.blob["map"])}],"selectedMapId":m.pk}]
    app("Panel de niveles","dashboard",{"widgets":guide_widgets,"widgetsConfig":{"layouts":{
        "md":[{"i":"guide-text","x":0,"y":0,"w":3,"h":5},{"i":"guide-map","x":3,"y":0,"w":9,"h":8}],
        "xxs":[{"i":"guide-text","x":0,"y":0,"w":2,"h":4},{"i":"guide-map","x":0,"y":4,"w":2,"h":7}]}},
        "map":deepcopy(m.blob["map"]),"version":2})
    for obj in [*docs,zones,points,m]:
        log("resource",obj.pk,obj.title)
    verify(docs,zones,points,m)
    log("complete")
main()
