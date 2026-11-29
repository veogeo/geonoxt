# GeoNode Taskferry overlay changelog

## 2026-11-29 — Cloud Run migration job receives the Taskferry profile

The Cloud Run web service had Taskferry enabled, but its separate bootstrap
job did not receive `GEONODE_TASKFERRY_ENABLED` or `TASKFERRY_CONFIG`. GeoNode
adds the `taskferry` app to `INSTALLED_APPS` conditionally, so the job's normal
`invoke migrations` omitted `taskferry.0001_initial`. Upload then failed with
`relation "taskferry_rate_limit_bucket" does not exist` when the adapter
created a rate-limit bucket.

Applied `taskferry.0001_initial`, `resource.0012_taskferryworkflow`, and
`resource.0013_taskferryworkflow_failure` to the active Cloud SQL database. The
deployment overlay now updates the existing bootstrap job with the same image
and Taskferry settings as the web service, keeping future deployments and
migrations aligned. The job name defaults to
`<GEONODE_RUN_SERVICE>-bootstrap` and can be overridden with
`GEONODE_BOOTSTRAP_JOB`. No GeoNode upstream files, rows, or stored uploads were
changed by these additive migrations.

Cloud validation after applying the migrations succeeded end to end: the unique
GeoJSON upload returned HTTP 201, GeoNode published the resource, and GeoServer
WFS `GetFeature` returned HTTP 200 with the expected single point and marker
property. Cloud Tasks drained after processing. The synthetic resource was then
deleted through GeoNode (HTTP 204); the catalogue returned zero matches and WFS
reported that the test feature type no longer exists. Cloud Run serves this
GeoServer at the service root (`/ows`); `/geoserver/ows` is not the Cloud Run
route and produced a 404 during the first probe.

The Taskferry execution record was no longer queryable at the end of the run;
the access log shows a `DELETE` for its `ExecutionRequest` ID. Therefore the
end-to-end success was confirmed from the published GeoNode resource, the WFS
feature response, the drained queue, and the completed cleanup rather than from
a retained execution-history row.

The same validation window exposed an independent capacity warning: Cloud Run
reported the GeoServer instance at its 8 GiB memory limit twice, and pgconfig
logged a JDBC connection acquisition failure. GeoServer subsequently recovered
and served the WFS checks, but this resource-pressure signal remains to be
investigated before increasing load. No scaling or resource limits were changed
as part of this Taskferry migration fix.

## 2026-11-29 — Activación local de Taskferry en VM

Se habilitó Taskferry en el Compose local con la imagen
`geonode/geonode:taskferry-20261129-policy-check`. El backend de VM quedó
configurado como Celery + Redis por Taskferry, con Django Tasks como API y la
ruta `kind=task` hacia `management_commands_http`. Se activó el perfil Compose
`taskferry`, que mantiene en ejecución el scheduler de harvesting.

Se aplicaron en la base ya existente las migraciones de
`management_commands_http` (0002 y 0003), `resource` (0012 y 0013) y
`taskferry` (0001). Django y Celery quedaron saludables; `settings.TASKS` carga
`taskferry_django.TaskferryBackend`, los dos workers Celery responden `pong` y
ambos registran `taskferry:dispatch`. El proceso `run_taskferry_harvesting_scheduler`
permanece activo.

El chequeo de Django terminó sin errores y conserva la advertencia esperada
`taskferry.W001`: el perfil de GeoNode solo enruta tareas (`kind=task`), no
trabajos `inline` o `job`. No deben enviarse esos tipos hasta agregar sus rutas.
Por GeoServer Cloud, todos los servicios quedaron saludables; WebUI y las
solicitudes WMS/WFS GetCapabilities respondieron HTTP 200 a través del gateway
por `/geoserver/`.

Para recuperar REST/WMS/WFS tras un proceso Docker que no pudo detener un PID
zombie, Compose reemplazó únicamente esos contenedores y se volvió a iniciar la
WebUI. No se borraron volúmenes, datos ni imágenes; la base PostGIS volvió a
quedar saludable con el volumen existente. Tras las correcciones del overlay,
los 18 tests de `geonode.upload.tests.unit.test_task` y un test de upload remoto
API pasaron en bases PostGIS temporales. Los tests usaron Redis DB 11–15, separado
del broker activo; la cola de producción quedó vacía. Esto valida los casos
focalizados de upload/importación, pero no equivale a una carga real desde la
WebUI. Cloud Run/Cloud Tasks no se desplegó ni se validó en esta activación.


## 2026-11-29 — Compatibilidad del upload con Django Tasks y Taskferry

La prueba de importación inválida mostraba que una traducción perezosa de Django
(`Promise`) llegaba al serializador JSON de Taskferry y ocultaba la excepción de
validación original. El overlay normaliza recursivamente solo traducciones
perezosas y contenedores; objetos que Taskferry no admita siguen produciendo un
error de serialización explícito.

La prueba de `copy_dynamic_model` llamó el ID de ejecución como `exec_id=`. El
hook de ciclo de vida del importador leía exclusivamente `args[0]` y lanzaba
`IndexError`; ahora acepta el primer argumento posicional o `exec_id` /
`execution_id` en keywords.

El flujo raster halló otro choque: el payload del importador puede tener una clave
de negocio `expires`, que colisionaba con la opción de caducidad de Taskferry.
`enqueue_upload_task` ahora entrega los datos del importador en un mapa separado
de las opciones del backend y el helper los normaliza antes de serializar. La
prueba raster también simulaba una tarea de GeoServer que ya no se invoca; se
actualizó el mock y se ejecutan los pasos encadenados inline, equivalente al
antiguo test eager de Celery y sin mandar tareas al broker.

