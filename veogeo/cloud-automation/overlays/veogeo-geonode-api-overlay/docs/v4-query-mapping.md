# Filtros y equivalencias de API v4

En los ejemplos el prefijo es `/api/v4`. El cliente debe enviar las claves
codificadas por su biblioteca HTTP (p. ej. `filter%5Btype%5D`). Las rutas que
exponen recursos JSON:API usan `filter[campo]=valor`, `sort=campo,-campo` y,
si la colección está paginada, `page[number]` base uno y `page[size]` de 1 a
100. La página predeterminada es de 25 elementos. El OpenAPI y el esquema de
cada colección declaran qué filtros y campos de orden acepta esa ruta; una
clave no declarada no debe considerarse aplicada. Los endpoints de protocolo,
esquema y operaciones de dominio tienen parámetros propios documentados en
esas mismas referencias.

No se interpretan Tastypie `__in` / `__icontains`, Dynamic REST
`filter{campo.in}`, ni `include[]` / `exclude[]` de forma genérica.

## Ámbito de filtros por colección

Los filtros se declaran y validan en la colección que los usa. OpenAPI, el
endpoint `/{colección}/schema/` y la validación de la vista deben coincidir;
un parámetro fuera del contrato devuelve JSON:API `400` antes de consultar
datos una vez superados los controles de autenticación y autorización del
endpoint. La prueba del contrato recorre todas las colecciones registradas que
declaran filtros y compara sus nombres en OpenAPI y discovery.

| Colección | Ámbito de filtro | Ejemplos que no se aceptan |
| --- | --- | --- |
| `/users/` | Identidad, exclusiones, username, grupo y búsqueda. `resource-type` y `resource-title` acotan conteos y, con `owners-only=true`, también los usuarios que aparecen. Acepta `service`; `layer` se normaliza a `dataset`. | Filtros de relaciones espaciales, categorías o assets. |
| `/groups/` | GroupProfile: sus IDs, IDs separados de `auth.Group`, slug, título exacto, acceso entre sus opciones y categorías. `search` busca subcadenas en título o slug. | Extensión, metadata de recursos, assets o ejecuciones. |
| Catálogos (`categories`, `regions`, `keywords`, `thesaurus-keywords`, `group-categories`, `licenses` y tipos de referencia) | Campos del modelo correspondiente. `with-resources`, `resource-type` y `resource-title` sólo aparecen donde hay relaciones y conteo; esos dos últimos acotan los recursos contados, no el texto del catálogo. `service` es un tipo válido y `layer` equivale a `dataset`. | Filtros de identidad, bbox o assets que no existan en el modelo listado. Los campos bbox de `regions` describen la región y no activan una búsqueda espacial de recursos. |
| `/resources/`, `/datasets/`, `/maps/`, `/documents/`, `/geoapps/` | Comparten filtros de metadatos y extensión. `resources` admite kind (`resource-type(s)`), application type (`application-type(s)`), subtype y alternate; `datasets` admite subtype y alternate; `documents` admite subtype; `geoapps` admite application type. | Cada ruta tipada rechaza filtros que repiten el tipo fijado por su path; maps no aceptan `subtype`, documentos/GeoApps no aceptan `alternate`. |
| `/styles/` | Identidad, título, nombre y asociación a dataset visible (`layer` / `dataset`, alias del mismo ID numérico). | `bbox` y filtros de metadata que no existen en Style. |
| `/assets/` | IDs, título y `Asset.type` exacto, dentro del alcance de permisos del caller. | `bbox`, categoría o tipo polimórfico de recurso. |
| `/executions/` | ID numérico del recurso asociado y acción exacta o lista de acciones; sólo filas del solicitante. | `bbox`, estilo o categoría. |
| `/facets/` y `/facets/{name}/` | Los filtros de recursos se aplican al conjunto que consume el proveedor. En `/facets/` se requiere `include-topics=true` para aplicar filtros; el detalle siempre calcula topics sobre el conjunto filtrado. | Filtros de usuario, grupo o estilo. |
| `/harvesters/` y `/harvesting-sessions/` | Nombre y estado del harvester; las sesiones filtran por ID de harvester. Las colecciones relacionadas al harvester quedan acotadas por el ID del path. | Categorías, bbox o campos de recursos que no son parte de la cosecha. |
| `/metadata/options/{kind}/` | Búsqueda de opciones; `exclude` sólo para `resources`; `thesaurus`/`sysid` sólo para `thesaurus-keywords`. | Parámetros de cosecha, grupos o extensión espacial. |
| `/management/jobs/` | Clave de comando de una operación habilitada. | Campos de recursos, grupos o assets. |
| `/resources/{id}/linked-resources/` | Filtros de recursos sobre los recursos vinculados y `filter[direction]` para la dirección de la relación. | Filtros de identidad o de ejecuciones. |

