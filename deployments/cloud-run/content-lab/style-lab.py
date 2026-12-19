"""Apply three synthetic level classes to the lab layers only."""
from geonode.layers.models import Dataset, Style
from geonode.geoserver.helpers import gs_catalog

for kind,colors in (("zonas",["#b9e4df","#42a69c","#12666c"]),
                    ("estaciones",["#ffdb85","#f5a623","#b65c12"])):
    d=Dataset.objects.get(name="lab_cdmx_"+kind)
    name="lab_cdmx_"+kind+"_nivel"
    rules=[]
    for level,color in enumerate(colors,1):
        symbol=('<PolygonSymbolizer><Fill><CssParameter name="fill">'+color+'</CssParameter></Fill>'
                '<Stroke><CssParameter name="stroke">#164b55</CssParameter><CssParameter name="stroke-width">1.5</CssParameter></Stroke></PolygonSymbolizer>'
                if kind=="zonas" else
                '<PointSymbolizer><Graphic><Mark><WellKnownName>circle</WellKnownName><Fill><CssParameter name="fill">'+color+
                '</CssParameter></Fill><Stroke><CssParameter name="stroke">#573a0a</CssParameter></Stroke></Mark><Size>'+str(8+level*3)+'</Size></Graphic></PointSymbolizer>')
        rules.append('<Rule><Name>Nivel '+str(level)+'</Name><Title>Nivel '+str(level)+'</Title>'
                     '<ogc:Filter><ogc:PropertyIsEqualTo><ogc:PropertyName>nivel</ogc:PropertyName>'
                     '<ogc:Literal>'+str(level)+'</ogc:Literal></ogc:PropertyIsEqualTo></ogc:Filter>'+symbol+'</Rule>')
    xml=('<?xml version="1.0" encoding="UTF-8"?><StyledLayerDescriptor version="1.0.0" '
         'xmlns="http://www.opengis.net/sld" xmlns:ogc="http://www.opengis.net/ogc">'
         '<NamedLayer><Name>'+name+'</Name><UserStyle><Title>Niveles sintéticos</Title>'
         '<FeatureTypeStyle>'+''.join(rules)+'</FeatureTypeStyle></UserStyle></NamedLayer></StyledLayerDescriptor>')
    if d.default_style and d.default_style.name==name and d.default_style.sld_body==xml:
        print("STYLE_LAB",d.pk,name,"unchanged",flush=True)
        continue
    style=gs_catalog.create_style(name,xml.encode(),overwrite=True,raw=True,workspace=d.workspace)
    layer=gs_catalog.get_layer(d.alternate)
    if not style or not layer: raise RuntimeError("GeoServer style or layer missing")
    layer.default_style=style
    gs_catalog.save(layer)
    obj,_=Style.objects.update_or_create(name=name,defaults={"workspace":d.workspace,"sld_title":"Niveles sintéticos","sld_body":xml,"sld_version":"1.0.0"})
    d.default_style=obj
    d.save(update_fields=["default_style"])
    d.styles.add(obj)
    print("STYLE_LAB",d.pk,name,flush=True)