Todo quedó en `geonode-taskferry-runtime-compat.patch` y
`geonode-taskferry-upload-test-compat.patch`, aplicados por
`materialize_overlay.py`. No se editaron archivos upstream. La materialización
completa aplicó todos los patches. Pasaron los 18 tests del módulo
`geonode.upload.tests.unit.test_task` y el caso
`geonode.upload.api.tests.TestImporterViewSet.test_remote_dataset_add_allowed_for_admin`.
La ejecución usó dos bases PostGIS temporales y Redis DB separado; no hubo tareas
en la cola operativa de Redis DB 0. `taskferry.W001` para `inline` y `job` sigue
siendo la advertencia conocida: GeoNode enruta únicamente `kind=task`.

## 2026-11-28 — leases de workflow y reintentos de hijos

La revisión de `TaskferryWorkflow` encontró dos huecos concretos. Primero, si un
worker moría después de reclamar un hijo, el JSON del workflow podía conservarlo
como `running` indefinidamente. Segundo, el wrapper marcaba el hijo como fallido
antes de que Celery o Cloud Tasks usaran el reintento ya configurado, por lo que
la siguiente entrega se convertía en no-op.

El overlay ahora guarda por hijo un token de fencing, número de intento, latido y
vencimiento de lease en el JSON de `TaskferryWorkflow`. El wrapper renueva cada
30 s (configurable con `TASKFERRY_WORKFLOW_HEARTBEAT_SECONDS`); el lease dura 180 s
por omisión y siempre es al menos tres intervalos (`TASKFERRY_WORKFLOW_LEASE_SECONDS`).
El scheduler común de harvesting revisa los workflows activos. Una entrega cuyo
lease venció puede reclamar el hijo con un token nuevo; una finalización tardía
del worker anterior no puede cambiar el resultado. Para filas creadas antes de
esta versión, el reconciliador aplica 30 min de gracia configurable con
`TASKFERRY_WORKFLOW_LEGACY_GRACE_SECONDS`.

Cuando un handler falla y el contexto Taskferry declara que queda un intento, el
wrapper libera el lease y vuelve el hijo a `pending` antes de propagar la
excepción. Si se agotaron los intentos, registra el fallo terminal y deja actuar
la barrera de error. Un lease expirado se declara fallido; no se reejecuta a
ciegas porque el proceso original podría seguir vivo y tener efectos externos.
El mensaje de fallo pide inspeccionar esos efectos antes de un reintento manual.
La entrega sigue siendo al menos una vez: fencing protege el registro de control,
no convierte operaciones externas en exactly-once ni mata el handler.

La decisión de liberar el hijo consulta el dueño de `RetryPolicy`: solo se libera
si Taskferry indica que el backend hará otra entrega. Con dueño `APPLICATION` o
`NONE`, el backend no está obligado a reintentar, así que el workflow registra el
fallo terminal en vez de dejar un hijo `pending` sin una entrega futura.

Todo quedó en `geonode-taskferry-workflow-leases.patch`, añadido a la lista de
materialización. No se editó el checkout upstream de GeoNode, no se creó una
migración de base de datos y no se tocó el despliegue activo.

La validación específica del cambio ejecutó las 8 pruebas de
`geonode.resource.test_taskferry_workflows` en PostGIS temporal. Aplicó las
migraciones `resource.0012_taskferryworkflow` y
`resource.0013_taskferryworkflow_failure`, y el chequeo de Django no encontró
errores. La suite de harvesting no se pudo ejecutar en esa sesión porque su
módulo accede a `AnonymousUser` al importarse y requiere su base de prueba
migrada; eso es un requisito de montaje de la prueba, no un fallo de producción.

Los límites Celery `time_limit` y `rate_limit` siguen abiertos y pertenecen a
Taskferry: aunque el core actual define `TimeoutPolicy`, `taskferry-django` no la
traslada desde Django Tasks y los adaptadores Celery/Cloud Tasks no anuncian
`TIMEOUT`; tampoco existe una política portable de `rate_limit`. No se debe
fingir equivalencia en GeoNode hasta que esas capacidades se implementen y
validen en los adaptadores.


## 2026-11-28 — Cierre de la migración y validación focalizada

Se reconstruyó la imagen local `geonode/geonode:taskferry-20261128-overlay-tests-fixed`
desde la fuente generada por los parches. Durante la preparación se encontró que
el test de harvesting por lotes necesitaba apagar el monitor de sesión para aislar
lo que verificaba. Al editar ese contexto también hubo que actualizar el parche de
tests que se aplica después sobre el mismo archivo. La corrección quedó únicamente
en `geonode-taskferry-upload-harvesting.patch` y
`geonode-taskferry-django-task-tests.patch`; el submódulo upstream no se modificó.

Una auditoría posterior encontró una prueba de upload remoto que todavía
parcheaba `enqueue_upload_task.s`, una firma Celery inexistente en el nuevo
encolador. Se agregó `geonode-taskferry-upload-test-compat.patch` para parchear
la función de encolado Django Tasks. La imagen local
`geonode/geonode:taskferry-20261128-inventory-final` se reconstruyó con todos los
patches aplicados. Esa prueba puntual aún no se ha ejecutado y no forma parte de
las 84 pruebas reportadas abajo.

