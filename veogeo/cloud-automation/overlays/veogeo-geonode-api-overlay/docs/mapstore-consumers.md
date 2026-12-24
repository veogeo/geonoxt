# MapStore: rutas propias y rutas de GeoNode que consume

Esta lista separa quién registra la ruta de quién la invoca. Cambiar el
prefijo de la API en el frontend no migra los contratos de los dos lados.

## Rutas que registra MapStore

| Ruta | Registro y función | Qué llevar al trabajo de MapStore |
| --- | --- | --- |
| `GET /api/v2/reqrules` | `geonode_mapstore_client.apps.run_setup_hooks` registra `RequestConfigurationView`; usa `RequestConfigurationRulesRegistry.get_rules(request)`. El cliente actual la pide desde `client/js/api/geonode/v2/constants.js` y las epics de seguridad. | Ruta legacy de MapStore. Se conserva mientras el cliente actual siga llamándola. |
| `GET /api/v2/oidc/config` y `GET /api/v4/oidc/config` (barra opcional) | La **variante instalada** añade `geonode_mapstore_client.noxt.oidc.OIDCClientConfigView`. Lee `NOXT_MAPSTORE_OIDC_*` y las opciones de GeoServer Cloud. Devuelve solamente configuración pública y `Cache-Control: no-store`. El checkout auditado `b924e0b` no registra estas rutas. | Tratar ambas como parte de la variante GeoNoXT de MapStore. No sustituirlas por `/api/v4/userinfo/` ni por `/o/.well-known/openid-configuration/`: esos endpoints tienen otro contrato. Rastrear el consumidor en el bundle de la variante antes de renombrarlas. |
| `GET /api/v4/reqrules/` (barra final) | El plugin v4 instalado por MapStore registra `MapStoreRequestRulesView` y envuelve la configuración en un documento JSON:API. | Es una ruta distinta de la canónica `/api/v4/reqrules` sin barra, que ahora pertenece a GeoNoXT. Queda identificada para revisar junto con los demás endpoints propios del plugin; este cambio no altera el cliente ni esa URL. |
| `/client/extensions` | `ExtensionsView`; URL de `extensionsRegistry` en `client/js/utils/AppUtils.js`. | Mantener bajo el namespace del cliente. Fuera del inventario `/api/*`. |
| `/client/pluginsconfig` | `PluginsConfigView`; lo llama `client/js/api/geonode/config/index.js` al cargar la configuración de plugins. | Mantener bajo el namespace del cliente. Fuera del inventario `/api/*`. |
| Inclusión de `/api/v2/` | El AppConfig de MapStore vuelve a incluir **el router importado de `geonode.api.urls`**. | Eliminar esa inclusión redundante en el cambio de MapStore cuando sus llamadas ya no dependan de ella. Las rutas duplicadas siguen siendo de GeoNode. |

## Propiedad actual y dirección futura de `reqrules`

Las rutas ahora tienen propietarios distintos:

- `/api/v2/reqrules` la registra MapStore en `run_setup_hooks`; la vista y
  `RequestConfigurationRulesRegistry` también pertenecen a
  `geonode_mapstore_client`. El MapStore desplegado aún consume esta ruta.
- `/api/v4/reqrules` (sin barra final) usa `RequestRulesView` de
  `veogeo_geonode_api.request_rules`. La crea GeoNoXT con DRF; no importa la
  vista ni el registry de MapStore y sigue disponible si MapStore no está
  instalado. La respuesta v4 genera una regla para `/api/v4`; no devuelve la
  regla `/api/v2` que usa la vista legacy.
- `/api/v4/reqrules/` (con barra final) sigue siendo la ruta del plugin de
  MapStore. Tiene otra envoltura de respuesta y se tratará aparte, sin cambiar
  llamadas del frontend en este cambio.
- `/api/v2/oidc/config` y `/api/v4/oidc/config` usan la vista OIDC de la
  variante GeoNoXT de MapStore. Sus datos describen la configuración pública
  del cliente OIDC; no equivalen al perfil `/userinfo` ni al documento de
  descubrimiento.

No cambié las llamadas del frontend MapStore en este trabajo porque todavía
falta verificar que sus consumidores y recursos sean compatibles con v4. Por
eso `/api/v2/reqrules` y sus reglas v2 permanecen para el cliente actual. Una
SPA autónoma u otro cliente puede usar desde ahora el endpoint y las reglas
v4; la migración del frontend se decide aparte.

### Razones

- La API mantiene el contrato de configuración aunque MapStore no esté
  instalado o el frontend se despliegue por separado.
- La autenticación, el alcance al host GeoServer y la política de caché quedan
  bajo propiedad explícita de GeoNoXT.
- Otros clientes pueden leer la misma configuración sin importar código de
  Django de MapStore.
- La prueba v4 puede comprobar el contrato y sus permisos sin exigir que la
  vista MapStore sea el manejador compartido.

### Implicaciones

- Las extensiones v4 pueden añadir reglas mediante
  `GEONODE_API_V4_REQUEST_RULE_HANDLERS`, que usa clases propias de GeoNoXT.
  El registry v2 de MapStore sigue perteneciendo a la ruta legacy.
- Mantener el contrato del documento (`{"rules": [...]}`), el placeholder
  `Bearer ${securityToken}`, el host permitido y el refresco `expires`; la
  respuesta nunca debe incluir el JWT del usuario.
- Implementar con DRF y documentar en OpenAPI. `reqrules` es configuración de
  solicitudes, no una colección de recursos; no necesita filtros ni un
  envelope JSON:API salvo que se decida un contrato distinto.
- La llamada del frontend MapStore a v4 se hará después de comprobar qué
  recursos puede migrar; este cambio de servidor no modifica sus consumidores.
- Probar v4 con y sin `geonode_mapstore_client` instalado, usuario autenticado
  y anónimo, regla deshabilitada, scopes de URL, expiración/refresh y reglas de
  extensiones. Comparar el comportamiento de v2 y v4; no exigir identidad de
  clase una vez que v4 tenga implementación propia.

La implementación del servidor está en este cambio y el seguimiento del
contrato permanece en el issue #435. La revisión del resto de APIs propias de
MapStore está separada de esta implementación.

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
