# GeoNode con Django Tasks y Taskferry

Este overlay migra las 49 operaciones identificadas en GeoNode a la API nativa
`django.tasks`. Taskferry escoge el motor por configuración: Celery + Redis en
la VM y Cloud Tasks en Cloud Run. El código del checkout upstream queda intacto;
las modificaciones de GeoNode se materializan desde `veogeo/patches`.

El inventario tarea por tarea está en [INVENTORY.md](INVENTORY.md). El registro
de causas, adaptaciones, límites y decisiones está en [CHANGELOG.md](CHANGELOG.md).

## Qué se migró

- Las 49 operaciones dejan de encolarse mediante `.delay()`, `.apply_async()` o
  Canvas Celery. Las entradas nuevas son Django Tasks y el envío pasa por
  Taskferry.
- Upload/importación y harvesting sustituyen `group/chord` por una barrera
  durable en `TaskferryWorkflow`, guardada en la base `resource` de GeoNode. La
  fila registra hijos, resultados, errores y callback; la migración 0012 crea el
  modelo y la 0013 añade el detalle de fallo.
- Las entregas que no han empezado se marcan `skipped` tras un fallo para que no
  corran junto con el rollback. Los callbacks pendientes se vuelven a intentar
  desde el scheduler. La publicación con proveedores externos es, como siempre,
  al menos una vez; una caída entre aceptar el callback y guardar su confirmación
  puede ocasionar una repetición y el callback debe ser idempotente.
- El scheduler de harvesting también usa Django Tasks. En VM corre como un
  servicio opcional del perfil `taskferry`; en Cloud Run lo dispara Cloud
  Scheduler a través de un endpoint autenticado.

La migración cubre el despacho y la coordinación con Django Tasks. El overlay
traduce los `rate_limit` del importador a límites Taskferry con reserva en la
base de GeoNode, y conserva los `time_limit=600` al usar Celery. Cloud Tasks
no puede detener un handler que ya comenzó; esa diferencia queda explícita.

## Dependencias del overlay

Versiones publicadas en PyPI al 29 de noviembre de 2026:

- `taskferry==0.2.3`
- `taskferry-django==0.5.0`
- `taskferry-celery[redis]==0.4.0`
- `taskferry-cloudtasks[gcp]==0.4.0` (sin cambios)

Django 6.1.3 y Python 3.12+ son necesarios para la API nativa de Django Tasks y
la integración publicada. GeoNode recibe esos cambios solo dentro del source
materializado por el overlay. `taskferry-django` registra `RateLimitBucket`;
ejecuta las migraciones antes de habilitar productores con límites de ritmo.

## VM: Celery + Redis a través de Taskferry

Configura el backend de Taskferry en `.env.geoserver-cloud` con el contenido de
[`vm-celery.example.json`](vm-celery.example.json), y establece:

```dotenv
NOXT_GEONODE_TASKFERRY_ENABLED=true
NOXT_GEONODE_TASKFERRY_CONFIG='{"backends":{"geonode-vm":{"factory":"celery","options":{"app":"geonode.celery_app:app"}}},"routes":[{"kind":"task","queue":"management_commands_http","backend":"geonode-vm"}],"defaults":{"task":"geonode-vm"}}'
COMPOSE_PROFILES=taskferry
```

El perfil inicia `taskferry-scheduler`, que despierta harvesting cada 30 segundos
por omisión (configurado por `HARVESTER_SCHEDULER_FREQUENCY_MINUTES`). El worker
Celery existente usa el broker Redis y registra el dispatcher de Taskferry. Las
tareas de GeoNode pasan su nombre de cola original al adaptador; no llaman la API
Celery directamente. Las filas históricas de comandos todavía pueden consultarse
y cancelarse con el código de compatibilidad mientras terminan trabajos de una
versión anterior.

## Cloud Run: Cloud Tasks

Usa el overlay OpenTofu de [`cloudrun/`](cloudrun/) para aprovisionar una cola
Cloud Tasks y sus permisos mínimos. Google solo permite letras, números y
guiones en los IDs físicos de cola, así que el overlay mapea las colas lógicas de
GeoNode (`harvesting`, `cleanup`, `management_commands_http`, etc.) a
`management-commands-http`. En VM los nombres Celery originales no cambian.

El límite de despacho queda en una tarea simultánea y una por segundo para
mantener bajo el consumo de la instancia Cloud Run de una sola réplica. La cola
no genera costo cuando está ociosa. El script
[`cloudrun/deploy-service.sh`](cloudrun/deploy-service.sh) actualiza la imagen y
añade solo las variables Taskferry a la revisión GeoNode existente; conserva las
variables y referencias a secretos que ya tenía el servicio.

Cloud Tasks entrega `POST /_taskferry/execute`; GeoNode verifica el token OIDC,
audiencia y service account antes de delegar a `handle_request`. Cloud Scheduler
usa el endpoint separado `POST /_taskferry/schedule/harvesting`, también protegido
con OIDC. El ejemplo [`cloud-scheduler.example.yaml`](cloud-scheduler.example.yaml)
configura un disparo cada minuto, el período mínimo de Cloud Scheduler. GeoNode
comprueba si cada harvester ya está listo.

