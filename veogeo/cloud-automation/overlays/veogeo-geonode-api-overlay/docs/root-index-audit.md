# Cobertura de `/api/` frente a `/api/v4/`

El [pase funcional posterior](functional-audit-2026-12-23.md) compara 83 pares
de detalle, filtros, paginación, errores, listas con dos sesiones, permisos y
escrituras sobre fixtures sintéticas. Confirma diferencias en `keywords` y
`owners` autenticados, además del fallo de la tarea de creación de mapas.
Las fixtures y cuentas se eliminaron. El resultado de abajo conserva el
alcance de la primera sonda anónima.

Sonda anónima del 2026-12-23 (16:38–16:40 UTC) contra
`https://geonoxt-dev-geonode-346buzolaa-uc.a.run.app`. Es una observación del
despliegue, no una prueba de las rutas de schema aún pendientes en [PR #194].
Las peticiones de lista usaron `GET`, `Accept: application/json` y `limit=2`
en Tastypie; en v4 usaron `Accept: application/vnd.api+json` y
`page[size]=2`. No hubo sesión. El código de respuesta fue 200 en las 16
parejas con esa página pequeña.

## Qué anuncian los índices

`GET /api/` responde 200 y anuncia 16 familias Tastypie. Cada entrada contiene
`list_endpoint` y `schema`; por ejemplo, `base` apunta a `/api/base/` y
`/api/base/schema/`. `GET /api/v4/` responde 200 y anuncia 31 colecciones de
plugins; cada entrada enlaza su contrato de colección, sin reproducir la
estructura de Tastypie. Las 16 familias tienen un destino conceptual en 13
colecciones v4 distintas. El índice `/api/v2/` anuncia otras 17 entradas
legacy: las 31 colecciones v4 también cubren funciones de v2 y plugins que
no pertenecen a `/api/`.

| Familia de `/api/` | Destino v4 | Total público legacy / v4 | Lectura de la sonda |
| --- | --- | ---: | --- |
| `base` | `resources` | 42 / 42 | Mismos 42 IDs en lista completa. |
| `categories` | `categories` | 0 / 20 | Distinta visibilidad anónima. |
| `datasets` | `datasets` | 32 / 32 | Mismos 32 IDs en lista completa. |
| `documents` | `documents` | 3 / 3 | Mismos tres IDs en lista completa. |
| `featured` | `resources?filter[featured]=true` | 0 / 0 | Sin fixture positiva para comprobar el filtro. |
| `geoapps` | `geoapps` | 4 / 4 | Mismos cuatro IDs en lista completa. |
| `group_profile` | `groups` | 0 / 0 | Sin fixture positiva; se debe comprobar el ID de GroupProfile. |
| `groupcategory` | `group-categories` | 0 / 0 | Sin fixture positiva. |
| `groups` | `groups` | 0 / 0 | Sin fixture positiva; el ID legacy es Django Group y el v4 es GroupProfile. |
| `keywords` | `keywords` | 0 / 9 | Distinta visibilidad anónima. |
| `maps` | `maps` | 2 / 2 | Mismos dos IDs en lista completa. |
| `owners` | `users?filter[owners-only]=true` | 0 / 1 | Distinta visibilidad anónima. |
| `profiles` | `users` | 0 / 1 | Distinta visibilidad anónima. |
| `regions` | `regions` | 0 / 259 | Distinta visibilidad anónima. |
| `styles` | `styles` | 24 / 24 con `limit=2` | La lista legacy completa responde 400; ver abajo. |
| `thesaurus/keywords` | `thesaurus-keywords` | 0 / 10 | Distinta visibilidad anónima. |

El código legacy ofrece una explicación de las seis diferencias de conteo:
`ApiLockdownAuthorization.read_list()` devuelve `[]` para anónimos
cuando `API_LOCKDOWN` está activo en categorías, keywords, regiones, owners y
keywords de tesauro; `GeoNodePeopleAuthorization.read_list()` hace lo mismo
en profiles. La sonda no verificó el valor desplegado de `API_LOCKDOWN`. La
API v4 anuncia sus colecciones y devuelve los catálogos o
propietarios visibles al anónimo. Esta diferencia de política impide afirmar
equivalencia estricta de las listas públicas. Hace falta decidir el contrato
de visibilidad deseado antes de cambiarlo.

La lista legacy de estilos devuelve 200 para `limit=2`, `5`, `10` y `20`, pero
`GET /api/styles/` y `?limit=24` responden 400: el objeto
`lab_cdmx_zonas_nivel` tiene `sld_url` vacío y el serializador no admite ese
valor. V4 devuelve 200 y anuncia 24 estilos. La igualdad del total en una
página pequeña no demuestra que la lista completa sea equivalente.

## Equivalencia de contrato y alcance de la evidencia

Los índices son equivalentes sólo como mecanismo de descubrimiento. El
documento legacy `/api/base/schema/` enumera campos y filtros Tastypie; el
contrato v4 de `resources` enumera rutas, métodos, filtros y la proyección
JSON:API. La forma de respuesta también cambia: `/api/base/` usa `objects` y
`meta.total_count`; `/api/v4/resources/` usa `data` y `meta.page.total`. En
el recurso público 65, `id`, `title` y `uuid` coinciden; el detalle legacy
contiene 57 campos frente a 24 atributos v4. El antiguo `resource_type=map`
se lee en v4 como `application-type=map`. El recurso dataset 59 conserva
también `id`, `title` y `uuid`, pero pasa de 72 campos legacy a 25 atributos
v4. Se requiere traducción por consumidor; no son documentos iguales.

La [matriz por método](method-parity.csv) inventaría 306 operaciones legacy
de Tastypie, v2, OAuth y otros adaptadores: 300 tienen un destino de ruta y
verbo v4, y seis son exclusiones deliberadas. El
[banco de compatibilidad](compatibility-bench.csv) registra `PASS` local de
ruta/verbo para 300, pero `NO EJECUTADO` funcional para esas mismas 300.
El desglose por prefijo de la ruta anterior es:

| Prefijo anterior | Operaciones | Ruta y verbo v4 localizados | Exclusiones |
| --- | ---: | ---: | ---: |
| `/api/` fuera de `/api/v2/` y `/api/o/` | 71 | 71 | 0 |
| `/api/v2/` | 222 | 217 | 5 |
| `/o/` | 11 | 10 | 1 |
| `/api/o/` | 1 | 1 | 0 |
| `/uploads/upload` | 1 | 1 | 0 |

Estas son combinaciones de método y ruta, no las 16 entradas del índice
Tastypie ni 300 equivalencias funcionales.

Esta primera sonda confirma un subconjunto de **lecturas anónimas**. El pase
posterior amplía roles, filtros, mutaciones y errores; los cuatro pares
vacíos todavía necesitan datos de prueba positivos.

El despliegue consultado todavía devuelve contratos de colección en
`/api/v4/schema/{colección}/` y el JSON Schema del formulario en
`/api/v4/metadata/schema/`. [PR #194] cambia el contrato a
`/api/v4/{colección}/schema/` y mueve el formulario a
`/api/v4/metadata/form-schema/`; esas rutas nuevas no se han validado en el
despliegue. La revisión y el digest del servicio no se verificaron en esta
sonda. Las observaciones se limitan a la URL y hora indicadas.

[PR #194]: https://github.com/veogeo/geonoxt/pull/194
