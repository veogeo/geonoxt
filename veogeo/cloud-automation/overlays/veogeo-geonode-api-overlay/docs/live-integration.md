# Prueba desechable: GeoNoXT v4 + GeoServer Cloud

El entorno materializa **el checkout activo de GeoNoXT** con
`deployments/cloud-run/overlays/geonode-cloud-runtime/prepare_context.py`.
Ese materializador aplica los overlays de GeoServer Cloud, GSXT, sesión OIDC
y Taskferry sobre una copia de `HEAD`. El parche de GeoNoXT ya incluye el
ciclo de vida de `GroupProfile`. El preflight comprueba que esté en el código
materializado. La imagen activa Django 6.1 y añade los
paquetes de API v4 a esa copia. El script imprime la revisión de origen y el
nombre único del proyecto. Se puede elegir otro checkout con
`V4_IT_GEONODE_REPO`.

| Pieza | Qué levanta |
| --- | --- |
| API y worker | Misma imagen de GeoNoXT + v4 + dependencias y migraciones del overlay Taskferry. El laboratorio instala el adaptador Taskferry-Celery y ejecuta el worker real sobre Redis; Cloud Tasks de producción no se emula. Importación y cambios de permisos siguen el dispatcher usado por GeoNoXT. |
| GeoServer Cloud | Gateway en la raíz, ACL, REST, WebUI, WFS, WMS, WCS, WPS y GWC, con las imágenes del overlay Cloud Run. El gateway usa DNS de Compose en lugar de los puertos localhost de los sidecars. |
| Catálogo y autorización | PostgreSQL nuevo. `restconfig` inicializa `pgconfig`; los demás servicios leen ese catálogo. ACL tiene su propio esquema en la misma base desechable de GeoServer. No hay volumen de catálogo en disco. |
| Eventos | Perfil `bootstrap-standalone,bus-pubsub` con un emulador local de Pub/Sub y el binder de la imagen ACL del overlay. El stack no necesita Config Server, Consul ni RabbitMQ. |
| Identidad | GeoNoXT emite y valida JWT bajo su OIDC local. Se genera una clave de firma por corrida. GeoServer Cloud usa las JWKS del emisor y el mismo mapeo de roles que Cloud Run. WebUI recibe configuración OIDC; la prueba automática usa Bearer, no ejecuta un login interactivo en el navegador. |
| Bases y archivos | Tres bases nuevas: Django, datos espaciales PostGIS y pgconfig/ACL. Media y staging se comparten entre API y worker en volúmenes del proyecto. No se montan volúmenes de un entorno existente. |

Se usa una red interna y no se publican puertos. Tampoco se utiliza el Cloud
Run activo, Cloud SQL, los topics reales de Pub/Sub, Terraform ni las
credenciales de esos ambientes. Los valores internos de Compose son sólo
fixtures. Los digest y permisos de acceso a las **imágenes** del registro
son independientes de las credenciales del entorno de ejecución.

## Ejecución

Desde la raíz del repositorio GeoNoXT:

```sh
bash veogeo/cloud-automation/overlays/veogeo-geonode-api-overlay/integration/run.sh --preflight
bash veogeo/cloud-automation/overlays/veogeo-geonode-api-overlay/integration/run.sh
```

El primer comando materializa el contexto y valida el Compose resuelto sin
crear contenedores. El segundo necesita acceso al socket Docker y permisos de
lectura de los registros fijados, incluidos Artifact Registry para GeoNoXT y
ACL. Las referencias por defecto salen de `environment.lock.json`; los tags
de GeoServer Cloud apuntan a `apiv4`. Si se está probando otra publicación,
fijar `V4_IT_GEONODE_IMAGE`, `V4_IT_GSC_REGISTRY`, `V4_IT_GSC_TAG` y
`V4_IT_GSC_BASE_TAG` antes de correr. El script elimina sus contenedores y
volúmenes con un `EXIT` trap; el nombre del proyecto permite inspeccionar logs
mientras corre. Para repetir exactamente una corrida, registrar los digests de
imágenes además de las revisiones y parches activos.

## Qué comprueba el verificador

1. Sube un documento por v4, espera al worker, descarga el asset original y
   compara los bytes. Comprueba que un usuario sin permiso no puede importar.
