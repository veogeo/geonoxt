# Requisitos confirmados: imagen compartida GeoNoXT

Este documento reúne las instrucciones explícitas del usuario para el trabajo de Compose, Cloud Run y los overlays relacionados. Las capturas y los errores adjuntos son evidencia de fallas, no instrucciones de implementación.

## Reglas de repositorios y límites

- MapStore se corrige en el overlay/repositorio `geonoxt-mapstore-client` de `PycharmProjects`. No editar el submódulo `mapstore2`: es de solo lectura.
- El usuario ejecuta el build/publicación de MapStore con GitHub Actions. No hacer un build local de MapStore; usar el artefacto que el usuario indique como publicado.
- Los cambios de GeoServer Cloud pertenecen a su overlay correspondiente. No trasladarlos al código base de GeoNoXT.
- Los cambios de API v4 pertenecen a su overlay de API v4.
- `geonoxt/settings_gsxt_overlay.py` contiene configuración necesaria. Preservar y reconciliar sus reglas existentes; no reemplazarlo ni duplicar implementaciones divergentes. Las ampliaciones específicas de API v4 deben vivir en un módulo de settings overlay aparte que importe la configuración común.
- No hacer stage, commit ni revert de cambios preexistentes del usuario.

## Build y despliegue

- Producir un único artefacto final con un build Docker limpio ejecutado localmente.
- La misma imagen y digest deben funcionar en Docker Compose y Cloud Run; sus diferencias se resuelven por variables de entorno y recursos de plataforma.
- No usar Cloud Build ni un build independiente para Cloud Run.
- Primero verificar la imagen local en Compose. Cuando esté correcta, etiquetar y subir esa misma imagen a Artifact Registry y desplegarla en Cloud Run con OpenTofu, de acuerdo con la orden previa del usuario.
- No publicar ni desplegar una imagen que no haya superado la verificación local.

## Comportamiento por plataforma

- **Taskferry debe estar activo en ambos entornos.** En Compose, Taskferry usa el backend Celery con Redis. En Cloud Run, Taskferry usa Google Cloud Tasks. No omitir Taskferry ni volver a enrutar las tareas de Compose directamente por fuera de él.
- **En Cloud Run, WhiteNoise sirve `/static/` desde la imagen.** `STATIC_ROOT` es `/usr/src/geonode/staticfiles/` y se llena con `collectstatic` durante el Docker build. No montar `STATIC_ROOT` en GCSFuse ni ejecutar `invoke statics` como parte del bootstrap. GCSFuse se reserva para medios subidos y Assets; no registrar una ruta Django adicional para estáticos. Compose conserva su enrutamiento estático local ya existente.
- Mantener configuración de runtime en variables de entorno; no crear dos builds con comportamiento distinto.
- Reutilizar `settings_gsxt_overlay.py` como base común, preservando sus opciones de GeoServer Cloud, medios, impresión, autenticación de MapStore y sesiones OIDC. La API v4 agrega su configuración desde un settings overlay inyectado y no edita el módulo base.

## Proveedor OIDC y ubicación de cambios

- El proveedor activo hoy es GeoNode. Mantenerlo para este trabajo y no retrasar la corrección actual por una migración futura.
- No asumir que GeoNode será siempre el proveedor. El usuario puede cambiar a Keycloak u otro proveedor estándar; cada proveedor tiene sus propias URLs y configuración. No introducir un validador genérico que trate todos los proveedores como si tuvieran los mismos endpoints.
- Dejar documentado el punto de configuración y el impacto de una futura elección: login y emisión de tokens en GeoNode o el proveedor externo; obtención/sesión del token y solicitudes a GeoNode y GeoServer en MapStore; issuer, audiencia, JWKS y validación en GeoServer Cloud; variables/secrets y URLs en la configuración y despliegue de ambos servicios; y pruebas integrales de login, WFS-T y estilos. Cuando se cambie el proveedor, ambos servicios deben confiar en el proveedor activo.
- Los cambios propios de MapStore —incluidos autenticación OIDC, Bearer, WFS-T y estilos— se mantienen en su repositorio y en su overlay `veogeo/`. No repartirlos en overlays externos al repositorio MapStore.
- No implementar el cambio a Keycloak ni otro proveedor hasta que el usuario lo solicite; dejar preparada la configuración y esta guía de impacto.

## Estado verificado al cierre (2026-12-01)