No hay un allowlist global que se copie a todos los endpoints. Hay tres
ámbitos separados: `/resources/` y sus colecciones tipadas comparten los
filtros de `ResourceBase`; facets, favoritos y recursos vinculados reutilizan
esos filtros porque consultan recursos; y los catálogos sólo comparten
`resource-type`, `resource-title` y `with-resources` cuando tienen una
relación real con recursos y exponen conteos asociados. Los demás endpoints
declaran filtros propios de su entidad. En `/users/`, `resource-type` y
`resource-title` se limitan a los conteos de recursos y al listado de dueños
cuando se pide `owners-only`; no convierten la colección de usuarios en una
colección de recursos.

La regla de ámbito cruza dominios: `filter[status]` sólo describe harvesters;
`filter[command]` sólo identifica operaciones habilitadas; `filter[type]`
describe assets; y `filter[application-type]` sólo reduce recursos que pueden
tener ese atributo, como GeoApps. Cada colección publica sólo los filtros que
puede aplicar y rechaza los demás con `400`.

## Recursos, datasets, mapas, documentos y GeoApps

Comparten `ResourceView`. El filtro tipado de la ruta y la visibilidad
de GeoNode se aplican antes de serializar; las relaciones no amplían acceso.
Los distintos filtros se combinan con AND. Las claves repetidas no expresan
una lista; cuando se admiten varias opciones se pasan en una sola clave.

