"""MapStore content for the synthetic CDMX lab; concatenated before seed.py."""
from copy import deepcopy
from io import BytesIO
import base64


def diagram(kind):
    """Create a legible, self contained illustration from the six synthetic records."""
    from PIL import Image, ImageDraw, ImageFont
    im=Image.new("RGB",(1200,630),"#102e3a")
    d=ImageDraw.Draw(im)
    def font(size):
        try:
            return ImageFont.truetype("DejaVuSans.ttf",size)
        except OSError:
            return ImageFont.load_default()
    def label(x,y,text,size,color="#eaf5f3"):
        d.text((x,y),text,font=font(size),fill=color)
    if kind=="cover":
        label(60,45,"LABORATORIO CDMX  /  ESCENARIO SINTETICO",23,"#77d5c7")
        label(60,112,"Una ciudad, seis zonas",48)
        label(60,185,"Mapa de lectura territorial",27,"#a9c7cc")
        for i in range(6):
            x=65+(i%3)*370; y=270+(i//3)*152
            color=["#b9e4df","#42a69c","#12666c"][i%3]
            d.rounded_rectangle((x,y,x+330,y+125),radius=14,fill=color)
            d.ellipse((x+150,y+45,x+180,y+75),fill="#f5a623",outline="#573a0a",width=3)
            label(x+15,y+12,"Z"+str(i+1),20,"#102e3a" if i%3<2 else "#ffffff")
    else:
        label(60,40,"DISTRIBUCION  /  NIVEL ORDINAL",25,"#77d5c7")
        label(60,90,"Dos zonas por nivel",42)
        for i,(name,color) in enumerate(zip(["Nivel 1","Nivel 2","Nivel 3"],["#b9e4df","#42a69c","#12666c"])):
            y=200+i*105
            label(60,y+18,name,27)
            d.rounded_rectangle((250,y,870,y+65),radius=10,fill=color)
            label(900,y+15,"2 zonas",25)
        label(60,555,"Datos didacticos; no representan mediciones reales.",21,"#a9c7cc")
    out=BytesIO(); im.save(out,format="PNG",optimize=True)
    return "data:image/png;base64,"+base64.b64encode(out.getvalue()).decode()


def build_presentations(m,docs):
    # MapStore's map enhancer reads data.layers and data.center directly.
    mapdata={**deepcopy(m.blob["map"]),"id":m.pk,"title":m.title}
    resources=[
        {"id":"scenario-map","type":"map","data":mapdata},
        {"id":"cover-image","type":"image","data":{"src":diagram("cover"),"title":"Seis zonas y estaciones","altText":"Esquema de seis zonas con sus estaciones"}},
        {"id":"levels-image","type":"image","data":{"src":diagram("levels"),"title":"Distribución por nivel","altText":"Dos zonas en cada uno de los tres niveles"}}
    ]
    def text(ident,html):
        return {"id":ident,"type":"text","html":html}
    def column(ident,contents,size="full",align="center",background=None):
        c={"id":ident,"type":"column","size":size,"align":align,"contents":contents}
        if background: c["background"]=background
        return c
    def paragraph(ident,title,contents):
        return {"id":ident,"type":"paragraph","title":title,"contents":[column(ident+"-col",contents)]}
    def bg(ref,typ):
        return {"type":typ,"resourceId":ref,"fit":"cover","size":"full","align":"center"}
    def immersive(ident,title,html):
        return {"id":ident,"type":"immersive","title":title,"contents":[
            column(ident+"-col",[text(ident+"-text",html)],"small","left",bg("scenario-map","map"))]}
    links="".join('<li><a href="/catalogue/#/document/%s">%s</a></li>' % (d.pk,d.title) for d in docs)
    cover={"id":"cover","type":"title","title":"Portada","cover":True,"contents":[
        {**text("cover-text","<h1>Resiliencia urbana en CDMX</h1><p>Una exploración de seis zonas sintéticas.</p>"),
         "size":"large","align":"center","theme":{"value":"cover","cover":{"color":"#ffffff","backgroundColor":"rgba(16,46,58,0.9)"}},"background":bg("cover-image","image")}]}
    sections=[cover,
      paragraph("intro","La pregunta",[
        text("intro-text","<h2>¿Cómo leer el territorio?</h2><p>En este ejercicio comparamos seis unidades de análisis y una estación simulada por zona. La pregunta es cómo cambia la lectura al pasar de la ubicación al nivel ordinal.</p><p>Los datos son sintéticos: no describen riesgos, cobertura ni condiciones reales de la ciudad.</p>")]),
      immersive("territorio","Mapa del escenario","<h2>1. Ubicar las zonas</h2><p>Los polígonos muestran las unidades de análisis y los puntos ámbar las estaciones simuladas. Amplía el mapa y selecciona una zona para consultar su nombre y nivel.</p>"),
      paragraph("distribution","Comparar niveles",[
        text("distribution-text","<h2>2. Comparar la distribución</h2><p>La escala va de 1 a 3. Hay dos zonas en cada nivel; el color más oscuro representa la categoría mayor. La igualdad de conteos no indica igualdad de superficie o población.</p>"),
        {"id":"levels-inline","type":"image","resourceId":"levels-image","size":"full","align":"center"}]),
      immersive("interpretacion","Leer el mapa","<h2>3. Interpretar</h2><p>En cada fila aparece una zona de cada nivel. Compare las etiquetas antes de interpretar los colores. Los puntos no representan áreas de servicio.</p>"),
      {"id":"banner","type":"banner","title":"Pausa metodológica","contents":[{"id":"banner-image","background":bg("levels-image","image")}]},
      {"id":"carousel","type":"carousel","title":"Guía de lectura","background":bg("scenario-map","map"),"contents":[
        column("card-1",[text("card-1-text","<h3>Ubicación</h3><p>Identifique la zona y su estación antes de comparar.</p>")]),
        column("card-2",[text("card-2-text","<h3>Categoría</h3><p>El nivel es ordinal: 3 está por encima de 2, pero la diferencia no mide distancia.</p>")]),
        column("card-3",[text("card-3-text","<h3>Limitaciones</h3><p>No se han medido exposición, población ni tiempos de respuesta.</p>")])]},
      paragraph("sources","Fuentes y alcance",[text("sources-text","<h2>Documentación</h2><p>Consulte las fichas para reproducir la lectura y conocer los campos.</p><ul>"+links+"</ul>")])
    ]
    app("Recorrido de resiliencia","geostory",{"type":"cascade","sections":sections,"resources":resources,"settings":{}})
    comparison=[
      {**deepcopy(cover),"id":"comparison-cover","title":"Lectura de niveles","contents":[
        {**text("comparison-title","<h1>Lectura de niveles</h1><p>Seis zonas, tres categorías ordinales.</p>"),
         "size":"large","align":"center","theme":{"value":"cover","cover":{"color":"#ffffff","backgroundColor":"rgba(16,46,58,0.9)"}}, "background":bg("cover-image","image")}]},
      paragraph("scale","Escala ordinal",[text("scale-text","<h2>Del mapa a la interpretación</h2><p>Dos zonas por categoría: 1 claro, 2 medio y 3 oscuro. Los valores ordenan las zonas sin expresar probabilidades.</p>"),
        {"id":"scale-image","type":"image","resourceId":"levels-image","size":"full","align":"center"}]),
      immersive("compare","Comparación espacial","<h2>Compare las zonas</h2><p>Seleccione los polígonos y contraste su nivel con la distribución. Los puntos identifican estaciones simuladas.</p>"),
      paragraph("limits","Alcance",[text("limits-text","<h2>Qué no se puede concluir</h2><p>Las geometrías son ilustrativas. No permiten estimar exposición real ni recomendar intervenciones.</p><table><thead><tr><th>Nivel</th><th>Zonas</th></tr></thead><tbody><tr><td>1</td><td>Zona 1 y Zona 4</td></tr><tr><td>2</td><td>Zona 2 y Zona 5</td></tr><tr><td>3</td><td>Zona 3 y Zona 6</td></tr></tbody></table>")]),
      paragraph("sources2","Fuentes",[text("sources2-text","<h2>Documentación</h2><ul>"+links+"</ul>")])
    ]
    app("Lectura de niveles","geostory",{"type":"cascade","sections":comparison,"resources":resources,"settings":{}})
    def dashboard(title,widgets,positions):
        layouts={}
        for bp,cols in [("lg",6),("md",6),("sm",4),("xs",2),("xxs",1)]:
            if cols==6:
                layouts[bp]=[{"i":w["id"],"x":x,"y":y,"w":width,"h":h} for w,(x,y,width,h) in zip(widgets,positions)]
            else:
                layouts[bp]=[{"i":w["id"],"x":0,"y":i*4,"w":cols,"h":4} for i,w in enumerate(widgets)]
        app(title,"dashboard",{"widgets":widgets,"layouts":layouts,"version":2})
    def note(ident,title,html):
        return {"id":ident,"widgetType":"text","title":title,"text":html}
    def mapwidget(ident,title,zones_only=False):
        data=deepcopy(mapdata)
        if zones_only:
            for layer in data.get("layers",[]):
                if layer.get("id")=="lab1":
                    layer["visibility"]=False
        return {"id":ident,"widgetType":"map","title":title,"map":data,"mapSync":False}
    def legend(ident):
        return {"id":ident,"widgetType":"legend","title":"Leyenda del mapa","dependenciesMap":{"map":"scenario-dashboard-map"}}
    dashboard("Panel de resiliencia",[
        note("overview","Guía del escenario","<h2>6 zonas · 6 estaciones</h2><p>Dos zonas por nivel. Datos sintéticos, sin valor operativo.</p>"),
        mapwidget("scenario-dashboard-map","Mapa del escenario"),
        note("reading","Cómo leer",'<p>Seleccione una zona para consultar su nivel. Los puntos ámbar son estaciones simuladas.</p><p>El nivel expresa orden, no riesgo medido.</p><p><a href="/catalogue/#/map/%s">Abrir mapa completo</a></p>' % m.pk),
        note("distribution","Distribución","<h3>Nivel 1: 2 zonas<br>Nivel 2: 2 zonas<br>Nivel 3: 2 zonas</h3>")
    ],[(0,0,2,2),(2,0,4,5),(0,2,2,2),(0,4,2,2)])
    dashboard("Panel de niveles",[
        note("scale","Escala de niveles","<h2>Escala ordinal</h2><p>1 · Claro<br>2 · Medio<br>3 · Oscuro</p>"),
        mapwidget("levels-map","Zonas por nivel",zones_only=True),
        note("counts","Conteos","<h3>2 zonas por nivel</h3><table><thead><tr><th>Nivel</th><th>Zonas</th></tr></thead><tbody><tr><td>1 · Claro</td><td>Zona 1, Zona 4</td></tr><tr><td>2 · Medio</td><td>Zona 2, Zona 5</td></tr><tr><td>3 · Oscuro</td><td>Zona 3, Zona 6</td></tr></tbody></table><p>Seis registros: un tercio por categoría.</p>"),
        note("limits","Alcance","<p>Los conteos no ponderan superficie ni población. Consulte la documentación:</p><ul>"+links+"</ul>")
    ],[(0,0,2,2),(2,0,4,5),(0,2,2,2),(0,4,2,2)])