Con PostGIS y Redis desechables, `manage.py check`, las migraciones y **84 pruebas**
pasaron. La cobertura fue: workflows durables, comandos y jobs, Resource Service,
`set_permissions`, harvesting y `upload.tests.unit.test_orchestrator`. Las
migraciones `resource.0012_taskferryworkflow` y
`resource.0013_taskferryworkflow_failure` se aplicaron en la base aislada.

No se considera aprobada la suite completa. Se detuvo una primera tanda al ver que
`geonode.upload.tests.unit.test_task` apunta al fallback `localhost:8080` del
GeoServer clásico. Esa prueba no sirve para certificar esta integración y no se
contó como fallo de Taskferry. Hace falta ejecutar esos flujos contra GeoServer
Cloud. Tampoco se probó la entrega real a Google Cloud Tasks; los casos de
proveedor cubiertos por pruebas unitarias usan dobles.

`manage.py check` mostró `taskferry.W001` para `inline` y `job`: son tipos de
trabajo genéricos de Taskferry. GeoNode utiliza `kind=task`, para el que el perfil
VM tiene default a Celery + Redis por Taskferry; no hay un productor GeoNode de los
otros dos tipos en el árbol auditado. No es un error del camino de Django Tasks.

La revisión estática del source generado encontró **49/49** entradas declaradas
con Django Tasks: 30 `taskferry_task`, 16 `taskferry_upload_task` y 3 tareas
`django.tasks.task`. No quedó llamada activa a Celery `.delay()` o
`.apply_async()` ni `group/chord`; `inspect.signature()` en el wrapper de upload
es reflexión de Python y no una firma Celery. Los únicos accesos Celery de
compatibilidad son para trabajos históricos/documentación, no para nuevos envíos.

No hubo despliegue, commit ni push. Las pruebas usaron contenedores temporales,
se limpiaron al salir, y el stack activo no se modificó.


## 2026-11-28 — Pruebas alineadas con la API Django Tasks

El primer barrido de las pruebas migradas encontró llamadas antiguas como
`task(...)`, `task.run()` y `task.apply()`. Las tareas creadas con
`django.tasks.task` son objetos `Task` y no son invocables como tareas Celery;
`.apply()` tampoco forma parte de su API. Eso causaba `TypeError` y
`AttributeError` en pruebas que intentaban llamar el cuerpo de manera síncrona.

Se añadió `geonode-taskferry-django-task-tests.patch`, aplicado después de los
parches funcionales. Las pruebas ahora llaman `task.func(None, ...)` para probar
el cuerpo directamente, sin publicar mensajes ni alterar el contrato de
producción. La prueba del callback de error de harvesting también fue actualizada:
Taskferry le entrega el error estructurado y el ID de la sesión, no el argumento
Celery anterior con `harvester_id`. La actualización no cambia código upstream y
mantiene las pruebas dentro del overlay.

## 2026-11-28 — Conversión de las 49 operaciones y coordinación durable

Se completó la ruta de despacho de las 49 operaciones inventariadas: comandos,
Resource Service, permisos, correo/notificaciones, documentos, limpieza,
GeoServer/seguridad, upload/importación y harvesting. En las entradas nuevas ya
no se invoca `.delay()`, `.apply_async()` ni Celery Canvas. VM conserva Celery +
Redis como motor configurado de Taskferry; Cloud Run usa Cloud Tasks. La app
`geonode.celery_app` existe para el adapter VM y para leer/cancelar trabajos
históricos, no como la API de encolado de los flujos migrados.

### Upload y harvesting: reemplazo de Canvas

Celery `group/chord` retenía resultados/callbacks en el backend de resultados y
no tenía un contrato portable con Django Tasks. Se añadió el modelo de overlay
`resource.TaskferryWorkflow` y migraciones 0012/0013. Antes de enviar hijos se
guardan sus especificaciones; cada entrega reclama un hijo y el callback no se
libera hasta que terminan los hijos que ya habían empezado. Un error marca los
hermanos todavía no iniciados como `skipped`, evitando que comiencen a la vez que
la compensación. Los resultados y el detalle de negocio siguen en `ExecutionRequest`
y `ResourceHandlerInfo`; `TaskferryWorkflow` solo conserva la coordinación.

El envío a un proveedor no puede quedar en una transacción atómica con la base de
GeoNode. Por eso el callback queda registrado como pendiente si el envío falla, y
el scheduler lo vuelve a intentar. Si el proveedor aceptó el envío pero el proceso
cayó antes de confirmar `dispatched=true`, se puede duplicar; callbacks y tareas
deben ser idempotentes. Un worker que muere tras reclamar un hijo puede dejarlo
`running`; requiere reconciliación porque no hay lease portable en esta integración.

### Scheduler

Taskferry habilitado desactiva el schedule de harvesting de Celery Beat. Compose
ofrece el servicio `taskferry-scheduler` bajo el perfil `taskferry`; en Cloud Run,
Cloud Scheduler llama una ruta OIDC independiente. Cloud Scheduler no permite la
frecuencia de 30 s que se documenta para la VM: el ejemplo usa un minuto y GeoNode
verifica en cada tick si el harvester está listo. El mismo tick reintenta callbacks
durables pendientes.

### Cola única en Cloud Tasks

Los nombres de cola Celery históricos se conservan en VM para que Taskferry pueda
enviarlos al worker existente. En Cloud Run se normalizan a la cola configurada
`GEONODE_TASKFERRY_CLOUD_QUEUE` (por omisión `management_commands_http`); el
ejemplo ya no implica que haya que crear una cola Cloud Tasks por cada nombre
Celery heredado.

