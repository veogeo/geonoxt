# Inventario de tareas GeoNode con Django Tasks + Taskferry

**Corte:** 2026-11-29.
**Rama de trabajo actual:** `codex/taskferry-upload-compat`, basada en `cn-vg` (commit `c7cde4d21`).
**Fuente revisada:** GeoNode materializado desde `veogeo/patches` en
`veogeo/target/reimplementation/source`, montado por el Compose GeoNode + GeoServer Cloud.

## Estado general

El barrido encontró **49 operaciones**: 46 usan el decorador `taskferry_task`
(que registra y enruta Django Tasks por Taskferry) y 3 están declaradas con
`django.tasks.task` y se despachan por el runtime configurado de Taskferry. Las
49 ya pasan por Django Tasks + Taskferry. El worker Celery sigue como backend VM
detrás de Taskferry; GeoNode ya no usa su API para despachar operaciones nuevas.
Cloud Run usa Cloud Tasks.

| Medida | Cantidad | Estado |
|---|---:|---|
| Operaciones con definición Django Tasks y despacho Taskferry | 49/49 (46 wrappers + 3 tareas explícitas) | Migradas en el consumidor |
| Operaciones nuevas que usan `.delay()`/`.apply_async()`/`.signature()` de Celery | 0 | Ninguna encontrada en código productivo del árbol generado |
| Coordinaciones Celery `group/chord` activas | 0 | Sustituidas por `TaskferryWorkflow` |
| Scheduler de harvesting dependiente de Celery Beat | 0 con Taskferry habilitado | Reemplazado por scheduler VM o Cloud Scheduler |
| Semántica de límites/rate limits totalmente equivalente | Parcial | Ritmo inicial común; timeout duro solo en Celery |

La app `geonode.celery_app` se conserva para el adapter de Taskferry en VM. El
único acceso directo restante a resultados/terminación Celery está en la lectura
y cancelación de filas de `ManagementCommandJob` creadas por versiones
anteriores; no despacha operaciones nuevas. El ejemplo de tareas de `celery_app.py`
está dentro de una cadena de documentación, no es código activo.

```mermaid
flowchart LR
    API[API, señales, modelos y comandos] --> DJ[Django Tasks]
    DJ --> TF[Taskferry]
    TF --> VM[VM: adaptador Celery + Redis]
    TF --> CR[Cloud Run: Cloud Tasks]
    TF --> WF[TaskferryWorkflow en BD GeoNode]
    WF --> CH[Resultados de hijos y callback durable]
    SCH[Scheduler VM / Cloud Scheduler] --> DJ
```

## Operaciones migradas

### Comandos, Resource Service y permisos — 3

| Django Task | Estado y persistencia | Despacho |
| --- | --- | --- |
| `geonode.management_commands_http.tasks.run_management_command_task` | Migrada. `ManagementCommandJob` guarda estado, salida, ID portable/proveedor e intentos. Los trabajos de una versión previa conservan lectura/cancelación Celery compatible. | Migrada |
| `geonode.resource.api.tasks.resouce_service_dispatcher_task` | Migrada. Cinco operaciones API usan la misma entrada. `ExecutionRequest` es el estado durable; mantiene vencimiento efectivo de 30 s. | Migrada |
| `geonode.tasks.tasks.set_permissions_task` | Migrada. La vista solo encola Django Task + Taskferry. Expiración efectiva de 30 s; no había una fila de ejecución específica. | Migrada |

### Correo, notificaciones, documentos y limpieza — 6

| Django Task | Ruta de entrada | Despacho |
| --- | --- | --- |
| `geonode.br.tasks.restore_notification` | Comando de restauración usa Taskferry. | Migrada |
| `geonode.tasks.tasks.send_email` | Django Task para entrega asíncrona; el envío síncrono existente permanece síncrono. | Migrada |
| `geonode.tasks.tasks.send_queued_notifications` | Encolado por Taskferry. | Migrada |
| `geonode.documents.tasks.create_document_thumbnail` | La entrada de fondo usa Taskferry; las llamadas internas síncronas usan una función Python separada. | Migrada |
| `geonode.documents.tasks.delete_orphaned_document_files` | Encolado por Taskferry. | Migrada |
| `geonode.documents.tasks.delete_orphaned_thumbnails` | Encolado por Taskferry. | Migrada |

### GeoServer y seguridad — 9

