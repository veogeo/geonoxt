# VeoGeo GeoNode API overlay

This overlay hosts the VeoGeo API v4 integration outside the GeoNode source
tree. GeoNode core remains an upstream dependency. Overlay patches are reserved
for URL wiring, legacy API shutdown, and dependency cleanup; v4 endpoint logic
lives in installable Python packages.

## Package layout

- `packages/veogeo-geonode-api/` provides the v4 plugin contract and URL
  discovery host.
- `packages/veogeo-geonode-api-groups/` provides canonical group reads and
  permission-checked group CRUD.
  Domain packages provide one coherent API area each, install as Django apps, and expose
  `<app>.api.v4.plugin:plugin`.
- `packages/veogeo-geonode-api-catalog/` mounts read-only categories, regions,
  hierarchical keywords, and thesaurus keywords at the v4 root.
- `packages/veogeo-geonode-api-users/` consolidates profile and owner reads as
  one permission-scoped `users` resource, with guarded account CRUD and explicit
  group-manager/resource-transfer actions.
- `packages/veogeo-geonode-api-resources/` provides shared resource,
  dataset, map, document, and GeoApp contracts, including permission-checked
  metadata writes, deletion, favorites, and association reads.
- `packages/veogeo-geonode-api-executions/` provides owner-scoped execution
  reads, status, and deletion.
- `packages/veogeo-geonode-api-upload-settings/` provides upload-limit reads
  and staff-only limit creation.
- `packages/veogeo-geonode-api-assets/` exposes permission-checked asset
  metadata writes/deletion and handler-backed download/link responses.
- `packages/veogeo-geonode-api-styles/` exposes read-only style metadata with
  visibility inherited from associated datasets.
- `packages/veogeo-geonode-api-metadata/` exposes metadata schema/instance
  reads and permission-checked sparse metadata operations.
- `packages/veogeo-geonode-api-facets/` adapts configured GeoNode facet
  providers to the v4 resource filters and JSON:API envelope.
- `packages/veogeo-geonode-api-oidc/` validates bearer JWTs from configured
  OIDC issuers and links `(issuer, sub)` to existing GeoNode users.
- `packages/veogeo-geonode-api-identity/` provides authenticated userinfo
  claims without embedding bearer credentials in the response.
- `packages/veogeo-geonode-api-harvesting/` exposes harvester configuration,
  harvestable-resource selection, and asynchronous session status.
- The deployment injects an overlay-owned composition URLConf that mounts
  `veogeo_geonode_api.urls` under `/api/v4/` before the existing GeoNoXT
  routes. The host discovers installed domain apps; no app mutates a shared
  router or changes `urlpatterns` from `AppConfig.ready()`.

The host serves the DRF-generated OpenAPI 3.1 contract at `/api/v4/openapi.json`
and the `drf-spectacular` Swagger and ReDoc views at `/api/v4/swagger/` and
`/api/v4/redoc/`. Schema generation scans only the installed API v4 plugin
routes. `JSONAPIAutoSchema` documents the shared `application/vnd.api+json`
document envelope for APIViews without DRF serializers; endpoint-specific
attribute and request contracts can be made precise with DRF serializers or
`@extend_schema`. Both Swagger and ReDoc load the complete installed v4
catalog through `/api/v4/openapi.json`, even without a session.
`/api/v4/openapi-public.json` is a compatibility alias for the identical
schema. The schema uses the v4 URLConf and generator without caller context,
literal examples/defaults or deployment-specific server URLs. `API_LOCKDOWN`
does not hide documentation or the collection contract index.
`GET /api/v4/` is the collection index; `/api/v4/schema/` is an alias of that
index. Individual collection contracts use `/api/v4/{collection}/schema/`,
including `/api/v4/metadata/schema/`. The metadata form JSON Schema lives at
`/api/v4/metadata/form-schema/`; `/api/v2/metadata/schema/` remains available
for legacy clients. The old `/api/v4/schema/{collection}/` route is removed.
The OpenAPI document remains the global HTTP contract at `/api/v4/openapi.json`.
Documentation visibility is not API permission: authenticated or privileged
operations retain their own access checks. Swagger accepts bearer credentials
over HTTPS, or GeoNoXT sign-in with CSRF-protected same-origin requests;
ReDoc is read-only.

## Response contract