### 2026-11-28 — Versiones actuales de PyPI y reintentos por tarea

La imagen de validación estaba usando core `0.2.0`, `taskferry-django 0.2.0`,
`taskferry-celery 0.2.1` y `taskferry-cloudtasks 0.3.1`, aunque ya se habían
publicado versiones más nuevas. La integración también enviaba `retry_policy` a
la clase `django.tasks.Task` base. Esa clase no admite esa opción; por eso el
proceso fallaba durante el registro de tareas antes de atender peticiones.

Se alinearon los pins del overlay con lo que PyPI publica al 28 de noviembre de
2026: core `0.2.2`, Django `0.4.0`, Celery `0.3.0` y Cloud Tasks `0.4.0`. La
versión nueva de `taskferry-django` proporciona `TaskferryTask` como clase de
backend, conserva la política de retry en el objeto Django Task y la convierte
en `TaskSpec.retry`. Sus adaptadores actuales exponen `EXECUTION_CONTEXT`, que
faltaba en los wheels incluidos en la primera imagen. El cambio está en
`geonode-taskferry-dependencies.patch` y la lista de instalación del overlay;
GeoNode upstream no se modifica.

Los reintentos siguen siendo propiedad del motor configurado: Celery los agenda
en VM y Cloud Tasks los agenda en Cloud Run. Taskferry traduce la política
portable, no ejecuta bucles de retry dentro del proceso web.

### Límites no resueltos

La migración de dispatch no equivale a paridad completa con opciones de Celery.
El `time_limit=600`/límite dinámico y el `rate_limit` por tarea de upload no se
expresan por el adaptador Django Tasks fijado. Se conservaron estados de negocio,
colas VM, demoras y expiraciones efectivas cuando el código de GeoNode las
comprobaba. El inventario separa las 49 tareas migradas de estas brechas y de la
validación funcional todavía pendiente. No se debe retirar Celery de VM ni
certificar producción hasta cerrar esos puntos y probar GeoNode + GeoServer Cloud
en ambos perfiles.

Pruebas focalizadas añadidas para el workflow durable: espera de todos los hijos,
fallo y omisión de hijos todavía pendientes, prevención de doble reclamo y reintento
durable de callback. El árbol generado requiere materializar parches y ejecutar
estas pruebas junto con las pruebas de upload actualizadas; no se reporta una
suite completa como aprobada en este corte.


## 2026-11-27 — Inventario inicial (histórico)

Esta fue la fotografía anterior a la conversión completa del 28 de noviembre. El
inventario inicial registró 3 entradas Django Tasks y 46 operaciones que todavía
se encolaban directamente con Celery. El estado vigente es el del inventario y
la entrada del 28 de noviembre al inicio de este documento.

Se corrigió el README para reflejar que la política Retry de Taskferry ya está
disponible y que los flujos Celery no se consideran fuera de alcance. Se cerraron
los dos bypasses directos: los comandos administrativos y Resource Service ahora
requieren Django Tasks/Taskferry; además, Resource Service ejecuta una función
Python normal y ya no conserva un decorador Celery ni usa `.run()`. La entrega
fallida marca `ExecutionRequest` como `FAILED`. Las pruebas existentes se
adaptaron para ejecutar esa función y verificar la ruta y el límite de 30 s.
La política `retry_policy` de permisos se registra solo con el backend Taskferry;
con el backend inmediato Django no recibe una opción que no admite.

## 2026-11-27 — `set_permissions` migra con reintentos portables

Taskferry publicó en PyPI la política de reintentos por tarea. Se actualizaron
los pins del overlay a `taskferry 0.2.2`, `taskferry-django 0.4.0`,
`taskferry-celery 0.3.0` y `taskferry-cloudtasks 0.4.0`. Esto resuelve el bloqueo
que impedía migrar tareas que dependen del `autoretry` de Celery sin perder los
reintentos en VM.

El overlay ahora ofrece `dispatch_set_permissions()`:
`geonode/base/views.py` siempre encola una Django Task y delega el trabajo a una
función compartida. Se quitó la tarea Celery directa para este flujo; no hay una
ruta paralela que omita Taskferry. VM lo enruta por el adaptador Celery + Redis y
Cloud Run por Cloud Tasks. Si Taskferry está desactivado, la solicitud falla con
un error de configuración explícito. No se modificó el árbol upstream. La tarea
Taskferry declara seis intentos totales, backoff exponencial de 3 a 30
segundos y sin jitter, igual que la tarea Celery anterior (`max_retries=5`,
`retry_backoff=3`, `retry_backoff_max=30`, `retry_jitter=False`). Ambos perfiles
usan la cola Taskferry ya configurada `management_commands_http`; no se crea una
cola `security` nueva en Cloud Tasks.

El endpoint original tenía expiración Celery de 30 segundos. Django Tasks no
ofrece un TTL portable en el `TaskSpec` actual. El overlay pasa una fecha ISO
serializable y la tarea no cambia permisos si empieza después de 30 segundos.
La entrega aún puede aparecer en el proveedor, pero será un no-op.
Esta vista no tenía una fila de trabajo o resultado durable y sigue sin tenerla;
el mensaje de interfaz confirma únicamente que la solicitud fue encolada.
Además, el límite Celery `time_limit=600` no tiene hoy un mapeo portable en el
adaptador Django de Taskferry y queda documentado como diferencia pendiente.

Se agregaron pruebas focalizadas para los dos perfiles, la política de retry,
la fecha de expiración serializable y las entregas vencidas. La validación se
hará sobre el overlay materializado antes de cerrar esta migración.