### Imagen, Compose y Cloud Run

- Se generó localmente una sola imagen limpia, `geonoxt-local:shared-clean-20261201`, y se probó en Compose antes de publicarla. Compose quedó arriba: GeoNode y Celery saludables, scheduler de Taskferry activo y servicios auxiliares saludables; se conservaron los volúmenes.
- Compose usa `GEONODE_TASKFERRY_ENABLED=true`, `GEONODE_TASKFERRY_PROVIDER=celery` y el backend Celery de Taskferry sobre Redis. La revisión Cloud Run usa `GEONODE_TASKFERRY_ENABLED=true`, `GEONODE_TASKFERRY_PROVIDER=cloudtasks` y la cola Cloud Tasks. Se creó el permiso `roles/run.invoker` requerido por la cuenta de entrega.
- La imagen se subió a Artifact Registry como `geonoxt:shared-clean-20261201`. El digest OCI del índice es `sha256:33ac8d0ae22c81f700d042beea8c768c27581d28c608123635b4f0ebfc2ed8c4`; su manifiesto `linux/amd64` es `sha256:3cb4d6b149383cf8c7f4f52df6bca1335ccb1924d55ec584bc1349b075663a6f`. Cloud Run ejecuta ese manifiesto hijo del mismo índice.
- OpenTofu aplicó esa imagen al servicio GeoNode y al job bootstrap. La revisión `geonoxt-dev-geonode-00016-l4r` está lista y recibe el 100% del tráfico. Se añadió un destino explícito `TRAFFIC_TARGET_ALLOCATION_TYPE_LATEST` en OpenTofu; antes, el servicio estaba fijado a la revisión 14 y una imagen nueva no recibía tráfico.
- Cloud Run conserva WhiteNoise como único handler de `/static/`; `GET /static/geonode/css/base.css` respondió 200. `NOXT_STATIC_SERVING_MODE` ya no se configura. `NOXT_MEDIA_SERVING_MODE=django` aplica únicamente a medios subidos. Los estáticos deben provenir del `STATIC_ROOT` incluido en la imagen.
- Las rutas `/api/v4/openapi.json`, `/api/v4/swagger/` y `/api/v4/redoc/` respondieron 200 en Compose. En Cloud Run, una solicitud sin sesión recibe 403 con `Sign in to discover API contracts.`; no reproduce el 500 anterior, pero falta confirmar las tres rutas desde una sesión autenticada de navegador. El Mac estaba bloqueado durante esta comprobación.
- Una auditoría completa de OpenTofu deja un único recurso con cambio pendiente: GeoServer Cloud. El plan ajustaría el marcador `NOXT_CLOUDRUN_DEPLOYMENT_REVISION` y quitaría anotaciones `client` que escribió `gcloud`. No se aplicó para evitar crear una revisión ajena a la publicación de GeoNode; la revisión 19 de GeoServer Cloud ya contiene los límites de memoria corregidos. Revisar ese cambio por separado antes del siguiente despliegue de GeoServer Cloud.

### WFS, MapStore y memoria

- GeoServer Cloud publicó en `GetCapabilities` el tipo exacto `municipios_cdmx_6bdf20bac771f500ef14a853ed5ae9fa`. `GetFeature` sin prefijo en WFS 1.1 y 2.0 respondió 200 y devolvió una entidad. El primer `GetCapabilities` tardó 115 s por arranque en frío; las dos consultas siguientes respondieron en menos de 2 s. Esto confirma que el tipo existe y se puede leer ahora, pero no sustituye una prueba autenticada del guardado de estilo/WFS-T desde MapStore.
- La base conservada de Compose no contiene ese feature type; por eso el mismo dato no pudo compararse en ambos entornos localmente. No se importó ni modificó información de los volúmenes.
- La wheel publicada por el Actions run `46757438922`, commit `1c53d2c0926694da4968592c141c2350a0414031`, SHA-256 `2c55716bb81877334154400ffd6148df3f88f7d979cac1ade33edb89d6394757`, quedó fijada en el build compartido. Incluye el fallback OIDC same-origin y las correcciones de namespace WFS-T. No se construyó MapStore localmente ni se tocó el submódulo `MapStore2`.
- La revisión 14 de GeoNode no registró eventos de límite de memoria. Los 27 eventos de OOM históricos ocurrieron en GeoServer Cloud antes de la revisión 19: la JVM calculaba `MaxRAMPercentage=40` sobre los 8 GiB agregados de la instancia, aunque cada contenedor Java tenía un límite menor. Los límites por contenedor `-Xmx` ya están aplicados y no se observaron OOM posteriores a la revisión 19.
- No hay evidencia de que los workers Celery causaran esos OOM; separar workers no corresponde a este diagnóstico. GeoServer Cloud sí registró errores transitorios de conexión PostgreSQL durante la inicialización en frío; la respuesta WFS posterior fue correcta. Vigilar esas conexiones si reaparecen.