| Origen típico | v4 | Semántica en la implementación |
| --- | --- | --- |
| `id`/`pk` individuales, `id__in` en Tastypie, `filter{pk}` en v2; identificador UUID | `filter[id]`, `filter[ids]=10,20`, `filter[uuid]` | PK individual, lista de PK o UUID exacto. Detalle acepta PK o UUID. No reutilizar una sintaxis de lista sin comprobar el proveedor. |
| `title__icontains`, `filter{title.icontains}`; búsqueda libre | `filter[title]` o `filter[search]` | El primero busca una subcadena en título; el segundo une título, resumen o propósito, sin distinguir mayúsculas. El filtro `search` conserva el OR del buscador de perfiles de GeoNode; los proveedores de índice y la búsqueda avanzada legacy no se sustituyen con esto. |
| Filtros por owner, category, group | `filter[owner]`, `filter[category]`, `filter[group]` | Usuario exacto por username, categoría por identifier, GroupProfile por slug a través de la relación FK. No son números de PK. |
| Dataset/map/document/GeoApp/Service; `filter{resource_type}` / `filter{resource_type.in}` | Los filtros legacy `resource_type` pasan a `filter[application-type]` / `filter[application-types]`. Para el modelo polimórfico se usa `filter[resource-type]` / `filter[resource-types]`. | `resource-type` filtra el modelo polimórfico, normaliza subclases GeoApp al kind `geoapp` y acepta `layer` como alias de `dataset`. `application-type` filtra el campo GeoNode guardado y expuesto en `attributes.application-type` (por ejemplo `geostory`); `application-types` admite una lista separada por comas. En colecciones tipadas sólo se anuncian los filtros que pueden reducir ese conjunto: datasets admiten `subtype(s)` y `alternate(s)`, documents admiten `subtype(s)`, y GeoApps admiten `application-type(s)`. Maps no admiten filtros de tipo que su ruta ya fija. |
| `filter{subtype}` / `filter{subtype.in}` | `filter[subtype]`, `filter[subtypes]=vector,raster` | Coincidencia exacta sin distinguir mayúsculas. |
| `filter{alternate}`, `filter{alternate.in}` usados por MapStore | `filter[alternate]=ws:capa`, `filter[alternates]=ws:a,ws:b` | Comparación exacta y sensible a mayúsculas de `alternate`, con el workspace incluido. Devuelve sólo datasets visibles. Si hay varias coincidencias se devuelven en la colección. |
| `keywords`, OR / AND | `filter[keyword]`, `filter[keyword-all]=a,b` | Slug exacto o nombre exacto sin distinguir mayúsculas. `keyword-all` hace un filtro por término (AND), 1–20 términos distintos; no hay OR general por lista de keywords. |
| `tkeywords`, regiones | `filter[thesaurus-keyword]`, `filter[region]` | URI `ThesaurusKeyword.about` exacta o código de región exacto. No aplicar aquí PK de thesaurus o región. |
| `extent` | `filter[bbox]=oeste,sur,este,norte` | WGS84 en grados, `ll_bbox_polygon__intersects` (PostGIS). Oeste mayor que este cruza el antimeridiano y se consulta con dos polígonos. No admite CRS arbitrario ni el arreglo legacy de múltiples extents. |
| `metadata_only` | `filter[metadata-only]=true/false` | Elige conjuntos separados; sin filtro, la colección incluye ambos valores según los permisos de GeoNode, igual que v2. `any` pide explícitamente ambos conjuntos. El detalle admite ambos por defecto. |
| `approved`, `published`, `featured`, `advertised` | `filter[approved]`, `filter[published]`, `filter[featured]`, `filter[advertised]` | Booleanos `true/false` sobre los respectivos campos. Los tres endpoints de listado legacy se consolidan en filtros. |
| Favoritos | `filter[favorite]=true/false` en colecciones de recursos; `/favorites/` | El filtro se aplica donde la colección puede contener recursos favoritos y se combina con los demás filtros. `/favorites/` ya es la lista de favoritos, así que no acepta un filtro redundante `favorite`; requiere login. |
| `sort[]`, `order_by` | `sort=-created,title` | Lista ordenada con `-` para descendente; restringida a `created,last-updated,title,popular-count,share-count,date`. Desempata por PK. |
| `include[]`, `exclude[]`, `api_preset` | `fields[resources]=title,category,owner`, `preset=bare/basic` | Proyección de atributos y relaciones; se mantienen el ID y tipo JSON:API. No expande objetos relacionados. Un fieldset explícito tiene prioridad sobre el preset. |
| `limit/offset`, `page/page_size` | `page[number]=1&page[size]=25` | Página base uno. Recursos admiten 1–100 registros por página. Un offset que no sea múltiplo del tamaño no se traduce exactamente. |
| Sesiones: `sort[]=started` / `sort[]=-started` | `sort=started` / `sort=-started` | V4 admite los seis campos del serializador breve y listas separadas por comas; añade ID como desempate. El orden predeterminado legacy no está declarado, así que el cliente debe solicitar orden explícito al comparar páginas. |

### Consultas por listas de IDs

En la sonda anónima del 2026-12-23,
`/api/base/?id__in=65,59` devolvió dos recursos, pero
`/api/base/?filter{pk.in}=65,59` ignoró el filtro y devolvió 42. En
`/api/v2/resources/`, esa última consulta respondió 400 y `pk__in=65,59`
devolvió la página sin filtrar. `/api/v4/resources/?filter[ids]=65,59`
devolvió los dos IDs correctos. Traducir la consulta que realmente ejecuta
cada proveedor; un 200 no demuestra que haya aplicado el filtro.

`filter[ids]=10,20` funciona en recursos y sus tipos, grupos, usuarios, assets,
estilos y los catálogos de referencia de la tabla siguiente. Envía de 1 a 100
IDs numéricos positivos, separados por coma en una sola clave. Los filtros de
lista se combinan con AND con el resto de la consulta. Cada colección conserva
su visibilidad y orden habitual, y devuelve sólo las coincidencias. Usa
`page[size]=100` para recibir todas las coincidencias del lote en una página.
Con `filter[metadata-only]=any` se pueden consultar juntos IDs con y sin datos.

El Tastypie `groups/set/…` identifica filas de `auth.Group`. Traduce esos IDs
con `GET /groups/?filter[auth-group-ids]=10,20` y usa el `data[].id` devuelto
para operar en v4. Para `group_profile/set/…` y para guardar nuevas referencias
se usa el ID de `GroupProfile` directamente en `filter[ids]`.