Este documento registra las adaptaciones del consumidor GeoNode para evaluar Django Tasks con Taskferry. El código de GeoNode se entrega en parches dentro de `veogeo/patches`; los checkouts upstream de GeoNode y MapStore permanecen intactos. El piloto tiene alcance deliberadamente acotado: no afirma que todas las tareas Celery se hayan migrado.

## 2026-11-27 — Django 6.1 y endurecimiento del piloto Taskferry (histórico)

Esta sección conserva el registro de una versión previa del overlay. La entrada
más reciente de arriba supersede el fallback Celery y el uso de `.run()` descritos
aquí; el inventario vinculado arriba refleja el estado vigente.

### Dependencias solicitadas y causas

- **Django 6.1.3:** se usa para evaluar la API nativa Django Tasks y el adaptador `taskferry-django` publicado.
- **django-autocomplete-light 5.0.0:** la versión 3.11.0 falló al importarse en Django 6 porque intenta importar `django.utils.itercompat`, eliminado en Django 6. Se fija 5.0.0, que el usuario identificó como compatible con Django 6+, mediante el overlay de dependencias del consumidor. No requiere una función nueva en Taskferry.
- **Integridad del wheel de MapStore:** el digest del artefacto del overlay se alineó con el digest oficial después de que la construcción aislada rechazara el valor anterior.

### Qué trabajo se migró y dónde vive el estado

El piloto abarca dos flujos: `management_commands_http` y el dispatcher de Resource Service. En el primero, se crea el trabajo, se envía por Django Tasks/Taskferry, se ejecuta un comando permitido y se guarda el resultado en la fila existente `ManagementCommandJob`. En el segundo, cinco operaciones de la API encolan el dispatcher mediante Django Tasks/Taskferry y el resultado queda en la fila existente `ExecutionRequest`. Taskferry gestiona la entrega y cada proveedor aplica la política de reintentos disponible; las filas de GeoNode siguen siendo la fuente durable del estado y la salida.

Celery sigue activo para el resto de GeoNode. No se migraron harvesting y uploads, workflows con `group`/`chord`, notificaciones, otros trabajos de recursos que no pasan por ese dispatcher ni los schedules de Celery Beat.

```mermaid
sequenceDiagram
    participant API as API de trabajos GeoNode
    participant DB as ManagementCommandJob (BD GeoNode)
    participant TF as Django Tasks + Taskferry
    participant D as Dispatcher Taskferry
    API->>DB: crea fila QUEUED
    API->>TF: enqueue(job_id) después del commit
    TF-->>API: ID portable + ID del proveedor
    API->>DB: guarda proveedor y backend
    TF->>D: entrega con contexto de intento
    D->>DB: marca STARTED, ejecuta comando y persiste salida
    API->>DB: consulta estado durable
```

### Segundo flujo: Resource Service

Los cinco puntos de entrada en `geonode/base/api/views.py` antes llamaban directamente a `resouce_service_dispatcher.apply_async(..., expiration=30)`. El overlay los dirige ahora a `dispatch_resource_service()`. El ajuste conserva ambos perfiles: si Taskferry está apagado, mantiene exactamente el enqueue de Celery con su expiración de 30 segundos; si está encendido, usa una tarea `django.tasks` en la cola `management_commands_http`, que delega al cuerpo `.run()` de la tarea Celery existente. Así se reutiliza la lógica de recursos sin crear un segundo envío Celery.

El estado sigue en el modelo upstream `ExecutionRequest`: la función ya registra `running`, `finished` o `failed` y los parámetros de salida/log. No se creó un modelo nuevo ni una migración. Este flujo aún no guarda el ID nativo del proveedor, no publica el número de intentos y no agrega cancelación. El task Celery original no declara autoretry; el lock existente por `execution_id` y la comprobación del estado `ready` limitan la ejecución duplicada si el proveedor vuelve a entregar un fallo.

```mermaid
sequenceDiagram
    participant API as GeoNode Resource Service API
    participant DB as ExecutionRequest en la BD
    participant TF as Django Tasks + Taskferry
    participant D as Tarea adaptadora
    participant C as Dispatcher Resource Service existente
    API->>DB: crea ejecución ready
    API->>TF: dispatch_resource_service(exec_id)
    TF->>D: entrega en management_commands_http
    D->>C: ejecuta el cuerpo .run(exec_id)
    C->>DB: registra running y resultado final
```

Se agregó una prueba unitaria para cada perfil. La ejecución aislada encontró dos pruebas y ambas pasaron. En esa ejecución, el app `django.contrib.postgres` se registró para reflejar la configuración del Compose, porque correr la imagen sin el Compose omite ese app y dispara los checks `postgres.E005`; no se usó ni modificó una base de datos.

### Bloqueo observado antes de publicar la política de reintentos (ya resuelto)

Se inspeccionó la versión publicada `taskferry-django 0.3.1` que contiene la imagen de laboratorio. `TaskferryBackend.build_spec()` construye el `TaskSpec` sin asignar su campo `retry`, que por defecto usa `RetryPolicy(max_attempts=1)`. El dispatcher Celery de Taskferry vuelve a encolar solo cuando la política recibida permite otro intento; por tanto, los metadatos `autoretry_for`, `max_retries` y `retry_backoff` de un task Celery no sobreviven al wrapper `.run()`.

