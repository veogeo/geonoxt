# Comparación funcional de la API anterior y v4 en dev

Sondas del 2026-12-23 (aprox. 17:12–17:28 UTC) contra
`https://geonoxt-dev-geonode-346buzolaa-uc.a.run.app`. Se comparó la
operación observable con `Accept` apropiado para cada API: JSON Tastypie en
`/api/`, JSON:API en las colecciones v4 y JSON simple en los alias de MapStore.
El [resultado anónimo reproducible](public-audit-2026-12-23.json) procede de
[`integration/compare_public.py`](../integration/compare_public.py). Las
pruebas con sesión usaron dos cuentas sintéticas creadas para este pase:
propietario de la fixture y usuario sin acceso, además de solicitudes anónimas.
Se borraron ambas cuentas y sus dos GeoApps al terminar. No se guardaron
credenciales, cookies ni respuestas que contengan tokens.

## Lecturas y filtros

El índice anterior anuncia 16 familias y v4 anuncia 31 colecciones. Las 16
listas de `/api/` y sus destinos v4 respondieron 200 con una página de dos
elementos. En las cinco familias públicas con datos (`base`, `datasets`,
`documents`, `geoapps`, `maps`) coinciden los conjuntos completos de IDs. Se
compararon sus **83 pares de detalles** (42 + 32 + 3 + 4 + 2): ambos lados
respondieron 200, coincidieron `id` y 19 campos escalares mapeados donde
estaban presentes. `created`, `date` y `last_updated` tienen los mismos
instantes, pero v4 añade `Z` al valor UTC; el comparador normaliza sólo esos
tres campos. Este pase no compara todos los campos ni las relaciones.

`id__in=65,59` en `/api/base/` y `filter[ids]=65,59` en v4 devolvieron los
mismos dos IDs. `order_by=title&limit=5&offset=5` y
`sort=title&page[number]=2&page[size]=5` devolvieron los mismos cinco IDs
para `base`/`resources` y para `datasets`. El detalle inexistente `999999`
respondió 404 en ambas API; una clave de ordenación inválida respondió 400
en ambas. En cambio, `pk__in=65,59` en Tastypie devolvió los 42 recursos:
esa clave se ignora. `filter{pk.in}` se ignoró en Tastypie y dio 400 en v2;
`filter{pk}=65` sí filtró v2. El [mapeo de consultas](v4-query-mapping.md)
se corrigió para no presentar esas sintaxis como equivalentes.

Con sesión de propietario y de usuario ajeno, los totales de `base` y
`geoapps` y todos sus IDs coincidieron entre las dos API: 44/44 y 6/6 para
el propietario; 43/43 y 5/5 para el ajeno. El GeoApp privado 86 fue 200
para su propietario y 404 para el ajeno y el anónimo en los cuatro detalles
`base`, `geoapps`, `resources` y `geoapps` v4. El GeoApp público 87 fue 200
para los tres actores. Estas fixtures se eliminaron después.

| Lista con sesión | Legacy | V4 | Resultado |
| --- | ---: | ---: | --- |
| `categories` | 20 | 20 | IDs iguales. |
| `keywords` | 19 | 9 | Faltan en v4 los IDs 2, 3, 4, 10, 11, 12, 15, 16, 17 y 18. |
| `owners` (propietario) | 4 | 3 | Legacy sólo: 1001, 1019; v4 sólo: 1000. |
| `owners` (ajeno) | 4 | 2 | La visibilidad de dueños depende del actor. |
| `profiles` | 4 | 4 | IDs iguales. |
| `regions` | 259 | 259 | IDs iguales tras recorrer las tres páginas v4. |
| `thesaurus/keywords` | 10 | 10 | IDs iguales. |

La implementación v4 de `keywords` usa
`HierarchicalKeyword.resource_keywords_tree(request.user)` y sólo incluye
nodos con etiquetas de recursos visibles, como la colección v2. Tastypie
lista también diez palabras sin ese uso. La implementación v4 de
`filter[owners-only]` obtiene dueños de recursos visibles; el conjunto
Tastypie `owners` sigue otra regla. Son diferencias de contrato que requieren
decidir el comportamiento deseado antes de declarar equivalencia.