## Verificación requerida en cambios futuros

1. Construir una sola imagen local limpia y probarla en Compose con Taskferry/Celery/Redis y WhiteNoise.
2. Solo después de pasar Compose, subir ese mismo digest a Artifact Registry y aplicar OpenTofu; nunca usar Cloud Build para construir una segunda imagen de GeoNoXT.
3. Verificar que Cloud Run apunte al digest publicado y que el 100% del tráfico vaya a la última revisión lista.
4. Probar API v4 y flujos de edición con una sesión autenticada; probar WFS con el typename real.
5. Revisar métricas y logs de memoria del servicio y de cada contenedor antes de proponer separar workers.

## Actualización: documentación API v4 (2026-12-01)

- API v4 usa `drf-spectacular==0.30.0` para generar el esquema OpenAPI y sus vistas oficiales de Swagger UI y ReDoc. No mantener un generador OpenAPI ni una interfaz Swagger propios.
- Se conserva únicamente `JSONAPIAutoSchema`, un adaptador DRF-Spectacular para describir el sobre JSON:API de endpoints que no declaran serializers DRF. Las rutas continúan bajo `/api/v4/` y el esquema escanea solo las rutas de API v4.
- La falla de Swagger era `SwaggerUIStandalonePreset is not defined`, causada por la carga de la interfaz personalizada. La vista oficial de DRF-Spectacular carga el bundle y el preset correctamente.
- En Compose, el esquema, Swagger y ReDoc respondieron 200 y el esquema generó OpenAPI 3.1 con 104 rutas. Cloud Run también fue revisado desde el navegador autenticado: Swagger muestra las operaciones y el esquema; el bundle, el preset y la solicitud del esquema cargaron correctamente, sin ese error de JavaScript.
- Se construyó localmente `geonoxt-local:drf-spectacular-20261201`, se verificó en Compose y se publicó la misma imagen como `geonoxt:drf-spectacular-20261201`. Digest OCI del índice: `sha256:e8cfd8c49099d8b4a6bade0ce48bcaa4811b2fcd322b39cfbb248438afe0270b`; manifiesto `linux/amd64`: `sha256:9ae8c49aa8655380c649cf71db9deab164644b6c69a8890d9a5fb506b4248fc9`.
- OpenTofu actualizó el servicio GeoNode y el job bootstrap. La revisión Cloud Run `geonoxt-dev-geonode-00017-bdj` está lista y recibe el 100% del tráfico. GeoServer Cloud no se modificó.

Esta actualización reemplaza únicamente el estado anterior que decía que faltaba confirmar Swagger desde una sesión autenticada; las demás observaciones y límites de ese cierre permanecen vigentes.

## Actualización: wheel MapStore con regla Bearer (2026-12-01)