La operación de permisos de `geonode/base/views.py` sería un siguiente candidato sencillo, pero su tarea Celery tiene `autoretry_for=(Exception,)`, cinco intentos y backoff de 3 a 30 segundos. No se migró: hacerlo ahora degradaría el perfil VM silenciosamente. Las políticas de reintento de la cola Cloud Tasks podrían cubrir Cloud Run, pero no resuelven la equivalencia con Celery ni la política individual del trabajo. La solución genérica debe vivir en `taskferry-django` —exponer/configurar `TaskSpec.retry` desde cada Django Task— y mapearse en ambos proveedores; no corresponde duplicar ese mecanismo en el overlay de GeoNode.

### Adaptaciones detectadas al probar

- **Cola predeterminada de Django Tasks:** el backend inmediato de Django solo acepta su cola `default`. La tarea declaraba siempre `management_commands_http`, así que GeoNode podía fallar durante el arranque incluso con Taskferry deshabilitado. El overlay elige la cola nombrada solo cuando `GEONODE_TASKFERRY_ENABLED` está activo; cuando está apagado usa `default`, y el endpoint continúa enviando por la tarea Celery heredada.
- **Objetos Task inmutables:** las pruebas que parcheaban `.enqueue` o `.get_backend` sobre una instancia de `Task` fallaban con `TypeError`. Se añadieron pequeñas funciones frontera en `utils.jobs` para encolar y resolver el backend; las pruebas simulan esas funciones sin mutar el objeto Django.
- **Formato de los webhooks:** `RequestFactory` interpretaba los bytes como un formulario porque las pruebas omitían el tipo de contenido. Las solicitudes de prueba ahora declaran `application/json`, igual que las entregas reales de Cloud Tasks.
- **Contexto al ejecutar la tarea directamente:** con `takes_context=True`, las llamadas sincrónicas de prueba deben pasar el contexto. Se proporciona un objeto con el número de intento, replicando el contrato de Django Tasks.
- **Carrera entre transacción y worker:** el envío ocurre en `transaction.on_commit`, para que el consumidor no vea una fila todavía no confirmada. Si el proveedor rechaza el envío, el fallo queda guardado como `FAILED`; el resultado de encolado y su ID nativo se persisten tras la aceptación.

### Límites de compatibilidad de dependencias

El resolver de pip rechaza Django 6.1 porque tres paquetes todavía declaran metadatos que limitan Django a `<5.3`: `django-geonode-mapstore-client 5.1.0.dev0`, `geonode-dynamic-rest 2.3.0.3` y `geonode-pinax-notifications 6.0.0.4`. El overlay los retira del conjunto que pip resuelve junto con GeoNode y los instala con `--no-deps`, conservando los paquetes y versiones que GeoNode ya usa; MapStore se instala desde el wheel fijado de GeoNoXT, no desde `master`.

Esto permite construir la imagen y ejecutar las validaciones del overlay, pero `pip check` sigue reportando las tres restricciones declaradas. La prueba focalizada no certifica todo el código de esos paquetes. La imagen es una imagen de laboratorio, no una actualización lista para producción. Para cerrar este límite hace falta que los proyectos publiquen metadatos compatibles o hacer una revisión amplia de compatibilidad antes de mantener cualquier corrección de metadatos en el overlay. No se modificaron checkouts upstream ni se alteró su metadata instalada.

### Validación

- DAL 5.0.0 eliminó el error de importación de Django 6 observado con DAL 3.11.0.
- La primera ejecución alcanzó 29 pruebas y expuso los defectos de cola y test doubles descritos arriba; se corrigieron en los parches del overlay.
- La imagen final se construye con Django 6.1.3, Taskferry 0.3.1 y NumPy 2.5.5. `python manage.py check` no reporta errores.
- La suite focalizada de `geonode.management_commands_http` y `geonode.upload.handlers.tiles3d` pasó **56 pruebas** en la imagen final, incluidas la entrega Taskferry, la cancelación best-effort y la regresión de NumPy.
- No se ejecutó la suite completa de GeoNode. `pip check` falla solamente por los tres límites Django declarados arriba; no debe presentarse este resultado como compatibilidad completa ni como imagen de producción.

## 2026-11-27 — NumPy 2.5.5 en Python 3.14

El pin `numpy==1.26.*` llegó a GeoNode en un cambio de Dependabot de septiembre de 2023 que lo actualizó de 1.25 para permitir la versión más reciente de entonces. En enero de 2026, al retirar `requirements.txt`, se copió el pin a `pyproject.toml`; el historial no documenta una restricción vigente que obligue a mantener 1.26.

Se fija NumPy 2.5.5 para el laboratorio. En la imagen final basada en Python 3.14 cargaron `pyproj 3.7.2`, `shapely 2.1.2` y `osgeo.gdal_array`; también se leyó una matriz mediante GDAL. NumPy 2 elimina alias de API: GeoNode usaba `np.NaN`, por lo que el overlay lo cambia a `np.nan` y agrega una prueba de regresión. La búsqueda de alias eliminados en el código cubierto encontró ese uso como incompatibilidad relevante.

La suite focalizada final terminó con **56 pruebas aprobadas**, incluida la regresión de `np.nan`. Esto comprueba NumPy 2.5.5 en las rutas evaluadas; no equivale a ejecutar toda la suite de GeoNode ni a certificar todas las integraciones de NumPy.

## 2026-11-27 — Validación con GeoServer Cloud y PostgreSQL nuevo

