# Decisión sobre formatos de descarga

## Recomendación

Conservar las opciones ya preparadas. Para archivos pequeños y medianos, usar WFS con límites y filtros. Para GeoPackage, validar primero el WPS Download preparado. Para exportaciones grandes, ofrecer un trabajo asíncrono persistente mediante Taskferry y almacenamiento de objetos como propuesta de arquitectura. No se han implementado opciones nuevas a raíz de esta evaluación.

## Lo observado y lo pendiente

En la consulta pública de capacidades WFS se anunciaron DXF, GML, Shapefile, GeoJSON, CSV, FlatGeobuf, GeoParquet, Arrow y JSON-FG. Anunciar un formato demuestra que está registrado, y aún se necesita descargar un archivo representativo y abrirlo para validar su contenido. El WPS público anterior anunciaba DownloadEstimator sin permitir descubrir Download. Las correcciones de cliente y servidor están en compilación o pendientes de despliegue y verificación según [los issues](ISSUE-TRACKING.md).

## Vector

| Formato | Vía | Uso y límites | Prioridad |
| --- | --- | --- | --- |
| GeoPackage | WPS Download preparado; existe también extensión de salida WFS | Un archivo SQLite interoperable. Validar CRS, atributos, geometría y contenido. La salida WFS crea un archivo temporal local y puede consumir memoria del contenedor. | Alta |
| GeoJSON | WFS | Fácil de consumir en web; verboso para grandes volúmenes. Revisar CRS y orden de coordenadas. | Alta |
| Shapefile ZIP | WFS | Amplia compatibilidad heredada. Puede truncar nombres y transformar tipos. Conservar todos los archivos del ZIP. | Alta |
| CSV | WFS | Análisis tabular. Verificar cómo se representa la geometría y la codificación. | Alta |
| GML 2/3/3.2 | WFS | Intercambio OGC y esquemas complejos. XML voluminoso. | Mantener |
| FlatGeobuf | Extensión de salida WFS, anunciada | Binario vectorial eficiente. Validar compatibilidad del lector y CRS. | Alta para usuarios GIS |
| GeoParquet | Parquetry de GeoServer Cloud, anunciado | Análisis columnar y nube. Verificar metadatos geoespaciales, CRS y lectores. | Alta para analítica |
| Arrow IPC | Parquetry de GeoServer Cloud, anunciado | Intercambio columnar para aplicaciones y procesamiento. Validar esquema y geometría en el consumidor. | Media |
| JSON-FG | Anunciado por WFS | Intercambio geoespacial con metadatos adicionales. Comprobar versión y compatibilidad del consumidor. | Media |
| DXF / DXF ZIP | Extensión DXF WFS y PPIO WPS | CAD. Revisar unidades, geometrías y versión DXF. | Mantener |
| Excel XLSX / XLS | Extensión Excel WFS | Tablas para usuarios de oficina. XLS tiene límites reducidos. Revisar truncamiento y representación de geometría. | Opcional |
| KML / KMZ | Salida WMS con extensión KML | Google Earth y visualización. Puede incluir estilos o enlaces de red. Verificar si se necesita una copia autónoma. | Opcional |
| GeoPackage por WFS | Extensión GeoPackage Output | Alternativa síncrona al WPS existente en el diseño. Requiere empaquetado y pruebas propios. Archivo temporal SQLite en disco local. | Evaluar solo si aporta valor |

GeoParquet como almacén de entrada y GeoParquet como salida son capacidades diferentes. La guía de GeoServer Cloud documenta la salida Parquetry. La lista efectiva depende de la versión y configuración desplegadas.

## Raster y mapas

| Producto | Vía | Consideraciones |
| --- | --- | --- |
| GeoTIFF | WCS o WPS Download | Cobertura con valores y georreferencia. Limitar dimensiones, bandas y área. |
| COG | Archivo fuente publicado o conversión controlada | Preferible entregar el objeto original autorizado cuando exista. WCS GeoTIFF no garantiza COG. Validar estructura antes de etiquetarlo. |
| GeoPackage raster / teselas | WPS Download o extensión GeoPackage Output en WMS | Distinguir valores de cobertura y teselas renderizadas. Validar resolución, extensión y tamaño. |
| NetCDF / NetCDF-4 | Extensión de salida WCS | Útil para cubos multidimensionales. Requiere lectores compatibles y, para NetCDF-4, bibliotecas nativas. |
| PNG / JPEG / TIFF renderizado | WMS | Imágenes de mapa con estilos. JPEG no conserva transparencia. No garantizan valores originales. |
| PDF / SVG | Salidas de mapa según extensiones | Cartografía para presentación. Comprobar fuentes, tamaño, licencias y estilos. |
| Animación y mapa compuesto | WPS DownloadMap / DownloadAnimation | Productos renderizados. Limitar fotogramas, píxeles y tiempo. Su disponibilidad requiere comprobación. |

