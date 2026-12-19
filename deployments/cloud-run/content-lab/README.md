# Laboratorio de contenido CDMX

Escenario sintético y didáctico: seis zonas, seis estaciones, dos PDF,
un mapa, dos GeoStories y dos tableros. Los datos no describen riesgos reales.

El flujo `content-lab.yml` se ejecuta tras un PR fusionado en `cn-vg`
que modifica estos archivos. Utiliza la imagen desplegada de GeoNoXT y
la tarea aislada `geonoxt-content-lab` en Cloud Run. La tarea comparte la
red privada, identidad y configuración de almacenamiento del servicio.
El código se ejecuta dentro de Cloud Run; no descarga datos al equipo.

La carga reutiliza los recursos identificados por nombre y propietario,
espera las importaciones asíncronas y actualiza los documentos MapStore
del laboratorio. Verifica registros, archivos vinculados, estilos,
respuestas de las API y solicitudes WFS y WMS directas con JWT. La verificación WPS pertenece al flujo de exportaciones.
Los estilos de tres niveles se aplican únicamente a las capas del laboratorio.
Los mensajes CONTENT_LAB y STYLE_LAB y los errores están en los registros
de la tarea. Chrome comprueba las páginas públicas y las superficies de mapa
de las historias y tableros.

Seguimiento: https://github.com/veogeo/geonoxt/issues/121

## Exportaciones raster

Tras desplegar, `cloud-run-on-merge.yml` ejecuta `verify-raster.py` en
Cloud Run sobre el raster sintético. Solicita una vista de 64 × 64 con
reproyección de EPSG:4326 a EPSG:3857 y abre COG, NetCDF clásico y NetCDF-4
con GDAL. Comprueba dimensiones, proyección, estructura COG y cabeceras.
WCS 2 permite solicitar la vista con subset, scaleSize y outputCrs.
La prueba crea el raster una sola vez y reutiliza el recurso.

La verificación vectorial se ejecuta también después del despliegue.
El archivo `wps-cache-refresh.json` solicita renovar una revisión WPS con
la misma imagen fijada en el lock cuando cambia el marcador. Se usa para
recuperar fuentes JDBC descartadas tras cambios de catálogo; la ejecución
posterior comprueba GeoPackage. Cambiar el marcador requiere revisar el
digest y la versión contra el lock.

## Revisión de contenido y presentación

Los PDF se crean mediante el importador con action=document_upload y permisos
de lectura y descarga públicos solo para los documentos sintéticos del laboratorio.
La estructura de mapa de GeoStory expone layers y center directamente en
resources[].data. Las historias incluyen portada, texto, mapa inmersivo,
imagen, banner y carrusel. Los tableros usan layouts adaptables y widgets de
mapa y texto. La verificación comprueba tipo, archivo, permisos y vista de los
documentos; Chrome revisa las páginas de historias y tableros.
