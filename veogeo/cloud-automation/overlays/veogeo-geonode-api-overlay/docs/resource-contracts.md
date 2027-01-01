# Resource API v4 contract

Source comparison: GeoNoXT `3e6ffa003a21b340809e6723754f3655d605018e`,
including Tastypie `ResourceBaseResource` / `LayerResource` / `MapResource` /
`DocumentResource` / `GeoAppResource` and Dynamic REST `ResourceBaseViewSet`
plus the specialized dataset, map, document, and geoapp viewsets.

## Canonical read endpoints

| v4 path | Resource scope | Identity |
| --- | --- | --- |
| `/api/v4/resources/` | All permission-visible polymorphic `ResourceBase` rows | Stable GeoNode primary key as string; UUID accepted in detail lookup |
| `/api/v4/datasets/` | Dataset (`Layer`) rows | Same underlying resource identity |
| `/api/v4/maps/` | Map rows | Same underlying resource identity |
| `/api/v4/documents/` | Document rows | Same underlying resource identity |
| `/api/v4/geoapps/` | GeoApp rows | Same underlying resource identity |

Read-only relationship actions preserve the old dataset/map associations:
`GET /datasets/{id}/maps/`, `GET /datasets/{id}/maplayers/`,
`GET /maps/{id}/datasets/`, and `GET /maps/{id}/maplayers/`. These use
permission-filtered resource lookups and GeoNode's moderation, publication,
and private-group visibility settings for related records. Map layer objects
are exposed as the canonical `map-layers` type with dataset/map relationship
IDs; clients must not rely on the old embedded Dynamic REST serializer shape.
Resource `group` relationships expose a `GroupProfile` only when the backing
`auth.Group` has one. System or integration groups without a profile serialize
the relationship as `null` and are omitted from `included`; their presence
must not make a resource collection fail.

`PATCH /maps/{id}/maplayers/` creates new layers when `data.id` is omitted and
updates listed existing layer IDs; unlisted layers remain. `PUT` applies the
same create/update rules and deletes map layers omitted from the supplied
array. Both operations run atomically, require `change_resourcebase` on the map,
reject IDs belonging to another map, and accept only `name`, `extra-params`,
`current-style`, `order`, `visibility`, `opacity`, and the `dataset` relationship.
Dataset links can target only datasets visible to the caller. The returned
collection uses the normal visibility-filtered GET representation.

All resource collections return JSON:API `resources` objects and the common
page-number pagination envelope documented in
[`api-v4-contract-conventions.md`](api-v4-contract-conventions.md). The
collection path constrains the returned subtype. V4 uses `dataset` as the
canonical public kind while accepting legacy `layer` as a filter synonym.
`attributes.resource-type` and `filter[resource-type]` name the polymorphic
resource kind. Registered GeoApp subclasses normalize to `geoapp` for
serialization and filtering. `attributes.application-type` and
`filter[application-type]` name the GeoNode application subtype stored on the
resource. Those two pairs stay aligned between response and query.

## Initial query contract

| Query | Behavior |
| --- | --- |
| `filter[title]` | Case-insensitive title contains |
| `filter[owner]` | Exact owner username |
| `filter[category]` | Exact category identifier |
| `filter[group]` | Exact public GroupProfile slug |
| `filter[resource-type]` | Exact polymorphic kind: `dataset`, `map`, `document`, `geoapp`, or `service`; accepts `layer` for dataset |
| `filter[resource-types]` | Comma-separated polymorphic kinds from `resource-type`; accepts `layer` for dataset |
| `filter[application-type]` | Exact value of the stored GeoNode application type, such as `geostory` |
| `filter[application-types]` | Comma-separated values of the stored GeoNode application type |
| `filter[subtype]` | Case-insensitive resource subtype |
| `filter[keyword]`, `filter[region]` | Exact keyword slug/name or region code |
| `filter[keyword-all]`, `filter[thesaurus-keyword]` | Match all listed hierarchical keyword names/slugs, or match the exact thesaurus keyword URI |
| `filter[bbox]` | Intersect the WGS84 extent with west,south,east,north in degrees. West greater than east crosses the antimeridian. |
| `filter[metadata-only]` | `true` selects metadata-only resources, `false` selects regular resources, and `any` opts into the detail visibility rules. Omission uses the collection's GeoNode visibility behavior. |
| `fields[resources]` | Comma-separated fieldset for the canonical resource projection; may include relationship names. |
| `preset` | Named resource fieldset (`bare`, `basic` or settings-defined). Explicit fields take precedence. |
| `filter[published]`, `filter[approved]`, `filter[featured]`, `filter[advertised]` | Strict boolean |
| `filter[favorite]` | `true` selects the caller's favorites; `false` excludes them. Anonymous `true` returns no rows. |
| `POST /api/v4/resources/{id}/favorite/` | Add current user's favorite; idempotent and returns 201 on create or 200 if already present |
| `DELETE /api/v4/resources/{id}/favorite/` | Remove current user's favorite; 204 on removal and 404 when no favorite exists |
| `GET /api/v4/favorites/` | Paginated favorites collection for the caller, intersected with resources currently visible to that caller |
| `filter[search]` | Case-insensitive title or abstract contains |
| `sort` | Comma-separated allow-listed fields; prefix `-` for descending |
| `page[number]`, `page[size]` | Page-number pagination; size 1–100 |

