# Seguimiento de incidencias

## Estado de aceptación

- [#121](https://github.com/veogeo/geonoxt/issues/121), [MapStore #10](https://github.com/veogeo/geonoxt-mapstore-client/issues/10) y [MapStore #26](https://github.com/veogeo/geonoxt-mapstore-client/issues/26) cerrados tras revisión autorizada. [Chrome, intento 2](https://github.com/veogeo/geonoxt/actions/runs/50533729258/attempts/2) confirmó el catálogo, el selector y el primer toque. La demora ocasional anterior no se reprodujo.
- [GeoServer #33](https://github.com/veogeo/geoserver-cloud/issues/33) cerrado por decisión del usuario de conservar solo KMZ. Excel y KMZ pasaron en [exportaciones](https://console.cloud.google.com/run/jobs/executions/details/us-central1/geonoxt-content-lab-lxksj?project=166414900085); COG y NetCDF clásico/4 pasaron en [Cloud Run](https://console.cloud.google.com/run/jobs/executions/details/us-central1/geonoxt-content-lab-2v4pv?project=166414900085). KML independiente queda fuera del alcance.
- [#119](https://github.com/veogeo/geonoxt/issues/119) sigue abierto. Publicaciones y revisión activa verificadas. Falta evidencia de la entrega de la conversación a Codex Cloud.

## Historial de verificaciones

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

- Resultado final: [contenido y navegación](https://github.com/veogeo/geonoxt/actions/runs/50531248261) correctos. Carga fría: 3,0 s hasta tarjetas; respuesta inicial 143 ms, DOM 908 ms. Primer toque abre map/65; sin 404 de miniaturas. La causa de la pausa ocasional de 31 s sigue sin demostrarse. #26 y #121 esperan confirmación del usuario.
- #33 de GeoServer Cloud: la repetición en Cloud Run validó COG, NetCDF clásico y NetCDF-4 con GDAL y reproyección. La ejecución anterior había agotado la espera. [Ejecución b7fwk](https://console.cloud.google.com/run/jobs/executions/details/us-central1/geonoxt-content-lab-b7fwk?project=166414900085).

- [#121](https://github.com/veogeo/geonoxt/issues/121): mapa 65 visible en Chrome. Se reemplaza la escritura directa de mapas y aplicaciones por sus APIs específicas. Pendiente de ejecución y confirmación.

- [#121](https://github.com/veogeo/geonoxt/issues/121): PR 138 corrigió el mapa 65, cuyo resource_type era null. La API pública devuelve map y las aplicaciones 57/60 y 58/61 devuelven geostory y dashboard. Se guardaron portadas para los cinco recursos. [Cloud Run y Chrome](https://github.com/veogeo/geonoxt/actions/runs/50533729258) completaron la creación y la comprobación del listado de mapas. Pendiente de confirmación del usuario.