La base GeoNode sigue siendo el registro durable del trabajo; Cloud Tasks solo
controla la entrega y reintentos. Las migraciones de Taskferry se ejecutan con
las migraciones normales de GeoNode al iniciar la nueva revisión. El timeout HTTP
se alinea con el despacho predeterminado de Cloud Tasks (10 minutos); no cancela
una operación externa que continúe tras el timeout.

## Límites que siguen abiertos

1. **Timeout duro `time_limit=600`:** se traduce a `TimeoutPolicy` al enrutar a
   Celery, incluidos los límites dinámicos de harvesting. Cloud Tasks no ofrece
   `TIMEOUT`, así que no detiene un handler que ya empezó. El lease recupera el
   estado del workflow, pero no mata el proceso.
2. **`rate_limit` de upload:** `IMPORTER_*_RATE_LIMIT` se convierte a una política
   Taskferry con reserva en la base compartida y se aplica antes del despacho. Es
   global por tarea y sin ráfagas; el valor Celery anterior era por worker, por lo
   que VM queda más conservador cuando se agregan workers. Los reintentos nativos
   no reservan otro turno. La migración de `taskferry-django` debe estar aplicada.
3. **Hijos y entrega al menos una vez:** cada hijo renueva un lease cada 30 s
   (lease predeterminado: 180 s). El scheduler marca fallido al hijo cuyo lease
   expiró, ejecuta la barrera de fallo y bloquea escrituras tardías con un token de
   fencing. Para filas previas a esta mejora, usa 30 min de gracia. No puede
   detener un proceso que siga vivo ni deshacer sus efectos externos; la fila de
   fallo pide revisar esos efectos antes de reintentar manualmente.
4. **Callbacks durables:** un workflow registra y reintenta callbacks no
   confirmados en el siguiente tick. Si el proveedor aceptó una entrega pero el
   proceso cayó antes de guardar `dispatched=true`, puede haber duplicado; los
   callbacks deben ser idempotentes.
5. **Validación funcional:** al 2026-11-28 pasaron 84 pruebas focalizadas de
   workflows, comandos, Resource Service, permisos, harvesting y orquestación de
   upload. `upload.tests.unit.test_task` requiere GeoServer y se debe ejecutar
   contra GeoServer Cloud; la suite completa y el perfil real de Cloud Tasks aún
   no están certificados. La prueba de upload remoto que se actualizó para dejar
   de parchear `.s()` tampoco está incluida en esas 84 y falta ejecutarla. El
   detalle está en `INVENTORY.md` y `CHANGELOG.md`.

   **Validación incremental del 2026-11-29:** con los paquetes publicados más
   recientes pasaron las 5 pruebas de políticas, la migración de Taskferry en
   SQLite temporal y el chequeo de ritmo entre reservas. Flake8 y el análisis de
   sintaxis también pasaron. La revisión Cloud Run `geonoxt-dev-geonode-00008-dzf`
   quedó lista; `/catalogue/` respondió 200 y una entrega real de Cloud Tasks con
   OIDC ejecutó el dispatcher y recibió 204. La tarea de humo usó correo sin
   destinatarios. Aún falta comprobar el productor `TaskferryBackend` mediante
   una operación normal de GeoNode, una carga real desde la WebUI y la suite
   completa.

Después de agregar leases, fencing y la decisión de reintentos según su dueño,
volvieron a pasar las **8 pruebas** del
módulo `geonode.resource.test_taskferry_workflows` en una base PostGIS temporal.
La prueba aplicó las migraciones y `manage.py` reportó que el sistema no tenía
errores. Esta validación focalizada cubre el cambio reciente; no convierte las
84 pruebas anteriores en una ejecución de la suite completa.

## Construir y aplicar localmente

La construcción genera el source aislado en `veogeo/target`, excluyendo archivos
`.env*` del contexto de imagen:

```sh
./veogeo/deployment/build-geonode-taskferry-image.sh geonode/geonode:taskferry-overlay-local
```

Después de apuntar `NOXT_GEONODE_CLOUD_IMAGE` a esa imagen, aplica la nueva
migración y levanta el perfil local:

```sh
./veogeo/deployment/compose.sh run --rm django python manage.py migrate
COMPOSE_PROFILES=taskferry ./veogeo/deployment/compose.sh up -d
```

El builder no sube la imagen ni despliega a GCP.


## Límites de ejecución y ritmo

Los valores `IMPORTER_*_RATE_LIMIT` conservan la sintaxis Celery: un número como
`5` significa cinco tareas por segundo; también se admiten `120/m` y `2/h`. Se
traducen a `RateLimitPolicy` y se reservan en la tabla `taskferry_rate_limit_bucket`
que crea la migración de `taskferry-django`. La reserva ocurre en la base compartida
antes de enviar la tarea, por lo que el límite por tarea se coordina entre
productores y workers. A diferencia de Celery, deja de multiplicarse por número de
workers y no permite ráfagas. Los reintentos nativos no reservan un turno nuevo.

Los `time_limit=600` declarados originalmente se traducen a `TimeoutPolicy` solo
cuando Taskferry enruta la tarea al adaptador Celery. Los límites dinámicos de
harvesting también llegan a ese adaptador. Cloud Tasks no declara capacidad
`TIMEOUT`: en Cloud Run no se establece un corte duro del handler en ejecución.
Los límites del servicio Cloud Run y la recuperación durable del workflow siguen
siendo necesarios, y no equivalen a matar la tarea a los 600 segundos.