2. Usa un grupo privado cuyo ID de `GroupProfile` difiere del ID de
   `auth.Group`. Comprueba que listado, detalle y grants v4 devuelven y aceptan
   el ID de `GroupProfile`, y verifica descarga del miembro, denegación al
   ajeno y al anónimo y revocación después de que termina el worker.
3. Importa dos puntos GeoJSON. Verifica tabla, geometría y SRID en PostGIS,
   la entrada del recurso en `pgconfig.resourceinfo` y los dos objetos por
   WFS a través del gateway Cloud. Prueba el filtro bbox de v4.
4. Usa el JWT de GeoNoXT para leer v4 y WFS directo con un miembro del grupo.
   Verifica la denegación previa al grant, el acceso tras el grant, la
   denegación al ajeno y la revocación a través de ACL. El verificador espera
   la propagación entre servicios antes de declarar el resultado.
5. Resuelve los dos espacios de IDs de grupos, verifica capacidades WMS/WFS/WCS
   anunciadas por v4 en el gateway, comprueba los filtros por `alternate` e IDs
   contra el catálogo importado y verifica acceso al schema por recurso y
   actualización por lote con permisos por objeto. Verifica el rollback de
   creación de grupos, el ID canónico de cada grant encolado y el contrato de
   descubrimiento desde la raíz v4.

## Evidencia de esta sesión

- **Raíz del fallo de inicialización:** el bootstrap ejecutaba `migrate` sólo
  contra `default`. GeoNode enruta `dynamic_models` y `geonode_importer` a la
  base `datastore`, así que la tabla `dynamic_models_modelschema` nunca se
  creaba allí y las cargas vectoriales fallaban durante importación o rollback.
  `integration/bootstrap.py` migra ahora ambos alias (`default` y `datastore`)
  antes de iniciar API y worker. `verify.py` comprueba la tabla antes de crear
  recursos. PostGIS se habilita en las tres bases (`geonode_v4_it`,
  `spatial_v4_it` y `geoserver_v4_it`).
- El verificador detectó además dos problemas del propio laboratorio: buscaba
  la capa en un almacén llamado `datastore`, aunque GeoNode la publica bajo el
  nombre de su base (`spatial_v4_it`), y la validación de `PATCH` rechazaba
  valores legacy en campos de metadatos que la petición no había modificado.
  Se corrigió el fixture del almacén y se hizo que el overlay valide sólo los
  campos cambiados; se añadió una prueba de regresión.
- **Corrida completa con servicios reales locales:** 2026-11-30, proyecto
  desechable `veogeo-v4-it-20261201001234-64836`. GeoNoXT `cn-vg` en
  `0b04b8d08e88deb531d801ef7df5a9a25c43caf0`; imagen
  `geonoxt:cloudrun-mapstore-b06ec9c-media-mode-20261130`, digest
  `sha256:9dbcde5841bc89150b4859ff0a6d0f8a6b85183ff26e0821b26153dd2d5b1a89`.
  GeoServer Cloud utilizó `cn-vg-b102b49a5be83411565df76a6ab3aaaaae535aa4`
  para Gateway, ACL, REST, WebUI, WFS, WMS, WCS, WPS y GWC. La ACL local usa
  su imagen construida con el parche Pub/Sub del overlay.
- Versiones de la imagen probada: Python 3.14, Django 6.1.3,
  `django-autocomplete-light` 5.0.0, `taskferry` 0.2.3,
  `taskferry-django` 0.5.0 y `taskferry-celery` 0.4.0.
- **Verificación funcional: pasó.** Inicialización de las dos bases;
  capacidades OGC; ciclo de vida de grupo y grants con ACL; carga de documento,
  ejecución del worker y comparación byte a byte del archivo; carga vectorial,
  persistencia de geometría/SRID en PostGIS, filtros bbox, catálogo pgconfig,
  publicación y lectura de dos features mediante WFS del gateway; lectura con
  Bearer, denegación/revocación de permisos y actualización parcial de recursos.
- **Suite del overlay: 31 tests aprobados, 0 fallidos.** Se ejecutaron dentro
  de la misma imagen y el mismo proyecto después de la verificación funcional:

  ```sh
  docker compose -p veogeo-v4-it-20261201001234-64836 \
    -f /var/folders/5s/7fyljcns3m955fh5l1bdyxfm0000gn/T/veogeo-v4-it-20261201001234-64836.vhCSZ09x \
    run --rm --no-deps --entrypoint python api -m django test tests --verbosity 2
  ```