Resource and action JSON endpoints are DRF views returning DRF `Response`.
Routes that represent JSON:API resources use the shared JSON:API 1.1 renderer
and `application/vnd.api+json`; collection filters, sort fields and pagination
are declared per collection and documented in the collection schema and
OpenAPI. Paginated JSON:API collections use one-based `page[number]` and
`page[size]` with a shared default of 25 and maximum of 100. Filters use
`filter[field]`; supported sorting uses comma-separated `sort` fields with
`-` for descending order. Those DRF APIViews also offer `BrowsableAPIRenderer` when the caller
requests `text/html`, so opening a collection in a browser shows the DRF page
instead of a raw JSON viewer. JSON:API remains the API representation for
clients that request it; HTML negotiation does not bypass visibility or write
permissions. File and XML endpoints use response types suited to those
representations.
OpenAPI documents, discovery documents and JSON Schemas are also served through
DRF `Response`, with their standard document structure and media types. They
are not JSON:API resource documents, so they do not receive a `data` envelope.
The Cloud Run OIDC discovery endpoint at `/api/v4/o/.well-known/openid-configuration/`
uses `APIView` and `JSONRenderer` while preserving the provider's standard
`application/json` document. It has no collection filters. The OAuth2/OIDC
protocol endpoints delegated to Django OAuth Toolkit keep their protocol
contracts and remain outside the resource API serializers. OIDC discovery
remains protocol JSON rather than the browsable resource API.
The HTML reference and static documentation assets use ordinary Django HTTP
responses because they are HTML, JavaScript, CSS or files.

The API implementation remains in the installable packages in this overlay.
The Cloud Run build copies and installs those packages and injects two modules:
`settings_gsxt_api_v4_overlay.py` registers the API apps and DRF settings, and
`urls_gsxt_api_v4_overlay.py` composes the v4 routes with existing GeoNoXT
routes. Cloud Run selects the settings extension with `DJANGO_SETTINGS_MODULE`;
it imports and extends the shared `settings_gsxt_overlay` module. API v4 does
not patch the existing settings, URL or view modules.

Installing a domain package and adding its Django app to `INSTALLED_APPS` is
the opt-in. The resource plugin requires execution tracking, and facets require
the resource plugin. The host reports missing dependencies during URL checks. Add `veogeo_geonode_api.apps.VeoGeoGeoNodeApiConfig` and
`veogeo_geonode_api_groups.apps.VeoGeoGeoNodeApiGroupsConfig` for the API
slice. Add `veogeo_geonode_api_users.apps.VeoGeoGeoNodeApiUsersConfig` for the
people resource, and `veogeo_geonode_api_catalog.apps.VeoGeoGeoNodeApiCatalogConfig` for
the reference catalog. Add
`veogeo_geonode_api_resources.apps.VeoGeoGeoNodeApiResourcesConfig` for the
resource catalog,
`veogeo_geonode_api_executions.apps.VeoGeoGeoNodeApiExecutionsConfig` for
execution tracking, and
`veogeo_geonode_api_upload_settings.apps.VeoGeoGeoNodeApiUploadSettingsConfig`
for upload configuration, and
`veogeo_geonode_api_assets.apps.VeoGeoGeoNodeApiAssetsConfig` for asset access.
Add `veogeo_geonode_api_styles.apps.VeoGeoGeoNodeApiStylesConfig` for styles.
Add `veogeo_geonode_api_metadata.apps.VeoGeoGeoNodeApiMetadataConfig` for
metadata schema and sparse values.
Add `veogeo_geonode_api_facets.apps.VeoGeoGeoNodeApiFacetsConfig` for facet
search.
Add
`veogeo_geonode_api_oidc.apps.VeoGeoGeoNodeApiOidcConfig` when OIDC bearer
authentication is enabled.
Add `veogeo_geonode_api_identity.apps.VeoGeoGeoNodeApiIdentityConfig` for the
authenticated `/api/v4/userinfo/` route.
Add `veogeo_geonode_api_harvesting.apps.VeoGeoGeoNodeApiHarvestingConfig` for
harvesting management routes.
A deployment may exclude a discovered app with
`VEOGEO_API_V4_EXCLUDED_APPS`. Plugin prefixes, namespaces, and names must be
unique; duplicate registrations fail application startup instead of silently
shadowing an endpoint. Root plugins may use an empty prefix to register
top-level resources; exact duplicate routes across plugins fail startup.

Install the host and desired domain wheels and add their Django app configs to
`INSTALLED_APPS`. A project can include the host once in its own URLConf:

```python
path("api/v4/", include("veogeo_geonode_api.urls")),
```

