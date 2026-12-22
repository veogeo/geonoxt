# Cloud delivery tracking

## Migración de APIs GeoNode y documentación

- [#189](https://github.com/veogeo/geonoxt/issues/189) · Abierta. Registro de rutas Tastypie, Dynamic REST y DRF hacia v4, diferencias de contrato y propuesta de separar `API_LOCKDOWN` de la documentación. La migración y los cambios de configuración quedan pendientes.

## Entrega verificada: exportaciones WFS

- [#185](https://github.com/veogeo/geonoxt/issues/185) · Cerrada tras [despliegue limpio](https://github.com/veogeo/geonoxt/actions/runs/50931182282).
- Los [PR 186](https://github.com/veogeo/geonoxt/pull/186) y [187](https://github.com/veogeo/geonoxt/pull/187) dimensionan el catálogo WFS y verifican el límite SQL mediante el job existente. WFS pasó de 2 a 8 conexiones para 4 solicitudes concurrentes; el presupuesto es 154 de 160.
- [Exportaciones](https://console.cloud.google.com/run/jobs/executions/details/us-central1/geonoxt-content-lab-q4lpf?project=geonoxt-dev-1): 15 formatos WFS y GeoPackage correctos; CSV 200 al primer intento. [Prueba concurrente](https://console.cloud.google.com/run/jobs/executions/details/us-central1/geonoxt-content-lab-hzjgs?project=geonoxt-dev-1): 12 de 12 solicitudes con cuatro trabajadores.
- GeoNoXT [4478e7c8](https://github.com/veogeo/geonoxt/commit/4478e7c828992db6c84ee25f74c344b54db25096), imagen `sha256:af1dd23357575c308798454e344ddbc41ce19f500f1e6a01801ac748e0237bfd`; GeoServer Cloud `cea783d3f5b7fd9a83fbe2432d84f5410832dbfb` y MapStore `3efde1b89713b9bd2121aca6152902a77346bb9e`. CI y ejecución se verificaron por separado.

## Entrega anterior verificada

Se verificaron las revisiones desplegadas y se registraron las correcciones en cada incidencia. Los resultados de CI y de ejecución se enlazan por separado.

- [GeoNoXT, fuente de la imagen](https://github.com/veogeo/geonoxt/commit/8700951304a3af1ca0e9f85f545817a09346d5a1).
- Imagen `us-central1-docker.pkg.dev/geonoxt-dev-1/geonoxt-dev-images/geonoxt@sha256:8840984d72b61a2e0f6cad77bec8d9e24bfbd5fa70ceb70ef898f2e0428915cf`.
- [Compilación y prueba del candidato WCS](https://github.com/veogeo/geonoxt/actions/runs/50786886993).
- [Publicación de GeoServer Cloud](https://github.com/veogeo/geoserver-cloud/actions/runs/50852224200) y [publicación de MapStore](https://github.com/veogeo/geonoxt-mapstore-client/actions/runs/50740441125).
- Se usaron `verify-environment-lock.py` y `build-local-image.sh` en Actions. El despliegue limpio reutilizó el digest verificado y creó revisiones nuevas de GeoNoXT y GeoServer.
- [MapStore 3efde1b89713](https://github.com/veogeo/geonoxt-mapstore-client/commit/3efde1b89713b9bd2121aca6152902a77346bb9e) y [GeoServer Cloud cea783d3f5b7f](https://github.com/veogeo/geoserver-cloud/commit/cea783d3f5b7fd9a83fbe2432d84f5410832dbfb).
- [Despliegue limpio](https://github.com/veogeo/geonoxt/actions/runs/50861113989/attempts/2) y [navegador con OIDC lento y COG](https://github.com/veogeo/geonoxt/actions/runs/50743399562).
- La comprobación entre revisiones de gateway y WebUI verificó la sesión y la página ACL.

| Repositorio | Incidencia | Estado |
| --- | --- | --- |
| geonoxt | [#185 · Evitar saturación del catálogo WFS durante exportaciones concurrentes](https://github.com/veogeo/geonoxt/issues/185) | Cerrada |
| geonoxt | [#176 · Evitar que la primera exportación ráster falle por el arranque de WCS](https://github.com/veogeo/geonoxt/issues/176) | Cerrada |
| geonoxt | [#170 · Invalidar permisos anónimos cuando Guardian no enumera los recursos visibles](https://github.com/veogeo/geonoxt/issues/170) | Cerrada |
| geonoxt | [#168 · Verificar entrada directa en frío y disponibilidad de impresión tras reinicios](https://github.com/veogeo/geonoxt/issues/168) | Cerrada |
| geonoxt | [#159 · Corregir el contrato de roles administrativos de GeoServer](https://github.com/veogeo/geonoxt/issues/159) | Cerrada |
| geonoxt | [#152 · El visor de documentos devuelve HTML vacío y PDF con MIME genérico](https://github.com/veogeo/geonoxt/issues/152) | Cerrada |
| geonoxt | [#150 · Investigar el origen del desfase de la secuencia de ResourceBase](https://github.com/veogeo/geonoxt/issues/150) | Cerrada |
| geonoxt | [#145 · Alinear requisitos declarados de Django en las dependencias activas](https://github.com/veogeo/geonoxt/issues/145) | Cerrada |
| geonoxt | [#119 · Coordinar compilación y despliegue de las tres ramas cn-vg en GitHub Actions](https://github.com/veogeo/geonoxt/issues/119) | Cerrada |
| geonoxt | [#106 · GeoServer Cloud y GeoNoXT usan almacenamiento y rutas inconsistentes](https://github.com/veogeo/geonoxt/issues/106) | Cerrada |
| geonoxt | [#103 · Miniaturas privadas se descargan de nuevo en cada apertura](https://github.com/veogeo/geonoxt/issues/103) | Cerrada |
| geonoxt | [#85 · Catalogue viewer: 3D imagery zoom and ArcGIS extent failures](https://github.com/veogeo/geonoxt/issues/85) | Cerrada |
| geonoxt | [#83 · 3D Tiles uploads derive false geographic extents from local coordinates](https://github.com/veogeo/geonoxt/issues/83) | Cerrada |
| geonoxt | [#27 · [GNX-GS-004] GeoServer Cloud WebUI no ofrece login OIDC](https://github.com/veogeo/geonoxt/issues/27) | Cerrada |
| geonoxt | [#26 · Completar la paridad de ACL y retirar la compatibilidad heredada de GeoFence](https://github.com/veogeo/geonoxt/issues/26) | Cerrada |
| geonoxt-mapstore-client | [#35 · Evitar espera duplicada de configuración OIDC durante el arranque](https://github.com/veogeo/geonoxt-mapstore-client/issues/35) | Cerrada |
| geonoxt-mapstore-client | [#30 · Render PDF document previews without a native browser PDF viewer](https://github.com/veogeo/geonoxt-mapstore-client/issues/30) | Cerrada |
| geonoxt-mapstore-client | [#19 · Triage and remediate MapStore client dependency advisories](https://github.com/veogeo/geonoxt-mapstore-client/issues/19) | Cerrada |
| geonoxt-mapstore-client | [#18 · Send the active OIDC JWT to GeoNode APIs](https://github.com/veogeo/geonoxt-mapstore-client/issues/18) | Cerrada |
| geonoxt-mapstore-client | [#16 · Use the active OIDC issuer's JWT access token for OGC requests](https://github.com/veogeo/geonoxt-mapstore-client/issues/16) | Cerrada |
| geonoxt-mapstore-client | [#15 · Callback OIDC bloquea el catálogo y fuerza inicio de sesión](https://github.com/veogeo/geonoxt-mapstore-client/issues/15) | Cerrada |
| geonoxt-mapstore-client | [#14 · WFS-T pierde QName o envía Bearer vacío](https://github.com/veogeo/geonoxt-mapstore-client/issues/14) | Cerrada |
| geonoxt-mapstore-client | [#13 · Editor de estilos pierde el contexto del dataset y el descubrimiento de formatos](https://github.com/veogeo/geonoxt-mapstore-client/issues/13) | Cerrada |
| geonoxt-mapstore-client | [#12 · URLs de teselas cambian al volver a abrir el mismo dataset](https://github.com/veogeo/geonoxt-mapstore-client/issues/12) | Cerrada |
| geonoxt-mapstore-client | [#11 · Rutas de visor y cámara incorrectas para 3D Tiles y COG](https://github.com/veogeo/geonoxt-mapstore-client/issues/11) | Cerrada |
| geonoxt-mapstore-client | [#9 · Solicitudes OGC al GeoServer propio pasan innecesariamente por proxy](https://github.com/veogeo/geonoxt-mapstore-client/issues/9) | Cerrada |
| geoserver-cloud | [#44 · Evitar la carrera al inicializar el almacén de claves en lecturas WFS concurrentes](https://github.com/veogeo/geoserver-cloud/issues/44) | Cerrada |
| geoserver-cloud | [#32 · Make the ACL Data Access Rules page compatible with strict Content Security Policy](https://github.com/veogeo/geoserver-cloud/issues/32) | Cerrada |
| geoserver-cloud | [#31 · Accept standard JWT access tokens and bridge validated identity to GeoServer security](https://github.com/veogeo/geoserver-cloud/issues/31) | Cerrada |
| geoserver-cloud | [#30 · Make the optional WebUI OIDC filter initializer idempotent](https://github.com/veogeo/geoserver-cloud/issues/30) | Cerrada |
| geoserver-cloud | [#28 · Remove gateway opaque-token expectations after moving JWT validation to GeoServer services](https://github.com/veogeo/geoserver-cloud/issues/28) | Cerrada |
| geoserver-cloud | [#21 · Teselas GWC se vuelven a transferir al navegador](https://github.com/veogeo/geoserver-cloud/issues/21) | Cerrada |
| geoserver-cloud | [#20 · Sesiones de gateway y WebUI se pierden entre instancias](https://github.com/veogeo/geoserver-cloud/issues/20) | Cerrada |
| geoserver-cloud | [#18 · Impresión WebUI y MapFish fallan en la imagen Cloud](https://github.com/veogeo/geoserver-cloud/issues/18) | Cerrada |

### Continuidad de Codex Cloud

La configuración guardada geonoxt-mapstore-client figura como no ejecutable y usa master/main. La [guía de continuidad](https://github.com/veogeo/geonoxt/blob/cn-vg/reports/CODEX-CLOUD-HANDOFF.md) recoge la configuración cn-vg necesaria. La lista de entornos no ofrece edición de esa configuración.

### Secuencia y caché verificadas

[#150](https://github.com/veogeo/geonoxt/issues/150) se cerró por mitigación verificada. El escritor histórico de la secuencia sigue sin atribución. La revisión de 88 registros PostgreSQL y de las operaciones administrativas de Cloud SQL no identificó al escritor anterior. Las dos colisiones muestran INSERT sin ID explícito. La secuencia activa y la inserción revertida se verificaron.

### Sesión entre revisiones

```text
SESSION_REVISION gateway geonoxt-dev-geoserver-c76109939a1 200 True
SESSION_REVISION gateway geonoxt-dev-geoserver-c94899661a1 200 True
SESSION_REVISION webui geonoxt-dev-geoserver-webui-c76109939a1 200 True
SESSION_REVISION webui geonoxt-dev-geoserver-webui-c94899661a1 200 True
SESSION_CROSS_REVISION_COMPLETE
```


- [GeoNoXT #119](https://github.com/veogeo/geonoxt/issues/119) · open until user confirmation.
- [GeoNoXT PR #118](https://github.com/veogeo/geonoxt/pull/118) · merge-gated deployment and pinned inputs.
- [MapStore PR #23](https://github.com/veogeo/geonoxt-mapstore-client/pull/23) · merged, release workflow started.
- [GeoServer Cloud PR #34](https://github.com/veogeo/geoserver-cloud/pull/34) · merged, image workflow started.
- [MapStore #10](https://github.com/veogeo/geonoxt-mapstore-client/issues/10) · download menu correction, runtime confirmation pending.

- [GeoNoXT #121](https://github.com/veogeo/geonoxt/issues/121) · laboratorio de contenido sintético; validación en Cloud Run, pendiente de confirmación del usuario.

- [Despliegue limpio final](https://github.com/veogeo/geonoxt/actions/runs/50861113989/attempts/2) y [PR 181](https://github.com/veogeo/geonoxt/pull/181) fijaron GeoServer Cloud y verificaron la reutilización local de WMS.
- [PR 180](https://github.com/veogeo/geonoxt/pull/180) protegió la secuencia de ResourceBase en el preflight y añadió reparación explícita. [Despliegue y prueba](https://github.com/veogeo/geonoxt/actions/runs/50846127396).
- [PR 46](https://github.com/veogeo/geoserver-cloud/pull/46) permitió cinco minutos de frescura en teselas anónimas y conservó la revalidación para solicitudes autenticadas. La prueba de Firefox en el mapa 65 registró cero bytes de red en las repeticiones.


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
