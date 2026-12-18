# MapStore: rutas propias y rutas de GeoNode que consume

Esta lista separa quién registra la ruta de quién la invoca. Cambiar el
prefijo de la API en el frontend no migra los contratos de los dos lados.

## Rutas que registra MapStore

| Ruta | Registro y función | Qué llevar al trabajo de MapStore |
| --- | --- | --- |
| `GET /api/v2/reqrules` | `geonode_mapstore_client.apps.run_setup_hooks` registra `RequestConfigurationView`; usa `RequestConfigurationRulesRegistry.get_rules(request)`. La aplicación consume la ruta vía `client/js/api/geonode/v2/constants.js` y las epics de seguridad. | Conservar la forma de las reglas y migrar el URL en el cliente y en su URLConf. No se sirve desde v4. |
| `GET /api/v2/oidc/config` (barra opcional) | La **variante instalada** añade `geonode_mapstore_client.noxt.oidc.OIDCClientConfigView`. Lee `NOXT_MAPSTORE_OIDC_*` y las opciones de GeoServer Cloud. Devuelve solamente configuración pública y `Cache-Control: no-store`. El checkout auditado `b924e0b` no registra esta ruta. | Tratarla como parte de la variante GeoNoXT de MapStore. No sustituirla por `/api/v4/userinfo/` ni por `/o/.well-known/openid-configuration/`: esos endpoints tienen otro contrato. Rastrear el consumidor en el bundle de la variante antes de renombrarla. |
| `/client/extensions` | `ExtensionsView`; URL de `extensionsRegistry` en `client/js/utils/AppUtils.js`. | Mantener bajo el namespace del cliente. Fuera del inventario `/api/*`. |
| `/client/pluginsconfig` | `PluginsConfigView`; lo llama `client/js/api/geonode/config/index.js` al cargar la configuración de plugins. | Mantener bajo el namespace del cliente. Fuera del inventario `/api/*`. |
| Inclusión de `/api/v2/` | El AppConfig de MapStore vuelve a incluir **el router importado de `geonode.api.urls`**. | Eliminar esa inclusión redundante en el cambio de MapStore cuando sus llamadas ya no dependan de ella. Las rutas duplicadas siguen siendo de GeoNode. |

Las páginas `/catalogue/`, `/metadata/{id}`, `/metadata/{id}/embed`,
`/datasets`, `/maps`, `/documents`, `/geostories` y `/dashboards`
también se registran desde el cliente. Son páginas HTML. El proxy `/gs`
y `/api/ows_endpoints/` son de GeoNode; no se deben confundir con el
registro de reglas de MapStore.

## Rutas de GeoNode consumidas por MapStore

La referencia inicial es `client/js/api/geonode/v2/constants.js`. Los
parámetros y las transformaciones de respuestas se aplican en
`client/js/api/geonode/v2/index.js` y `metadata.js`. La tabla incluye
familias, no presupone que cada constante tenga una llamada activa.

| Familia consumida | Destino y cambio |
| --- | --- |
| `resources`, `datasets`, `documents`, `maps`, `geoapps` | Colecciones y detalles v4. Cambiar el adaptador de payload: JSON:API `data[].id`, `attributes` y `relationships`; para mapa/GeoApp, `/{id}/configuration/` entrega el blob separado. |
| `resource_types`, `favorites`, `approved`, `published`, `featured` | `/resource-types/`, `/favorites/` y filtros explícitos de `/resources/`. Las respuestas y los contadores no conservan el wrapper v2. |
| `users`, `owners`, `groups`, `categories`, `keywords`, `regions` | Colecciones homónimas, salvo owners: `/users/?filter[owners-only]=true`. Respetar el ID de GroupProfile en las relaciones de grupos; nunca enviar el ID de `auth.Group`. |
| `facets` | `/facets/` y `/facets/{name}/`; convertir filtros por recurso, flags y paginación. Usar las listas declaradas `ids`, `alternates`, `subtypes`, `resource-types` y `type`. |
| `executionrequest` y estado de importación | `/executions/` y `/executions/{uuid}/status/`. Leer el identificador y el estado desde `data`. |
| `uploads` | `POST /uploads/upload/` bajo v4, más `/uploads/limits/`. El cliente también puede consumir rutas HTML y utilidades de subida; revisar el URL concreto antes de sustituir. |
| `metadata` | Subrutas de schema, instances, sparse y options. Reemplazar `include[]` / `exclude[]` en la consulta de recurso de `metadata.js` por `fields[resources]` donde corresponda. |
| `assets` | `/assets/` y `/resources/{id}/assets/`; respetar las rutas de descarga y el nuevo envelope. |
| `userinfo` | `/userinfo/` de v4. Entrega claims y no reenvía el token de acceso; la sesión OIDC del SPA sigue siendo responsabilidad del cliente. |

Para cada consumidor, registrar método, query real y campos leídos.
Ejecutar con un usuario autorizado y otro que no deba ver el recurso.
Solo entonces marcarlo migrado y retirar el equivalente legacy.
