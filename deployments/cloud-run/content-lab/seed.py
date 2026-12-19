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
            b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>",
            b"<< /Length "+str(len(stream)).encode()+b" >>\nstream\n"+stream+b"\nendstream"]
    out = b"%PDF-1.4\n"; offsets = [0]
    for i,obj in enumerate(objs,1):
        offsets.append(len(out)); out += str(i).encode()+b" 0 obj\n"+obj+b"\nendobj\n"
    pos=len(out); out+=b"xref\n0 6\n0000000000 65535 f \n"
    for off in offsets[1:]: out+=f"{off:010d} 00000 n \n".encode()
    return out+b"trailer\n<< /Size 6 /Root 1 0 R >>\nstartxref\n"+str(pos).encode()+b"\n%%EOF\n"

def document(title, lines):
    existing=Document.objects.filter(title=prefix+title,owner=owner).first()
    if existing:
        if not existing.files or existing.extension != "pdf":
            raise RuntimeError("Invalid existing lab document; remove it before reseeding: "+str(existing.pk))
        doc=existing
    else:
        import textwrap
        lines=[part for line in lines for part in (textwrap.wrap(line, 62) or [""])]
        response=client.post(reverse("importer_upload"), {
            "title":prefix+title, "action":"document_upload",
            "base_file":SimpleUploadedFile("lab-"+title.replace(" ","-")+".pdf",pdf(lines),"application/pdf")})
        if response.status_code != 201:
            raise RuntimeError("Document import failed: "+str(response.status_code))
        doc=None
        for _ in range(180):
            doc=Document.objects.filter(title=prefix+title,owner=owner).first()
            if doc and doc.files:
                break
            time.sleep(5)
        if not doc or not doc.files:
            raise RuntimeError("Document import did not complete: "+title)
    doc.set_permissions({"users":{"AnonymousUser":["view_resourcebase","download_resourcebase"]},"groups":[]})
    if doc.resource_type != "document" or not doc.files or not doc.href:
        raise RuntimeError("Document is missing its type or file: "+str(doc.pk))
    if not doc.thumbnail_path:
        from PIL import Image, ImageDraw, ImageFont
        from io import BytesIO
        image=Image.new("RGB",(600,360),"#102e3a")
        draw=ImageDraw.Draw(image)
        try:
            small=ImageFont.truetype("DejaVuSans.ttf",20)
            large=ImageFont.truetype("DejaVuSans.ttf",30)
        except OSError:
            small=large=ImageFont.load_default()
        draw.rectangle((28,26,572,33),fill="#77d5c7")
        draw.text((28,52),"LABORATORIO CDMX  /  DOCUMENTO",font=small,fill="#77d5c7")
        draw.text((28,115),title,font=large,fill="#ffffff")
        for i in range(4):
            draw.rounded_rectangle((28,190+i*30,520-i*45,199+i*30),radius=4,fill="#42a69c")
        out=BytesIO()
        image.save(out,format="JPEG",quality=90)
        doc.save_thumbnail("lab-document-"+str(doc.pk)+".jpg",out.getvalue())
        doc.refresh_from_db()
        if not doc.thumbnail_path or not doc.thumbnail_url:
            raise RuntimeError("Document thumbnail was not saved: "+str(doc.pk))
    log("document ready",doc.pk,title)
    return doc