Anónimamente siguen seis diferencias de visibilidad de catálogo y usuarios
documentadas en el [índice](root-index-audit.md). La lista completa de
`styles` responde 400 en Tastypie y 200 en v4; con páginas pequeñas ambas
responden 200. `featured`, `group_profile`, `groupcategory` y `groups`
permanecieron sin datos positivos. La creación v4 de grupos exige un actor
administrador; las cuentas sintéticas normales no pueden generar esa fixture.

## Escrituras, permisos y tareas

`POST /api/v4/geoapps/` creó dos GeoApps (201). `PATCH` v4 de permisos quitó
la lectura pública del GeoApp 86 (202, ejecución terminada), lo que permitió
la matriz de acceso anterior. `PATCH /api/v4/geoapps/86/` por el propietario
modificó el título (200), y la lectura legacy vio el cambio; luego se
restauró el título. El ajeno recibió 404. `PATCH /api/geoapps/86/` devolvió
405 para ambos actores: esa ruta Tastypie anuncia sólo GET, de modo que la
edición v4 es capacidad adicional y no una equivalencia de escritura legacy.

`DELETE` v4 del GeoApp público ajeno devolvió 403 al primer usuario; el del
GeoApp privado devolvió 404 al ajeno. Cada propietario borró su GeoApp con
204. Cada cuenta borró su propio usuario con 204. Los cuatro detalles
de los objetos y cuentas eliminados devolvieron 404 al terminar.

`POST /api/v4/maps/` devolvió 202 para ambos usuarios, pero las dos
ejecuciones acabaron en `failed` con el mensaje saneado **“Could not enqueue
map creation.”** No apareció ningún mapa nuevo. La autorización de creación
se alcanzó, pero el flujo de negocio no se completó; queda bloqueada la
comparación positiva de creación de mapas y sus efectos. La causa de la
cola no se verificó.

## Alias de protocolo

`GET /api/v2/oidc/config/` y `GET /api/v4/oidc/config/` respondieron 200 con
el mismo cuerpo JSON para anónimo, propietario y ajeno. `GET /api/v2/reqrules`
y `GET /api/v4/reqrules` respondieron 200 para los tres; el cuerpo anónimo
fue idéntico. Con sesión, la forma del JSON coincidió y las únicas
diferencias entre llamadas consecutivas fueron `rules[0].expires` y
`rules[0].headers.Authorization`, valores efímeros generados por solicitud.
En el despliegue auditado el 2026-12-23, MapStore registraba v2 y el URLConf de
GeoNoXT delegaba v4 a `geonode_mapstore_client.views.RequestConfigurationView`;
la prueba de entonces comprobaba esa resolución compartida. Ese dato describe
el despliegue y no la implementación fuente actual. El cambio actual da a v4
una vista DRF propia de GeoNoXT en `/api/v4/reqrules/` con regla `/api/v4`; v2 conserva la vista y el
patrón legacy para los consumidores que aún usan esa ruta. La implementación
nueva requiere su propia validación de despliegue antes de reemplazar la
evidencia histórica. No se registraron los valores de autorización.
Los issues de sólo lectura [#367](https://github.com/veogeo/geonoxt/issues/367)
y [#371](https://github.com/veogeo/geonoxt/issues/371) se cerraron con esa
evidencia; el issue global #189 permanece abierto.

## Alcance del resultado

Las pruebas de lectura y las mutaciones anteriores prueban subconjuntos
concretos, no las 300 operaciones mapeadas en
[`compatibility-bench.csv`](compatibility-bench.csv). Faltan datos positivos
para las cuatro listas vacías, usuarios con funciones de editor, gestor y
administrador, varias operaciones v2, filtros por relación, archivos,
GeoServer, clientes MapStore y la revisión/digest de la imagen Cloud Run
observada. La ruta nueva `/api/v4/{colección}/schema/` de PR #194 aún no
estaba desplegada; esta comparación no la certifica. Ninguna fila del banco
se marca `PASS` funcional global a partir de estas muestras. Los hallazgos
de `keywords`, `owners`, estilos y creación de mapas impiden cerrar la
equivalencia general de `/api/` frente a v4.

El commit de documentación `4b1ae4bf6` pasó el gate de
[GeoNode Test Suites](https://github.com/veogeo/geonoxt/actions/runs/51394570238)
y el [workflow Cloud Run de PR](https://github.com/veogeo/geonoxt/actions/runs/51394570458).
Las suites de contenedor se omitieron y el workflow no desplegó este commit;
la evidencia funcional anterior procede de peticiones directas al servicio.