The five collection routes share resource metadata, visibility, and spatial
filters. Filters whose values are fixed by a typed path are omitted there, and
subtype-specific filters appear only where that model supports them:

| Collection | Additional filters that apply to the type |
| --- | --- |
| `/resources/` | `alternate(s)` (datasets only), `resource-type(s)`, `application-type(s)`, `subtype(s)` |
| `/datasets/` | `alternate(s)`, `subtype(s)` |
| `/maps/` | None; the path already selects maps |
| `/documents/` | `subtype(s)` |
| `/geoapps/` | `application-type(s)` |

`filter[bbox]` applies to any resource kind with a stored WGS84 extent. It is
not a general-purpose parameter for users, groups, styles, assets, or execution
records. Other collection domains publish only filters on their own fields or
on explicitly related resources such as catalog counts; the OpenAPI contract
and collection schema list the exact filters for each route.

Resource filters, `sort`, and page controls apply to collection routes. Detail
routes reject collection filters and pagination/sort parameters; resource
details still accept the representation controls `include`, `fields[resources]`,
and `preset`.

Results are always constrained by GeoNode's resource permission filter before query
filters are applied. A filter cannot widen visibility. Anonymous reads use
GeoNode's existing resource visibility rules, as the legacy API does; the
`API_LOCKDOWN` setting does not silently replace a public collection with an
empty result. With no `filter[metadata-only]`, a mixed resource collection
keeps the legacy `metadata_only=None` behavior. Use `true` or `false` to select
one side, or `any` where the endpoint exposes that explicit choice.

The resource projection includes metadata, date and publication flags,
extent/bbox, type-specific fields (`name`, `alternate`, `has-time`,
`mime-type`, `extension`, `url-suffix`, `featured-url`), download links,
associated links, metadata contact roles, `is-copyable`, and the `thumbnail-url`
handler. Every visible resource response includes the requesting caller's
effective `permissions` and legacy-shaped `perms`, including anonymous users;
`favorite` is `false` for anonymous users. This lets the catalogue show public
view and download actions while preserving GeoNode's authorization checks.
Contact-role user details and permission values remain subject to the
resource's existing visibility and authorization checks. Relationships use
JSON:API linkage; clients that need
relationship labels must request `include=owner,category,group,keywords,
thesaurus-keywords,regions,license,restriction-code-type,
spatial-representation-type`. `include=executions` expands a relationship only
for the authenticated caller's unfinished execution requests that match the
resource by resource foreign key or input/output UUID. Each included execution
provides the legacy consumer fields (`user`, `status`, `function-name`,
`input-parameters`, `output-parameters`, `resource-id`, `action`, timestamps,
and `status-url`); `status-url` points to `/api/v4/executions/{id}/status/`.
Anonymous callers receive an empty executions relationship. Finished requests
and another user's requests are never exposed through this relationship.