Cloud Run uses the injected composition URLConf above so its routing remains
separate from GeoNode's and GeoNoXT's existing URL modules. An integration
that cannot use that build overlay should create an equivalent project-owned
root URLConf instead of patching a GeoNode view or URL file.

Each domain app exports one immutable descriptor from
`<app>.api.v4.plugin`:

```python
from veogeo_geonode_api.discovery import ApiV4Plugin

plugin = ApiV4Plugin(
    name="groups",
    prefix="groups",
    namespace="veogeo_groups_v4",
    urlconf="veogeo_geonode_api_groups.api.v4.urls",
)
```

Its URL module declares `app_name`. Discovery is limited to Django apps already
installed in the deployment; it does not inspect arbitrary Python packages.
Missing optional plugin modules are skipped, while import failures inside an
installed plugin stop startup so a broken API cannot disappear silently.

## Legacy API retirement

Do not disable Tastypie or v2 routes before v4 covers their required behavior
and consumers have moved. The later overlay patch set will remove their route
registrations and imports, remove legacy dependencies and settings, and add
the single v4 include. It will not edit files in the GeoNode checkout. Patch
application must fail if the pinned upstream context has drifted; no fuzzy or
partial patching is allowed.

Keep API v3 untouched. The v4 overlay owns its own versioned contract and
discovery host.

The full legacy route inventory, old-to-new map, comparison workflow, and
per-endpoint completion register live in
`docs/api-v4-migration-register.md`.

## Group contract decision

The v4 public `groups` resource represents `geonode.groups.models.GroupProfile`.
`django.contrib.auth.models.Group` is an internal one-to-one backing record,
not a second public resource. The legacy Tastypie `groups` and `group_profile`
resources therefore converge on one v4 type. See `docs/groups-contract.md`
for identity, privacy, membership, and migration rules.

## External OIDC bearer authentication

The OIDC package is an optional DRF authentication class. It validates access
JWTs against configured issuer JWKS, exact issuer and audience, expiration and
issued-at claims, then resolves the verified `(iss, sub)` pair through the
`OIDCIdentity` table. It does not create users, match mutable email addresses,
or treat JWT claims as GeoNode roles. GeoNode's own permissions remain the
authorization source. Unknown issuers fall through so the existing OAuth2
authenticator can handle GeoNode-issued bearer tokens.

Example project settings (keep all current DRF authenticators in the list):

```python
VEOGEO_OIDC_PROVIDERS = [
    {
        "issuer": "https://identity.example.org/realms/geonode",
        "jwks_url": "https://identity.example.org/realms/geonode/protocol/openid-connect/certs",
        "audience": "geonode-api",
        "algorithms": ["RS256"],
    },
]

REST_FRAMEWORK["DEFAULT_AUTHENTICATION_CLASSES"] = [
    "veogeo_geonode_api_oidc.authentication.OIDCBearerAuthentication",
    *REST_FRAMEWORK["DEFAULT_AUTHENTICATION_CLASSES"],
]
```

Install the OIDC app, run its migration, and link each external subject to an
existing local user with
`python manage.py link_oidc_identity --issuer ISSUER --subject SUBJECT --user USERNAME`.
Links are unique per issuer and subject and per issuer and local user. JWKS
retrieval failures return 503; invalid or unlinked tokens fail authentication.
HTTP issuer/JWKS URLs are rejected unless `VEOGEO_OIDC_ALLOW_INSECURE_HTTP`
is explicitly enabled for development.

## Current status

The groups plugin provides JSON:API 1.1 endpoints at
`/api/v4/groups/` and `/api/v4/groups/{GroupProfile-id}/`. It supports
`filter[title]`, `filter[slug]`, `filter[access]`, `sort`, and bounded
`page[number]` / `page[size]` (filters use exact-match values); it exposes one
canonical group resource backed by `GroupProfile`. Staff can create/delete;
managers can patch; staff can replace with PUT. Slugs are immutable through
v4 to avoid desynchronizing the backing `auth.Group` memberships and
permissions. Authentication is inherited from the deployment's DRF
`DEFAULT_AUTHENTICATION_CLASSES`, so existing Basic, session, OAuth bearer,
and configured API-key authenticators remain available. Add the optional OIDC
authenticator to that list to accept validated external OIDC access tokens.
Read-only `members`, `managers`, and `resources` subresources apply
membership checks and resource visibility filters.

