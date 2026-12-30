# Equivalencias y huecos de rutas

**Todavía hay huecos.** Este mapa distingue destino disponible, cobertura
parcial y rutas que pertenecen a otro componente. “Disponible” se refiere
al código y al contrato; el [pase con servicios reales](live-integration.md)
ya verificó los flujos descritos allí, aunque esto no completa la migración ni
el retiro de las APIs antiguas. Los destinos de las tablas llevan `/api/v4`
salvo donde se indica un prefijo completo. La evidencia de registros exactos,
incluidas variantes con regex y namespaces, es
[api-route-inventory.jsonl](api-route-inventory.jsonl).

La [comparación de los índices `/api/` y `/api/v4/`](root-index-audit.md)
separa cobertura de rutas, listas públicas y equivalencia funcional.

## Tastypie: `/api/`

Aplicar cada fila al listado y al detalle. El detalle de v4 usa el ID en
`data.id`, no `resource_uri` ni el nombre interno del serializer.

| Ruta legacy | Destino | Nota |
| --- | --- | --- |
| `base` | `resources` | Proyección polimórfica; campos y filtros más acotados. Incluye servicios visibles y conserva `resource-type=service` para el modelo Service. |
| `datasets`, `documents`, `maps`, `geoapps` | Familias homónimas | Cada colección aplica su modelo; mapas y GeoApps tienen `configuration` separado. |
| `featured` | `resources/?filter[featured]=true` | Colección de recursos, no un recurso Featured separado. |
| `groups` | `groups` | **El ID cambia:** el ID antiguo es Django Group. Resolver con `GET /groups/?filter[auth-group-ids]={legacy_id}`. La respuesta incluye el ID canónico de GroupProfile. |
| `group_profile` | `groups` | Conserva el PK de GroupProfile. Usa `filter[category]=slug` o `filter[category-ids]=1,2`; los conteos de categorías siguen la visibilidad de grupos y recursos. |
| `groupcategory` | `group-categories` | Conserva IDs; `member_count` se presenta como `group-count` (cuenta grupos visibles, no personas) y `resource_counts` como `resource-counts`. La UI GeoNode migra mediante adaptador JSON:API del overlay Cloud Run. |
| `owners` | `users/?filter[owners-only]=true` | Detalle por ID de usuario, no por nombre mostrado. |
| `profiles` | `users` | Proyección de usuario disponible; scope y privacidad difieren. |
| `categories`, `regions`, `keywords` | Familias homónimas | IDs de los modelos correspondientes. Ver filtros y conteos. |
| `thesaurus/keywords` | `thesaurus-keywords` | Distinguir PK del catálogo, URI `about` de relaciones y el identifier del tesauro. |
| `styles` | `styles` | SLD en detalle; hereda visibilidad de datasets. |
| `/{familia}/schema/` | `GET /{colección}/schema/` | Usa el nombre v4 de la primera tabla. Por ejemplo, `/api/base/schema/` → `/api/v4/resources/schema/` y `/api/owners/schema/` → `/api/v4/users/schema/`. Devuelve rutas, métodos, campos públicos, filtros y paginación de la colección. |
| `/{familia}/set/{ids}/` | `GET /{colección}/?filter[ids]=10,20&page[size]=100` | Aplica a las familias de la tabla. Para grupos de Tastypie usar `filter[auth-group-ids]`. Para owners y featured añadir el filtro de su fila. La colección devuelve las coincidencias visibles y ordena con sus reglas habituales. |
| `/api/` raíz de descubrimiento | `GET /api/v4/` o `GET /api/v4/schema/` | Enlaces públicos a contratos de las colecciones de plugins habilitados. La autenticación se aplica al ejecutar cada operación. |

La ruta canónica de contrato de colección es `/api/v4/{colección}/schema/`,
incluida `/api/v4/metadata/schema/`. Describe rutas, métodos, campos y filtros.
El JSON Schema del formulario de metadatos se obtiene en
`/api/v4/metadata/form-schema/`; corresponde a `/api/v2/metadata/schema/`.
MapStore consume la nueva ruta para el formulario. La antigua
`/api/v4/schema/{colección}/` deja de estar disponible.

