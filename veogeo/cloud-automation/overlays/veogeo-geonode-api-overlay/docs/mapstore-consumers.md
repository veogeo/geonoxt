# MapStore: rutas propias y rutas de GeoNode que consume

Esta lista separa quién registra la ruta de quién la invoca. Cambiar el
prefijo de la API en el frontend no migra los contratos de los dos lados.

## Wheel `apiv4` más reciente (2027-01-02)

MapStore PR [#57](https://github.com/veogeo/geonoxt-mapstore-client/pull/57)
quedó integrada en `apiv4` como
`168f06b7922759fd09d9a067586e86a06328c3bf`. Actions run
[`53192155781`](https://github.com/veogeo/geonoxt-mapstore-client/actions/runs/53192155781)
pasó lint, pruebas del cliente, compilación y publicación de wheel. La release
es `mapstore-client-manual-5.1.0.dev0-168f06b79227`; SHA-256
`aa51e845864318be47f52ecae114391737784f09036f27c4546701fda9038a1f`. Incluye
reintento acotado de descubrimiento de `/api/v4/` y una vista visible para
reintentar si el arranque sigue fallando (PR #52), además de permitir el primer
toque a través de la máscara de refresco móvil sin quitar el resaltado activo
(PR #57).

GeoNoXT PR [#497](https://github.com/veogeo/geonoxt/pull/497) desplegó la wheel
anterior. La aceptación de navegador detectó el 503 sintético de arranque sin
recuperación y una máscara de carga que interceptó el primer toque. Este nuevo
pin actualiza ambos locks y el checksum de Dockerfile; la aceptación Cloud Run
debe comprobar esos dos casos después del despliegue.

## Rutas que registra MapStore

| Ruta | Registro y función | Qué llevar al trabajo de MapStore |
| --- | --- | --- |
| `GET /api/v2/reqrules` | `geonode_mapstore_client.apps.run_setup_hooks` registra `RequestConfigurationView`; usa `RequestConfigurationRulesRegistry.get_rules(request)`. | Ruta legacy de MapStore, aún registrada para consumidores externos. El cliente activo pide `/api/v4/reqrules/`. |
| `GET /api/v2/oidc/config` y `GET /api/v4/oidc/config` (barra opcional) | La **variante instalada** añade `geonode_mapstore_client.noxt.oidc.OIDCClientConfigView`. Lee `NOXT_MAPSTORE_OIDC_*` y las opciones de GeoServer Cloud. Devuelve solamente configuración pública y `Cache-Control: no-store`. El checkout auditado `b924e0b` no registra estas rutas. | El cliente activo usa la ruta v4. La ruta v2 permanece por compatibilidad. No sustituirlas por `/api/v4/userinfo/` ni por `/o/.well-known/openid-configuration/`: esos endpoints tienen otro contrato. |
| `/client/extensions` | `ExtensionsView`; URL de `extensionsRegistry` en `client/js/utils/AppUtils.js`. | Mantener bajo el namespace del cliente. Fuera del inventario `/api/*`. |
| `/client/pluginsconfig` | `PluginsConfigView`; lo llama `client/js/api/geonode/config/index.js` al cargar la configuración de plugins. | Mantener bajo el namespace del cliente. Fuera del inventario `/api/*`. |
| Inclusión de `/api/v2/` | El AppConfig de MapStore vuelve a incluir **el router importado de `geonode.api.urls`**. | Eliminar esa inclusión redundante en el cambio de MapStore cuando sus llamadas ya no dependan de ella. Las rutas duplicadas siguen siendo de GeoNode. |

## Propiedad de las rutas y migración de `reqrules`

Las rutas ahora tienen propietarios distintos:

- `/api/v2/reqrules` la registra MapStore en `run_setup_hooks`; la vista y
  `RequestConfigurationRulesRegistry` también pertenecen a
  `geonode_mapstore_client`. Se conserva como ruta de compatibilidad.
- `/api/v4/reqrules/` usa `RequestRulesView` de
  `veogeo_geonode_api.request_rules`. La crea GeoNoXT con DRF; no importa la
  vista ni el registry de MapStore y sigue disponible si MapStore no está
  instalado. La respuesta v4 genera una regla para `/api/v4`; no devuelve la
  regla `/api/v2` que usa la vista legacy.
- El plugin v4 de MapStore ya no registra un endpoint `reqrules`. Las
  peticiones a `/api/v4/reqrules` sin barra redirigen a la ruta canónica con
  barra final; ambas formas llegan al mismo contrato GeoNoXT.
- `/api/v2/oidc/config` y `/api/v4/oidc/config` usan la vista OIDC de la
  variante GeoNoXT de MapStore. El cliente activo consume v4. Sus datos
  describen la configuración pública del cliente OIDC; no equivalen al perfil
  `/userinfo` ni al documento de descubrimiento.

El frontend MapStore de `apiv4` importa el adaptador
`client/js/api/geonode/v4` en sus apps, epics, rutas y editores de recursos.
También usa v4 para `reqrules`, OIDC config, userinfo, uploads, assets,
metadata, groups, executions y recursos. La auditoría estática no encontró
importaciones activas del módulo `client/js/api/geonode/v2` fuera del propio
módulo de compatibilidad. Las fixtures de cliente verifican URLs, parámetros,
JSON:API, relaciones, configuración separada y respuestas 204. La validación
de runtime que se describe abajo corresponde al despliegue anterior; debe
repetirse con el wheel nuevo de `apiv4` después del despliegue de GeoNoXT.

En la traza de red de Chromium de ese despliegue anterior se observaron
`/api/v4/oidc/config/`, `/api/v4/`, `/api/v4/reqrules/`,
`/api/v4/documents/62/`, `/api/v4/resources/62/configuration/`,
`/api/v4/assets/37/link` y `/api/v4/resources/62/thumbnail/`; no observó
solicitudes a `/api/v2/`. El `download-url` apunta al recurso inline v4; sus
1,215 bytes coinciden con el PDF del único miembro de `/api/v4/assets/37/download`.

La migración de primera parte quedó en GeoNoXT MapStore `apiv4` con los PRs
[#46](https://github.com/veogeo/geonoxt-mapstore-client/pull/46) y
[#49](https://github.com/veogeo/geonoxt-mapstore-client/pull/49). El PR #49 se
integró como `008e04027cd9fe9404e2d9bcefb7aa6dbc03df38`. El workflow de
publicación
[`52890742505`](https://github.com/veogeo/geonoxt-mapstore-client/actions/runs/52890742505)
pasó lint, pruebas, compilación y build de wheel, y publicó
`mapstore-client-5.1.0.dev0-008e04027cd9`, SHA-256
`a3f75750b8262c24212e72e967cfaf02567816c4bd0d7c3e117215137c1b1e39`.
El adaptador normaliza atributos, IDs y relaciones JSON:API genéricamente y
mantiene allowlists por endpoint. Las rutas de recursos comparten campos solo
cuando el modelo y la proyección los soportan; categorías, keywords y regiones
exponen filtros de catálogo y conteos; usuarios y grupos, estilos, assets,
ejecuciones, facets, harvesting, jobs y metadatos conservan filtros propios.
El candidato GeoNoXT fija la wheel siguiente en ambos locks y en la validación
SHA-256 del Dockerfile. PR #470 ya se integró en `apiv4`; el cliente más nuevo,
PR #50, también se integró y su wheel pasó build y publicación. La traza del
despliegue actual todavía muestra llamadas legacy en las páginas clásicas de
perfil y grupos, así que la migración del cliente servido queda pendiente hasta
que el nuevo wheel se publique en GeoNoXT y pase la comprobación de navegador.
El PR #47 revirtió la migración funcional de cliente de `cn-vg`. El código v2
permanece para consumidores externos; la traza del cliente de primera parte no
demuestra que no existan consumidores externos.

### Seguimiento del cliente (2026-12-31)

MapStore PR #50 quedó integrado en `apiv4` como
`4d933454d3a422b18c46d48288eb37360469bf6e`. La wheel publicada por Actions run
[`53011412861`](https://github.com/veogeo/geonoxt-mapstore-client/actions/runs/53011412861)
es `mapstore-client-5.1.0.dev0-4d933454d3a4`, SHA-256
`dd62ce688e9f724a6444437e0bf8039a04abf9a11fe2a341ad8d4b3d68b2f9a2`. La suite
del cliente pasó 412/412, además de lint, compilación y wheel. La prueba
runtime de categorías v2/v4 preserva los 20 IDs e identificadores, y el
adaptador convierte el sobre JSON:API a la forma que espera MapStore.

La captura y comprobación anterior del cliente servido aún mostraban:

- `/people/profile/admin/` pide
  `/api/base/?owner__username=admin&limit=16&offset=0` (seguimiento #197).
- `/groups/` pide `/api/groupcategory/` y
  `/api/group_profile/?limit=16&offset=0`; la vista reporta `Total:` vacío y
  `page 1 of NaN` (seguimiento #221 y #223).

El runtime overlay de GeoNoXT incluye ahora el adaptador de perfil para
`/api/v4/resources/`: convierte `limit/offset`, tabs de tipo y la búsqueda OR
del perfil a filtros v4, solicita `owner,category,group` y adapta los atributos
JSON:API a los campos que pinta `_resourcebase_snippet.html`. La prueba de
navegador usa un dataset sintético cuyo término aparece sólo en `purpose`,
comprueba el filtro de propietario/tipo, las relaciones incluidas y recupera
una página fuera de rango. El legacy se considera migrado sólo después de que
Actions aplique el overlay y la comprobación del navegador pase en la revisión
Cloud Run correspondiente.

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
- La ruta v2 se conserva para clientes externos y versiones antiguas. La
  migración descrita aquí corresponde al primer cliente MapStore; no autoriza
  retirar rutas compartidas de GeoNode.
- Probar v4 con y sin `geonode_mapstore_client` instalado, usuario autenticado
  y anónimo, regla deshabilitada, scopes de URL, expiración/refresh y reglas de
  extensiones. Comparar el comportamiento de v2 y v4; no exigir identidad de
  clase una vez que v4 tenga implementación propia.

La implementación del servidor está en este cambio. Los issues #433 y #435 se
cerraron después de verificar el contrato v4 desplegado; las rutas legacy se
conservan para compatibilidad externa. La revisión del resto de APIs propias
de MapStore está separada de esta implementación.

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
| `resources`, `datasets`, `documents`, `maps`, `geoapps` | Migrado a colecciones y detalles v4. El adaptador convierte JSON:API `data[].id`, `attributes` y `relationships`; incluye relaciones de ejecución del usuario autenticado para el seguimiento de operaciones. Mapa/GeoApp carga el blob separado desde `/{id}/configuration/`. |
| `resource_types`, `favorites`, `approved`, `published`, `featured` | Migrado a `/resource-types/`, `/favorites/` y filtros explícitos de `/resources/`. La UI recibe su forma compatible desde el adaptador. |
| `users`, `owners`, `groups`, `categories`, `keywords`, `regions` | Migrado a colecciones v4; owners usa `/users/?filter[owners-only]=true`. Las relaciones de grupos conservan el ID de GroupProfile; el adaptador no envía el ID de `auth.Group`. |
| `facets` | Migrado a `/facets/` y `/facets/{name}/`; el cliente traduce filtros por recurso, flags y paginación a la gramática v4. |
| `executionrequest` y estado de importación | Migrado a `/executions/` y `/executions/{uuid}/status/`; el adaptador lee identificador y estado desde `data`. Los recursos usan `include=executions` para que Operation y ExecutionTracker reanuden procesos del usuario actual después de navegar o recargar. |
| `uploads` | `POST /uploads/upload/` y `/uploads/limits/` usan v4; las utilidades HTML del uploader siguen siendo rutas del cliente. |
| `metadata` | Migrado a schema, instances, sparse y options v4; el editor lee las opciones JSON:API y usa `fields[resources]` en los recursos. |
| `assets` | Migrado a `/assets/` y `/resources/{id}/assets/`; el cliente usa las rutas v4 de descarga y maneja el 204 de eliminación. |
| `userinfo`, `reqrules`, OIDC config | El cliente activo usa rutas v4. `userinfo` no reenvía el token de acceso; `reqrules` conserva el contrato para Bearer y OIDC config mantiene su forma pública específica. |

La revisión profunda encontró un consumidor indirecto que no aparecía en el
primer escaneo de imports: `MapStore2/web/client/api/GeoNode.js`. El servicio
de catálogo de MapStore lo usaba para buscar y resolver recursos por tipo; el
formulario de filtros lo usaba para cargar la configuración de facetas y sus
temas. Ambos flujos ahora delegan a los adaptadores de v4 del cliente mediante
`veogeo/patches/mapstore-geonode-api-v4.patch`, y la persistencia obtiene las
facetas directamente del adaptador v4. Se conserva la forma que MapStore
consume, se usa el `baseUrl` de cada servicio y se traducen su paginación por
offset y los filtros seleccionados a la gramática de v4.

Las fixtures del cliente cubren URLs y parámetros de catálogo/facetas,
paginación, JSON:API, relaciones, configuración separada y valores de faceta
seleccionados con conteo cero. El escaneo estático no encuentra solicitudes
activas a `/api/v1/` o `/api/v2/` fuera del módulo explícito de compatibilidad
v2. El flujo desplegado de primera parte se verificó en Chrome y en una traza
CDP posterior al despliegue; eso no prueba que no haya consumidores externos.
Los endpoints legacy siguen disponibles hasta revisar su uso.
