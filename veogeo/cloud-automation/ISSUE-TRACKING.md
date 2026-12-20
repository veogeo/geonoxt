# Cloud delivery tracking

- [GeoNoXT #119](https://github.com/veogeo/geonoxt/issues/119) · open until user confirmation.
- [GeoNoXT PR #118](https://github.com/veogeo/geonoxt/pull/118) · merge-gated deployment and pinned inputs.
- [MapStore PR #23](https://github.com/veogeo/geonoxt-mapstore-client/pull/23) · merged, release workflow started.
- [GeoServer Cloud PR #34](https://github.com/veogeo/geoserver-cloud/pull/34) · merged, image workflow started.
- [MapStore #10](https://github.com/veogeo/geonoxt-mapstore-client/issues/10) · download menu correction, runtime confirmation pending.

- [GeoNoXT #121](https://github.com/veogeo/geonoxt/issues/121) · laboratorio de contenido sintético; validación en Cloud Run, pendiente de confirmación del usuario.

## Verificación del selector y contenido enriquecido

- [MapStore #10](https://github.com/veogeo/geonoxt-mapstore-client/issues/10): el selector mezclaba formatos WFS y WPS. MapStore 1abe4225242cadf75574393c677b6c0b3ac293d4 corrige la lista y conserva GeoPackage por WPS.
- [GeoNoXT PR 124](https://github.com/veogeo/geonoxt/pull/124): publicación y pruebas de exportación en [Actions](https://github.com/veogeo/geonoxt/actions/runs/50467166794). Cloud Run confirmó los formatos vectoriales y un GeoPackage con tablas válidas. Se corrige la persistencia de la referencia de imagen entre pasos para continuar a la comprobación del navegador.
- [Contenido #121](https://github.com/veogeo/geonoxt/issues/121): documentos 52/53, capas 54/55/59, mapa 56, historias 57/60 y tableros 58/61. Chrome comprobó su visualización desde Actions. Mantener las incidencias abiertas hasta la confirmación del usuario.

### Resultado en el navegador publicado

[Chrome en Actions](https://github.com/veogeo/geonoxt/actions/runs/50470620331) abrió el selector con un clic real y mostró GeoParquet, Arrow IPC, FlatGeobuf, JSON-FG, KMZ, Excel XLS/XLSX y GeoPackage, además de formatos clásicos. El evento sintético anterior solo mostraba el valor seleccionado y producía un falso negativo. La prueba ahora usa entrada de puntero de Chrome y comprueba las opciones visibles. La misma ejecución abrió el mapa 56, las historias 57 y 60 y los tableros 58 y 61.

La [verificación de Cloud Run](https://github.com/veogeo/geonoxt/actions/runs/50467166794) completó las exportaciones vectoriales, GeoPackage con tablas válidas y las pruebas ráster. La referencia de imagen del resumen falló después de las pruebas y se corrige en este cambio. Se mantiene abierta la aceptación de las incidencias hasta confirmación del usuario.

## Revisión de aceptación

#121, MapStore #10 y MapStore #26 cerrados tras [Chrome](https://github.com/veogeo/geonoxt/actions/runs/50533729258/attempts/2) y validación de exportaciones en Cloud Run. #33 permanece abierto por KML independiente. #119 permanece abierto por la entrega de la conversación a Codex Cloud. La revisión geonoxt-dev-geonode-00120-nw6 atendía el 100 % del tráfico al verificar.

[GeoServer #33](https://github.com/veogeo/geoserver-cloud/issues/33) cerrado. El usuario eligió KMZ como única variante para Google Earth. Excel, KMZ, COG y NetCDF clásico/4 verificados en Cloud Run.


## Revisión de incidencias del 19 de diciembre de 2026

Se revisaron 49 incidencias de GeoNoXT, MapStore y GeoServer Cloud. Quince se cerraron, cuatro por sustitución del objetivo histórico. Las 34 restantes tienen un plan individual en GitHub. Se conservaron los servicios y sus versiones.

El detalle y las pruebas se encuentran en [reports/ISSUE-TRACKING.md](../../reports/ISSUE-TRACKING.md). La prueba OIDC encontró una redirección a login sin `login_required`; el sondeo WMS agotó su tiempo de espera y fue cancelado.


## Revisión de las revisiones activas

GeoNoXT `geonoxt-dev-geonode-00120-nw6` atiende el 100 % del tráfico. Su manifiesto AMD64 corresponde al índice OCI del commit `a1b7778d562447df7b759fae7661c246ec481cea`. Los ocho servicios principales de GeoServer coinciden con los digests del registro.

[GeoNoXT #117](https://github.com/veogeo/geonoxt/issues/117) y [#114](https://github.com/veogeo/geonoxt/issues/114) tienen correcciones preparadas. La prueba OIDC sobre la imagen activa pasó y la protección del contexto pasó dos pruebas locales. El endpoint desplegado y el contexto completo requieren verificación posterior a la publicación. Las esperas de otros servicios y sus planes se detallan en [el índice principal](../../reports/ISSUE-TRACKING.md).

El contexto local también valida las credenciales antes de construir. La materialización con exclusión de entorno elimina archivos .env* a cualquier profundidad.

## Revisión ampliada del 20 de diciembre de 2026 UTC

[PR 144](https://github.com/veogeo/geonoxt/pull/144) alinea el registro principal con los pines activos y verifica las restricciones Python y el contexto materializado. La matriz de autenticación en Cloud Run y las pruebas de tipos de token se documentan en [el índice principal](../../reports/ISSUE-TRACKING.md). Las incidencias abiertas conservan sus planes individuales.

## Promoción de la revisión de incidencias

[PR 144](https://github.com/veogeo/geonoxt/pull/144) incorpora el registro de la imagen local y la promoción por digest. La fuente `9315e5be84afaebc2b25bf3e22b9da80b64a9a3c` se construyó y publicó como `sha256:100062675def371c98aff10b41b76b09bdddd443ea8312afcff6260cfe26c71d`. El despliegue y las comprobaciones de ejecución quedan pendientes de la fusión. El detalle por incidencia figura en [el índice principal](../../reports/ISSUE-TRACKING.md).

## Resultado de la revisión en la versión desplegada

La revisión `geonoxt-dev-geonode-00122-dln` recibe todo el tráfico con el digest registrado en el lock principal. [Actions](https://github.com/veogeo/geonoxt/actions/runs/50567836980) documenta la promoción y los intentos de verificación. GeoNoXT #111, #117 y #114, MapStore #20 y GeoServer #24 se cerraron tras comprobar sus criterios. Quedan 30 incidencias abiertas con motivos y planes en [el índice principal](../../reports/ISSUE-TRACKING.md). La latencia de WCS se sigue en #106 y los requisitos declarados de Django en #145.

[Las dos comprobaciones de Chrome](https://github.com/veogeo/geonoxt/actions/runs/50570143788) y [la ejecución automática](https://github.com/veogeo/geonoxt/actions/runs/50570144261) pasaron sin reiniciar la aplicación. #106 conserva el seguimiento de latencia.

El entorno guardado de Codex Cloud para estos repositorios figura como no ejecutable y usa master/main. #119 sigue abierto hasta publicar una configuración con cn-vg y validar la sesión.


## Verificación de aceptación del 20 de diciembre de 2026 UTC

GeoNoXT `00122-dln` continúa activo con la imagen `sha256:100062675def371c98aff10b41b76b09bdddd443ea8312afcff6260cfe26c71d`. La revisión de pruebas cerró [GeoNoXT #108](https://github.com/veogeo/geonoxt/issues/108), [MapStore #22](https://github.com/veogeo/geonoxt-mapstore-client/issues/22) y [GeoServer #17](https://github.com/veogeo/geoserver-cloud/issues/17), [#19](https://github.com/veogeo/geoserver-cloud/issues/19) y [#26](https://github.com/veogeo/geoserver-cloud/issues/26).

[GeoNoXT #149](https://github.com/veogeo/geonoxt/issues/149) registró la reparación puntual de la secuencia de ResourceBase de 4 a 65. Una inserción posterior se revirtió correctamente. [#150](https://github.com/veogeo/geonoxt/issues/150) investiga el origen. No se cambió el esquema ni se modificaron filas existentes.

La [documentación de diagnósticos](../../reports/diagnostics/README.md) conserva los comandos y los límites de cada prueba. Los issues restantes mantienen su plan individual. La sesión del gateway sin Bearer devolvió 403 y el PDF sintético 404. La revisión del código y los builds de CI se registran por separado de la ejecución en Cloud Run.

## Visor de documentos y acceso REST

- [GeoNoXT #152](https://github.com/veogeo/geonoxt/issues/152) sigue abierto hasta verificar el despliegue. El HTML de `document_embed.html` estaba vacío y el almacenamiento entregaba PDF como `application/octet-stream`. El parche agrega imagen, marco PDF o enlace según el tipo. `get_download_response` asigna MIME PDF e inline después del permiso, y las vistas permiten marcos del mismo origen. La descarga adjunta conserva su comportamiento.
- El cliente `gsxt_rest._upstream_request` usaba Basic para REST. Ahora reenvía el Bearer del usuario o genera uno desde su sesión. Si falta la identidad devuelve 401 sin contactar GeoServer. Las pruebas de regresión se ejecutan con la imagen desplegada en Cloud Run.
- La evidencia de diagnóstico corresponde a la revisión `geonoxt-dev-geonode-00122-dln`. La verificación del navegador y del servicio queda pendiente de la nueva revisión.

## GeoServer administrator role

The GeoNoXT JWT previously sent raw group names as roles and the Cloud Run
mapping translated `admin` to `ADMIN`. GeoServer requires
`ROLE_ADMINISTRATOR`. A group called admin could also appear on a regular
user. The overlay now issues a separate roles claim and reserves the
`noxtgeoserveradmin` authority for actual superusers. The OIDC UserInfo
response exposes the same filtered roles. The deployment synchronizes the
seven service mappings after the new issuer is active and tests both an
administrator and a temporary ordinary user with spoofed group names.
The temporary user and groups are rolled back. See GeoServer #31 and GeoNoXT
#27 for runtime verification.

## Django dependency metadata compatibility

The pinned MapStore, dynamic-rest and notification distributions declare
Django <5.3 while the application uses 6.1.3. The isolated image build applies
a bounded <6.2 compatibility declaration to these exact versions, updates
their RECORD hashes and runs pip check. The script fails on version or
metadata drift. This is a VeoGeo build override and does not assert upstream
support. Regression tests cover the declared range, dynamic serialization
and notification model imports. See GeoNoXT #145.

## Corrección del contrato REST de GeoServer

La ACL REST desplegada exigía el rol local `ADMIN` en las reglas
`/**:GET,HEAD` y `/**:POST,DELETE,PUT`. El filtro JWT entregaba
`ROLE_ADMINISTRATOR`, por lo que la autorización rechazaba al administrador.

La sincronización conserva `ADMIN` y añade `ROLE_ADMINISTRATOR` a esas
reglas. Usa las credenciales de servicio existentes para el ajuste de
arranque y verifica inmediatamente el acceso JWT. Revierte el cambio si
la verificación falla. La prueba de roles comprueba que un usuario ordinario
con nombres de grupo privilegiados sigue recibiendo 403.

La prueba reversible de Cloud Run [ejecución q72bq](https://console.cloud.google.com/run/jobs/executions/details/us-central1/geonoxt-content-lab-q72bq?project=geonoxt-dev-1)
obtuvo 200 para el administrador y 403 para el usuario ordinario.
Se añade la prueba de edición WFS-T y del ciclo de estilos mediante GSXT.
La promoción y las pruebas completas quedan pendientes de este PR.

## Disparador de despliegue y pruebas

El merge del PR 160 solo modificó el workflow y las pruebas bajo rutas excluidas
por `paths-ignore`, por lo que GitHub no inició Cloud Run. Se eliminan esas
dos exclusiones. El gate sigue exigiendo un PR fusionado en `cn-vg`.
Las actualizaciones de pruebas o del propio workflow vuelven a desplegar y
ejecutar los contratos. Los cambios exclusivos de índices siguen excluidos.

## Correcciones de aceptación de ACL, 3D y servicios

La prueba aislada de Cloud Run detectó que la ACL rechazaba Polygon
cuando el contrato exige MultiPolygon. El overlay normaliza polígonos
válidos a WGS84 y rechaza límites inválidos. La prueba
[q4zsr](https://console.cloud.google.com/run/jobs/executions/details/us-central1/geonoxt-content-lab-q4zsr?project=geonoxt-dev-1)
verificó reglas de usuario y grupo, eliminación repetida y fallo cerrado.
La carga ZIP de 3D Tiles tampoco alcanzaba su manejador. El parche
reconoce el tileset, verifica rutas y conserva archivos relacionados al
extraerlo. La prueba aislada verificó el reconocimiento y el rechazo de
rutas inseguras. La prueba completa de importación queda en la promoción.

Las verificaciones de impresión recorren los diseños publicados. La
prueba de WebUI inicia sesión por el gateway y comprueba controles ACL
y CSP. La prueba de caché solicita teselas WMS y WMTS por rutas vigentes.
La verificación de compilación y los resultados de ejecución se
registran por separado. La promoción completa sigue pendiente.
