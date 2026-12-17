# Seguimiento de incidencias GeoNoXT

Índice retrospectivo al 17 de diciembre de 2026. GitHub conserva la descripción, solución, evidencia y pasos pendientes de cada incidencia. Los estados son una instantánea y pueden cambiar. Una compilación correcta no acredita un despliegue ni una prueba en navegador.

## Corrección de descargas

- [Ruta directa al GeoServer propio](https://github.com/veogeo/geonoxt-mapstore-client/issues/9)
- [GeoPackage y formatos anunciados](https://github.com/veogeo/geonoxt-mapstore-client/issues/10)
- [Registro de WPS Download](https://github.com/veogeo/geoserver-cloud/issues/16)

[Evaluación de formatos y tiempos de espera](DOWNLOAD-OPTIONS.md)

## Procedimiento para cambios futuros

1. Buscar incidencias existentes en el repositorio responsable. Reutilizar la incidencia si cubre el mismo problema.
2. Registrar síntoma, impacto, causa confirmada o hipótesis y pasos de reproducción. Evitar tokens, credenciales y datos personales.
3. Añadir solución, archivos de overlay o parche, versión fijada, commits y enlaces a ejecuciones de CI.
4. Registrar por separado las pruebas de código, compilación, despliegue y verificación en ejecución. Anotar resultados y bloqueos.
5. Vincular incidencias entre repositorios y añadir una actualización cuando cambie el estado. Cerrar cuando se cumplan los criterios de aceptación o documentar la razón del cierre.

## Incidencias por repositorio

### geonoxt

- [Handle OIDC `prompt=none` requests in GeoNode's OAuth validator](https://github.com/veogeo/geonoxt/issues/117) · abierta
- [Normalize SITEURL when generating login URLs](https://github.com/veogeo/geonoxt/issues/116) · abierta
- [Align GeoNode Compose with the rebuilt local image tag](https://github.com/veogeo/geonoxt/issues/115) · abierta
- [Exclude local credentials from the GeoNode Docker build context](https://github.com/veogeo/geonoxt/issues/114) · abierta
- [Authenticate GeoNode APIs with the active OIDC JWT access token](https://github.com/veogeo/geonoxt/issues/113) · abierta
- [Use the GeoNoXT MapStore client fork as GeoNode dependency](https://github.com/veogeo/geonoxt/issues/112) · abierta
- [Remove GeoServer Cloud opaque-token introspection after JWT migration](https://github.com/veogeo/geonoxt/issues/111) · abierta
- [Issue signed OIDC JWT access tokens for GeoServer Cloud](https://github.com/veogeo/geonoxt/issues/110) · abierta
- [Support JWT-sized OAuth access tokens in GeoNode storage](https://github.com/veogeo/geonoxt/issues/109) · abierta
- [Generación de miniaturas falla con almacenamiento remoto](https://github.com/veogeo/geonoxt/issues/108) · abierta
- [Construcciones locales y Cloud Run usan versiones distintas](https://github.com/veogeo/geonoxt/issues/107) · abierta
- [GeoServer Cloud y GeoNoXT usan almacenamiento y rutas inconsistentes](https://github.com/veogeo/geonoxt/issues/106) · abierta
- [Keepalive de GeoServer genera tráfico externo y reinicios fríos](https://github.com/veogeo/geonoxt/issues/105) · abierta
- [Estáticos de MapStore se vuelven a descargar en Firefox](https://github.com/veogeo/geonoxt/issues/104) · abierta
- [Miniaturas privadas se descargan de nuevo en cada apertura](https://github.com/veogeo/geonoxt/issues/103) · abierta
- [Catalogue viewer: 3D imagery zoom and ArcGIS extent failures](https://github.com/veogeo/geonoxt/issues/85) · abierta
- [3D Tiles uploads derive false geographic extents from local coordinates](https://github.com/veogeo/geonoxt/issues/83) · abierta
- [3D Tiles ZIP loses referenced content files in storage](https://github.com/veogeo/geonoxt/issues/80) · cerrada
- [Visor 3D dispara zoomToExtent sin tamaño de mapa](https://github.com/veogeo/geonoxt/issues/78) · cerrada
- [Las fichas 3D pierden el subtipo en detail_url de MapStore](https://github.com/veogeo/geonoxt/issues/76) · cerrada
- [3D Tiles crea ResourceBase sin Dataset en cargas ZIP y URL](https://github.com/veogeo/geonoxt/issues/73) · cerrada
- [La importación remota puede caducar mientras espera en Taskferry](https://github.com/veogeo/geonoxt/issues/70) · cerrada
- [Remote GeoNode WMS registration times out on large capabilities documents](https://github.com/veogeo/geonoxt/issues/67) · cerrada
- [GeoNode remote registration fails when caching OWSLib XML](https://github.com/veogeo/geonoxt/issues/64) · cerrada
- [GeoNode WMS adapter returns a tuple in remote registration](https://github.com/veogeo/geonoxt/issues/61) · cerrada
- [GeoNode remote registration returns a handler instead of WMS capabilities](https://github.com/veogeo/geonoxt/issues/58) · cerrada
- [Vector upload callback loses Taskferry bound argument](https://github.com/veogeo/geonoxt/issues/55) · cerrada
- [GeoNode remote registration masks upstream failures as 404](https://github.com/veogeo/geonoxt/issues/53) · cerrada
- [COG publication fails the post-publication store/SRID check](https://github.com/veogeo/geonoxt/issues/51) · cerrada
- [Vector upload: Taskferry chord passes results as execution ID](https://github.com/veogeo/geonoxt/issues/50) · cerrada
- [GeoTIFF publication fails when GDAL receives a storage URI](https://github.com/veogeo/geonoxt/issues/47) · cerrada
- [GeoJSON upload fails when importer opens a storage reference as a local file](https://github.com/veogeo/geonoxt/issues/46) · cerrada
- [Make middleware tests compatible with Cloud authentication](https://github.com/veogeo/geonoxt/issues/30) · cerrada
- [Prevent caching of GeoServer proxy responses](https://github.com/veogeo/geonoxt/issues/29) · cerrada
- [Transfer permissions to the new resource owner](https://github.com/veogeo/geonoxt/issues/28) · cerrada
- [GNX-GS-004 GeoServer Cloud WebUI no ofrece login OIDC](https://github.com/veogeo/geonoxt/issues/27) · abierta
- [Completar la paridad de ACL y retirar la compatibilidad heredada de GeoFence](https://github.com/veogeo/geonoxt/issues/26) · abierta
- [GNX-GS-002 Nginx apunta al GeoServer legacy y las capas mezclan URLs OGC](https://github.com/veogeo/geonoxt/issues/25) · cerrada
- [La prueba Bearer de GeoServer Cloud usa una base distinta a la introspección de GeoNode](https://github.com/veogeo/geonoxt/issues/24) · cerrada
- [ExecutionRequest no devuelve source="upload_workflow" para una carga](https://github.com/veogeo/geonoxt/issues/23) · cerrada
- [El endpoint de ExecutionRequest cambió el código de respuesta para usuarios anónimos](https://github.com/veogeo/geonoxt/issues/22) · cerrada
- [La validación al eliminar un manager no devuelve user_is_manager](https://github.com/veogeo/geonoxt/issues/21) · cerrada
- [ProfileAutocomplete omite usuarios disponibles en los tests de metadatos](https://github.com/veogeo/geonoxt/issues/20) · cerrada
- [La autocompletación de usuarios omite miembros de grupos públicos](https://github.com/veogeo/geonoxt/issues/19) · cerrada
- [Los endpoints de permisos devuelven grupos y permisos distintos a los esperados](https://github.com/veogeo/geonoxt/issues/18) · cerrada
- [test_base_resources recibe una URI de tesauro con puerto 8002 en vez de 8000](https://github.com/veogeo/geonoxt/issues/17) · cerrada
- [El fixture de thumbnails falla con una clave foránea a django_content_type](https://github.com/veogeo/geonoxt/issues/16) · cerrada
- [WmsServiceHarvestingTestCase falla porque el puerto 8000 está ocupado](https://github.com/veogeo/geonoxt/issues/15) · cerrada
- [La suite no crea el grupo registered-members requerido por pruebas de visibilidad](https://github.com/veogeo/geonoxt/issues/14) · cerrada
- [Los tests de proveedores OIDC fallan al resolver provider_class](https://github.com/veogeo/geonoxt/issues/13) · cerrada
- [CreateLayerCoreTest conecta a una base de datos de prueba inexistente](https://github.com/veogeo/geonoxt/issues/12) · cerrada
- [Falta el comando load_thesaurus](https://github.com/veogeo/geonoxt/issues/11) · cerrada
- [`test_dataset_creation_with_custom_srs` falla si no se define `TEST_RUN_INTERNAL_APPS`](https://github.com/veogeo/geonoxt/issues/10) · cerrada
- [El test UTM de miniaturas no publica la capa antes de pedir su miniatura](https://github.com/veogeo/geonoxt/issues/9) · cerrada
- [La creación de capas en GeoServer Cloud usa el workspace predeterminado `ne`](https://github.com/veogeo/geonoxt/issues/8) · cerrada
- [La creación de capas expone `fid` y rompe las expectativas de atributos clásicos](https://github.com/veogeo/geonoxt/issues/7) · cerrada
- [Las pruebas de miniaturas usan un SITEURL inaccesible desde el contenedor Django](https://github.com/veogeo/geonoxt/issues/6) · cerrada
- [Las pruebas de miniaturas dependen de capas de ejemplo ausentes en GeoServer Cloud](https://github.com/veogeo/geonoxt/issues/5) · cerrada
- [Las pruebas vectoriales pierden permisos de reemplazo después de ejecutar seguridad](https://github.com/veogeo/geonoxt/issues/4) · cerrada
- [Al copiar un recurso, el usuario que inició la copia puede perder los permisos de propietario](https://github.com/veogeo/geonoxt/issues/3) · cerrada
- [Las pruebas de seguridad y carga vectorial fallan al ejecutarse juntas](https://github.com/veogeo/geonoxt/issues/2) · cerrada
- [Integrate GeoServer Cloud 3 with the GeoNode Docker deployment](https://github.com/veogeo/geonoxt/issues/1) · abierta

### geonoxt-mapstore-client

- [MapStore: refresh active-IdP access tokens](https://github.com/veogeo/geonoxt-mapstore-client/issues/22) · abierta
- [Do not force GeoNode login while loading MapStore](https://github.com/veogeo/geonoxt-mapstore-client/issues/21) · abierta
- [Encode the PKCE SHA-256 digest as bytes](https://github.com/veogeo/geonoxt-mapstore-client/issues/20) · abierta
- [Triage and remediate MapStore client dependency advisories](https://github.com/veogeo/geonoxt-mapstore-client/issues/19) · abierta
- [Send the active OIDC JWT to GeoNode APIs](https://github.com/veogeo/geonoxt-mapstore-client/issues/18) · abierta
- [Regenerate checked-in MapStore assets with the OIDC JWT client](https://github.com/veogeo/geonoxt-mapstore-client/issues/17) · abierta
- [Use the active OIDC issuer's JWT access token for OGC requests](https://github.com/veogeo/geonoxt-mapstore-client/issues/16) · abierta
- [Callback OIDC bloquea el catálogo y fuerza inicio de sesión](https://github.com/veogeo/geonoxt-mapstore-client/issues/15) · abierta
- [WFS-T pierde QName o envía Bearer vacío](https://github.com/veogeo/geonoxt-mapstore-client/issues/14) · abierta
- [Editor de estilos pierde el contexto del dataset y el descubrimiento de formatos](https://github.com/veogeo/geonoxt-mapstore-client/issues/13) · abierta
- [URLs de teselas cambian al volver a abrir el mismo dataset](https://github.com/veogeo/geonoxt-mapstore-client/issues/12) · abierta
- [Rutas de visor y cámara incorrectas para 3D Tiles y COG](https://github.com/veogeo/geonoxt-mapstore-client/issues/11) · abierta
- [Export Data omite GeoPackage y formatos anunciados por WFS](https://github.com/veogeo/geonoxt-mapstore-client/issues/10) · abierta
- [Solicitudes OGC al GeoServer propio pasan innecesariamente por proxy](https://github.com/veogeo/geonoxt-mapstore-client/issues/9) · abierta

### geoserver-cloud

- [Make the ACL Data Access Rules page compatible with strict Content Security Policy](https://github.com/veogeo/geoserver-cloud/issues/32) · abierta
- [Accept standard JWT access tokens and bridge validated identity to GeoServer security](https://github.com/veogeo/geoserver-cloud/issues/31) · abierta
- [Make the optional WebUI OIDC filter initializer idempotent](https://github.com/veogeo/geoserver-cloud/issues/30) · abierta
- [Align Tileverse Storage version with Parquetry's runtime API](https://github.com/veogeo/geoserver-cloud/issues/29) · abierta
- [Remove gateway opaque-token expectations after moving JWT validation to GeoServer services](https://github.com/veogeo/geoserver-cloud/issues/28) · abierta
- [Make GeoServer WebUI OIDC login opt-in through the deployment environment](https://github.com/veogeo/geoserver-cloud/issues/27) · abierta
- [Validate OIDC Bearer JWTs independently in each GeoServer Cloud service](https://github.com/veogeo/geoserver-cloud/issues/26) · abierta
- [Publish GeoServer Cloud images to GHCR with `latest` and use them in the integrated Compose stack](https://github.com/veogeo/geoserver-cloud/issues/25) · abierta
- [Use JWT-only OIDC validation for GeoServer Cloud Bearer requests](https://github.com/veogeo/geoserver-cloud/issues/24) · abierta
- [WPS Download se empaqueta pero no se registra](https://github.com/veogeo/geoserver-cloud/issues/22) · abierta
- [Teselas GWC se vuelven a transferir al navegador](https://github.com/veogeo/geoserver-cloud/issues/21) · abierta
- [Sesiones de gateway y WebUI se pierden entre instancias](https://github.com/veogeo/geoserver-cloud/issues/20) · abierta
- [Suscripciones anónimas Pub/Sub se acumulan sin caducidad](https://github.com/veogeo/geoserver-cloud/issues/19) · abierta
- [Impresión WebUI y MapFish fallan en la imagen Cloud](https://github.com/veogeo/geoserver-cloud/issues/18) · abierta
- [SLDService falla al cargar dependencias en REST](https://github.com/veogeo/geoserver-cloud/issues/17) · abierta
- [WPS anuncia DownloadEstimator pero omite Download y GeoPackage](https://github.com/veogeo/geoserver-cloud/issues/16) · abierta