La ejecución anterior de la suite completa usó ajustes de integración contra el GeoServer monolítico en `localhost:8080`; esos fallos de integración no describen GeoNoXT + GeoServer Cloud y se descartaron. El error de Django 6.1 en `ResourceBase.get_user_perms()` sí era una regresión local: el `UNION` conservaba un `ORDER BY` que ya no correspondía a columnas seleccionadas. Se añadió un parche overlay que limpia ese orden y una prueba de regresión en `geonode.security.tests.TestUserHasPerms`; esa prueba todavía no se ha ejecutado en el Compose Cloud.

Al iniciar ese Compose desde una base vacía, ACL detectó que faltaban el rol y la base `geoserver` que comparten ACL y pgconfig. El SQL de inicialización del overlay toma usuario, contraseña y nombre de base desde variables del Compose y crea/actualiza el rol y la base antes de que arranquen esos servicios; también instala PostGIS en `geoserver`, porque las migraciones ACL/pgconfig requieren el tipo `geometry`. El primer intento duplicó `CREATE DATABASE geonode_data`, que `geonode.sh` ya ejecuta, y abortó el script antes de crear el rol Cloud. Se quitó esa sentencia redundante. Los cambios permanecen en el overlay de GeoNode; el Compose y los checkouts upstream no se editan.




## 2026-11-28 — Primera tanda de tareas simples

Se migraron siete operaciones (correo/restauración, notificaciones, miniaturas y
limpieza de documentos, y eliminación de datasets) a entradas Django Tasks que
Taskferry despacha según el proveedor configurado. En VM ese perfil sigue usando
Celery + Redis por el adaptador Taskferry; la definición de tarea en GeoNode ya no
usa decoradores Celery ni encola por `.delay()`/`.apply_async()`.

La miniatura de documento mantiene una función Python síncrona separada para
llamadas internas que antes ejecutaban la tarea de forma directa; el encolado usa
la nueva entrada Django Task. Se corrigió una duplicación inicial que habría
expuesto ambas rutas como tareas, y un import insertado accidentalmente dentro
de un bloque de fallback. El patch del overlay se regeneró y volvió a materializar
completo.

**Estado de inventario:** 10 de 49 operaciones migradas, 39 pendientes. El overlay
completo aplica; la batería funcional aún requiere correr contra el Compose de
GeoServer Cloud con los ajustes Django 6 correspondientes.


## 2026-11-28 — Tareas GeoServer y seguridad

Se migraron las nueve tareas de GeoServer/ACL/Guardian a entradas Django Tasks +
Taskferry: actualización de catálogo, estilos, sincronización posterior a cambios,
miniaturas, borrado de recursos y mapas, y sincronización/eliminación de reglas de
seguridad. Las señales y `GeoServerResourceManager` encolan mediante el helper
Taskferry, manteniendo `transaction.on_commit`, demoras de cinco segundos y
expiraciones de 30 segundos donde aplicaban. El ID portable de Taskferry sustituye
el ID Celery en los bloqueos por tarea. La limpieza de conexiones y el reintento
exponencial común se realizan en la envoltura del overlay.

Dos operaciones que antes ejecutaban `.delay()` y enseguida esperaban `.get()`, así
como las llamadas de estilos que ejecutaban una tarea Celery de forma síncrona,
conservan esa semántica mediante funciones Python internas; no generan entregas
Celery ni dejan al navegador esperando por un resultado que Django Tasks no ofrece
con el mismo contrato.

El overlay elimina la clase base `FaultTolerantTask` de estas tareas; su cierre de
conexiones quedó centralizado en `taskferry_task`. No queda `delay()` ni
`apply_async()` bajo `geonode/geoserver`. El límite Celery `time_limit=600` todavía
no tiene mapeo portable por tarea y permanece registrado como brecha.

**Estado de inventario:** 19 de 49 operaciones migradas; 30 siguen en harvesting y
upload/importación, donde dependen de coordinación y scheduler.


## 2026-11-28 — Ejecución con paquetes Taskferry actuales

Al reconstruir se probará primero la inicialización real con el perfil Taskferry
activado, ya que correr tests con el perfil desactivado no ejercita la clase
`TaskferryTask` ni los backends Celery/Cloud Tasks. La validación reportada se
limita a las suites ejecutadas efectivamente en este árbol overlay; cualquier
brecha de semántica Celery restante conserva estado pendiente en el inventario.


## 2026-11-29 — integración de políticas publicadas de Taskferry

El usuario publicó `taskferry 0.2.3`, `taskferry-django 0.5.0` y
`taskferry-celery 0.4.0`; el pin de `taskferry-cloudtasks 0.4.0` no cambió. El
overlay actualiza las primeras tres dependencias y añade
`geonode-taskferry-policies.patch`, aplicado después de los patches de workflows.
No se modificó el checkout upstream de GeoNode ni se mezcló la rama a `cn-vg`.

La nueva versión de `taskferry-django` transporta `RateLimitPolicy` y
`TimeoutPolicy` desde una tarea Django. GeoNode interpreta la configuración
`IMPORTER_*_RATE_LIMIT` con sintaxis Celery y reserva turnos en la tabla de
Taskferry antes del despacho. Esta tabla requiere las migraciones normales de
Django. Los límites son compartidos por tarea entre productores/workers y sin
ráfagas; como el límite Celery anterior era por worker, el agregado VM puede
reducirse al sumar workers. Los reintentos del proveedor no reservan otro turno.

Se mantienen `time_limit=600` y los límites dinámicos de harvesting cuando la ruta
selecciona Celery, mediante `TimeoutPolicy`. Cloud Tasks no anuncia la capacidad
`TIMEOUT`, así que la política no se adjunta en Cloud Run. El lease recupera el
registro durable del hijo, pero no termina un handler vivo; no se presenta como
paridad completa entre proveedores.