Fuentes 3D Tiles, nubes de puntos y archivos originales requieren su propio contrato de descarga. Un archivo vectorial WFS no representa automáticamente una escena 3D. Para archivos originales aplicar permisos y entregar las referencias asociadas completas.

## Tiempos de espera y operación

- WFS GetFeature suele ser una petición síncrona. Usar `count`, `startIndex`, filtros espaciales, selección de atributos y orden estable cuando se pagine. Comprobar límites y consistencia durante cambios concurrentes. Evitar descargar todo en memoria del navegador.
- Un formato compacto reduce transferencia, pero no elimina consultas lentas ni límites del servidor. Medir tiempo hasta primer byte, duración, filas, tamaño, memoria y fallos.
- Cloud Run puede devolver 504 cuando vence la petición y el contenedor puede continuar trabajando. El cliente podría tener un límite menor. El máximo configurable del servicio es 60 minutos. Véase [Google Cloud](https://docs.cloud.google.com/run/docs/configuring/request-timeout).
- WPS admite ejecución y consulta de estado según proceso y configuración. Validar que estado, resultados y permisos sobrevivan a cambios de instancia y revisiones. La ubicación temporal local de Cloud Run consume memoria y se pierde al detenerse la instancia. Véase [contrato de contenedor](https://docs.cloud.google.com/run/docs/container-contract).
- Para trabajos grandes evaluar una cola mediante Taskferry, idempotencia, reintentos, límites de concurrencia, estado persistente, cancelación y limpieza de objetos. Entregar el resultado por un mecanismo autorizado de corta duración. Revalidar permisos al solicitar y recuperar el archivo. Evitar URLs firmadas públicas permanentes.
- Comprobar que los límites de WFS y WPS no produzcan resultados incompletos silenciosos. Contrastar conteos y extensiones espaciales antes de aceptar el archivo.

## Validación antes de habilitar formatos

1. Consultar capacidades del servicio y permisos del recurso.
2. Probar una muestra pequeña, una capa grande y una capa privada.
3. Abrir el archivo resultante con un lector independiente y comprobar cantidad de entidades, CRS, atributos, geometrías y tipo MIME.
4. Probar denegación, interrupción, límites y recuperación entre instancias.
5. Registrar resultados, versión desplegada y tiempos en los issues relacionados.

## Referencias

- [Formatos WFS](https://docs.geoserver.org/stable/en/user/services/wfs/outputformats.html)
- [WPS Download](https://docs.geoserver.org/stable/en/user/extensions/wps-download/rawDownload/)
- [Límites WPS Download](https://docs.geoserver.org/main/en/user/extensions/wps-download/index.html)
- [Salida GeoPackage](https://docs.geoserver.org/stable/en/user/extensions/geopkg-output/usage/)
- [Excel WFS](https://docs.geoserver.org/main/en/user/extensions/excel/)
- [FlatGeobuf](https://docs.geoserver.org/main/en/user/community/flatgeobuf/installing/)
- [GeoParquet y Arrow de GeoServer Cloud](https://geoserver.org/geoserver-cloud/user-guide/wfs-geoparquet-arrow-ipc/)
- [DXF](https://docs.geoserver.org/stable/en/user/extensions/dxf/)
- [KML](https://docs.geoserver.org/main/en/user/extensions/kml/overview/)
- [WCS](https://docs.geoserver.org/main/en/user/services/wcs/outputformats/)
- [NetCDF](https://docs.geoserver.org/main/en/user/extensions/netcdf-out/)

## COG de la vista

El endpoint especial de GeoNoXT solicita una cobertura WCS con extensión,
dimensiones y CRS de salida. GDAL convierte el GeoTIFF resultante a COG con
DEFLATE y bloques de 512 y valida LAYOUT=COG. Requiere permisos de vista y
descarga, autenticación y el controlador COG. El límite síncrono es 2048 por
lado y 128 MiB de entrada. La reproyección y el remuestreo de WCS pueden
cambiar valores. DEFLATE no introduce pérdida adicional. La exportación no
entrega los bytes originales salvo coincidencia accidental.
