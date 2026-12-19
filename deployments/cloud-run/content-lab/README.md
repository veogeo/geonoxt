# Laboratorio de contenido CDMX

Escenario sintético y didáctico: seis zonas, seis estaciones, dos PDF,
un mapa, una GeoStory y un tablero. Los datos no describen riesgos reales.

El flujo `content-lab.yml` se ejecuta tras un PR fusionado en `cn-vg`
que modifica estos archivos. Utiliza la imagen desplegada de GeoNoXT y
la tarea aislada `geonoxt-content-lab` en Cloud Run. La tarea comparte la
red privada, identidad y configuración de almacenamiento del servicio.
El código se ejecuta dentro de Cloud Run; no descarga datos al equipo.

La carga reutiliza los recursos identificados por nombre y propietario,
espera las importaciones asíncronas y actualiza los documentos MapStore
del laboratorio. Verifica registros, archivos vinculados, estilos,
respuestas de las API y solicitudes WFS, WMS y WPS directas con JWT.
Los mensajes CONTENT_LAB y los errores están en los registros de la tarea.
La ejecución no sustituye una revisión visual en el navegador.

Seguimiento: https://github.com/veogeo/geonoxt/issues/121
