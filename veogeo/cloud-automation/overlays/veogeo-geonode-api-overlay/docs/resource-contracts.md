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

`PATCH /maps/{id}/maplayers/` creates new layers when `data.id` is omitted and
updates listed existing layer IDs; unlisted layers remain. `PUT` applies the
same create/update rules and deletes map layers omitted from the supplied
array. Both operations run atomically, require `change_resourcebase` on the map,
reject IDs belonging to another map, and accept only `name`, `extra-params`,
`current-style`, `order`, `visibility`, `opacity`, and the `dataset` relationship.
Dataset links can target only datasets visible to the caller. The returned
collection uses the normal visibility-filtered GET representation.

All endpoints return the same JSON:API `resources` type and base attributes;
the collection path constrains the returned subtype. V4 uses `dataset` as the
canonical public kind while accepting legacy `layer` as a filter synonym.
`resource-type` is the GeoNode application subtype; `type` is the polymorphic
kind. These are distinct concepts.

## Initial query contract

| Query | Behavior |
| --- | --- |
| `filter[title]` | Case-insensitive title contains |
| `filter[owner]` | Exact owner username |
| `filter[category]` | Exact category identifier |
| `filter[group]` | Exact public GroupProfile slug |
| `filter[type]` | Comma-separated `dataset`, `map`, `document`, `geoapp`; accepts `layer` for dataset |
| `filter[resource-type]` | Exact GeoNode app subtype |
| `filter[subtype]` | Case-insensitive resource subtype |
| `filter[keyword]`, `filter[region]` | Exact keyword slug/name or region code |
| `filter[keyword-all]`, `filter[thesaurus-keyword]` | Match all listed hierarchical keyword names/slugs, or match the exact thesaurus keyword URI |
| `filter[bbox]` | Intersect the WGS84 extent with west,south,east,north in degrees. West greater than east crosses the antimeridian. |
| `filter[metadata-only]` | Select only metadata records or only regular records; omission keeps the regular GeoNode visibility default. |
| `fields[resources]` | Comma-separated fieldset for the canonical resource projection; may include relationship names. |
| `preset` | Named resource fieldset (`bare`, `basic` or settings-defined). Explicit fields take precedence. |
| `filter[published]`, `filter[approved]`, `filter[featured]`, `filter[advertised]` | Strict boolean |
| `filter[favorite]` | Authenticated user's favorite resources only/excepted |
| `POST /api/v4/resources/{id}/favorite/` | Add current user's favorite; idempotent and returns 201 on create or 200 if already present |
| `DELETE /api/v4/resources/{id}/favorite/` | Remove current user's favorite; 204 on removal and 404 when no favorite exists |
| `GET /api/v4/favorites/` | Paginated favorites collection for the caller, intersected with resources currently visible to that caller |
| `filter[search]` | Case-insensitive title or abstract contains |
| `sort` | Comma-separated allow-listed fields; prefix `-` for descending |
| `page[number]`, `page[size]` | Page-number pagination; size 1–100 |

Results are always constrained by `get_resources_with_perms()` before query
filters are applied. A filter cannot widen visibility. Anonymous reads use
GeoNode's existing resource visibility rules, as the legacy API does; the
`API_LOCKDOWN` setting does not silently replace a public collection with an
empty result. Authenticated requests include permission
and favorite attributes; sensitive fields such as contact roles, raw metadata,
and download URLs are deliberately absent from this first shared projection.

## Mapping from the old contracts

| Old field/behavior | v4 mapping | State |
| --- | --- | --- |
| Tastypie `id`, Dynamic REST `pk` | `data.id` | Implemented for reads |
| `uuid` | `attributes.uuid`; also accepted as detail key | Implemented for reads |
| `resource_type`, `subtype`, polymorphic model | `resource-type`, `subtype`, `type` / collection path | Canonicalized; confirm every installed GeoApp subtype |
| `owner`, `category`, `group`, `keywords`, `tkeywords`, `regions`, `license`, and metadata code lists | JSON:API relationship linkage with target type and canonical primary key; group uses `GroupProfile` identity, never `auth.Group` ID | Relationship linkage implemented; included resources and visibility-sensitive relationship review remain |
| Dates, title, abstract, publication and approval flags | Same semantic attributes using kebab-case | Read projection implemented |
| Search, owner/category/group/type filters | Explicit `filter[...]` names | Initial read mapping; legacy aliases and all DREST operators still need consumer comparison |
| `extent`, keyword AND, `metadata_only`, `include[]` / `exclude[]` | `filter[bbox]`, `filter[keyword-all]`, `filter[metadata-only]`, `fields[resources]` | Implemented for the catalog projection; index provider behavior and relationship expansion remain separate. |
| Tastypie `featured` resource and v2 approved/published/favorites collections | `filter[featured]`, `filter[approved]`, `filter[published]`, `filter[favorite]`, and `/favorites/` | Read filters and favorites collection are implemented; legacy wrapper and pagination parity remain to compare |

## Metadata changes and deletes

`PUT` and `PATCH /resources/{id}/` (also available on the typed collection
routes) accept the JSON:API `resources` type and a narrow metadata attribute
set: title, abstract, attribution, DOI, dates, language, edition, purpose,
maintenance frequency, constraints, supplemental information, data-quality
statement, and metadata-only. `PUT` requires title and abstract. Both require
GeoNode's `change_resourcebase_metadata` permission and honor site read-only
and maintenance modes. The implementation records the edit through
`metadata_tracker`, validates the model, then invokes the registered resource
manager update path so downstream metadata and catalog hooks run. Other fields,
including permission flags, relationships, and bbox, require dedicated actions.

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

## Remaining coverage and verification

- The canonical metadata schema and sparse values live under `/api/v4/metadata/`.
  Generic resource PUT/PATCH still accepts a narrower field set than old v2.
- Dataset relationships to maps are writable via map layers. The dataset-side
  relationship collections are views of those same associations.
- Pending: full dataset subtype projections, structural dataset editing outside
  importer replace/upsert, advanced search/filter parity,
  and deployment verification of visibility, workers, GIS and storage effects.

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

`PUT` and `DELETE /api/v4/resources/{id}/thumbnail/` require `change_resourcebase` and
accepts an uploaded image, a PNG/JPEG base64 data URI, or an HTTP(S) image URL
ending in `.png`, `.jpg`, or `.jpeg`. Uploaded and decoded images are limited
to 1 MB and validated as PNG/JPEG. URL values are stored as thumbnail URLs;
the API does not fetch remote URLs. The response uses the canonical JSON:API
resource representation, including `attributes.thumbnail-url`.
DELETE clears the thumbnail relation and removes managed storage after the
database transaction commits; it is idempotent and returns `204`.

## Linked resources

`GET /api/v4/resources/{id}/linked-resources/` lists outgoing visible resources
by default, including links generated from a map's layers. Use
`filter[direction]=incoming` to list visible sources instead. `POST` accepts `{"data": ["resource-id"]}`
to create links; `DELETE` accepts the same body to remove them. Both mutations
require `change_resourcebase` on the source, reject self-links and invisible or
unknown targets, and process the batch atomically. Repeating a create or delete
is safe. Responses use JSON:API resource objects for reads and a `meta` list of
canonical target IDs for writes.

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