The catalog plugin currently provides JSON:API 1.1 read endpoints at
`/api/v4/categories/`, `/regions/`, `/keywords/`, `/thesaurus-keywords/`,
`/group-categories/`, `/licenses/`, `/restriction-code-types/`, and
`/spatial-representation-types/`, each with a detail route. Their field and
filter translations are recorded in `docs/catalog-contracts.md`.

The resource plugin provides permission-filtered endpoints at
`/api/v4/resources/`, `/datasets/`, `/maps/`, `/documents/`, and `/geoapps/`,
with detail routes, plus authenticated favorite add/remove. It supports bounded
pagination, stable sorting, and visibility-aware filters. Resource detail
routes also support permission-checked metadata PUT/PATCH and subtype-manager
deletion. Create/import, copies, permissions, bbox, and linked-resource writes
remain dedicated workflows documented in `docs/resource-contracts.md`.

The users plugin provides `/api/v4/users/` list/detail endpoints, guarded
account create/patch/delete, permission-scoped resources and groups reads, and
explicit group-manager demotion and resource ownership transfer actions. It
combines legacy profile and owner projections while applying field privacy and
visible-resource counts. Only superusers can grant staff/superuser status. See
`docs/people-contracts.md` for the old/new mapping and action payloads.

Execution tracking is available under `/api/v4/executions/`; authenticated
users see their own records, and superusers can inspect other users' status.
Upload settings are available at
`/api/v4/uploads/limits/sizes/` and
`/api/v4/uploads/limits/parallelism/`; staff can create limits with `POST`.
Only collection reads and creation are exposed, matching the pinned upstream
viewsets' effective HTTP methods. See `docs/upload-settings-contracts.md`.
Asset lists/details and metadata PUT/PATCH are available at `/api/v4/assets/`;
download/link actions go through GeoNode's registered handlers, and deletion
uses the asset lifecycle signals after permission and protected-asset checks.
Asset response fields and privacy boundaries are documented in
`docs/asset-contract.md`.
Style lists and details are available at `/api/v4/styles/`; visibility follows
the permissions on associated datasets, and SLD bodies are returned only for
detail requests. See `docs/styles-contract.md` for field and filter mappings.
Metadata schema and permission-checked schema-instance reads live under
`/api/v4/metadata/`. Sparse metadata values support bounded get/upsert/delete;
all eight legacy metadata autocomplete routes map to the unified
`/api/v4/metadata/options/{kind}/` collection. Full and partial schema-instance
writes use GeoNode's metadata manager and CSW update flow. See
`docs/metadata-contracts.md`.
Configured GeoNode facet providers are exposed through
`/api/v4/facets/` and `/api/v4/facets/{name}/`, using v4 resource filters.
See `docs/facets-contract.md`.
The authenticated `/api/v4/userinfo/` endpoint returns local identity,
canonical group slugs, and GeoNode permission claims with `no-store` caching;
it never returns the request's access token.
Harvesting routes live at `/api/v4/harvesters/`,
`/api/v4/harvesters/{id}/harvestable-resources/`, and
`/api/v4/harvesting-sessions/`. Management operations require a superuser;
harvesting jobs still enter GeoNode's existing asynchronous task workflow.

Resource creation and import use GeoNode's registered managers and importer
handlers. Map and GeoApp configuration, linked resources, canonical resource
grants, ISO metadata, time series, and thumbnail operations have dedicated
routes. See `docs/resource-contracts.md` for request shapes and old-to-new
mappings. The first-party MapStore client now calls these v4 routes through its
JSON:API adapter; its lint and synthetic test suite pass. Database-backed
handler, storage, permission, and asynchronous side effects still need the
deployment-level checks recorded in the endpoint contracts.

The optional `veogeo-geonode-api-operations` module exposes administrator jobs
with server-defined command arguments. GeoServer identity adapters are part of
the identity plugin. See `docs/operations-contract.md` and
`docs/identity-service-contract.md`.

Facet providers now have a v4 adapter and MapStore calls it through v4. Each
configured provider still needs full-stack parity verification. Old routes
remain mounted for compatibility; their removal is a separate overlay cutover
after external consumer and runtime checks.

For local lint and syntax checks, use the Django/DRF versions pinned by the
GeoNoXT checkout (currently Django 5.2.19 and DRF 3.18.3). A full GeoNode
runtime additionally needs its Python-supported geospatial and database
libraries; installing the API packages alone does not validate ORM,
permissions, storage handlers, Celery tasks, or GeoServer behavior.