La actualización se incorpora solo como overlay. La prueba focalizada verifica la
conversión de valores Celery y que el timeout solo se adjunte cuando la ruta
seleccionada usa Celery.

**Validación incremental, 2026-11-29:** el source materializado aplicó todos los
parches; se construyó localmente la imagen
`geonode/geonode:taskferry-20261129-policy-check` con los tres paquetes recién
publicados. Pasaron las 5 pruebas de `geonode.test_taskferry_policies`, la
migración de la app Django de Taskferry en SQLite temporal y una comprobación de
que las reservas consecutivas respetan el intervalo configurado. También pasaron
Flake8 en los módulos de soporte/prueba y el análisis de sintaxis de los módulos
Python materializados afectados.

Esta comprobación no desplegó ni recreó servicios. No ejecutó la suite completa,
la prueba de upload remoto contra GeoServer Cloud ni una entrega real de Cloud
Tasks. La imagen es local y no se publicó. El timeout duro sigue siendo exclusivo
del backend Celery; Cloud Tasks no puede terminar un handler que ya comenzó.

## 2026-11-29 — Cola Cloud Tasks con nombre válido de Google

La primera provisión de Cloud Tasks rechazó el nombre `management_commands_http`:
Google solo admite letras, números y guiones en el ID físico de la cola. El
overlay conserva las colas originales en VM y mapea todas las colas lógicas de
GeoNode a `management-commands-http`. Esto incluye los productores que fijan la
cola directamente: management commands, permisos y Resource Service. Se añadió
una prueba de regresión para el mapeo compartido.

La infraestructura Cloud Tasks queda descrita en `cloudrun/` con OpenTofu. La
cola se limita a un despacho simultáneo y uno por segundo; los recursos y
permisos son independientes del servicio GeoServer y no cambian sus imágenes.
La cola no tiene costo por permanecer vacía. El estado OpenTofu local se guarda
bajo `veogeo/target/`, excluido del árbol versionado.

## 2026-11-29 — Cola Cloud Tasks con nombre válido de Google

La primera provisión de Cloud Tasks rechazó el nombre `management_commands_http`:
Google solo admite letras, números y guiones en el ID físico de la cola. El
overlay conserva las colas originales en VM y mapea todas las colas lógicas de
GeoNode a `management-commands-http`. Esto incluye los productores que fijan la
cola directamente: management commands, permisos y Resource Service. Se añadió
una prueba de regresión para el mapeo compartido.

La infraestructura Cloud Tasks queda descrita en `cloudrun/` con OpenTofu. La
cola se limita a un despacho simultáneo y uno por segundo; los recursos y
permisos son independientes del servicio GeoServer y no cambian sus imágenes.
La cola no tiene costo por permanecer vacía. El estado OpenTofu local se guarda
bajo `veogeo/target/`, excluido del árbol versionado.

## 2026-11-29 — Primer despliegue de Taskferry en Cloud Run

Se publicó una imagen AMD64 versionada desde el source generado por los overlays:
`us-central1-docker.pkg.dev/geonoxt-dev-1/geonoxt-dev-images/geonoxt:cloudrun-taskferry-20261129-c7cde4d`.
La imagen incluye Django 6.1.3, NumPy 2.5.5 y los paquetes publicados
`taskferry 0.2.3`, `taskferry-django 0.5.0`, `taskferry-celery 0.4.0` y
`taskferry-cloudtasks 0.4.0`. La compilación de Cloud Build no pudo leer su
bucket de staging (403); para evitar ampliar permisos del proyecto se compiló
localmente para `linux/amd64` y se subió a Artifact Registry con una configuración
Docker temporal.

OpenTofu creó la cola física `management-commands-http` y permisos acotados para
el service account de GeoNode y el service agent de Cloud Tasks. La cola queda
limitada a una tarea simultánea y una entrega por segundo. El primer intento de
revisión expiró mientras Cloud SQL seguía detenido; se confirmó que OpenTofu ya
declara `activation_policy = ALWAYS`, se alineó el estado manual con esa
configuración y la segunda revisión arrancó correctamente. La instancia existente
`db-f1-micro` de 10 GB está activa; Cloud SQL genera costo mientras permanezca
encendida aunque Cloud Run escale a cero.

La revisión GeoNode `geonoxt-dev-geonode-00008-dzf` quedó lista y recibe el 100%
del tráfico. El script de despliegue actualizó solo la imagen, el timeout y las
variables Taskferry mediante `--update-env-vars`, preservando el resto de la
configuración y secretos existentes. GeoServer Cloud no se actualizó. El script
usa `~` como separador de variables para no confundirlo con `@` en la dirección
del service account.

**Comprobaciones remotas:** `/catalogue/` respondió HTTP 200; la cola está en
`RUNNING` con los límites esperados; un `POST` sin OIDC a `/_taskferry/execute`
respondió 403, como exige el control de autenticación. Después se insertó una
única tarea Cloud Tasks con token OIDC y el sobre v2 de Django Tasks. Ejecutó
`geonode.tasks.tasks.send_email` con una lista vacía de destinatarios (no se
entregó correo); Cloud Run registró HTTP 204 y Cloud Tasks eliminó la tarea
completada. Esto verifica la autenticación OIDC, el receptor y el dispatcher,
pero no el productor `TaskferryBackend` invocado desde una operación normal de
GeoNode. Cloud Scheduler no se creó; el disparo periódico de harvesting sigue
desactivado. La suite completa de GeoNode no se ejecutó en este paso.