| Django Task | Puntos de encolado | Despacho |
| --- | --- | --- |
| `geonode.geoserver.tasks.geoserver_update_datasets` | Catálogo; llamadas actualizadas. | Migrada |
| `geonode.geoserver.tasks.geoserver_set_style` | Estilos; operaciones síncronas mantienen su función Python directa. | Migrada |
| `geonode.geoserver.tasks.geoserver_create_style` | Estilos; llamadas actualizadas. | Migrada |
| `geonode.geoserver.tasks.geoserver_post_save_datasets` | Señales de guardado; conserva `transaction.on_commit`. | Migrada |
| `geonode.geoserver.tasks.geoserver_create_thumbnail` | Thumbnail; llamadas actualizadas. | Migrada |
| `geonode.geoserver.tasks.geoserver_cascading_delete` | Borrado de recurso; conserva el envío después de commit. | Migrada |
| `geonode.geoserver.tasks.geoserver_delete_map` | Limpieza de mapas. | Migrada |
| `geonode.geoserver.tasks.synch_guardian` | Sincronización de permisos Guardian. | Migrada |
| `geonode.geoserver.tasks.geoserver_delete_security_rules` | Limpieza de reglas; conserva el retardo de cinco segundos. | Migrada |

La función síncrona que sustituye una llamada Celery `.delay().get()` ejecuta el
cuerpo Python sin encolar, porque Django Tasks no ofrece ese mismo contrato de
resultado inmediato.

### Capas y datasets — 1

| Django Task | Ruta | Despacho |
| --- | --- | --- |
| `geonode.layers.tasks.delete_dataset` | Encolado por Taskferry. | Migrada |

### Harvesting — 14

| Django Task | Adaptación | Despacho |
| --- | --- | --- |
| `geonode.harvesting.tasks.harvesting_scheduler` | Invocada por proceso VM o por endpoint autenticado desde Cloud Scheduler. | Migrada |
| `geonode.harvesting.tasks.harvesting_dispatcher` | Despacha tareas por Taskferry. | Migrada |
| `geonode.harvesting.tasks.harvesting_session_monitor` | Auto-reprograma con `countdown`; finaliza sesiones atascadas. | Migrada |
| `geonode.harvesting.tasks.harvest_resources` | Crea `ExecutionRequest`; inicia flujo fan-out. | Migrada |
| `geonode.harvesting.tasks._harvest_resource` | Hijo por recurso; registra resultado/errores en `ExecutionRequest`. | Migrada |
| `geonode.harvesting.tasks._finish_harvesting` | Callback de finalización durable. | Migrada |
| `geonode.harvesting.tasks._finish_harvesting_chunk` | Callback por lote. | Migrada |
| `geonode.harvesting.tasks.queue_next_chunk_batch` | Sustituye chord anidado por lotes acotados y barrera persistente. | Migrada |
| `geonode.harvesting.tasks._handle_harvesting_error` | Callback de error. | Migrada |
| `geonode.harvesting.tasks.check_harvester_available` | Encolada por Taskferry. | Migrada |
| `geonode.harvesting.tasks.update_harvestable_resources` | Despacha flujo fan-out/fan-in. | Migrada |
| `geonode.harvesting.tasks._update_harvestable_resources_batch` | Hijo de la actualización por lotes. | Migrada |
| `geonode.harvesting.tasks._finish_harvestable_resources_update` | Callback de éxito durable. | Migrada |
| `geonode.harvesting.tasks._handle_harvestable_resources_update_error` | Callback de error durable. | Migrada |

### Upload/importación — 16

| Django Task | Adaptación | Despacho |
| --- | --- | --- |
| `geonode.upload.import_orchestrator` | El wrapper llama el cuerpo como función Python y mantiene hooks de ciclo de vida del importador. | Migrada |
| `geonode.upload.import_resource` | Taskferry; mantiene estados de `ExecutionRequest`. | Migrada |
| `geonode.upload.publish_resource` | Taskferry; forma parte de la secuencia de importación. | Migrada |
| `geonode.upload.create_geonode_resource` | Taskferry; sigue el workflow por pasos. | Migrada |
| `geonode.upload.copy_geonode_resource` | Taskferry; mantiene campos de copia. | Migrada |
| `geonode.upload.create_dynamic_structure` | Hijo de fan-out; arguments de cada capa/chunk serializables. | Migrada |
| `geonode.upload.copy_dynamic_model` | Taskferry; copia de modelos dinámicos. | Migrada |
| `geonode.upload.copy_geonode_data_table` | Taskferry; copia de tabla. | Migrada |
| `geonode.upload.rollback` | Taskferry; compensación del importador. | Migrada |
| `dynamic_model_error_callback` | Callback Taskferry para limpieza del modelo dinámico. | Migrada |
| `geonode.upload.upsert_data` | Taskferry; mantiene estado de la operación. | Migrada |
| `geonode.upload.refresh_geonode_resource` | Taskferry; actualiza metadatos tras importación. | Migrada |
| `geonode.upload.copy_document_resource` | Taskferry; conserva la función síncrona interna donde se necesita. | Migrada |
| `geonode.upload.copy_raster_file` | Taskferry. | Migrada |
| `geonode.upload.import_next_step` | Sustituye el enqueue Celery del próximo paso. | Migrada |
| `geonode.upload.import_with_ogr2ogr` | Taskferry. | Migrada |