Included catalog projections use fields defined by the installed GeoNode
models: category includes `identifier`, display `name`, `description`,
`gn-description`, and `is-choice`; the display name falls back to the
identifier when `gn_description` is empty. Hierarchical keyword includes
`name`, `slug`, and `description` (an empty string when the model has no such
field). A missing optional group logo is represented by `logo-url: null` and
does not fail the resource response. Public thumbnail GETs are allowed only
after the same `view_resourcebase` visibility check used by resource detail;
thumbnail PUT and DELETE still require `change_resourcebase`.

## Mapping from the old contracts

| Old field/behavior | v4 mapping | State |
| --- | --- | --- |
| Tastypie `id`, Dynamic REST `pk` | `data.id` | Implemented for reads |
| `uuid` | `attributes.uuid`; also accepted as detail key | Implemented for reads |
| `resource_type`, `subtype`, polymorphic model | `application-type`, `subtype`, `resource-type` / collection path | Query and response names now identify the two model type concepts consistently |
| `owner`, `category`, `group`, `keywords`, `tkeywords`, `regions`, `license`, and metadata code lists | JSON:API relationship linkage with target type and canonical primary key; group uses `GroupProfile` identity, never `auth.Group` ID | Linkage and direct `include` objects are implemented |
| Dates, title, abstract, publication and approval flags | Same semantic attributes using kebab-case | Read projection implemented; selected metadata and flags are writable with field-specific permissions |
| Search, owner/category/group/type filters | Explicit `filter[...]` names | First-party client filters are mapped and covered by the v4 adapter tests; unsupported Dynamic REST operators are rejected. |
| `extent`, keyword AND, `metadata_only`, `include[]` / `exclude[]` | `filter[bbox]`, `filter[keyword-all]`, `filter[metadata-only]`, `fields[resources]`, and `include` | Implemented on the resource projection. |
| Tastypie `featured` resource and v2 approved/published/favorites collections | `filter[featured]`, `filter[approved]`, `filter[published]`, `filter[favorite]`, and `/favorites/` | Read filters and the favorites collection use v4 JSON:API paging; MapStore consumes them through its v4 adapter. Runtime permission parity remains to verify. |

## Metadata changes and deletes

`PUT` and `PATCH /resources/{id}/` (also available on the typed collection
routes) accept a JSON:API `resources` object. Writable attributes are title,
abstract, attribution, DOI, dates, language, edition, purpose, maintenance
frequency, constraints, supplemental information, data-quality statement,
`metadata-only`, `metadata-uploaded-preserve`, `is-published`, `is-approved`,
`featured`, `advertised`, and `extent`. `PUT` requires title and abstract.
The `group` relationship is writable using a `groups` identifier whose ID is a
`GroupProfile` primary key. `extent` is `null` or
`{ "srid": "EPSG:4326", "coords": [xmin, ymin, xmax, ymax] }`.

Metadata fields require `change_resourcebase_metadata`; publication,
moderation, featured, and general resource fields use their corresponding
GeoNode permission (`publish_resourcebase`, `approve_resourcebase`,
`feature_resourcebase`, or `change_resourcebase`). The group relationship and
extent require `change_resourcebase`. The same per-field checks apply to
`PATCH /resources/bulk/`; a metadata grant cannot be used to change a field
that requires a stronger resource permission. All writes honor site read-only
and maintenance modes, use `metadata_tracker`, validate the model, and invoke
the registered resource manager update path so downstream metadata and catalog
hooks run.

`DELETE /resources/{id}/` requires `delete_resourcebase` and calls the
registered concrete resource manager, which performs GeoServer, map-layer,
style, uploaded-file, permission-cache, and linked-harvester cleanup according
to the resource subtype.

## Resource asset actions

`GET` and multipart `POST /resources/{id}/assets/` expose the assets linked to
the resource and upload new files through GeoNode's registered asset handler.
The read action requires `view_resourcebase`; upload requires
`change_resourcebase`, validates GeoNode's allowed document/dataset extensions,
rejects unsafe XML/SLD, enforces the `asset_upload_size` byte limit, and blocks
the reserved `Original` and `Files` titles. The response is a JSON:API asset
resource with its resource relationship. `DELETE
/resources/{id}/assets/{asset-id}/` requires `change_resourcebase` and delegates
to GeoNode's `unlink_asset`: protected assets cannot be unlinked, shared assets
lose only this resource link, and an otherwise unshared asset is deleted via
the registered lifecycle handler.