Los filtros `alternates`, `subtypes`, `resource-types` y `application-types`
aceptan de 1 a 100 valores separados por coma y respetan el límite de longitud
del filtro. Usa `alternate` exacto para un nombre que contenga una coma literal.

### Otras colecciones y acciones

| Colección v4 | Consulta efectiva |
| --- | --- |
| `/groups/` | `filter[title]`, `filter[slug]`, `filter[access]` exactos; `filter[search]` busca subcadena en título o slug; `filter[category]=slug`, `filter[category-ids]=1,2` o `filter[category-slugs]=research,climate`. `sort=title,-created` admite campos separados por coma; por defecto ordena por `title`. No existe filtro por nombre del Django Group. GroupProfile privado sólo visible a miembro o superusuario. |
| `/users/` (profiles / owners legacy) | `filter[username]` exacto; `filter[search]` OR de subcadena en username, nombre y apellidos; `filter[group]` por slug visible; `filter[owners-only]` restringe a dueños. `filter[resource-type]` acepta `dataset/map/document/geoapp/service` (`layer` es alias de dataset) y `filter[resource-title]` limita por subcadena de título; ambos acotan conteos y, si `owners-only=true`, la lista de dueños. Los conteos por tipo incluyen `service-count` y no mezclan servicios con GeoApps. `sort=username,-date_joined` admite campos separados por coma. |
| `/categories/` | `identifier`, `is-choice` exactos; `search` sobre identifier, gn_description, description; `sort=identifier,gn_description` según campo y dirección. `resource-type/title` sólo acotan conteos y `with-resources` filtra categorías por ese conjunto visible. |
| `/regions/` | `code` y `parent` (PK) exactos, `name` subcadena, `search` sobre nombre/código; sort `name/code`. |
| `/keywords/` | `slug` exacto, `name` subcadena; `search` sobre nombre/slug; sort `path/name/slug`. La lista parte del árbol de keywords adjuntas a recursos visibles para el caller; incluye nodos anidados con tags y excluye términos de sistema sin uso visible. `resource-type` y `resource-title` acotan conteos y `with-resources` opera sobre ese conjunto acotado. |
| `/thesaurus-keywords/` | `id` PK exacta, `alt-label` subcadena, `thesaurus` identifier exacto; `search` sobre etiqueta y datos del tesauro; sort `alt_label/id`. |
| `/group-categories/` | `slug` exacto, `name` subcadena, `search` sobre slug/nombre/descripción; sort `name/slug`. `group-count` cuenta GroupProfiles visibles; `resource-counts` agrupa recursos visibles por tipo y estado, suma subtipos GeoApp en `geoapp` y expone `service` por separado. |
| `/licenses/` | `identifier` exacto, `name` subcadena, `search` sobre identifier/nombre/abreviatura/descripción; sort `name/identifier/abbreviation`. |
| `/restriction-code-types/`, `/spatial-representation-types/` | `identifier` e `is-choice` exactos; `search` sobre identifier y descripciones; sort `identifier/gn_description`. |
| Catálogos con conteo (categorías, regiones, keywords, thesaurus keywords y group-categories) | `filter[with-resources]=true/false` usa relaciones con recursos visibles. `filter[resource-type]` (`dataset/map/document/geoapp/service`, con `layer` como alias) y `filter[resource-title]` acotan esas asociaciones; no hacen búsqueda sobre el texto del catálogo. En `/keywords/`, la colección base ya usa el árbol visible de GeoNode y estos filtros delimitan las asociaciones que se cuentan. |
| `/styles/` | `id` exacto, `title/name` subcadena; `layer/dataset` son alias para filtrar por el ID numérico de un dataset asociado. Sólo estilos visibles por sus datasets. |
| `/facets/` y `/facets/{name}/` | Reusa los filtros de recursos para los conteos del proveedor. Colección: flags `include-topics/include-config/include-links`, `lang`; los filtros sólo aplican con `include-topics=true`. Detalle: `key` repetible, `topic-contains`, `lang`, `include-config`, página base uno de 25 por defecto y máximo 100. El adaptador convierte la página a un offset base cero al llamar al proveedor. |
| `/resources/{id}/linked-resources/` | `filter[direction]=outgoing/incoming` (outgoing por defecto); aplica filtros de recursos y visibilidad al conjunto relacionado y pagina con `page[number]` / `page[size]` como `/resources/`. |
| `/resources/{id}/configuration/` | Lee o actualiza el blob del subtipo con `resource-configurations`; requiere `view_resourcebase` o `change_resourcebase`. Es la ruta común para el `data` antiguo de datasets y documentos; maps/GeoApps mantienen alias tipados. |
| `/assets/` | `filter[title]` subcadena, `filter[type]` tipo exacto. Colección por dueño salvo superusuario; detalle/descarga aplican sus propios permisos de recursos. |
| `/executions/` | `filter[resource]` PK del recurso; sólo filas del solicitante. Detalle/estado incluyen excepción para superusuario. |
| `/harvesters/`, `/harvesting-sessions/` | Harvesters: `filter[name]` subcadena y `filter[status]` exacto entre `ready`, `updating-harvestable-resources`, `aborting-update-harvestable-resources`, `harvesting-resources`, `aborting-harvesting-resources` o `checking-availability`. Sesiones: `filter[harvester]` por PK. `/harvesters/{id}/harvestable-resources/` se acota por harvester del path. |
| `/metadata/options/{kind}/` | `q` o `filter[search]` buscan texto; si llegan ambos deben ser iguales. `exclude` sólo aplica a recursos; `thesaurus` (alias `sysid`) sólo aplica a keywords de tesauro. Paginación JSON:API base uno (25 por defecto, máximo 100); el total y los enlaces cubren todo el conjunto filtrado. El schema/instancia de metadatos usa `lang`. |
| `/uploads/limits/{sizes,parallelism}/` | Paginación JSON:API base uno (25 por defecto, máximo 100); orden fijo por `slug`. |
| `/management/jobs/` | `filter[command]` acepta la clave de una operación habilitada y filtra por comando, app y argumentos. Orden por fecha y PK descendentes. |
| `/identity/users/` | Adaptador GeoServer: `page` base uno, grupos de 100. `/identity/users/{identifier}/` busca username exacto y recurre a email exacto. |
| Relaciones `/groups/{id}/...`, `/users/{id}/...` | Se acotan por la entidad del path y por visibilidad; admiten `page[number]` base uno y `page[size]` de 1 a 100 (25 por defecto), sin heredar toda la lista de filtros de la colección. |