def lab_thumbnail(obj, kind):
    if obj.thumbnail_path:
        return
    from PIL import Image, ImageDraw, ImageFont
    from io import BytesIO
    image=Image.new("RGB",(900,450),"#102e3a")
    draw=ImageDraw.Draw(image)
    def font(size):
        try:
            return ImageFont.truetype("DejaVuSans.ttf",size)
        except OSError:
            return ImageFont.load_default()
    draw.rectangle((0,0,900,10),fill="#77d5c7")
    draw.text((45,35),"LABORATORIO CDMX  /  "+kind.upper(),font=font(23),fill="#77d5c7")
    draw.text((45,83),obj.title.split(" | ")[-1],font=font(34),fill="#ffffff")
    for i in range(6):
        x=48+(i%3)*130; y=165+(i//3)*110
        color=["#b9e4df","#42a69c","#12666c"][i%3]
        draw.rounded_rectangle((x,y,x+112,y+91),radius=9,fill=color)
        draw.ellipse((x+44,y+33,x+68,y+57),fill="#f5a623",outline="#573a0a",width=2)
    for i in range(3):
        y=180+i*65
        draw.rounded_rectangle((485,y,810-i*42,y+22),radius=8,fill=["#b9e4df","#42a69c","#12666c"][i])
    draw.text((45,405),"Escenario sintético  ·  6 zonas / 6 estaciones",font=font(19),fill="#a9c7cc")
    out=BytesIO()
    image.save(out,format="JPEG",quality=90)
    obj.save_thumbnail("lab-"+kind+"-"+str(obj.pk)+".jpg",out.getvalue())
    obj.refresh_from_db()
    if not obj.thumbnail_path:
        raise RuntimeError("Missing thumbnail: "+str(obj.pk))

def api_write(route, payload, pk=None):
    url=reverse(route, kwargs={"pk":pk}) if pk is not None else reverse(route)
    method=client.patch if pk is not None else client.post
    response=method(url, data=json.dumps(payload), content_type="application/json")
    expected=200 if pk is not None else 201
    if response.status_code != expected:
        raise RuntimeError("API write failed: "+route+" HTTP "+str(response.status_code)+" "+response.content[:600].decode(errors="replace"))
    return response.json()

def make_map(zones, points):
    title=prefix+"Escenario de resiliencia"
    m=Map.objects.filter(title=title,owner=owner).first()
    layers=[{"id":"osm","name":"mapnik","type":"osm","title":"OpenStreetMap","group":"background","visibility":True}]
    maplayers=[]
    for idx,d in enumerate([zones,points]):
        style=d.default_style.name if d.default_style else ""
        layers.append({"id":"lab"+str(idx),"name":d.alternate,"type":"wms","title":d.title,
                       "url":settings.GEOSERVER_PUBLIC_LOCATION.rstrip("/")+"/ows","visibility":True,
                       "style":style,"group":"Default","format":"image/png","opacity":1})
        layer={"name":d.alternate,"dataset":d.pk,"current_style":style,"order":idx,
               "visibility":True,"opacity":1,"extra_params":{"msId":"lab"+str(idx)}}
        existing=MapLayer.objects.filter(map=m,dataset=d).first() if m else None
        if existing:
            layer["pk"]=existing.pk
        maplayers.append(layer)
    blob={"version":2,"map":{"center":{"x":-99.15,"y":19.405,"crs":"EPSG:4326"},
          "zoom":11,"projection":"EPSG:3857","layers":layers},"widgetsConfig":{"layouts":{"md":[],"xxs":[]}}}
    payload={"title":title,"abstract":description,"resource_type":"map","data":blob}
    if not m:
        payload["maplayers"]=maplayers
    result=api_write("maps-detail" if m else "maps-list",payload,m.pk if m else None)
    m=Map.objects.get(pk=result["map"]["pk"])
    if m.resource_type!="map" or set(m.maplayers.values_list("dataset_id",flat=True))!={zones.pk,points.pk}:
        raise RuntimeError("Map type or dataset links invalid: "+str(m.pk))
    # The map API does not expose the local flag on MapLayer.
    m.maplayers.filter(dataset_id__in=[zones.pk,points.pk]).update(local=True)
    m.set_default_permissions()
    lab_thumbnail(m,"mapa")
    log("map API",m.pk,m.resource_type)
    return m

def app(title, typ, blob):
    a=GeoApp.objects.filter(name=prefix+title,owner=owner,resource_type=typ).first()
    payload={"name":prefix+title,"title":prefix+title,"resource_type":typ,"abstract":description,"data":blob}
    if not a:
        payload["owner"]=owner.username
    result=api_write("geoapps-detail" if a else "geoapps-list",payload,a.pk if a else None)
    a=GeoApp.objects.get(pk=result["geoapp"]["pk"])
    if a.resource_type!=typ or a.blob!=blob:
        raise RuntimeError("GeoApp type or content invalid: "+str(a.pk))
    a.set_default_permissions()
    lab_thumbnail(a,typ)
    log(typ+" API",a.pk)
    return a

def verify(docs,zones,points,m):
    for obj in [*docs,zones,points,m]:
        obj.refresh_from_db()
        log("verified record",obj.pk,obj.title)
    from django.contrib.auth.models import AnonymousUser
    for d in docs:
        if d.resource_type != "document" or not AnonymousUser().has_perm("base.download_resourcebase", d.get_self_resource()):
            raise RuntimeError("Document type or public download permission missing: "+str(d.pk))
        preview=Client().get(reverse("document_embed",args=[d.pk]))
        if preview.status_code != 200:
            raise RuntimeError("Document preview failed: "+str(d.pk))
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
        record=r.json()["geoapp"]
        if record["resource_type"]!=typ or not record.get("data"):
            raise RuntimeError("GeoApp API returned invalid type or data: "+typ)
    r=client.get(reverse("maps-detail",kwargs={"pk":m.pk}),{"include[]":"data"})
    log("api map",m.pk,r.status_code)
    if r.status_code!=200: raise RuntimeError("Map API failed")
    data=r.json()["map"]
    if data["resource_type"]!="map" or len(data["data"]["map"]["layers"])!=3:
        raise RuntimeError("Map API returned invalid type or configuration")
    if {x["name"] for x in data["maplayers"]}!={zones.alternate,points.alternate}:
        raise RuntimeError("Map API returned invalid layers")
    public=Client().get(reverse("base-resources-detail",kwargs={"pk":m.pk}))
    if public.status_code!=200 or public.json()["resource"]["resource_type"]!="map":
        raise RuntimeError("Public catalogue has an invalid map type")
    # Browser verification checks live WMS images independently of content creation.

def main():
    docs=[
      document("Guía de lectura",[
        "LABORATORIO CDMX | Guía de lectura",
        "Escenario sintético: seis zonas y seis estaciones. No representa riesgos oficiales.",
        "1. Abra el mapa del escenario y active las capas de zonas y estaciones.",
        "2. Compare los tonos: claro = nivel 1, medio = nivel 2, oscuro = nivel 3.",
        "3. Seleccione un polígono para consultar su nombre y nivel.",
        "4. Revise los puntos ámbar. Una estación dibujada no demuestra cobertura real.",
        "5. Consulte el tablero para comparar los seis registros.",
        "Los niveles son categorías ordinales, no probabilidades."]),
      document("Ficha metodológica",[
        "LABORATORIO CDMX | Ficha metodológica",
        "Datos construidos con fines didácticos; no proceden de mediciones.",
        "Seis polígonos rectangulares en dos filas y tres columnas.",
        "Cada polígono tiene una estación en su centro aproximado.",
        "Coordenadas geográficas EPSG:4326. El visor puede usar EPSG:3857.",
        "Niveles por zona: 1, 2, 3, 1, 2, 3. Dos zonas por nivel.",
        "No se calculan distancias de servicio ni exposición de personas.",
        "La comparación es descriptiva y no permite tomar decisiones reales."]),
      document("Diccionario de datos",[
        "LABORATORIO CDMX | Diccionario de datos",
        "nombre: etiqueta de zona o estación. Tipo: texto.",
        "nivel: categoría ordinal entera 1, 2 o 3. No tiene unidad física.",
        "escenario: texto fijo 'sintetico'.",
        "Geometría de zonas: polígono. Geometría de estaciones: punto.",
        "Sistema de referencia de origen: EPSG:4326.",
        "Valores ausentes: no se esperan en este conjunto de seis registros.",
        "Use nombre para identificar cada elemento; no compare diferencias como magnitudes."])
    ]
    zones=dataset("zonas"); points=dataset("estaciones")
    m=make_map(zones,points)
    build_presentations(m,docs)
    verify(docs,zones,points,m)
    log("complete")
main()