- El worker local usa Taskferry-Celery y Redis. Pub/Sub se emula sólo para el
  bus de GeoServer Cloud. No se probó el proveedor Cloud Tasks, IAM de GCP,
  Cloud SQL, Cloud Run/autoscaling ni el login OIDC desde un navegador público.
- Durante la miniatura de un dataset, GeoNode intentó descargar mosaicos OSM;
  la red local no resolvió `tile.openstreetmap.org`. GeoNode registró el error,
  omitió el fondo y continuó: la importación y publicación pasaron. El
  `system check` también emitió `taskferry.W001` para las rutas `inline` y
  `job`, que este flujo no utilizó. Son advertencias observadas, no fallos de
  las 31 pruebas ni de la verificación de publicación.
- El Compose del laboratorio usa red interna y no publica puertos. No se
  conectó a Cloud Run, Cloud SQL ni Pub/Sub real; se descargó la imagen de
  GeoNoXT desde Artifact Registry y se reutilizó una imagen local de ACL.
  El proyecto desechable y sus volúmenes se eliminaron al conservar esta
  evidencia.

## Retarget a `apiv4` (2026-12-30)

- MapStore PR #46 dejó el cliente de primera parte en `apiv4`. Actions run
  `52814047575` publicó la wheel de commit `bd89437c03a782ce29e4fc8c2d6c69cb1c94ee1a`,
  SHA-256 `2b526b0270814819695332e94c7a0e4fe9170feae58be5a64ad3dc0c2254d725`.
  El script de integración ya lee la etiqueta APIV4 y el digest de GeoNoXT
  directamente del lock.
- GeoServer Cloud commit `9948204e1e3c9db1c3e12b316611e5b219b7db70` pasó
  Actions run `52195949483`; las imágenes de sus ocho servicios están fijadas
  por digest en el lock.
- La validación de lock, la materialización del contexto y la prevalidación de
  Compose pasaron con esos pines. La ejecución completa no arrancó servicios:
  este runner carece de permiso para descargar el ACL privado de Artifact
  Registry (`Unauthenticated request`, `downloadArtifacts`). No quedó ningún
  contenedor ni volumen del proyecto. La validación integral sintética queda
  para el workflow APIV4 autenticado, que construye el candidato y corre las
  pruebas de Cloud Run/Chrome después del merge.

## Filtros por colección y wheel MapStore (2026-12-31)

- MapStore PR #49 se integró en `apiv4` como
  `008e04027cd9fe9404e2d9bcefb7aa6dbc03df38`. Su workflow de publicación
  [`52890742505`](https://github.com/veogeo/geonoxt-mapstore-client/actions/runs/52890742505)
  pasó lint, pruebas unitarias, compilación y build de wheel. El artefacto
  publicado es `mapstore-client-5.1.0.dev0-008e04027cd9`, SHA-256
  `a3f75750b8262c24212e72e967cfaf02567816c4bd0d7c3e117215137c1b1e39`.
- El cliente normaliza JSON:API con un adaptador común y aplica allowlists
  propias por endpoint. El contrato de filtros se comparte solo entre rutas
  que operan sobre el mismo dominio o proyección: recursos y subtipos comparten
  campos compatibles, mientras catálogos, usuarios, grupos, estilos, assets,
  ejecuciones, facets, harvesting, jobs y metadatos conservan filtros de sus
  modelos y relaciones. Las pruebas del cliente cubren traducciones legacy,
  filtros admitidos y rechazos fuera de alcance.
- GeoNoXT PR #470 define los conjuntos de filtros por colección para runtime,
  OpenAPI y discovery. Recursos y rutas tipadas comparten únicamente filtros
  compatibles con el modelo; los catálogos comparten solo las relaciones de
  conteo aplicables, y las colecciones de identidad, grupos, estilos, assets,
  ejecuciones, facets, harvesting, jobs y metadatos tienen contratos propios.
  Las pruebas comparan los conjuntos publicados y exigen error JSON:API 400
  para filtros fuera de ámbito. La prueba de contrato anterior pasó; el commit
  que fija la wheel publicada ahora está ejecutando CI. No se afirma validación
  de runtime desplegada: el PR del servidor no se ha integrado y la aceptación
  sintética de Cloud Run corre sólo al integrar el PR en `apiv4`.