Ejemplo para un catálogo nuevo:

```sh
curl -G 'http://localhost:8000/api/v4/datasets/' \
  --data-urlencode 'filter[bbox]=-102,19,-100,20' \
  --data-urlencode 'filter[keyword-all]=catastro,urbano' \
  --data-urlencode 'sort=-last-updated' \
  --data-urlencode 'fields[resources]=title,owner,bbox,alternate' \
  --data-urlencode 'page[number]=1'
```

Los valores y nombres de campos de esta guía corresponden al código actual
del overlay. El catálogo de referencia y las opciones de metadatos tienen
formatos y reglas específicas de sus vistas, no comparten un filtro global.

## Importación remota con autenticación

`POST /uploads/upload/` acepta la envoltura registrada por GeoNode:
`authentication: {type, payload}`. Sólo se procesa cuando el handler remoto
seleccionado declara soporte; `url` debe ser HTTPS y no puede incluir usuario
ni contraseña. El payload se limita a 1024 bytes y se almacena mediante
`AuthConfig`, que cifra el contenido con la clave configurada por GeoNode.
La tarea encolada recibe el ID de AuthConfig; nunca recibe el secreto. Una
importación sin autenticación mantiene el contrato normal de URL pública.

## Schema por recurso

`GET /metadata/form-schema/?lang=es` entrega el schema global. Para construir el
formulario de un recurso existente, pide
`GET /metadata/instances/42/schema/?lang=es`. El resultado es
`application/schema+json` y añade `geonode:resource` con `id`,
`resource-type`, `metadata-only`, la URL de `instance` y `can-edit` como
indicación del permiso de escritura de metadatos. Un recurso inexistente u
oculto devuelve `404`. Los valores se leen desde la instancia indicada.

## Descubrimiento OWS

