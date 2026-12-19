# Seguimiento de incidencias

- [Índice de entrega y despliegue](../veogeo/cloud-automation/ISSUE-TRACKING.md)
- [Laboratorio de contenido #121](https://github.com/veogeo/geonoxt/issues/121) · pendiente de confirmación del usuario.

- [Exportaciones raster y formatos #33](https://github.com/veogeo/geoserver-cloud/issues/33) · corrección WCS 2 y verificación en Cloud Run; pendiente de confirmación.

- [Selector de exportación MapStore #10](https://github.com/veogeo/geonoxt-mapstore-client/issues/10) · corrección en MapStore PR 24 y 25, integrada en GeoNoXT PR 124. Exportaciones verificadas en Cloud Run; menú publicado verificado en [Chrome](https://github.com/veogeo/geonoxt/actions/runs/50470620331); pendiente de aceptación del usuario.

- [#121](https://github.com/veogeo/geonoxt/issues/121): reconstrucción de documentos, historias y tableros del laboratorio; pendiente de confirmación del usuario.

- [MapStore #26](https://github.com/veogeo/geonoxt-mapstore-client/issues/26): caché de entradas y navegación táctil; comprobar tras el despliegue y esperar confirmación.

- [MapStore #26](https://github.com/veogeo/geonoxt-mapstore-client/issues/26): Chrome localizó el toque en un icono sin enlace. MapStore PR 28 agrega apertura desde toda la tarjeta. Versión 87c91bee5f8b, [Actions](https://github.com/veogeo/geonoxt-mapstore-client/actions/runs/50528907266). Pendiente validación tras despliegue y confirmación del usuario.
- [#121](https://github.com/veogeo/geonoxt/issues/121): documentos 62–64, mapa 65, historias 57 y 60, tableros 58 y 61. Chrome confirmó mapas WMS y menú de exportación en [Actions](https://github.com/veogeo/geonoxt/actions/runs/50526886137). Las portadas requerían guardar thumbnail_path; esta revisión lo corrige. Pendiente verificación final y confirmación del usuario.

- [MapStore #26](https://github.com/veogeo/geonoxt-mapstore-client/issues/26): MapStore PR 28 e integración GeoNoXT PR 133 publicados en Cloud Run. [Chrome](https://github.com/veogeo/geonoxt/actions/runs/50530307004) abrió map/65 al primer toque y no registró errores de miniaturas. La primera carga tardó 31,2 s en esa ejecución y 3–4 s en otras; se registrarán tiempos de navegación para localizar la demora. Pendiente de confirmación del usuario.
- [#121](https://github.com/veogeo/geonoxt/issues/121): [Chrome](https://github.com/veogeo/geonoxt/actions/runs/50526886137) confirmó los mapas 65, 57, 58, 60 y 61. PR 133 guarda portadas reales para los documentos 62–64; PR 134 separa la creación de la consulta WMS. Pendiente de confirmación del usuario.
- [COG y otros formatos #33](https://github.com/veogeo/geoserver-cloud/issues/33): la comprobación de exportación del [despliegue](https://github.com/veogeo/geonoxt/actions/runs/50529790473) obtuvo HTTP 502 tras 60 s de espera en GeoServer. La revisión de GeoNoXT está activa; la exportación COG requiere nueva verificación.