## Resource configuration and type-specific behavior

`GET` and `PUT /api/v4/{resources|datasets|maps|geoapps}/{id}/configuration/`
read or replace the resource manager's `blob` as a JSON:API
`resource-configurations` resource. Documents use the generic `resources`
route. The read requires `view_resourcebase`; writes require
`change_resourcebase`, honor read-only/maintenance mode, and run through the
registered manager so map-layer updates and GeoNode side effects are retained.
This is how MapStore reads and saves map, GeoApp, dataset, and document
configuration without relying on the v2 `data` field.

Dataset relationships to maps are writable through map layers. The dataset-side
relationship collections are read views of those same associations.
Structural dataset creation, replacement, and upsert go through the registered
upload handlers; direct mutation of dataset features or storage is not exposed
as generic resource metadata PATCH.

## Copy via the resource service

`POST /api/v4/resources/{id}/copy/` accepts a JSON object with an optional
`title` and returns `202` with an execution ID. Poll
`GET /api/v4/executions/{id}/status/`. The caller owns the copy; the API
does not accept an owner override or arbitrary manager defaults. Dispatch
uses the existing GeoNode resource service after the database commit.
For resources managed by the importer, v4 instead uses the handler recorded on
the resource to schedule the copy. The route and execution response are the
same for both paths.

## Resource thumbnails

`PUT` and `DELETE /api/v4/resources/{id}/thumbnail/` require
`change_resourcebase`; PUT accepts an uploaded image, a PNG/JPEG base64 data URI, or an HTTP(S) image URL
ending in `.png`, `.jpg`, or `.jpeg`. Uploaded and decoded images are limited
to 1 MB and validated as PNG/JPEG. URL values are stored as thumbnail URLs;
the API does not fetch remote URLs. `GET /api/v4/resources/{id}/thumbnail/`
serves a managed file through GeoNode's configured media storage or redirects
only to a validated HTTP(S) thumbnail URL. The resource projection and its
`Thumbnail` link both point to this v4 route. `download-url` points to the
default available v4 or external download link; GeoNode-managed asset downloads
use the v4 asset routes. Thumbnail responses are permission-checked, marked
`private, no-cache`, and vary on cookies and authorization. The response uses the canonical JSON:API
resource representation, including `attributes.thumbnail-url`.
DELETE clears the thumbnail relation and removes managed storage after the
database transaction commits; it is idempotent and returns `204`.

For documents, `attributes.download-url` is the inline preview source. When a
default asset is linked, it points to `/api/v4/assets/{id}/link`, which serves
the original file with its media type and inline disposition so the catalogue
viewer can render PDFs and other supported media. `attributes.download-urls`
continues to expose the attachment/package endpoint (including
`/api/v4/assets/{id}/download`) for explicit download actions. If no default
asset is linked, the serializer falls back to the document's `href` and then
the default download URL. Other resource kinds keep their default download URL
semantics.

## Linked resources

`GET /api/v4/resources/{id}/linked-resources/` lists outgoing visible resources
by default, including links generated from a map's layers. Use
`filter[direction]=incoming` to list visible sources instead. `POST` accepts `{"data": ["resource-id"]}`
to create links; `DELETE` accepts the same body to remove them. Both mutations
require `change_resourcebase` on the source, reject self-links and invisible or
unknown targets, and process the batch atomically. Repeating a create or delete
is safe. Responses use JSON:API resource objects for reads and a `meta` list of
canonical target IDs for writes. The GET collection accepts the shared resource
filters, sort, and one-based `page[number]` / `page[size]` controls; each is
applied after direction and resource visibility are resolved.

`PUT /api/v4/datasets/{id}/recalc-bbox/` requires `change_resourcebase`,
optionally accepts a four-number `[xmin, ymin, xmax, ymax]` override, and calls
GeoNode's dataset/GeoServer bbox recalculation method. A failed GeoServer
recalculation returns `502`; success returns the updated dataset resource.

## Resource permissions

`GET`, `PUT`, `PATCH`, and `DELETE /api/v4/resources/{id}/permissions/`
require `change_resourcebase_permissions`. PUT and PATCH accept the same
JSON:API document that GET returns:

```json
{
  "data": {
    "type": "resource-permissions",
    "id": "17",
    "attributes": {
      "users": [{"id": "8", "level": "edit"}],
      "groups": [{"id": "24", "level": "view"}],
      "audiences": {"public": "none", "registered-members": "view"}
    }
  }
}
```

Group IDs here are **GroupProfile primary keys**, the same ones returned by
`GET /groups/`. The special audiences have string keys and do not appear as
groups. No backing Django group ID is accepted or returned. Levels are
`none`, `view`, `download`, `edit`, and `manage`; the projection may also show
the read-only `owner` level. The anonymous audience only accepts `none`,
`view`, or `download`. Explicit audience changes require the corresponding
GeoNode capability.

PATCH merges entries; PUT replaces visible user and group grants; DELETE
clears those grants. All preserve owner, administrator, and internal grants.
Private group grants outside the caller's scope stay unchanged. Omitted
audiences are preserved. When a projected level is unchanged the underlying
permission codenames are kept as-is. Real changes lock the row, mark it dirty
and queue the existing resource-service permissions task after commit. Poll
the returned execution `status-url`; a no-op returns the current document.

## Map creation

`POST /api/v4/maps/` or `POST /api/v4/resources/` accepts a JSON:API resource
with `resource-type: "map"`, a required title, and an optional abstract. The
caller must have `base.add_resourcebase`; the map manager creates the map
asynchronously and the response returns the v4 execution and status URL. Dataset
and document creation use the import endpoint, including the configured empty dataset handler.

## Import and subtype operations

| Legacy operation | v4 entry point | Change in contract |
| --- | --- | --- |
| `POST /uploads/upload` | `POST /api/v4/uploads/upload/` | Existing handler-specific multipart fields (e.g. `base_file`) and JSON for remote or empty dataset payloads. Returns `202` and an execution object. |
| Document upload and replacement | Same import endpoint, with `action=document_upload` or `document_replace` | Document handler validates file or remote URL; replacement requires the visible document ID in `resource_pk` and edit access. |
| Dataset replace and upsert | Same import endpoint, with `action=replace` or `upsert` | Requires `resource_pk` and dataset data edit access. |
| Dataset metadata XML or SLD upload | Same import endpoint, with `action=resource_metadata_upload` or `resource_style_upload` | Requires `resource_pk` and the corresponding metadata or style edit permission; format handlers and size checks are reused. |
| Resource importer copy | `POST /api/v4/resources/{id}/copy/` | Selects the stored resource handler; resources without a handler use the resource manager. |
| GeoApp create | `POST /api/v4/geoapps/` | JSON:API `resources` object with `resource-type`, `name`, `title`, optional `abstract` and `configuration`. Caller supplies no owner. |
| Map and GeoApp `data` / `blob` | `GET/PUT /api/v4/{maps\|geoapps}/{id}/configuration/` | Dedicated `resource-configurations` resource with the same ID and an object in `attributes.configuration`. PUT replaces the blob via the concrete manager. |
| Dataset `timeseries` | `GET/PUT /api/v4/datasets/{id}/timeseries/` | `dataset-timeseries` document, kebab-case attributes and explicit `has-time`. Only date/datetime attribute IDs from that dataset are accepted. |
| Resource `iso_metadata_xml` | `GET /api/v4/resources/{id}/iso-metadata/` | Authorized raw XML attachment with an explicit XML media type; returns 404 when absent. |
| Resource `resource_types` | `GET /api/v4/resource-types/` | JSON:API type IDs, kind and counts constrained by resource visibility. Access grants use the separate permissions endpoint. |
| Resource `set_thumbnail_from_bbox` | `POST /api/v4/resources/{id}/thumbnail/from-extent/` | Accepts `bbox: [xmin, ymin, xmax, ymax]`, explicit EPSG `crs` and optional integer `zoom`. |

The v4 importer retains GeoNode's streaming MIME configuration and registered
file/ZIP/XML validators. File staging uses worker-accessible storage; dispatch
happens after execution creation commits. Remote imports use the existing
remote-resource permission and URL policy; embedded or supplied remote
credentials are not accepted in v4. GeoApp types are configured with
`VEOGEO_API_V4_GEOAPP_TYPES` or the installed client's `CLIENT_APP_LIST`.
