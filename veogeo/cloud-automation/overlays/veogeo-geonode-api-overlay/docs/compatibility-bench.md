# Banco de compatibilidad de operaciones anteriores → API v4

La [tabla completa](compatibility-bench.csv) tiene una fila identificada por `M001`–`M306` por cada combinación de verbo y ruta anterior del [inventario de métodos](method-parity.csv). Conserva variantes, fichas de código, parámetros detectados, ordenación, autorización, destino, adaptación de llamada y respuesta, fixture mínima, aserciones y **dos resultados separados**. La tabla está pensada para que un cliente nuevo pueda implementar v4 sin depender del formato anterior y para que una futura migración pueda repetirse caso por caso.

| Cobertura | Cantidad | Evidencia actual |
| --- | ---: | --- |
| Operaciones anteriores inventariadas | 306 | Rutas resueltas con `django.urls.resolve()` en el entorno de inspección. |
| Operaciones con al menos un destino v4 | 293 | 304 pares de verbo y ruta resueltos; algunos orígenes tienen varios destinos según tipo o uso. |
| Operaciones sin destino demostrado | 12 | Marcadas `SIN DESTINO`; no cuentan como equivalentes. |
| Exclusión intencional | 1 | `PUT /o/authorize/` se conserva en el proveedor anterior y se rechaza en el alias v4. |
| Comparaciones completas de cuerpos, permisos, respuesta y efectos | 0 de 306 | No se ha ejecutado un pase exhaustivo con fixtures en la revisión desplegada. La columna `resultado_funcional_en_revision_vigente` nunca dice `PASS`. |

## Qué significa cada columna

`query_y_filtros_legacy` combina claves explícitas detectadas en el código con los filtros declarados por Tastypie. `query_y_filtros_v4` incluye las claves detectadas en las vistas v4 y sus filtros declarados. Son un **inventario de código**, no una promesa de que todas las combinaciones sean válidas. Las fichas `Lnnn` y `Nnnn` se corresponden con la [auditoría del issue #189](https://github.com/veogeo/geonoxt/issues/189). Los perfiles se extrajeron del código GeoNoXT `ad24c615f75b77da1d3a692eb133dd058d365e3b` y del overlay v4 inspeccionado; el cruce de métodos se actualizó contra `8333ed174e0f8b211a7901c2ac4a6263237da8ff` y esta rama. Las claves dinámicas y los filtros heredados de librerías necesitan prueba de solicitud real.

`adaptacion_de_llamada_y_respuesta` especifica el cambio conocido de verbo, URL, filtro, ID o envoltura. Donde dice “verificar”, la equivalencia es sólo una hipótesis. Para OAuth y otros alias del mismo handler se debe conservar el protocolo original, sin convertirlo a JSON:API. Para colecciones de datos v4 se debe usar su contrato JSON:API y validar `data`, `attributes`, `relationships`, paginación y errores según el caso. El cambio `POST /api/o/v4/tokeninfo` → `POST /api/v4/identity/token-info/` mantiene el verbo y usa el nombre de acción v4 con guiones; las rutas anteriores permanecen intactas.

`resultado_ruta_y_verbo_local=PASS` significa únicamente que Django resolvió la ruta y la vista v4 anuncia el verbo. Una sonda `OPTIONS` recorrió los 304 destinos: 220 respondieron 200 y anunciaron el verbo, 82 respondieron 401 y lo anunciaron, y los 2 casos de `/o/authorize/` redirigieron al login con 302 (su verbo se comprobó en la clase). **No prueba** serialización, autenticación, reglas de objeto, ejecución de tareas ni igualdad funcional. `resultado_funcional_en_revision_vigente=NO EJECUTADO` conserva esa distinción. El banco automático es [`tests/test_method_parity_bench.py`](../tests/test_method_parity_bench.py): impide perder una fila, un destino, un verbo o una brecha conocida. Se ejecutó con el cargador local de inspección y sus dependencias; no es la imagen Cloud Run.

## Pase funcional necesario en GCP

Para cada `Mnnn` con destino, usar el cuerpo y los parámetros específicos de la ruta indicados en el [cruce](endpoint-crosswalk.md), los [filtros v4](v4-query-mapping.md) y el contrato de su familia (`*-contracts.md`). Crear una fixture desechable con propietario/editor, usuario ajeno y, cuando proceda, usuario anónimo. Guardar las peticiones y respuestas saneadas, código HTTP, IDs y estado persistido. Ejecutar primero la llamada anterior y después la adaptación v4 sobre fixtures equivalentes; para mutaciones, usar dos objetos independientes o restaurar un snapshot entre llamadas. Comparar la **operación de negocio**: registros visibles, relaciones, archivos por SHA-256, permisos, errores, cambios en base y estados terminales de Taskferry o GeoServer. No exigir bytes JSON idénticos entre Tastypie/Dynamic REST y JSON:API.

La fila se puede marcar `PASS` sólo si la comparación funcional está documentada con revisión Cloud Run, digest de imagen, fecha, identidad de prueba y evidencia sin secretos. Marcar `FAIL` con diferencia reproducible, `BLOCKED` si falta plugin/fixture/permiso y `N/A` únicamente si se decidió excluir el comportamiento. Los casos que cambian verbo deben probar el nuevo verbo y su cuerpo, no asumir que un `OPTIONS` exitoso equivale a una operación. Para `M287` (`executionrequest/{pk}`), resolver el UUID de ejecución antes de llamar a `/api/v4/executions/{uuid}/`.

Las 12 operaciones sin destino requieren diseño o exclusión explícita antes de declarar paridad funcional: escritura en lote de `extra_metadata`, descarga `data/` para tres tipos, comandos directos de gestión y cinco `POST` de autocomplete. `PUT /o/authorize/` es una exclusión deliberada sólo en v4. Las APIs originales no deben modificarse al cerrar esas brechas.

## Ejecución del gate de contrato

Ejecutar `tests/test_method_parity_bench.py` con el entorno Django materializado del proyecto; el archivo no necesita base de datos ni hace peticiones de escritura. En esta sesión se cargó mediante el entorno aislado de inspección y pasó 5 pruebas. Este resultado valida la tabla, las rutas y la sonda `OPTIONS` del código inspeccionado. El verificador de `environment.lock.json` debe pasar antes de cualquier build o despliegue; el pase funcional se hará sobre la revisión Cloud Run vigente después de ese paso.