Los handlers CSV, XLSX, vector y dataset vacío ya no crean `group`/`chord`
Celery: guardan la lista de hijos y resultados antes de liberar el callback.

## Coordinación durable y scheduler

El modelo overlay `geonode.resource.models.TaskferryWorkflow` se guarda en la
base de datos de GeoNode, app `resource`. No sustituye las filas de dominio:
`ExecutionRequest` y `ManagementCommandJob` siguen siendo el estado de negocio
para sus respectivos flujos. La tabla nueva sirve exclusivamente para coordinación
fan-out/fan-in y registra estado, hijos, resultados JSON, error y callbacks.

| Perfil | Cómo despierta el scheduler | Frecuencia |
|---|---|---:|
| VM | Servicio Compose `taskferry-scheduler`, en `COMPOSE_PROFILES=taskferry`; envía `harvesting_scheduler` por Django Tasks/Taskferry a Celery + Redis. | 30 s por omisión, configurables |
| Cloud Run | Cloud Scheduler llama `/_taskferry/schedule/harvesting` con OIDC; el endpoint verifica audiencia, service account y nombre del job. | 1 min; mínimo administrado |

El mismo tick VM/Cloud Run reconcilia leases vencidos y vuelve a intentar
callbacks durables aún no aceptados por el proveedor. El lease se renueva cada
30 s y dura 180 s por omisión; las filas antiguas sin lease reciben 30 min de
gracia. Si el proveedor aceptó la tarea y el proceso cayó antes de
guardar la confirmación, puede ocurrir una entrega duplicada. Los handlers y
callbacks deben ser idempotentes; Taskferry no promete entrega exactly-once.

## Diferencias restantes frente a Celery

La conversión de **despacho** está completa; la equivalencia de comportamiento no
está certificada todavía.

El cambio reciente de leases y reintentos se verificó aparte en PostGIS temporal:
pasaron las 8 pruebas de `geonode.resource.test_taskferry_workflows`; las
migraciones y el chequeo del sistema también terminaron correctamente. Esas
pruebas verifican reclamo y duplicados, reintentos, fencing de intentos antiguos,
latidos, reconciliación de un lease vencido, ejecución de la barrera de fallo y
que una política con reintento a cargo de la aplicación no deje hijos pendientes
que el backend no volverá a entregar.

1. **Timeout duro `time_limit=600`:** ahora se convierte a `TimeoutPolicy` para
   tareas enrutadas al adaptador Celery, incluido el límite dinámico de harvesting.
   Cloud Tasks no ofrece `TIMEOUT`, por lo que no puede terminar de forma dura un
   handler ya iniciado. El watchdog/lease recupera el estado del workflow, no mata
   el proceso. No hay equivalencia completa entre VM y Cloud Run en este punto.
2. **Ritmo de upload:** los `IMPORTER_*_RATE_LIMIT` se traducen a políticas
   `RateLimitPolicy` y se reservan en `taskferry_rate_limit_bucket` antes de
   despachar, con base de datos compartida en VM y Cloud. El límite se aplica por
   tarea en el conjunto de productores/workers, sin ráfagas; el `rate_limit` antiguo
   de Celery era por worker, así que el agregado de VM ahora es más conservador al
   aumentar workers. Los reintentos del proveedor no consumen otra reserva.
   La migración de `taskferry-django` debe estar aplicada antes de encolar tareas.
3. **Entrega al menos una vez:** los proveedores pueden volver a entregar tras
   perderse una confirmación. La barrera evita ejecutar hijos aún no iniciados
   después de un fallo. Los leases y tokens de fencing evitan que un intento
   antiguo deje un hijo en `running` para siempre o sobrescriba al nuevo; la
   recuperación no garantiza exactly-once ni interrumpe un handler que siga vivo.
4. **Callback aceptado, confirmación perdida:** se reintentará en el siguiente
   tick; puede duplicarse si el proveedor ya lo había aceptado.
5. **Resultados de upload:** el modelo nuevo guarda resultados JSON de cada hijo
   para el chord; el detalle funcional del upload sigue en `ExecutionRequest` y
   `ResourceHandlerInfo`.