`GET /ows-endpoints/` lista WMS, WCS, WFS, catálogos CSW y el sitio.
El consumidor lee `attributes.service` (por ejemplo, `OGC:WMS`) y
`attributes.url`. Las URLs de capacidades OGC salen de la URL OWS pública
configurada en GeoNode o de `GEOSERVER_PUBLIC_LOCATION` más `/ows`. El
ajuste Django `VEOGEO_API_V4_OWS_URL` permite publicar una URL específica.
El gateway Cloud Run puede usar su raíz y el de VM puede conservar
`/geoserver/`. La API omite credenciales en las URLs y sólo conserva
parámetros de consulta OGC. El consumidor envía un Bearer válido en la
cabecera correspondiente si el servicio requiere autenticación.

## Mutaciones por lote

`PATCH` y `DELETE` se ofrecen en `/resources/bulk/`, `/groups/bulk/` y
`/assets/bulk/`. Los lotes aceptan 1 a 25 IDs canónicos en cadenas, sin
duplicados ni parámetros de consulta. Un usuario autenticado necesita el
mismo permiso por objeto que en la ruta de detalle. La API comprueba todo
el lote antes de iniciar las escrituras.

Ejemplo para `PATCH /api/v4/resources/bulk/` con
`Content-Type: application/vnd.api+json`.

```json
{
  "data": [
    {"type": "resources", "id": "42", "attributes": {"title": "Ríos"}},
    {"type": "resources", "id": "57", "attributes": {"abstract": "Inventario 2026"}}
  ]
}
```

Cada PATCH acepta los campos del detalle de su colección y devuelve las
representaciones actualizadas. En PostgreSQL las escrituras del lote
comparten una transacción. Los efectos externos de un gestor de recursos
no forman parte de esa transacción.

Para DELETE envía sólo `type` e `id` por elemento. Grupos devuelve `204`
si completa el lote. Recursos y assets devuelven `200` con
`data[].meta.status` por ID (`deleted` o `failed`). GeoServer Cloud y el
almacenamiento pueden aplicar parte de una eliminación antes de un fallo.
Conciliar los IDs marcados `failed` consultando el detalle y el servicio
externo antes de reintentar. Un lote vacío o con IDs duplicados devuelve
`400`. Si falla una autorización durante el chequeo inicial, el lote se
rechaza antes de modificar ningún objeto.

### Creación por lote

`POST /maps/bulk/`, `/geoapps/bulk/`, `/groups/bulk/` y `/users/bulk/`
reciben de 1 a 25 objetos en `data`. Cada objeto usa los mismos atributos
que el POST individual y omite `id`. Para mapas también se admite
`POST /resources/bulk/` con `resource-type=map` explícito en los atributos.
Las reglas y permisos de creación se aplican a todo el lote.

Mapas devuelven `202` y una ejecución por objeto. Los registros se crean
en una transacción y el envío ocurre tras confirmarla. El resultado en el
worker se consulta por ejecución. GeoApps, grupos y usuarios devuelven
`201` con los recursos creados en el mismo orden. La transacción cubre
las escrituras de base de datos y conserva la validación del POST individual.

### Descubrimiento y schemas de colección

`GET /api/v4/` enlaza los contratos de las colecciones registradas.
`GET /api/v4/{colección}/schema/` describe rutas y métodos habilitados,
con rutas relativas al montaje v4. Las familias que venían de Tastypie
también declaran los campos de su recurso JSON:API, filtros, orden y
paginación. El schema identifica los campos posibles y la respuesta
efectiva depende del tipo, permisos y proyección de la solicitud.
`GET /api/v4/metadata/schema/` describe la colección `metadata`. El JSON
Schema del formulario se sirve en `GET /api/v4/metadata/form-schema/`, con
`lang`; corresponde a `/api/v2/metadata/schema/`. La forma anterior
`/api/v4/schema/{colección}/` deja de estar disponible.

### Estadísticas de atributos

`GET /datasets/{id}/attributes/?include=statistics` asigna a cada campo
`attributes.statistics` con `count`, `min`, `max`, `average`, `median`,
`stddev`, `sum`, `unique-values` y `last-stats-updated`. Son valores
almacenados en GeoNode y conservan la representación original de texto
o nulo si aplica. El cálculo puede cubrir el dataset completo, por eso
sólo lo pueden pedir su dueño o un superusuario. La consulta habitual
sigue devolviendo los descriptores permitidos.