- El Actions run [`46757438922`](https://github.com/veogeo/geonoxt-mapstore-client/actions/runs/46757438922) terminó exitosamente en `cn-vg`, commit `1c53d2c0926694da4968592c141c2350a0414031`. La wheel publicada tiene SHA-256 `2c55716bb81877334154400ffd6148df3f88f7d979cac1ade33edb89d6394757`.
- Se construyó en local una única imagen limpia, `geonoxt-local:mapstore-bearer-20261201`, y Compose la verificó antes del push. Django y Celery quedaron saludables, el scheduler de Taskferry activo; `/api/v4/openapi.json`, Swagger, ReDoc y el CSS servido por WhiteNoise respondieron 200. Compose mantiene `GEONODE_TASKFERRY_ENABLED=true` con `GEONODE_TASKFERRY_PROVIDER=celery`.
- Se publicó esa misma imagen como `us-central1-docker.pkg.dev/geonoxt-dev-1/geonoxt-dev-images/geonoxt:mapstore-bearer-20261201`. Digest del índice OCI: `sha256:c8b97e3753ec8cd797aaf377f5502423a2ab1840d83628a91ac32132a314d62b`; manifiesto `linux/amd64` ejecutado por Cloud Run: `sha256:d917cf1c51c8eb96c9eacfc691480b5f86fcdd413731bd81d7413f5fb32f22b3`.
- OpenTofu actualizó únicamente el servicio GeoNode y el job bootstrap; el plan dirigido tuvo 0 altas, 2 cambios y 0 destrucciones. La revisión `geonoxt-dev-geonode-00018-btt` quedó `Ready=True` con 100% del tráfico y el digest hijo publicado. Cloud Run tiene `NOXT_MAPSTORE_GEOSERVER_BEARER_ENABLED=true`, Taskferry habilitado con `cloudtasks`; GeoServer Cloud no se recreó.
- La página principal y WhiteNoise (`/static/geonode/css/base.css`) respondieron 200. El smoke check sin sesión dio 403 en `/api/v4/openapi.json`, pero Swagger y ReDoc respondieron 500 al intentar renderizar esa denegación: el log muestra `InvalidTemplateEngineError: Could not find config for 'django' in settings.TEMPLATES`. Esto se limita a la solicitud anónima; no se volvió a probar la interfaz con sesión en esta actualización.
- El plan completo posterior a la aplicación dejó únicamente un cambio pendiente en `google_cloud_run_v2_service.geoserver_cloud[0]`. Se dejó intacto porque corresponde al drift previo de GeoServer Cloud, no a este despliegue de GeoNode.

## Despliegue del wheel MapStore 1c53d2c (2026-12-01)

- El run [`46757438922`](https://github.com/veogeo/geonoxt-mapstore-client/actions/runs/46757438922), commit `1c53d2c0926694da4968592c141c2350a0414031`, terminó con 368 pruebas aprobadas; las cuatro pruebas OIDC que habían fallado en el reporte anterior pasan en este run. El wheel tiene SHA-256 `2c55716bb81877334154400ffd6148df3f88f7d979cac1ade33edb89d6394757`.
- Se construyó una sola imagen local, `geonoxt-local:mapstore-1c53d2c`, desde ese wheel. Django quedó saludable en Compose; `/`, `/catalogue/`, `/api/v4/openapi.json`, `/api/v4/swagger/` y `/api/v4/redoc/` respondieron 200 localmente.
- Esa misma imagen se publicó como `us-central1-docker.pkg.dev/geonoxt-dev-1/geonoxt-dev-images/geonoxt:mapstore-client-1c53d2c09266`; digest del índice OCI `sha256:2913ddd7e7cdbaf65ad0ea85774b05a6d8fe65c9a8adfa70c1444017b361f369`, manifiesto `linux/amd64` usado por Cloud Run `sha256:fe8c83b38efa3626502e6c225af26774808d75d41b2e7b6e3c8f9d8344111edf`.
- OpenTofu aplicó 0 altas, 3 cambios y 0 destrucciones: imagen nueva para GeoNode y su job bootstrap, y CORS de GeoServer Cloud para aceptar `Authorization`. La revisión `geonoxt-dev-geonode-00019-fmq` quedó lista con 100% del tráfico y sirve la nueva etiqueta.
- Desde los endpoints públicos, `GetCapabilities` y `GetFeature` WFS 1.1.0 aceptaron `typeName=geonode:prueba_ex_1`; `GetFeature` devolvió `prueba_ex_1.1`. La preflight a `/wfs` y `/ows` devolvió `access-control-allow-headers: content-type, authorization`.
- No se envió una transacción WFS-T ni se guardó o creó un estilo durante esta comprobación, porque ambas operaciones modificarían la capa o los estilos compartidos. El smoke de GeoNode sin sesión devolvió 403 para el esquema; Swagger/ReDoc anónimos terminaron en 500 al intentar renderizar la denegación por la falta del alias Django en `TEMPLATES`. Eso no comprueba el flujo con la sesión autenticada del navegador.

## Respuestas confirmadas por el usuario

1. Compose: `GEONODE_TASKFERRY_ENABLED=true`, `GEONODE_TASKFERRY_PROVIDER=celery` y Taskferry configura el backend Celery/Redis. Cloud Run: Taskferry con `cloudtasks`.
2. WhiteNoise permanece habilitado en la imagen compartida; en Cloud Run es el único handler de `/static/`. Compose conserva su enrutamiento estático existente.
3. `settings_gsxt_overlay.py` es el módulo común; preservar su contenido y agregar comportamiento mediante los overlays correspondientes.
4. Diagnosticar la causa de memoria de Cloud Run y separar workers si la evidencia muestra que causan los reinicios.
5. Tras pasar Compose, subir el mismo digest a Artifact Registry y aplicar OpenTofu a Cloud Run.

## Actualización: límite temporal de conexiones PostgreSQL (2026-12-01)

- Los logs de la revisión `geonoxt-dev-geonode-00019-fmq` relacionan el 503 de `/api/v2/datasets` y errores cercanos de `/api/v2/reqrules` con PostgreSQL agotando las conexiones no reservadas para superusuarios.
- La instancia actual es `db-f1-micro`, PostgreSQL 15, sin flags SQL explícitos en el estado de Terraform. En el tier pequeño, Cloud SQL usa 25 conexiones por defecto.
- A petición del usuario, `deployments/cloud-run/variables.tf`, `main.tf` y `terraform.auto.tfvars` configuran `sql_max_connections=35`. Terraform ya aplicó el cambio; la instancia `geonoxt-dev-postgres` reinició, volvió a estado `RUNNABLE` y mantiene el tier `db-f1-micro`. La verificación de Cloud SQL confirmó la bandera `max_connections=35`.
- Verificar ahora que `/api/v2/datasets` y `/api/v2/reqrules` respondan tras el reinicio y vigilar memoria y conexiones antes de subir más el límite. Cloud SQL estima 2–3 MB por conexión inactiva; las consultas activas consumen memoria adicional.

## Actualización: wheel MapStore 46811377613 y verificación pendiente (2026-12-01)

- El Actions run [`46811377613`](https://github.com/veogeo/geonoxt-mapstore-client/actions/runs/46811377613) terminó exitosamente en `cn-vg`, commit `ef0faf20374deca0ee13dd1a7aa820136d64d2b6`. Lint, pruebas y compilación de producción pasaron. El wheel publicado tiene SHA-256 `eb1cb55e9bdd566feb9ae2d411ea33c5a52023bb4f011cfb521e74377bec3421`.
- El Dockerfile del runtime quedó fijado a ese wheel y se construyó sin caché una imagen `linux/amd64`, `geonoxt-local:mapstore-ef0faf20374d`. Su ID local es `sha256:1f2b3e47db6a78bdc8892806cf5fa965a60a385a6453c62bf3ad32524b99673a`.
- Para Compose se usaron archivos temporales fuera del checkout: `.env_dev` apunta a `localhost` para servicios que dentro de Compose requieren nombres DNS (`db`, `redis`, `geoserver`), y el script de inicialización no creó `geonode_data` porque el rol `geonode` ya existía. Se creó esa base únicamente en el volumen local nuevo de esta prueba. Django quedó `healthy` y la página respondió 200 desde dentro del contenedor; nginx quedó `unhealthy` y la solicitud desde el host expiró. El daemon de Docker después dejó de responder a las consultas, así que la comprobación integral de Compose no está aprobada.
- El plan dirigido de OpenTofu está guardado en `/private/tmp/geonoxt-mapstore-ef0faf20374d.tfplan`: 0 altas, 2 cambios, 0 destrucciones; actualiza la imagen de GeoNode y la del job bootstrap. No se aplicó ni se subió la imagen. La revisión activa sigue siendo `geonoxt-dev-geonode-00019-fmq` con 100% del tráfico.
- Las capturas más recientes siguen mostrando un fallo WFS-T: GeoServer responde `Feature type 'prueba_ex_1' is not available` para `typeName="geonode:prueba_ex_1"`. El usuario también confirma que la solicitud del navegador no lleva Bearer y que StyleEditor falla. El run de CI exitoso no demuestra que estos tres flujos estén resueltos; hay que comprobarlos con la imagen desplegada y sesión autenticada.
- Próximo paso: recuperar Docker Desktop, completar Compose por nginx, publicar exactamente la imagen local ya construida y aplicar el plan guardado. Después, verificar en navegador autenticado la presencia del Bearer, el QName/typeName publicado por GetCapabilities, una edición WFS-T reversible y la edición/creación de estilos. No declarar resuelto ninguno hasta releer el valor guardado y volver a abrir el estilo.

## Corrección: estáticos de Cloud Run (2026-12-02)

- El usuario ya había indicado que WhiteNoise debía servir los estáticos. La configuración anterior contradijo esa regla: `STATIC_ROOT` apuntaba a `/mnt/volumes/statics/static/` dentro del bucket GCSFuse, y el bootstrap ejecutaba `invoke statics`.
- La evidencia pública de `/catalogue/` mostraba que la revisión GeoNode `geonoxt-dev-geonode-00020-88q`, aunque usa la imagen con el wheel `ef0faf20374d`, seguía entregando `gn-catalogue.js` con `geonode-mapstore-client-vmaster-b06ec9cc5d644b80d456e3e7070264f966092042`. El tag `{% client_version %}` lee `mapstore/version.txt` de `STATIC_ROOT`; al persistir ese archivo en GCS, sobrevivió al cambio de imagen y el navegador ejecutó un bundle anterior.
- La configuración corregida guarda `STATIC_ROOT` en `/usr/src/geonode/staticfiles/`, incluido en la imagen mediante `collectstatic` durante el Docker build. WhiteNoise sirve ese contenido. El volumen GCSFuse queda solo para `/uploaded/` y Assets (`MEDIA_ROOT` y `ASSETS_ROOT`), y el bootstrap deja de publicar estáticos al bucket.
- No copiar el bundle al bucket para sortear el problema. Después de construir y desplegar la imagen corregida, comprobar que `/catalogue/` muestra la versión `ef0faf20374deca0ee13dd1a7aa820136d64d2b6` en `client_version` y que el script correspondiente está dentro de la revisión. Hasta aplicar ese despliegue, el servicio que está activo aún sirve los estáticos persistidos y las pruebas de WFS-T/estilos no representan el bundle nuevo.

## Actualización: despliegue MapStore 83929252 (2026-12-04)

- Se desplegó la wheel del Actions run [`47441050616`](https://github.com/veogeo/geonoxt-mapstore-client/actions/runs/47441050616), commit `83929252d2fc835f114a6b7bd902a215062ba524`, SHA-256 `38b909a86efe5a65be1faffd30fad1cdf37fe29257de0286dbc6a0ea2eddc8ff`.
- La imagen compartida `mapstore-client-83929252d2fc` tiene digest OCI `sha256:01b5fd38a9f277e85eb727c5033e01d2f28b1fd42411c2ae97bea2715e156983`. OpenTofu aplicó solo el servicio GeoNode y el job bootstrap, 0 altas, 2 cambios, 0 destrucciones. La revisión `geonoxt-dev-geonode-83929252d2fc` quedó lista y recibe el 100% del tráfico. GeoServer Cloud no se modificó.
- `/` y `/catalogue/` respondieron HTTP 200; el HTML público de `/catalogue/` anuncia el bundle `geonode-mapstore-client-vmaster-83929252d2fc835f114a6b7bd902a215062ba524`.
- `/gsxt/pdf/info.json` ya pasa autorización anónima, pero responde HTTP 502. Los logs registran `TimeoutError` al leer la respuesta de GeoServer tras 30 s. Una llamada anónima directa a `https://geonoxt-dev-geoserver-346buzolaa-uc.a.run.app/pdf/info.json` responde HTTP 200; falta corregir el tramo saliente GeoNode→GeoServer.
- No declarar corregido el error `No service: ( CLASSIFY.JSON )` del Classification editor: no se volvió a abrir/guardar un estilo en navegador con esta revisión. Verificar la solicitud y respuesta de clasificación con un usuario autenticado antes de cerrar ese problema.
- La regla permanente sigue vigente: cambios de MapStore se hacen como overlay en `veogeo/` del checkout `geonoxt-mapstore-client`; `mapstore2` es submódulo upstream y no se modifica, ensucia ni publica. La wheel consumida por GeoNoXT se referencia por URL y SHA inmutables.

## Actualización: autorización ACL y regresiones del cliente (2026-12-05)

- Commit MapStore `ef768a6aec16c009c7d87d476a2b26d5c7055b41`, Actions run `47487265977` exitoso; wheel SHA-256 `5b9d79e414a83ba4f4515d6891cff78c8e94b02c7b36b14cb47288d3222b4aa4`. Cambios permanentes solo bajo `veogeo/`; submódulo MapStore2 limpio.
- El interceptor envía las operaciones WFS sin Authorization cuando no hay token válido y deja autorizar a GeoServer ACL y a los permisos del dataset; conserva Bearer cuando existe un token válido. No decide permisos según GET/POST. GetFeature anónimo devuelve entidades y una Update anónima contra una entidad inexistente es rechazada sin modificar datos.
- Se restauró la notificación al recibir SAVE_SUCCESS del WFS-T. La inicialización del editor pide JSON en Accept para versión, manifiesto y fuentes, rechaza metadatos incompletos sin cachearlos y termina el estado de carga ante errores. Suite local: 376 pruebas aprobadas; lint aprobado; CI, compilación y publicación de wheel aprobadas.
- Imagen compartida `mapstore-client-ef768a6aec16`, digest OCI `sha256:30e07e2d9be28cb04aa827756571659d078b02672b025f838e911ecf289d5864`; manifiesto amd64 `sha256:9a1748b44d28dd0e897a9bea94f6a5f91355066c90e1be4efef4d7d9641f28c9`. Django y Celery saludables en Compose; página local HTTP 200. Se ajustó el host Redis del healthcheck solo en el perfil temporal de comprobación.
- Cloud Run: revisión `geonoxt-dev-geonode-ef768a6aec16` lista y con 100% del tráfico; solo se actualizaron GeoNode y bootstrap. El catálogo anuncia el bundle ef768a6a. En Chrome anónimo, la tabla muestra filas reales y contador de 20 entidades; se comparó con la tabla vacía anterior al despliegue.
- Con sesión administrativa existente, los endpoints GSXT de versión, manifiesto, fuentes, metadatos de la capa y clasificación equalInterval respondieron HTTP 200 JSON. No se guardó ni modificó un estilo en esta comprobación. El toast y la interfaz de estilos con sesión quedan sin verificación visual, aunque sus pruebas de regresión pasan.

## Regla permanente: Cloud Run sin Memorystore (2026-12-05)

- El usuario ordenó retirar Memorystore y confirmó que no lo necesita: Taskferry usa Cloud Tasks. No volver a crear una instancia Redis en GCP para este stack ni volver a condicionar GeoNode a Memorystore.
- La migración anterior dejó incorrectamente `enable_temporary_redis=true`, una validación que exigía Redis y los valores BROKER_URL/CELERY_RESULT_BACKEND apuntando a su IP. Se retiran el recurso `google_redis_instance.temporary`, sus variables/output y la referencia de API gestionada.
- Cloud Run elimina BROKER_URL y configura CELERY_RESULT_BACKEND=cache+memory://. Con ASYNC_SIGNALS=False, la imagen comprobada arranca con CELERY_BROKER_URL=memory://, ejecución heredada inmediata, cachés LocMem y sesiones en PostgreSQL. Taskferry conserva el proveedor cloudtasks y la cola durable geonode-media. No sustituir Cloud Tasks por una cola en memoria.
- La comprobación de arranque usa la misma imagen ef768a6aec16; no se reconstruye MapStore por este cambio de infraestructura. El nombre de revisión de GeoNode incluye un sufijo derivado del entorno para permitir cambios de configuración manteniendo la misma imagen inmutable.
- Esta retirada corresponde a GCP. El Redis de Compose pertenece a su proveedor local Celery y no se elimina con este cambio.

## 503 al abrir el editor: límite de conexiones del datastore (2026-12-05)

- Las capturas de 00:38 corresponden a errores de PostgreSQL `remaining connection slots are reserved for non-replication superuser connections`, registrados en GeoNode. El límite de Cloud SQL observado es 40.
- El datastore `geonode:geonode_data` tenía min connections=10 y max connections=100, además de evicción/idle de 300 s. Esos valores se replican por servicio GeoServer y pueden superar el límite compartido. Se actualizó vía REST, conservando las demás propiedades, a mínimo 0, máximo 2 y evicción/idle 60 s; se releyeron los valores después del HTTP 200.
- `geoserver-datastore-pool-limits.patch` elimina la repetición del valor 10/100 al crear datastores en futuras imágenes. Es un parche de consumidor, aplicado por prepare_context.py; no cambia upstream. Cloud usa 0/2 por defecto y permite variables GEOSERVER_DATASTORE_MIN_CONNECTIONS/MAX_CONNECTIONS. Otros perfiles mantienen sus valores previos por defecto.