No debe afirmarse que la migración está lista para retirar toda dependencia de
Celery: en VM Celery + Redis siguen siendo el backend elegido; lo que se retiró
es el acoplamiento de los flujos GeoNode a la API Celery para encolar.

## Pruebas adaptadas y comprobaciones de cierre

Los tests upstream que ejecutaban directamente tareas Celery se ajustaron en el
parche `geonode-taskferry-django-task-tests.patch`: Django 6.1 expone cada tarea
como un objeto `Task`, no como función invocable ni como instancia Celery con
`.apply()`/`.run()`. Para probar el cuerpo sin encolar, los tests llaman
`task.func(None, ...)`, donde `None` representa el contexto que normalmente
inyecta el dispatcher. También se actualizó el callback de fallo de harvesting
para recibir la firma actual (`failure`, `harvesting_session_id`). La prueba de
lotes apaga el monitor solo durante ese caso, y las expectativas reflejan la
serialización JSON como listas y el valor predeterminado de expiración. Estos son
cambios de pruebas dentro del overlay; producción sigue encolando por Django
Tasks + Taskferry.

La prueba de upload remoto que todavía parcheaba `enqueue_upload_task.s` quedó
actualizada en `geonode-taskferry-upload-test-compat.patch`. El mismo parche
actualiza el mock raster obsoleto y conserva el flujo eager de prueba mediante
ejecución inline, sin broker. Se ejecutó el caso remoto API y pasó.

**Validación local final, 2026-11-28:** se construyó la imagen
`geonode/geonode:taskferry-20261128-overlay-tests-fixed` desde el source
materializado. `manage.py check` terminó sin errores. Las migraciones llegaron a
`resource.0012_taskferryworkflow` y `resource.0013_taskferryworkflow_failure`.
Pasaron **84 pruebas** de estos módulos:

- `geonode.resource.test_taskferry_workflows`
- `geonode.management_commands_http.tests` y `geonode.management_commands_http.test_taskferry_overlay`
- `geonode.resource.api.test_taskferry_dispatch`
- `geonode.tasks.test_taskferry_set_permissions`
- `geonode.harvesting.tests.test_tasks`
- `geonode.upload.tests.unit.test_orchestrator`

La validación anterior usó PostGIS y Redis temporales. El 2026-11-29 se completó
el módulo `geonode.upload.tests.unit.test_task`: **18 pruebas pasaron** con las
correcciones de serialización, lifecycle kwargs, payload `expires` y test raster
inline. También pasó el test de upload remoto API. Se usaron las bases temporales
`test_taskferry_20261129_geonode` y `test_taskferry_20261129_geonode_data`, y
Redis DB aislados; el broker operativo DB 0 conservó la cola vacía. Esto no es la
suite completa de GeoNode ni una carga real desde la WebUI. Tampoco se probó una
entrega real del servicio Cloud Tasks.

El chequeo de Django emitió `taskferry.W001` únicamente para los tipos genéricos
`inline` y `job`. Esta integración de GeoNode despacha solo Django Tasks (`kind=task`),
y tiene backend por defecto para ese tipo; no se encontraron llamadas de GeoNode
que envíen trabajos `inline` o `job`.

Pendiente antes de certificar ambos despliegues: una carga/importación manual
completa desde la WebUI sobre GeoNode + GeoServer Cloud y una entrega de integración
con Cloud Tasks real. Los límites de `time_limit`, `rate_limit`, entrega al menos
una vez y reconciliación de hijos `running` siguen descritos arriba.

**Validación incremental, 2026-11-29:** se construyó una imagen local con
Taskferry 0.2.3, taskferry-django 0.5.0 y taskferry-celery 0.4.0. Pasaron las
5 pruebas de `geonode.test_taskferry_policies`, la migración de la app Django de
Taskferry en SQLite temporal y el chequeo de intervalo entre reservas. Flake8 y
el análisis de sintaxis de los módulos Python materializados afectados pasaron.
La prueba de upload remoto contra GeoServer Cloud, la suite completa, una entrega
real de Cloud Tasks y el despliegue siguen pendientes.


**Verificación de upload, 2026-11-29:** después de actualizar solo los patches del
overlay, `materialize_overlay.py` aplicó la serie completa. Pasaron los 18 tests
de `geonode.upload.tests.unit.test_task` y el test remoto
`TestImporterViewSet.test_remote_dataset_add_allowed_for_admin`. Se aislaron las
colas de prueba en Redis DB 11–15; no se ejecutó nada en el broker operativo DB 0.
