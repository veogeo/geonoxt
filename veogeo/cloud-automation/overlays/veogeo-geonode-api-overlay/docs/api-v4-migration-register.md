# API v4 migration register

This is the working record for replacing GeoNode's Tastypie API and the
Dynamic REST / API v2 surfaces with VeoGeo API v4. Update the register when a
contract is inspected, implemented, corrected, verified, or retired. A route
counts as migrated only when its behavior, authorization, consumer usage, and
cutover status are recorded here.

## Seguimiento vigente (2027-01-02)

MapStore PR [#57](https://github.com/veogeo/geonoxt-mapstore-client/pull/57)
quedó integrado en `apiv4` como
`168f06b7922759fd09d9a067586e86a06328c3bf`. Actions run
[`53192155781`](https://github.com/veogeo/geonoxt-mapstore-client/actions/runs/53192155781)
pasó lint, pruebas del cliente, compilación y publicación de la wheel
`mapstore-client-manual-5.1.0.dev0-168f06b79227`, SHA-256
`aa51e845864318be47f52ecae114391737784f09036f27c4546701fda9038a1f`. La
wheel añade reintento acotado al descubrir `/api/v4/`, recuperación manual
visible si el bootstrap se agota y deja pasar el primer toque a través de la
máscara de refresco móvil, conservando el resaltado activo.

GeoNoXT PR [#497](https://github.com/veogeo/geonoxt/pull/497) desplegó la wheel
anterior. La aceptación de navegador reprodujo dos fallos concretos: un 503
sintético inicial de `/api/v4/` dejaba el catálogo vacío hasta recargar, y una
máscara del grid interceptaba el primer toque en móvil. Este pin contiene las
correcciones del cliente; falta que el siguiente despliegue y la aceptación
Cloud Run demuestren la recuperación y la navegación con un solo toque.

## Latest audit and handoff

**Seguimiento posterior (2026-12-31):** MapStore PR
[#50](https://github.com/veogeo/geonoxt-mapstore-client/pull/50) se integró en
`apiv4` como `4d933454d3a422b18c46d48288eb37360469bf6e`. El run de publicación
[`53011412861`](https://github.com/veogeo/geonoxt-mapstore-client/actions/runs/53011412861)
pasó lint, 412 pruebas, compilación y build de wheel. La wheel publicada es
`mapstore-client-5.1.0.dev0-4d933454d3a4`, SHA-256
`dd62ce688e9f724a6444437e0bf8039a04abf9a11fe2a341ad8d4b3d68b2f9a2`.
GeoNoXT PR #470 se integró en `apiv4` como
`0c4673d053d89ad030f592087a37b9cdeec34803`; sus conjuntos de filtros por
colección ya están en runtime, OpenAPI y discovery. El candidato actual de
GeoNoXT fija la nueva wheel en ambos locks, el checksum del Dockerfile y el
patch mantenido. El lock y la descarga de la wheel se verificaron localmente;
queda integrar ese candidato y correr su aceptación Cloud Run/Chrome.

La traza del cliente servido todavía muestra consumidores legacy activos en
perfil (`/api/base/?owner__username=admin&limit=16&offset=0`) y grupos
(`/api/groupcategory/` y `/api/group_profile/?limit=16&offset=0`). Los issues
de esos consumidores permanecen abiertos hasta comprobar la UI con datos
sintéticos después del despliegue. El contrato común de sintaxis, orden,
paginación y errores no implica compartir filtros de dominio; las pruebas de
OpenAPI/discovery/runtime rechazan con JSON:API 400 parámetros fuera de ámbito.

**Estado actual (2026-12-30):** el destino de esta migración es `apiv4` en
GeoNoXT, MapStore y GeoServer Cloud. MapStore PR
[#46](https://github.com/veogeo/geonoxt-mapstore-client/pull/46) quedó mergeado
en `bd89437c03a782ce29e4fc8c2d6c69cb1c94ee1a`; Actions run
[`52814047575`](https://github.com/veogeo/geonoxt-mapstore-client/actions/runs/52814047575)
publicó la wheel `mapstore-client-5.1.0.dev0-bd89437c03a7`, SHA-256
`2b526b0270814819695332e94c7a0e4fe9170feae58be5a64ad3dc0c2254d725`. GeoServer
Cloud `apiv4` commit `9948204e1e3c9db1c3e12b316611e5b219b7db70` pasó el run
[`52195949483`](https://github.com/veogeo/geoserver-cloud/actions/runs/52195949483);
sus ocho imágenes de servicio están fijadas por digest en el lock.

El candidato GeoNoXT se basa en `apiv4` y fija esos dos orígenes. El PR de
GeoNoXT y la validación de Cloud Run contra ese candidato siguen pendientes;
no se afirma que el wheel nuevo ya esté desplegado. Los PRs GeoNoXT #466 y
MapStore #47 revirtieron el código funcional de la migración en `cn-vg`. La
única diferencia que queda en esa rama de GeoServer Cloud es la guarda que
deshabilita publicaciones desde `cn-vg`.

La implementación mantiene una gramática común para filtros `filter[...]`,
orden `sort`, paginación `page[number]`/`page[size]`, validación estricta y
errores. Los nombres y tipos de filtro dependen de cada recurso; las listas de
catálogo acotadas, rutas de protocolo y servicios no paginados conservan las
excepciones descritas en `api-v4-contract-conventions.md`.

### Evidencia histórica anterior al retarget

La traza CDP y la aceptación descritas a continuación corresponden a revisiones
anteriores de Cloud Run y no sustituyen la aceptación del nuevo wheel de
`apiv4`.

Verificación: API PR [#457](https://github.com/veogeo/geonoxt/pull/457),
permisos/miniaturas PR [#458](https://github.com/veogeo/geonoxt/pull/458),
preview inline PR [#459](https://github.com/veogeo/geonoxt/pull/459),
documentación de consumidores PR #460 y corrección de métodos de usuario PR
[#461](https://github.com/veogeo/geonoxt/pull/461) están fusionados. El PR
#459 ejecutó **118 pruebas** y en ese momento OpenAPI tenía **109 rutas / 177
operaciones**. El PR #461 añadió una prueba de regresión y aisló métodos de
colección/detalle de `/users/`, retirando tres verbos anunciados por error.
La suite de ese PR ejecutó **119 pruebas** y pasó los chequeos de sistema.
El despliegue y la aceptación de Cloud Run de #461 están registrados en el
run [`52780861176`](https://github.com/veogeo/geonoxt/actions/runs/52780861176).
El run #461 sí desplegó la revisión `geonoxt-dev-geonode-00181-cj5`, al 100 %
del tráfico, con imagen
`sha256:1ddd1db2631cd9ccb01c108c95e7119e431073b1b4309f808453821ee573959e`.
La sonda de contenido `wfs-transaction` falló en el primer run y dejó el
workflow en rojo antes de que se ejecutaran sus pruebas de Chrome. El run de
seguimiento #52790440152 desplegó la revisión `geonoxt-dev-geonode-00182-6xz`
con la imagen `sha256:f8c302c0e844edf827b277a2abd9e2a2ca8f58830db6ca8bf617f467707f3089`
y corrió las 11 sondas. WFS-T pasó; también pasaron `wfs-startup`, `print`,
`resource-sequence`, `webui`, `editing`, `acl-parity` y `3d-placement`. Fallaron
`geoserver-cache`, `raster` y `exports`. Chrome pasó exportaciones y catálogo;
la prueba WMS falló porque solo 14 de 16 teselas repetidas se reutilizaron en
fase 2. El resumen de ejecución no encontró trazas ni códigos de tarea; el
siguiente cambio amplía la recopilación para todas las sondas fallidas y añade
el estado de cada tesela no reutilizada.

La matriz HTTP independiente contra esa revisión recorrió **109 rutas / 174
operaciones**: cero 5xx, cero errores de transporte y ninguna mutación aceptada
con cuerpo vacío. Las respuestas 401/403 corresponden a rutas protegidas; los
404 se enviaron con IDs o slugs sintéticos inexistentes. `PATCH /users/`,
`DELETE /users/` y `POST /users/1/` devolvieron 405 JSON:API; OpenAPI anuncia
solo GET/POST para colección y GET/PATCH/DELETE para detalle.
En los **30 GET paginados**, `page[number]=1&page[size]=1` produjo 22 respuestas
200, 7 respuestas protegidas 401 y un 404 por la relación sintética inexistente.
`page[size]=0` y `page[size]=101` produjeron 22 respuestas 400, las mismas 7
respuestas 401 y ese 404; no hubo estados inesperados.

El navegador confirmó mapas, GeoStories, dashboards, catálogo, PDF visible y
la UI de exportación. Una traza de 25 rutas únicas de API registró solo
`/api/v4/` (cero `/api/v2/`). El catálogo frío y la navegación móvil también
pasaron. En el run #52790440152, el menú y contenido de exportación pasó; el
chequeo WMS registró 18/34 teselas locales en la carga fría y 14/16 en la
segunda navegación. El chequeo se ajusta para aceptar un 304 como
revalidación correcta y para reportar el motivo de cada tesela que no se
reutilice.

El despliegue anterior pasó en
[`52761346311`](https://github.com/veogeo/geonoxt/actions/runs/52761346311):
revisión `geonoxt-dev-geonode-00179-l4c`, al 100 % del tráfico, imagen
`sha256:bbf04711abf8ff6e57a4d5119777b7286891c75b6194b54aeaabb9381ae7ce77`.
Chrome verificó el canvas PDF con píxeles visibles, el diálogo y formatos de
exportación, catálogo, mapas, GeoStories y dashboards. Una traza CDP de
`/catalogue/#/document/62` registró llamadas a `/api/v4/documents/62/`,
`/api/v4/assets/37/link` y demás rutas v4 de la página, sin solicitudes
`/api/v2/`. La respuesta inline de 1,215 bytes coincide byte por byte con el
único PDF dentro del ZIP de descarga.

El OpenAPI live actual tiene **109 rutas / 174 operaciones**; 30 GET ofrecen
paginación y sus 583 declaraciones de filtros tienen tipo OpenAPI. Las reglas
comunes no fuerzan que todos los endpoints tengan los mismos filtros. Se
conservan rutas legacy para otros clientes: no se retiró ninguna y la paridad
general de las 306 operaciones legacy no está declarada ni es necesaria para
el corte del cliente MapStore de primera parte. El issue #189 sigue abierto
para auditar el uso externo y completar decisiones de retiro por endpoint.

- [Endpoint crosswalk and gaps](endpoint-crosswalk.md): legacy action to v4 destination.
- [Filter and query mapping](v4-query-mapping.md): names, values and semantics by collection.
- [MapStore ownership and consumers](mapstore-consumers.md): separate work for the client.
- [Disposable integration run](live-integration.md): real-service verifier and recorded execution limits.
- Latest local integration: GeoNoXT `0b04b8d08e88deb531d801ef7df5a9a25c43caf0`, Django 6.1.3 and DAL 5.0.0; real-service flows passed and the overlay suite passed 31/31. This verifies the documented flows only; it does not complete legacy API migration or cutover. See [run evidence and limits](live-integration.md#evidencia-de-esta-sesion).
- `GroupProfile.pk` is the canonical public group ID. Tastypie `group_profile` and Dynamic REST `/api/v2/groups/` use that identity. Tastypie `/api/groups/` uses `auth.Group.pk`; migrate it by the stored one-to-one relation and never pass it through as a GroupProfile ID.
- The additive group lifecycle overlay hardens `GroupProfile.save()` and `delete()` without renaming models or adding a table. It is applied to materialized GeoNoXT Cloud Run source and to the disposable API integration context.

## Baseline and scope

- Audited source: GeoNoXT commit `3e6ffa003a21b340809e6723754f3655d605018e`.
- API v3 is an independent official track and is outside this migration.
- GeoNode core remains unmodified. API v4 endpoint code lives in independently
  installable packages; a Cloud Run build injects its settings extension and
  root URLConf as separate files. API v4 does not patch existing settings,
  views, or URL modules. Source-pinned patches are reserved for any later
  legacy-route cutover and dependency cleanup after parity is proven.
- Current overlay implementation: plugin host, groups, people, resources,
  reference-catalog, asset, style, metadata, facets, identity, harvesting, and
  optional OIDC bearer authentication. Implemented reads cover groups, users/owners, resources,
  datasets, maps, documents, GeoApps, categories, regions, hierarchical
  keywords, thesaurus keywords, executions, upload configuration, styles, and
  metadata schema/sparse fields, harvesters and sessions. Implemented writes
  include group/user management, resource metadata and deletion, asset metadata
  and deletion, upload-limit creation, metadata manager operations, and
  harvestable-resource batch selection. Group/user read subresources and
  resource favorites/association operations are also present. Facets route
  through configured GeoNode providers using v4 resource filtering.
- Current cutover state: **no old route has been removed**. The v4 plugins are
  additive and currently include groups, users, resources, reference catalog,
  executions, upload settings, assets, styles, identity, harvesting, and
  optional OIDC.

## Migration procedure and record

Each API area follows this sequence:

1. **Inventory:** identify every URL pattern, router registration, HTTP
   method, serializer, model, custom action, query parameter, and response
   shape in the pinned source.
2. **Consumer trace:** locate frontend, MapStore, GeoServer, CLI, and external
   calls; record which calls are still active and which are compatibility-only.
3. **Contract comparison:** compare identity, fields, relationships, filters,
   ordering, pagination, errors, authentication, authorization, and side
   effects across Tastypie, Dynamic REST, and any existing DRF equivalent.
4. **Canonical decision:** select one v4 resource/action and record explicit
   old-to-new ID and parameter translations. Preserve distinct meanings;
   do not merge endpoints merely because they use the same Django model.
5. **External implementation:** add the v4 module as an installable app or
   package. Keep endpoint code and its domain policy out of GeoNode core.
6. **Correction:** reconcile differences found by contract and consumer review.
   Record the issue, correction, and affected clients in the ledger below.
7. **Verification:** verify response and error contracts, permission parity,
   model side effects, pagination/filter behavior, auth modes, and supported
   client flows. Record commands/results and source revision.
8. **Client migration:** move first-party clients to v4 and observe remaining
   old-route traffic where logging permits.
9. **Overlay cutover:** remove only the completed route registrations and
   imports from a disposable source tree. Make patch application fail on
   revision/context drift.
10. **Dependency cleanup:** remove Tastypie, Dynamic REST, settings, renderers,
    and compatibility code only after a repository-wide import and runtime
    audit shows no remaining consumer.

### Current work log

| Date | Step | Finding or change | Evidence / status |
| --- | --- | --- | --- |
| 2026-12-30 | Retarget API and client migration to `apiv4` | Moved the MapStore v4 consumers to the `apiv4` branch, pinned the resulting wheel, and retained the latest GeoServer Cloud `apiv4` images. Reverted the functional client/API migration from `cn-vg`. | MapStore PR #46 merged at `bd89437c03a782ce29e4fc8c2d6c69cb1c94ee1a`; wheel run 52814047575 passed and its SHA-256 is recorded above. GeoServer run 52195949483 passed. GeoNoXT candidate lock and Dockerfile now agree; lock verification, materialization, and 8 build-context guard tests passed. Local disposable integration preflight passed, but the full Compose run could not pull the private ACL Artifact Registry image because this runner has no Artifact Registry credentials. Cloud Run candidate tests and browser acceptance are pending. |
| 2026-12-30 | User collection/detail method isolation and live smoke | Separated GET/POST collection behavior from GET/PATCH/DELETE detail behavior so `/users/` no longer advertises or dispatches detail-only mutations, and `/users/{id}/` no longer advertises POST. OpenAPI exposes 109 routes / 174 operations. | API PR #461 merged as `031a2a0f94525d6d27c64f7142019b08c80eb51f`; run 52780194443 passed 119 tests and system checks. Deployed revision `geonoxt-dev-geonode-00181-cj5`. Live 174-operation matrix had no 5xx/transports or accepted empty mutations; all three invalid user verbs return 405. The 30 paginated GETs were checked with real collection IDs: page 1/size 1 gave 22×200, 7×401 and 1×404; size 0 and 101 gave 22×400, 7×401 and 1×404; repeated size gave 23×400 and 7×401. No unexpected outcomes occurred. The browser API trace recorded 25 unique v4 routes and zero v2 routes. |
| 2026-12-30 | Machine-readable pagination constraints | Added OpenAPI minimum, maximum and default values for shared pagination. Identity service declares its 100-row page default, 1–100 size bound, 1–1,000,000 page-number bound, and deprecated `page` alias. The public schema keeps only these safe pagination defaults while still redacting filter and schema defaults. | Live OpenAPI audit found 732 typed query parameters, including 583 typed filters (467 string, 90 boolean, 26 integer), with no duplicate query names or missing types. The earlier public schema omitted machine-readable pagination bounds/defaults. PR #463 passes the 119-test API contract suite; its deployed schema verification is pending. |
| 2026-12-30 | Continue deployed acceptance after probe failures | Keep the Cloud Run job red when any probe fails, but run every content probe and all Chrome checks so a content error cannot hide client regressions. Collect diagnostics for every failing execution and show per-tile WMS reuse state; accept HTTP 304 as successful cache revalidation. | Run #52790440152 deployed revision `geonoxt-dev-geonode-00182-6xz`. Eight of 11 Cloud Run probes passed, including WFS-T; `geoserver-cache`, `raster`, and `exports` failed, but the old summary had no Cloud Logging test lines or task exit codes. Chrome export and catalogue passed; WMS reuse failed at 14/16 repeated tiles. PR #464 passes its summary, YAML/shell, and Node checks; a combined deploy with the new diagnostics is pending. |
| 2026-12-30 | Query contract normalization and MapStore v4 migration | Centralized JSON:API pagination parsing (default 25, max 100), strict booleans, query/filter validation and OpenAPI parameter types. Applied these rules across paginated v4 collections while retaining documented protocol exceptions and endpoint-specific filter catalogues. Migrated first-party MapStore calls to a JSON:API v4 adapter, including resource, group, metadata, facet, execution, asset, upload and identity flows. Fixed facet forwarding, included-resource serializers, public thumbnail reads, execution filter/sort support, OIDC account propagation, audience permission round-trips, and nested download URL normalization. | API PR #457: overlay materialization/image build passed; run 52733514301 and GeoNode Test Suites run 52733514290 are green. Contract suite: 109 tests; public/full OpenAPI parity: 109 paths / 177 operations. Client PR #45 merged as `c1dcd1316cc17731827ff3aca2b0f64c9252039d`; Actions run 52735041143 passed lint, 408 tests, production compile, wheel build, dependency audit and catalogue-overlay checks. Wheel release and SHA are recorded in the Cloud Run lock/Dockerfile in PR #457. Cloud Run post-merge deploy and runtime probes are pending. API/client routes remain additive; no legacy route has been removed. |
| 2026-12-24 | DRF JSON response audit and OIDC discovery | The installed first-party API v4 packages already use DRF `Response`; the Cloud Run OIDC discovery adapter was the remaining first-party view using Django `JsonResponse`. It now uses `APIView`, `JSONRenderer`, and a documented OpenAPI response while preserving the standard OIDC JSON document. Its v4 route has one slash-terminated form. The discovery document is not JSON:API and has no collection filters; resource collections retain their existing JSON:API filters. | Tests cover the DRF response, OIDC fields, CORS header, OpenAPI media type, slash redirect, and the absence of `JsonResponse` in installed v4 package modules. Related tracking: #189 and discovery issue #416. |
| 2026-12-24 | Overlay-owned URL and settings composition | The Cloud Run build injects an API v4 settings extension and a project-owned URLConf. Cloud Run selects the settings extension through `DJANGO_SETTINGS_MODULE`; it imports the shared GeoNoXT settings and adds only v4 apps, DRF configuration, and the injected URLConf. The v4 host mounts ahead of existing GeoNoXT routes; NetCDF and OIDC routes also live in the injected module. API v4 no longer patches existing settings, views, or URL modules. | PR `#428` passed build and all 64 API v4 contract tests. Its post-merge Cloud Run acceptance execution `geonoxt-content-lab-n5d77` failed before the service update; the service did not receive the candidate image. |
| 2026-12-24 | Injected API v4 settings validation | Removed the remaining patch against shared GeoNoXT settings. The build and deployment workflow select the injected settings module for contract checks, candidate acceptance and the planned service update; the preflight verifies its 14 plugin AppConfig paths. API v4 wiring now consists of installable plugin packages plus injected settings and URLConf files, without patching existing settings, views, or URLs. | PR `#429` merged as `dc82a8a2552d7cb8358a76fd6c44f7ced8008e16`. Actions run `51515925821` passed image build, Django URL check, and all 64 API v4 contract tests. Post-merge candidate image `sha256:38c951ee7f99bebb7046d3f835c1f9251e455dd309a5a51df171fc3c753df8dc` failed Cloud Run acceptance in execution `geonoxt-content-lab-xr9nf` (`failedCount=1`, `NonZeroExitCode`). The workflow identity could not read Cloud Logging, so the failing test and traceback are unknown. Service update did not run; deployed route behavior and functional parity remain unverified. |
| 2026-12-24 | Public OpenAPI schema under lockdown | The global OpenAPI document is intentionally public and redacted under `API_LOCKDOWN`; access checks remain on the documented operations. Updated the dependency gate to require `/api/v4/openapi.json` to return the same public schema as `/api/v4/openapi-public.json`, instead of expecting a 403. | Actions run `51520785947` failed in `geonoxt-content-lab-qbkjh` because the old assertion at `test_dependency_contracts.py:89` expected 403 while the endpoint returned 200. This matches the documented contract and the existing `test_openapi.py` coverage. The service update did not run. PR `#431`, run `51525944839`, passed image build, Django checks and all 64 API v4 contract tests; post-merge candidate acceptance and service verification remain pending. |
| 2026-12-24 | Canonical OpenAPI link in reference pages | Swagger and ReDoc use `/api/v4/openapi.json` as their canonical schema URL; `/api/v4/openapi-public.json` remains a compatibility alias. Updated the dependency gate to check the canonical link for anonymous and signed-in documentation pages. The pre-merge image suite now runs `geonoxt.tests.test_dependency_contracts` alongside the API overlay tests. | The post-merge run `51527468956` failed in `geonoxt-content-lab-5zfxt` because `test_dependency_contracts.py:98` expected the alias in Swagger/ReDoc HTML, while the implementation correctly linked to `../openapi.json` (also covered by `tests/test_openapi.py`). The API v4 suite passed in PR #431 but this Cloud Run dependency test was only exercised post-merge. The service update did not run. This correction and its candidate verification remain pending. |
| 2026-12-22 | Unified public reference and harvesting sessions | A 69-pair anonymous GET diagnostic found v4 schema/index 403 under `API_LOCKDOWN` even when several legacy schemas were public. `ApiDiscoveryView.get()` and `_DocumentationAccessMixin.initial()` imposed documentation gates. Removed them; `/api/v4/openapi.json` and its `openapi-public.json` alias now serve the same complete, redacted schema to all, and Swagger/ReDoc use it directly. Operation permissions still apply. The same diagnostic found v2 harvesting session GET public (17 sessions) while v4 returned 401; v4 session list/detail now allow public reads with only the legacy brief fields for anonymous callers and extra operational fields for superusers. | Static GET diagnostic on revision `2eb32856`; directed tests and deployment recheck required. Legacy routes untouched. |
| 2026-12-22 | Public metadata, limits, styles and OWS | In deployed revision `be28284a`, legacy metadata for visible resource 65 returned 200 while v4 returned 404; legacy upload limits returned 3 size rows and 1 parallelism row while v4 returned empty lists; legacy OWS discovery returned 5 entries while v4 returned 403. The v4 style list was also empty because it added an `API_LOCKDOWN` empty-query filter after selecting public datasets. Removed these extra v4-only gates. Visibility still follows the resource or associated dataset; upload limit writes still require staff. Also removed the same empty group-count branch for public group categories. | Anonymous HTTP probes on the active Cloud Run revision; directed tests added. Rebuild, deployment and runtime recheck required. Legacy `/api/styles/` itself returns 400 because a style has an empty `sld_url`; do not edit the original API. |
| 2026-12-22 | Public collection runtime check | Revision `be28284a` (GeoNoXT `c9ae5cb8`) matched all returned IDs and totals for v2 versus v4 resources 42, datasets 32, maps 2, documents 3, GeoApps 4, categories 20, regions 259, keywords 9, groups 0, owners 1, assets 0. V2 `/users/` returned 401 while v4 `/users/` exposed the same public owner profile without email. | `reports/test-runs/v4-public-parity-final.csv` in deployment workspace; anonymous GET only, no functional write or authenticated proof. |
| 2026-12-22 | Public owner projection | Cloud Run returned one visible owner from `/api/v2/owners/` but an empty v4 `/users/?filter[owners-only]=true`. `UserView.get_queryset()` stopped before its existing anonymous owner scope when `API_LOCKDOWN` was true. Removed that early empty-query return; the preexisting `visible_resources()` filter still limits owners to visible resources. | Anonymous Cloud Run comparison and directed owner-scope test. V2 `/users/` still requires authentication; v4's consolidated route can show public owners, a documented contract difference. Recheck the new revision. |
| 2026-12-22 | Hierarchical keyword audience | The first public-read deployment restored the keyword collection but returned 19 rows versus 9 from v2. V2 calls `HierarchicalKeyword.resource_keywords_tree(request.user)` and retains only nodes with tags on visible resources; v4 read all keyword rows. V4 now applies that same visibility tree before filters and pagination. | Public ID/name comparison on Cloud Run and a directed nested-node test. Recheck the newly deployed revision before marking parity. |
| 2026-12-22 | Public read parity | The active Cloud Run revision returned 42 resources, 32 datasets, 2 maps, 3 documents, 4 GeoApps, 20 categories, 259 regions and 9 keywords from legacy reads, but zero from the matching v4 reads. `ResourceView.get_queryset()` and `CatalogReadView.filtered_queryset()` each appended `queryset.none()` for anonymous users whenever `API_LOCKDOWN` was true, even after the GeoNode visibility filter. Removed that extra v4 gate for these public collections. | `reports/test-runs/v4-public-parity.csv` in the deployment workspace records the pre-fix runtime probe; two directed tests check that anonymous reads retain the permission-filtered queryset. Recheck counts and object visibility on a newly deployed revision before declaring runtime parity. |
| 2026-11-30 | Multi-database initialization and live integration | The disposable bootstrap migrated only `default`, while GeoNode routes dynamic models/importer tables to `datastore`; fresh vector imports therefore failed because `dynamic_models_modelschema` was absent. Bootstrap now migrates both aliases before API/worker startup, and the verifier checks the datastore schema before exercising imports. The live run also exposed and fixed the fixture's wrong GeoServer store name and partial metadata validation against unchanged legacy fields. | Clean GeoServer Cloud + GeoNoXT Compose integration passed: document and vector imports, worker/storage round trip, PostGIS, pgconfig, WFS through gateway, Bearer/ACL grant and revoke; 31/31 overlay tests passed. Details and limits in `live-integration.md`. |
| 2026-11-27 | Baseline | Pinned the URL overlay to GeoNoXT `3e6ffa0`; added the v4 include ahead of the Tastypie catch-all. | Historical source context check passed; the direct URL patch was retired on 2026-12-24 in favor of an injected composition URLConf. |
| 2026-11-27 | Group comparison | Unified Tastypie `groups` (`auth.Group`), Tastypie `group_profile` (`GroupProfile`), and Dynamic REST `/api/v2/groups` onto one canonical `groups` resource backed by `GroupProfile`. | `groups-contract.md`; list/detail and read-only members/managers/resources subresources implemented. |
| 2026-11-28 | Group CRUD | Added staff create/delete and manager PATCH/staff PUT for canonical GroupProfile resources; create joins the caller as manager, validates relations, and keeps slug immutable. | `groups-contract.md`; full permission/permission-cache integration verification pending. |
| 2026-11-28 | User account CRUD and actions | Added staff account creation, owner/admin profile changes and permitted self-deletion, password validation, GeoNode deletion rules, group-manager demotion, and resource ownership transfer through the resource manager. Only superusers can grant staff/superuser flags. | `people-contracts.md`; JSON:API IDs are canonical; ORM/storage/signal integration verification pending. |
| 2026-11-28 | Userinfo security correction | Added authenticated `/api/v4/userinfo/` identity claims with canonical GroupProfile slugs, GeoNode permission claims, and no-store headers; removed the old response's access-token disclosure from the v4 contract. | `veogeo-geonode-api-identity`; legacy route remains until GeoServer/MapStore callers migrate. |
| 2026-11-28 | Map/resource association reads | Added dataset maps/maplayers and map datasets/maplayers routes, filtering nested resources through GeoNode publication, moderation, and private-group visibility policy. | `resource-contracts.md`; MapLayer response-shape changes are documented; verify ORM visibility under full GeoNode runtime. |
| 2026-11-28 | Harvesting API | Added superuser-only v4 harvester CRUD, worker-configuration validation, explicit status-triggered workflows, stable-ID batch selection updates, and read-only harvesting sessions. Async tasks are scheduled after DB commit. | `harvesting-contracts.md`; validate worker/task behavior and cascade side effects in a full GeoNode deployment. |
| 2026-11-28 | Asset metadata and deletion | Added permission-checked asset PUT/PATCH and handler-signal-backed DELETE with protected-asset conflict behavior. | `asset-contracts.md`; storage deletion must be exercised against configured handlers before cutover. |
| 2026-11-28 | Resource-scoped assets | Added permission-checked GET/multipart POST at `/resources/{id}/assets/` and DELETE at `/resources/{id}/assets/{asset-id}/`; preserves extension/XML safety checks, reserved titles, configured byte limits, shared-asset unlink behavior, and handler cleanup. | `resource-contracts.md`; execute the pinned GeoNode asset upload and deletion flows against the full runtime before cutover. |
| 2026-11-28 | Map-layer mutations | Added atomic `PATCH`/`PUT /maps/{id}/maplayers/` to create/update layer entries, optionally replace the map's full layer list, validate visible dataset relationships, and preserve visibility-filtered responses. | `resource-contracts.md`; map creation/data updates and dataset relationship mutations remain separate; exercise manager/database behavior in the deployment runtime. |
| 2026-11-28 | Resource thumbnails | Added permission-checked `PUT` and storage-aware `DELETE /resources/{id}/thumbnail/`, PNG/JPEG upload and data URI validation, a 1 MB bound, and URL thumbnail support; responses use the canonical resource representation. | `resource-contracts.md`; validate thumbnail manager storage and URL display against a full GeoNode deployment. |
| 2026-11-28 | Linked resources | Added visible-target `GET`, atomic idempotent `POST` and `DELETE` at `/resources/{id}/linked-resources/`, using canonical resource IDs and `change_resourcebase` for mutation. | `resource-contracts.md`; verify behavior against linked-resource hooks and first-party client expectations. |
| 2026-11-28 | Dataset bbox recalculation | Added `PUT /datasets/{id}/recalc-bbox/` with edit permission checks, finite positive-area override validation, and delegation to GeoNode's dataset/GeoServer recalculation method. | `resource-contracts.md`; exercise GeoServer failures, CRS handling, and persisted extent updates in a deployed environment. |
| 2026-11-28 | Resource permission management | Canonical GroupProfile IDs, explicit audience keys, visibility-scoped grants, row locking and after-commit dispatch. Preserve unchanged raw grants, including grants on hidden groups. | `resource-contracts.md`; request-level mapping checks pass; verify guardian writes, worker results and cache invalidation live. |
| 2026-11-28 | Map creation | Added async `POST /maps/` and generic `/resources/` map creation using the registered map manager, caller ownership, narrow JSON:API attributes, and after-commit task dispatch. Dataset/document creation stays tied to import/upload workflows. | `resource-contracts.md`; verify manager thumbnail setup, map layer defaults, and task lifecycle with GeoServer and the deployment database. |
| 2026-11-28 | Import and copy | Connected v4 to handler discovery, streaming validation, staging, execution records and after-commit dispatch for documents and datasets; copy selects either the stored importer handler or resource manager. | `resource-contracts.md`; request-level document import with stubbed storage/queue passes. |
| 2026-11-28 | Subtype operations | Implemented GeoApp creation, map and GeoApp configuration, dataset time series, ISO XML, resource-type counts and thumbnail generation from extent. Added subtype fields, fieldsets and geospatial filters. | `resource-contracts.md`; compare client use and verify GIS side effects live. |
| 2026-11-28 | HTTP contract repair | Resource writes referenced the wrong Configuration module. The inherited GeoNode error handler also raised on simple field errors; v4 now owns validation responses and preserves auth challenges through a shared host mixin. | Request checks for bad input, JSON:API body parsing and XML output. |
| 2026-11-28 | Operations and identity | Optional jobs plugin with server-defined commands; service routes for GeoServer roles and local OAuth token inspection. | `operations-contract.md` and `identity-service-contract.md`; validate worker and GeoServer service clients live. |
| 2026-11-28 | Resource metadata writes and deletion | Added a narrow JSON:API metadata update contract with field permission checks, metadata tracking, registered resource-manager updates, and manager-backed resource deletion. | `resource-contracts.md`; verify concrete managers, GeoServer hooks, and metadata history in the full runtime. |
| 2026-11-27 | Group authorization correction | Private-group reads are visible to members and superusers; staff status alone is not enough in the audited Tastypie authorization class. | Compared `GroupProfileAuthorization` with the v4 queryset. |
| 2026-11-27 | Group query correction | Use the prefetched category and keyword relations when serializing list results to avoid per-group relation queries. | Updated the v4 representation to consume the page queryset's prefetch cache. |
| 2026-11-27 | Authentication | Added optional signed OIDC JWT validation and explicit issuer/subject-to-user links; retained GeoNode OAuth bearer fallback. | `veogeo-geonode-api-oidc`; syntax checked, not integration-tested. |
| 2026-11-27 | Catalog implementation | Added read-only JSON:API collections/detail for categories, regions, hierarchical keywords, and thesaurus keywords; used permission-filtered resource counts and documented the old/new field mappings. | `veogeo-geonode-api-catalog`; `catalog-contracts.md`; syntax checked, no request-level integration tests yet. |
| 2026-11-27 | People implementation | Added a read-only canonical `users` list/detail covering visible profiles and resource owners; field privacy, owner scopes, and count mappings are recorded. | `veogeo-geonode-api-users`; `people-contracts.md`; no old route removed. |
| 2026-11-28 | Resource contract and initial implementation | Added a common permission-filtered read API for polymorphic resources and explicit dataset/map/document/GeoApp collection paths; documented field, filter, and legacy action gaps. | `veogeo-geonode-api-resources`; `resource-contracts.md`; AST parse and pinned routing patch check passed; Django integration runtime unavailable. |
| 2026-11-29 | Group categories and resource blobs | Added visibility-aware group/resource counts and exact category filters; added generic permission-checked resource configuration reads/writes for dataset/document blobs through their resource managers. | Catalog and resource configuration routes; verify aggregate queries and manager side effects with the isolated stack. |
| 2026-11-29 | Protected remote import credentials | Accepts only registered remote-handler auth envelopes over HTTPS, bounds payload size, persists credentials through GeoNode's encrypted AuthConfig inside the execution transaction, and keeps secrets out of queued task payloads and exception logs. | Import route and remote handler integration; validate Basic Auth against a protected test source in the isolated stack. |
| 2026-11-28 | Reference catalog expansion | Added group-category, license, restriction-code, and spatial-representation read collections with shared filtering, ordering, pagination, and JSON:API errors. | Catalog plugin URLs and views; MapStore autocomplete migration is recorded in the 2026-12-30 entry; database-backed count parity remains pending. |
| 2026-11-27 | Group, user, and favorite actions | Added group member/manager/resource reads; user resource/group reads; favorites collection and idempotent add/remove; corrected resource group filtering and JSON:API group/relationship IDs. | `groups-contract.md`, `people-contracts.md`, `resource-contracts.md`; AST parse and pinned routing patch check passed; integration runtime unavailable. |
| 2026-11-27 | Execution and upload-configuration reads | Added owner-scoped execution list/detail/status/delete and public upload size/parallelism reads. | `execution-contracts.md`, upload-settings package; full stack not installed in the venv. |
| 2026-11-28 | Upload-limit creation | Ported the effective upstream POST-create operations for size and parallelism limits, restricted to staff/superusers, with field validation and duplicate conflict handling. | `upload-settings-contracts.md`; model/storage side effects and permissions require full GeoNode integration verification. |
| 2026-11-27 | Asset reads and delivery | Added permission-checked asset list/detail plus handler-backed download and inline-link responses. | `veogeo-geonode-api-assets`, `asset-contracts.md`; CRUD and storage integration tests remain pending. |
| 2026-11-28 | Style metadata reads | Added the old `/api/styles/` projection under `/api/v4/styles/`, preserving detail-only SLD bodies, explicit dataset filters, and permission inheritance from visible datasets. | `veogeo-geonode-api-styles`, `styles-contract.md`; full-stack permission and GeoServer integration tests pending. |
| 2026-11-28 | Metadata schema and sparse values | Added schema discovery, permission-filtered instance reads, full/partial manager-backed updates with CSW refresh, and bounded sparse metadata get/upsert/delete operations. | `veogeo-geonode-api-metadata`, `metadata-contracts.md`; full handler side effects need full-stack integration verification. |
| 2026-11-28 | Metadata autocomplete consolidation | Added one JSON:API option collection for users, resources, regions, hierarchical keywords, groups, categories, licenses, and localized thesaurus keywords; retained visibility and canonical GroupProfile IDs. | `metadata-contracts.md`; the MapStore adapter now reads `data[].id` / `attributes.label`; full GeoNode request/permission integration remains to verify. |
| 2026-11-28 | Facets adapter | Added list/detail routes for configured GeoNode facet providers, using canonical v4 resource filters and a JSON:API envelope without invoking the old Dynamic REST viewset. | `veogeo-geonode-api-facets`, `facets-contract.md`; configured provider and full-stack permission parity verification pending. |
| 2026-11-28 | Local verification environment | Created `.venv-api-v4-py312` with Python 3.12.15; installed GeoNode's 92 non-native requirements, the 14 v4 packages editable, GeoNode editable, psycopg2 2.9.13 (compiled against the existing libpq), PDOK validator, uWSGI 2.0.30, and Ruff. Reused QGIS's bundled GDAL 3.13.3/GEOS for local Django initialization. With a temporary v4 URLConf that preserves upstream routes and adds the overlay include, Django 5.2.19 system checks reported no issues (7 silenced); all 12 URL plugins loaded and route-collision validation passed. Ruff, Python compilation, and the additive routing-patch applicability check pass. | The only remaining declared dependency mismatch is GeoNode/PDOK's pinned GDAL distribution (GeoNode requires 3.12.2); local URL checks used QGIS's GDAL 3.13.3. This does not validate PostGIS, GeoServer, Celery execution, storage I/O, or request-level permissions. |
| 2026-11-29 | Correct-version v4 verification and integration harness | Added an isolated Python 3.12.15 runtime with Django 6.1.3, DAL 5.0.0, and Taskferry-Celery 0.2.0. Enabled `django.contrib.postgres` in the integration settings. Updated the disposable build context to retain the production Cloud Tasks requirements while supplying a separate Celery profile for the local worker stack. | All 30 API v4 route/contract tests pass under Django 6.1.3/DAL 5.0.0; system checks pass with 7 upstream silenced checks. Compose preflight passes against GeoNoXT `c7cde4d21f84ab4b5bb9761d2d127d5942424fb3`. Real PostGIS, GeoServer Cloud, worker, storage, import, publication, and ACL integration remain unverified because the sandbox denies Docker socket access. |
| 2026-12-30 | Synthetic integration startup correction | The post-merge disposable stack exposed a duplicate `django.contrib.postgres` app: GeoNode base settings already register it, and the integration settings added it a second time. Removed the redundant entry so Django can initialize. | Run `52860489863` failed before API assertions or deployment; its `init` traceback identified `Application labels aren't unique, duplicates: postgres`. Re-run the disposable integration after merging this correction. |

## Old-to-new route map

The target paths below are canonical v4 destinations. “Initial read-only
replacement” means a first v4 implementation exists; old routes remain
available and that status does not claim full behavioral parity.

### Tastypie (`Api(api_name="api")`, mounted at `/api/`)

These resources inherit GET-only behavior in the audited snapshot unless noted
otherwise. The old `resource_name` paths are listed as clients address them.

| Old path | Old resource / model | Canonical v4 destination | v4 status / contract note |
| --- | --- | --- | --- |
| `/api/groups/` | `GroupResource`, Django `auth.Group` plus `group_profile` relation | `/api/v4/groups/` | **Partial projection, canonical identity implemented.** V4 exposes GroupProfile PKs; `filter[auth-group-ids]={id}` resolves a legacy ID through the stored relation. The category-detail UI moves through the Cloud Run client overlay. Legacy `resource_counts` is not exposed by this group resource. Never pass a Django Group ID as the v4 resource ID. |
| `/api/group_profile/` | `GroupProfileResource` | `/api/v4/groups/` | **Partial projection.** GroupProfile PK remains canonical; `filter[category]={slug}` and `filter[category-ids]=1,2` are implemented. Field parity and database-backed counts remain to verify in the disposable stack. The group listing page uses this endpoint through the Cloud Run client overlay; group details tolerate a missing default-logo static asset. |
| `/api/groupcategory/` | `GroupCategoryResource` | `/api/v4/group-categories/` | Read collection/detail and visibility-aware group/resource counts implemented. V4 reports `group-count` (visible GroupProfile rows) and per-type `resource-counts`, rolling GeoApp subtypes into `geoapp` and keeping services under `service`; Cloud Run group-category UI uses a JSON:API adapter that fetches every page for its filter sidebar. |
| `/api/owners/` | `OwnersResource`, privacy-limited user projection | `/api/v4/users/?filter[owners-only]=true` | Initial read-only mapping implemented. Old path still active; verify clients and URL-prefix handling before cutover. |
| `/api/profiles/` | `ProfileResource`, `Profile` / user profile | `/api/v4/users/` | Initial read-only mapping implemented. Anonymous behavior and email privacy intentionally follow the documented unified v4 policy. |
| `/api/regions/` | `RegionResource` | `/api/v4/regions/` | Initial read-only replacement implemented. Type/title filters constrain visible-resource counts. |
| `/api/styles/` | `StyleResource` (GeoServer-backed when enabled) | `/api/v4/styles/` | Read-only list/detail implemented; detail-only SLD body, visible-dataset authorization, and dataset filters documented in `styles-contract.md`; permission parity still needs full-stack tests. |
| `/api/keywords/` | `TagResource`, hierarchical keywords | `/api/v4/keywords/` | Initial read-only replacement implemented. Distinct from thesaurus keywords; v4 defaults to full vocabulary and supports `filter[with-resources]=true`. |
| `/api/thesaurus/keywords/` | `ThesaurusKeywordResource` | `/api/v4/thesaurus-keywords/` | Initial read-only replacement implemented. Preserves active-language label, thesaurus identifiers, and visible-resource counts. |
| `/api/categories/` | `TopicCategoryResource` | `/api/v4/categories/` | Initial read-only replacement implemented. Preserves identifier and permission-filtered resource counts. |
| `/api/base/` | `ResourceBaseResource`, polymorphic resources | `/api/v4/resources/` | Resource projection and query mapping implemented. The GeoNode profile consumer is being migrated in the Cloud Run runtime overlay to owner-filtered JSON:API, including owner/category/group relations, legacy card fields, type filters, OR search and pagination; keep the legacy route published until browser acceptance passes. |
| `/api/featured/` | Featured `ResourceBase` projection | `/api/v4/resources/?filter[featured]=true` | Filter implemented; compare response wrapper and pagination before marking complete. |
| `/api/datasets/` | `LayerResource` / Dataset projection | `/api/v4/datasets/` | Initial read projection implemented; compare v2 dataset fields and mutation/import workflows. |
| `/api/maps/` | `MapResource` | `/api/v4/maps/` | Initial read projection implemented; compare v2 map fields and map-layer actions. |
| `/api/geoapps/` | `GeoAppResource` | `/api/v4/geoapps/` | Initial read projection implemented; dynamic subtype contract pending. |
| `/api/documents/` | `DocumentResource` | `/api/v4/documents/` | Initial read projection implemented; compare v2 documents and linked-resource behavior. |

### API v2: Dynamic REST and other DRF routes

The shared `DynamicRouter` collects Dynamic REST registrations as domain URL
modules are imported. The project mounts its final router at `/api/v2/` after
those imports. API v2 also includes separate DRF routers and APIViews, listed
below; they are not all Dynamic REST endpoints.

| Old path / resource | Important behavior to compare | Canonical v4 destination | Status |
| --- | --- | --- | --- |
| `/api/v2/groups/` (`GroupViewSet`) | CRUD permissions; `members`, `managers`, `resources` detail actions | `/api/v4/groups/` plus `/{id}/members`, `/{id}/managers`, `/{id}/resources` subresources | Group CRUD implemented with canonical GroupProfile IDs; read actions retain membership gating and visibility filtering; explicit membership mutations do not exist on the old API. |
| `/api/v2/resources/` (`ResourceBaseViewSet`) | Polymorphic search, presets, favorites, resource types, permissions, metadata, assets, linked resources, resource-service create/update/delete/copy | `/api/v4/resources/` plus explicit subresources/actions | Read slice, favorites, association reads/writes, metadata PUT/PATCH slice, manager-backed DELETE/copy, resource-scoped assets, thumbnails, linked resources, permission management, and map skeleton creation implemented. Subtype/import and XML routes are mapped in resource-contracts.md. Named visual fieldsets are available; remaining metadata fields and advanced filters still need review. |
| `/api/v2/datasets/` | Dataset CRUD/partial update, metadata, maps/maplayers, timeseries, bbox recalculation | `/api/v4/datasets/` | Reads, maps/maplayers associations, time series, and bbox recalculation implemented. Create/replace/upsert use the v4 import endpoint. Generic metadata writes have a narrower field set. |
| `/api/v2/maps/` | Map CRUD, maplayers, datasets | `/api/v4/maps/` | Read/create, configuration changes, and atomic map-layer list patch/replacement implemented. Layers are the writable path for dataset associations. |
| `/api/v2/documents/` | Document CRUD and linked resources | `/api/v4/documents/` | Upload and replace reuse the v4 import endpoint; generic metadata writes and outgoing/incoming links available. |
| `/api/v2/geoapps/` | GeoApp CRUD | `/api/v4/geoapps/` | Read/create, generic metadata writes and configuration updates implemented for configured GeoApp types. |
| `/api/v2/users/` (`UserViewSet`) | User CRUD plus resources, groups, remove-from-manager, resource transfer | `/api/v4/users/` with separately authorized actions | Account create/patch/delete and resources/groups subresources implemented; manager demotion and ownership transfer are named POST actions. Full-stack side-effect parity and consumer migration remain pending. |
| `/api/v2/owners/` | Lightweight owner collection from base router | `/api/v4/users/?filter[owners-only]=true` | Initial read-only mapping implemented; old route still active and field privacy intentionally tightened. |
| `/api/v2/categories/` | Topic category list/detail | `/api/v4/categories/` | Initial read replacement; old count/with-resources semantics recorded in `catalog-contracts.md`. |
| `/api/v2/keywords/` | Hierarchical keyword list/detail and href behavior | `/api/v4/keywords/` | Initial read replacement; v4 exposes tree path/depth and explicit with-resources filter. |
| `/api/v2/tkeywords/` | Thesaurus keyword list/detail | `/api/v4/thesaurus-keywords/` | Initial read replacement; old serializer differences are recorded in `catalog-contracts.md`. |
| `/api/v2/regions/` | Region list/detail | `/api/v4/regions/` | Initial read replacement; response and consumer parity remain to verify. |
| `/api/v2/executionrequest/` | List/retrieve/delete execution requests | `/api/v4/executions/` | Initial list/detail/delete implementation; owner scope, response fields, and pagination need runtime parity verification. |
| `/api/v2/harvesters/` | Harvester operations | `/api/v4/harvesters/` | CRUD implemented in the harvesting plugin; preserve worker validation and async transitions; integration verification pending. |
| `/api/v2/harvesters/{id}/harvestable-resources/` | Nested harvester resources | `/api/v4/harvesters/{id}/harvestable-resources/` | List and atomic batch selection updates implemented using stable remote identifiers. |
| `/api/v2/harvesting-sessions/` | Asynchronous session reads | `/api/v4/harvesting-sessions/` | Read-only list/detail implemented; anonymous callers receive the legacy brief fields, superusers receive additional operational fields. |
| `/api/v2/metadata/` | Metadata ViewSet and schema/sparse-field actions | `/api/v4/metadata/` | Schema, permission-checked instance read, full/partial manager-backed update, and sparse get/upsert/delete implemented; full-stack handler/CSW side-effect verification pending. |
| `/api/v2/metadata/autocomplete/thesaurus/{id}/keywords` | Localized thesaurus keyword autocomplete | `/api/v4/metadata/options/thesaurus-keywords/?thesaurus={id}` | Implemented; stable `about` URI IDs and common JSON:API option envelope; client shape update required. |
| `/api/v2/metadata/autocomplete/users` | Visible-user autocomplete | `/api/v4/metadata/options/users/` | Implemented with existing `get_available_users` scope and minimal labels; client shape update required. |
| `/api/v2/metadata/autocomplete/resources` | Visible linked-resource autocomplete and exclusion parameter | `/api/v4/metadata/options/resources/` | Implemented with GeoNode visibility, type label, and `exclude`; client shape update required. |
| `/api/v2/metadata/autocomplete/regions` | Region autocomplete | `/api/v4/metadata/options/regions/` | Implemented; client shape update required. |
| `/api/v2/metadata/autocomplete/hkeywords` | Hierarchical keyword autocomplete | `/api/v4/metadata/options/keywords/` | Implemented; new contract returns stable IDs plus labels; client shape update required. |
| `/api/v2/metadata/autocomplete/groups` | Group autocomplete | `/api/v4/metadata/options/groups/` | Implemented using canonical `GroupProfile` IDs and private-group visibility; client shape update required. |
| `/api/v2/metadata/autocomplete/categories` | Topic category autocomplete | `/api/v4/metadata/options/categories/` | Implemented; category identifier remains the option ID; client shape update required. |
| `/api/v2/metadata/autocomplete/licenses` | License autocomplete | `/api/v4/metadata/options/licenses/` | Implemented; client shape update required. |
| `/api/v2/assets/` | Asset CRUD, download and link actions | `/api/v4/assets/` | Read, download/link, metadata PUT/PATCH, and handler-signal-backed DELETE implemented; storage lifecycle verification remains pending. Resource-scoped upload and unlink actions are under `/api/v4/resources/{id}/assets/`. |
| `/api/v2/upload-size-limits/` | Upload configuration; effective upstream methods GET/POST | `/api/v4/uploads/limits/sizes/` | Collection/detail reads and staff/superuser create implemented; update/delete intentionally absent because the pinned viewset does not enable those methods. |
| `/api/v2/upload-parallelism-limits/` | Upload concurrency configuration; effective upstream methods GET/POST | `/api/v4/uploads/limits/parallelism/` | Collection/detail reads and staff/superuser create implemented; update/delete intentionally absent because the pinned viewset does not enable those methods. |

### Other routes that must be retired or explicitly retained

| Old path | Current surface | Target decision | Status |
| --- | --- | --- | --- |
| `/api/v2/userinfo/` | DRF `UserInfoView`, returns identity, groups, access token, and permissions | `/api/v4/userinfo/` | Implemented as authenticated claims with no-store caching and without bearer-token echo; client migration and permission-claim parity remain. |
| `/api/v2/facets/` and facet detail | DRF facet views, configured `FACET_PROVIDERS`, cross-facet filters, topic pagination | `/api/v4/facets/` and `/api/v4/facets/{name}/` | Provider adapter and topic pagination are implemented; MapStore now sends v4 `filter[field]`, one-based `page[number]`, and hyphenated flags. Full provider parity remains pending. |
| `/api/v2/resource-service/execution-status/{id}` | Resource service status view | `/api/v4/executions/{id}/status/` | Implemented owner/superuser-scoped alias; verify exact old response shape and status codes. |
| `/uploads/upload` | Registered importer handles upload, replacement, attachments and remote resources | `POST /api/v4/uploads/upload/` | Implemented for configured handlers; verified request dispatch with stubs. Protected remote credentials and live worker verification remain. |
| `/api/v2/resources/{id}/copy` | Separate PUT importer route | `POST /api/v4/resources/{id}/copy/` | Implemented for both importer and resource managers; workers need live verification. |
| `/api/v2/management/commands/` and `.../jobs/` | Command discovery, job creation, start/stop/status | `/api/v4/management/commands/` and `/jobs/` | Optional superuser plugin; server-defined commands only. See operations-contract.md. |
| `/api/v2/api-auth/` | DRF browsable-auth login | Session login through GeoNode's account routes | Retained protocol entry point for the legacy browsable API; v4 accepts existing session authentication. |
| `/api/roles`, `/api/adminRole`, `/api/users[/<identifier>]` | Custom GeoServer/authorization compatibility views | Service adapters under `/api/v4/identity/` | Implemented with GeoServer role shapes and restricted access. See identity-service-contract.md. |
| `/api/o/v4/tokeninfo` | Custom OAuth token inspection; optional introspection-key gate | `POST /api/v4/identity/token-info/` | Restricted adapter for local OAuth tokens; issuer validation for external OIDC. Client wiring remains. |
| `/o/` OAuth2/OIDC provider endpoints | OAuth toolkit protocol endpoints, not Tastypie/Dynamic REST | Preserve and manage as the identity-provider protocol surface; do not remove as API cleanup | Retained by design unless the IdP architecture changes. |

## Contract decisions and corrections to carry forward

1. **Groups are one resource.** `GroupProfile` is the public entity;
   `auth.Group` is the internal one-to-one authorization backing record.
   Never equate their IDs, names, or slugs. The v4 public `id` is the
   `GroupProfile` primary key.
2. **Group visibility follows the audited code.** Anonymous users can see
   non-private groups unless API lockdown is enabled. Private groups are
   visible to members and superusers; staff status alone does not grant access
   in the current `GroupProfileAuthorization` implementation.
3. **The group v4 endpoint has explicit relational filters.** It exposes
   `filter[category]=slug` and bounded `filter[category-ids]=1,2` after the
   visibility boundary. Member/resource count logic is implemented for group
   categories; consumer and aggregate-query parity still needs runtime proof.
4. **OIDC is authentication, not authorization.** The optional plugin verifies
   configured JWT issuers and maps `(iss, sub)` explicitly to a local user;
   GeoNode permissions remain authoritative. Existing Basic, session, and
   GeoNode OAuth bearer authenticators stay configured alongside it.
5. **Tastypie, Dynamic REST, and DRF v2 are separate surfaces.** Removing the
   Tastypie include does not remove the shared DynamicRouter; removing Dynamic
   REST does not migrate the other v2 DRF views. Cutover patches must account
   for each independently.
6. **Catalog comparison detail** for the four implemented reference resources
   is in `catalog-contracts.md`; implementation there is read-only and does not
   imply the matching old routes are safe to remove.
7. **People routes are not interchangeable.** Profiles, Tastypie owners,
   Dynamic REST owners, and Dynamic REST users have different scopes and
   privacy. V4 consolidates their reads and implements account and named
   management actions; `perms`, userinfo, and legacy consumer parity remain.

## Per-endpoint comparison card

Copy this card into the work log for each resource before marking it complete:

```text
Area and source revision:
Old URLs and methods:
Old serializer / fields / relationships:
Old query syntax, sorting, pagination, errors:
Old authentication and authorization, including object filtering:
Old writes, side effects, signals, transactions:
Consumers and call sites:
Overlapping Tastypie / Dynamic REST / DRF contracts:
Chosen canonical v4 URL, method, schema, and ID semantics:
Field / filter / ID translations:
Intentional behavior changes and client update:
Implementation package and files:
Corrections discovered and applied:
Verification performed and source revision:
Client migration evidence:
Overlay removal patch and dependency cleanup:
Cutover date / rollback route:
```

### Group field translation recorded so far

| Old contract | Current v4 representation | Remaining difference |
| --- | --- | --- |
| Tastypie `GroupProfile.id` | JSON:API `data.id` (string form of GroupProfile PK) | None for canonical GroupProfile identity. |
| Tastypie `GroupResource.id` (`auth.Group` PK) | No direct v4 ID; `filter[auth-group-ids]={id}` resolves to the linked `GroupProfile` | Resolve through the stored one-to-one `GroupProfile.group` relation; never pass through as v4 `id`. |
| Tastypie `GroupResource.name` (`auth.Group.name`) | `attributes.slug` is the intended public lookup key | V4 currently does not accept `filter[name]`; add an explicit legacy translation only if a live consumer needs it. |
| `title`, `slug`, `description`, `email`, `access` | Same-named group attributes | Present in the current GET representation. |
| `categories` nested GroupCategory resources | `relationships.categories` linkage to canonical group-category IDs | Included-resource behavior and sparse fields remain out of scope. |
| `member_count`, `manager_count` | `member-count`, `manager-count` attributes | Values are present; verify count visibility/serialization parity. |
| `logo_url`, `detail_url` | `logo-url`, `detail-url` attributes | v4 computes logo URL without Tastypie's serializer; compare absolute/relative URL behavior in deployment. |
| Tastypie `resource_counts` | `resource-counts` per group category | Aggregates visible resources by type and status; group-category output has a unit contract test and still needs database-backed verification. |
| Dynamic REST `members`, `managers`, `resources` actions | `/api/v4/groups/{id}/members/`, `/managers/`, `/resources/` | Read actions implemented; verify output parity and pagination with clients. |

## Completion gate

Do not remove a legacy route until its comparison card is complete, the v4
replacement and client change are available, permission/side-effect parity is
verified, monitoring shows no unhandled consumer, and the overlay patch can be
applied repeatably to the pinned source. Do not remove a dependency while any
import, serializer, filter backend, renderer, setting, test, or app still uses
it. Keep API v3 untouched throughout.

## Additional API and client migrations

| Legacy action / client use | Canonical v4 destination | State |
| --- | --- | --- |
| Resource `keywords`, `tkeywords`, `regions` relationship endpoints | Relationship IDs on `GET /api/v4/resources/{id}/`; resolve through reference catalog | Resource linkage and catalog lookup are available. No duplicate relationship payloads. |
| Resource `executions` relationship | `GET /api/v4/executions/?filter[resource]={id}` | Implemented for the caller's visible execution records. |
| Dataset `attribute_set` | `GET /api/v4/datasets/{id}/attributes/` | Attribute descriptors implemented. Hidden attributes require metadata edit access. Raw distribution statistics are not in the projection. |
| Dataset `styles` | `GET /api/v4/styles/?filter[dataset]={id}` | Use the style catalog with the dataset filter. |
| Dataset `metadata` XML upload | `POST /api/v4/uploads/upload/` | `action=resource_metadata_upload`, `base_file`, `resource_pk`. |
| MapStore document media preview | `resources.attributes.download-url` plus `resources.attributes.download-urls` | Deployed and verified. The preview URL uses the inline v4 asset link; the attachment ZIP remains in `download-urls`. Serializer regression tests passed in #459; post-merge Chrome confirmed visible PDF canvas and dataset export dialog in run `52761346311`. |
| Resource `extra_metadata` | `/api/v4/metadata/` schema, instance, and sparse-field endpoints | Uses the metadata manager; migrate client payloads by schema field rather than copying obsolete wrappers. |
| Resource create/update/delete service actions | Resource collection creation, import actions, or detail writes by operation | V4 uses async creation/import with progress when needed. Ordinary metadata writes and delete on the resource detail run synchronously. |
| Dynamic REST `api_preset=bare/basic` | `preset=bare/basic` or `fields[resources]` | Configurable named fieldsets. MapStore viewer presets that included the blob use the configuration routes. |
| MapStore `GET /api/v2/reqrules`; GeoNoXT `GET /api/v4/reqrules/` | The active MapStore client now calls `/api/v4/reqrules/`. Keep the v2 route for external or older clients. GeoNoXT owns the v4 route, with a trailing slash; the no-slash form redirects to it. | The v4 route uses GeoNoXT's `RequestRulesView` and emits a `/api/v4` rule with `${securityToken}`, GeoServer host scope and expiry refresh. The MapStore v4 plugin no longer registers a competing request-rules route. Extensions use `GEONODE_API_V4_REQUEST_RULE_HANDLERS`. See [MapStore consumers](mapstore-consumers.md#propiedad-de-las-rutas-y-migración-de-reqrules) and issue #435. |
| Dynamic REST collection writes | `/resources/bulk/`, `/maps/bulk/`, `/geoapps/bulk/`, `/groups/bulk/`, `/users/bulk/`, `/assets/bulk/` | POST by supported creation type. PATCH and DELETE require explicit IDs and authorization per object. See [batch contracts](v4-query-mapping.md#mutaciones-por-lote). |

## Reproduce the route inventory

With the overlay installed and the additive URLConf active:

```sh
python scripts/list_api_routes.py --scope legacy
python scripts/list_api_routes.py --scope v4
python -m django test tests
```

The checked-in `api-route-inventory.jsonl` captures the audited API v4 plugin
patterns and legacy registrations, including the optional operations plugin
and MapStore's v2 route: 103 v4 patterns and 554 legacy registrations (339
distinct patterns, including Tastypie routes). It is a snapshot, not a complete
list of compatibility aliases in the current Cloud Run URL composition; for
example, `/api/v4/reqrules/` is covered in `method-parity.md` and
`mapstore-consumers.md`. This is an inventory of URL registrations, not a
measure of behavioral parity. The inventory includes framework-generated
aliases and marks function-based callbacks with unknown methods rather than
guessing. The tests exercise requests, payload handling and dispatch
preparation with external systems stubbed. They do not write to a live GIS,
storage, database, or worker.
The local run used the QGIS GDAL available in the workspace.