La lista legacy deja `metadata_only=None` cuando no recibe `filter{metadata_only}`; `ResourceBasePermissionsFilter` incluye entonces recursos con ambos valores. La lista v4 debe pasar explícitamente `metadata_only=None` a `get_visible_resources()`: el valor predeterminado `False` excluye los servicios de solo metadatos. Para pedir solo uno de los valores, usar `filter[metadata-only]=true|false` en v4.

En el detalle, `resource_type` de v2 corresponde a `data.attributes.application-type` de v4. `data.attributes.resource-type` identifica el modelo polimórfico amplio: por ejemplo, `dashboard` y `geostory` pasan a `geoapp`, y un recurso base con tipo de aplicación `dataset` puede mostrar `resourcebase`. El tipo específico no se pierde; el cliente debe leer `application-type` cuando necesita distinguir esas variantes.

## GeoNode core: Dynamic REST y otras vistas de `/api/v2/`

Donde el router anuncia métodos, el listado del inventario los cruza con
`http_method_names`. Eso todavía no prueba que una mutación se pueda ejecutar:
el serializer, los permisos o el handler pueden restringirla más.

| Ruta o acción legacy | Destino | Estado del contrato |
| --- | --- | --- |
| `resources/approved`, `/published`, `/featured` | `GET /resources/?filter[approved/published/featured]=true` | Usar una sola clave concreta por filtro. |
| `resources/favorites`, `resources/{id}/favorite` | `GET /favorites/` y `POST/DELETE /resources/{id}/favorite/` | Mismo vínculo por usuario con visibilidad; forma JSON:API. |
| `resources/resource_types` | `GET /resource-types/` | Conteos por tipo visible; IDs y nombres de tipos pueden diferir de legacy. |
| `resources/create/{resource_type}`, POST de colecciones | `POST /maps/`, `POST /geoapps/` o `POST /uploads/upload/` | Elegir por tipo. No hay clon exacto de creación genérica para tipos registrados arbitrarios. |
| `resources/{id}/update`, `/delete` | `PUT/PATCH/DELETE /resources/{id}/` | Escrituras del detalle son síncronas y aceptan menos campos; no reproducen el contrato de tarea legacy. |
| `PUT resources/{id}/copy` (registrada también como ruta de importador) | `POST /resources/{id}/copy/` | Despacha según el handler o manager asociado; devuelve ejecución. |
| `resources/{id}/permissions` | `GET/PUT/PATCH/DELETE /resources/{id}/permissions/` | Grants por usuario/GroupProfile. PUT sustituye grants administrables, PATCH mezcla, DELETE los limpia conservando restricciones del sistema. La tarea guarda IDs de GroupProfile. Público y usuarios registrados se representan como audiencias. |
| `resources/{id}/set_thumbnail`, `delete_thumbnail`, `set_thumbnail_from_bbox` | `PUT/DELETE /resources/{id}/thumbnail/` y `POST /resources/{id}/thumbnail/from-extent/` | Cambian método y payload; extensión usa bbox, CRS y zoom. |
| `resources/{id}/iso_metadata_xml` | `GET /resources/{id}/iso-metadata/` | XML autorizado, no wrapper JSON. |
| `resources/{id}/asset`, `/assets`, `/assets/{asset_id}` | `GET/POST /resources/{id}/assets/` y `DELETE /resources/{id}/assets/{asset_id}/` | Consolidación de lectura y escritura. |
| `resources/{id}/extra_metadata` | `metadata/instances/{id}/sparse/bulk/` para GET/POST/PUT/DELETE; `sparse/{key}/` para una clave | El lote v4 usa `data[]` JSON:API, IDs de SparseField y valores objeto. Solo trata claves `extra_`; máximo 100 por solicitud y permiso de cambio de metadatos para escritura. |
| `{resources,datasets,maps,documents,geoapps}/{id}/linked_resources` | `GET/POST/DELETE /resources/{id}/linked-resources/` | Resuelve vínculos salientes/entrantes y permisos por recurso. |
| `{resources,datasets,maps,documents,geoapps}/{id}/{keywords,tkeywords,regions}` | `relationships` de `GET /resources/{id}/`, más catálogos | Enlace JSON:API; no hay ruta separada ni expansión genérica. |
| `{resources,datasets,maps,documents,geoapps}/{id}/executions` | `GET /executions/?filter[resource]={id}` | Sólo las del solicitante son listables. |
| `{resources,datasets,maps,documents,geoapps}/{id}/data` | `GET/PUT /resources/{id}/configuration/`; se conservan los atajos tipados de maps y geoapps | El serializer anterior toma `ResourceBase.blob`; v4 lo entrega en `data.attributes.configuration`. Exige permiso de vista/cambio y actualiza el `blob` por el manager real del subtipo. |
| `datasets/{id}/{maps,maplayers}` y `maps/{id}/{datasets,maplayers}` | Mismas subrutas | Las escrituras de capas se hacen en `maps/{id}/maplayers/`; otros enlaces son lecturas. |
| `datasets/{id}/attribute_set` | `GET /datasets/{id}/attributes/` | Descriptores visibles por defecto. `?include=statistics` agrega las estadísticas persistidas. Acceso para dueño o superusuario. |
| `datasets/?filter{alternate}=ws:name`, `filter{alternate.in}`, `filter{pk.in}` | `GET /datasets/?filter[alternate]=ws:name`, `filter[alternates]=ws:a,ws:b`, `filter[ids]=10,20` | Comparación exacta de `alternate`, unión dentro de cada lista, AND entre filtros y visibilidad de datasets. También se admite en `resources/` y en facetas. |
| `datasets/{id}/styles` | `GET /styles/?filter[dataset]={id}` | Estilos visibles. |
| `datasets/{id}/timeseries`, `/recalc-bbox` | Mismas subrutas | Contratos de operación v4, no copiar payload legacy. |
| `PUT datasets/{id}/metadata` | `POST /uploads/upload/` | `action=resource_metadata_upload`, `base_file`, `resource_pk`. |
| `groups/{id}/{members,managers,resources}` | Mismos nombres | Lee miembros/recursos según visibilidad; actualizar una membresía no equivale a editar un grant. |
| `users/{id}/{groups,resources}` | Mismos nombres | Perfiles y visibilidad unificados. |
| `users/{id}/remove_from_group_manager`, `/transfer_resources` | `POST /users/{id}/actions/remove-group-manager/`, `/actions/transfer-resources/` | Confirmar payload de cada acción de usuario. |
| `groups`, `users`, `regions`, `categories`, `keywords` | Familias homónimas | Ver [filtros y proyecciones](v4-query-mapping.md). |
| `owners`, `tkeywords` | `users/?filter[owners-only]=true`, `thesaurus-keywords/` | No conservar automáticamente las relaciones DREST embebidas. |
| `executionrequest`, `resource-service/execution-status/{id}` | `executions/`, `executions/{uuid}/status/` | Scope por usuario, formato y nombres nuevos. |
| `harvesters`, `harvesters/{id}/harvestable-resources`, `harvesting-sessions` | Familias homónimas | Cambios de selección y lifecycle auditados en el contrato de harvesting. |
| `facets`, `facets/{name}` | Familias homónimas | Adaptador por proveedor, no traducción automática de filtros legacy. |
| `metadata/schema/{id?}`, `metadata/instance/{id}`, `metadata/sparse/{id}/{key}` | `metadata/form-schema/`, `metadata/instances/{id}/schema/`, `metadata/instances/{id}/`, `metadata/instances/{id}/sparse/{key}/` | El esquema por ID conserva la versión localizada y añade contexto autorizado en `geonode:resource`. |
| `metadata/autocomplete/{users,resources,regions,hkeywords,groups,categories,licenses}` | `metadata/options/{kind}/`, `hkeywords` → `keywords` | Usar `q` y leer `data[].attributes.label`, no `results` de Select2. |
| `metadata/autocomplete/thesaurus/{id}/keywords` | `metadata/options/thesaurus-keywords/?thesaurus={id}` | Valores del tesauro y localización según contrato de metadatos. |
| `assets/{id}/{download,link}/{path?}` y listado/detalle | Familias homónimas | Rutas por handler, conservar distinción inline/attachment. `download-url` en el listado por recurso usa el endpoint v4 del plugin de assets y vale `null` si el plugin no está instalado o el solicitante carece de permiso. |
| `upload-size-limits`, `upload-parallelism-limits` | `uploads/limits/sizes/`, `uploads/limits/parallelism/` | GET y POST según métodos efectivos upstream. |
| `management/commands/`, jobs globales o anidados y start/stop/status | `management/commands/` y `management/jobs/` | Plugin optativo. `POST` de commands anterior crea job; usar `POST /management/jobs/` con clave configurada, autostart opcional y args/kwargs fijados por el servidor. Usa `GET /management/jobs/?filter[command]={clave}` para listar. La ejecución arbitraria anterior no está expuesta en v4. |
| `userinfo` | `userinfo/` | Identidad, no se devuelve el token. |
| `api-auth/login`, `api-auth/logout`, raíz DREST | `GET /api/v4/` para descubrimiento | La sesión y el protocolo OAuth usan sus propias rutas. |
| `PATCH/DELETE` de colección en recursos, grupos y assets | `PATCH/DELETE /resources/bulk/`, `/groups/bulk/`, `/assets/bulk/` | IDs explícitos, permisos por objeto y máximo 25 por lote. Las ediciones comunes desde colecciones tipadas usan `/resources/bulk/`. Ver [contratos de lote](v4-query-mapping.md#mutaciones-por-lote). |
| Creación masiva de Dynamic REST | `POST /maps/bulk/`, `/geoapps/bulk/`, `/groups/bulk/`, `/users/bulk/` | `data` contiene hasta 25 objetos sin ID. Mapas devuelven ejecuciones y usan el worker. Grupos, usuarios y GeoApps devuelven recursos creados. Dataset y documento se crean mediante su importador. |
| `patch-all` de Dynamic REST | Filtrar en la colección y enviar los IDs a PATCH del lote | Cada escritura debe identificar los objetos que se pretende editar. |

## Fuera del router Dynamic REST

| Ruta | Dueño | Destino |
| --- | --- | --- |
| `POST /uploads/upload` | Importador GeoNode | `POST /api/v4/uploads/upload/`; multipart/JSON por acción, nuevo contrato de ejecución. |
| `GET /api/ows_endpoints/` | GeoNode core, `geonode.proxy.OWSListView` | `GET /api/v4/ows-endpoints/`. En el procesador WMS, leer `data[].attributes.service` y `data[].attributes.url`. Las URLs se publican sin credenciales. Enviar Bearer por cabecera al servicio protegido. |
| `/api/roles`, `/api/adminRole`, `/api/users`, `/api/o/v4/tokeninfo` | Integración GeoServer | Adaptadores bajo `/api/v4/identity/`; deben probarse con el cliente correspondiente. |
| `/o/` (authorize/token/JWKS/introspect/userinfo/logout según instalación) | Proveedor OAuth/OIDC | Protocolo que permanece con su URL y no se elimina al retirar Tastypie. |
| `/api/v2/reqrules`, `/api/v2/oidc/config` | MapStore y variante GeoNoXT instalada | El cliente MapStore activo usa `/api/v4/reqrules/` y `/api/v4/oidc/config/`. `RequestRulesView` es nativa de GeoNoXT y apunta sus reglas a `/api/v4`; la forma sin barra redirige a la ruta canónica. Las rutas v2 quedan intactas para consumidores externos. `/api/v4/oidc/config` continúa usando la vista de la variante MapStore. Ver [inventario de consumidores](mapstore-consumers.md). |

Las diferencias contractuales intencionales son acotadas: la creación acepta
sólo tipos con manager/plugin v4 registrado; no ofrece creación polimórfica
para subtipos arbitrarios. Tampoco replica operadores abiertos de Dynamic REST
(`field__in`, `field__icontains`, `pk.in`, `patch-all`) como sintaxis libre;
los filtros v4 están limitados por colección y las escrituras por lote exigen
IDs explícitos, permisos por objeto y un tamaño máximo. Las sustituciones para
alternates, listas de IDs y operaciones masivas están en la
[guía de filtros](v4-query-mapping.md). Cada consumidor que dependa de esas
diferencias debe migrar su consulta; las rutas y acciones inventariadas sí
tienen un destino o una exclusión con dueño documentado.
