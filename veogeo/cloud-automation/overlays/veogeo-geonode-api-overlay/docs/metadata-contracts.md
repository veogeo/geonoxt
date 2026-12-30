# Metadata API v4 contract

The metadata plugin adds:

| Route | Behavior and authorization |
| --- | --- |
| `GET /api/v4/metadata/` | Discovery links to the current schema and resource-specific instances. |
| `GET /api/v4/metadata/schema/` | Describes the `metadata` collection routes, methods, filters, and pagination. This is the canonical collection contract. |
| `GET /api/v4/metadata/form-schema/` | Returns the configured GeoNode JSON Schema for metadata forms; `lang` selects the schema language. This corresponds to `/api/v2/metadata/schema/`; MapStore uses this v4 URL for the form. |
| `GET /api/v4/metadata/instances/{resource-id}/` | Returns the schema instance only when the caller can view the resource. |
| `PUT /api/v4/metadata/instances/{resource-id}/` | Updates the full instance through GeoNode's metadata manager; requires metadata-change permission and updates the resource and CSW metadata. |
| `PATCH /api/v4/metadata/instances/{resource-id}/` | Applies a partial instance through the same metadata manager, permission, and side-effect path. |
| `GET /api/v4/metadata/instances/{resource-id}/sparse/{key}/` | Reads one sparse value after resource view permission checks. |
| `PUT /api/v4/metadata/instances/{resource-id}/sparse/{key}/` | Upserts a string/null value after metadata-change permission checks; enforces the model's 64-character key and 1024-character value bounds and rejects schema-key collisions. |
| `DELETE /api/v4/metadata/instances/{resource-id}/sparse/{key}/` | Deletes a sparse value after metadata-change permission checks. |
| `GET /api/v4/metadata/instances/{resource-id}/sparse/bulk/` | Lists the resource's `extra_` sparse fields as JSON:API `sparse-fields` objects with stable row IDs, keys and object values. Requires resource visibility. |
| `POST /api/v4/metadata/instances/{resource-id}/sparse/bulk/` | Creates 1–100 `extra_N` fields from `data: [{type: "sparse-fields", attributes: {value: {...}}}]`; requires metadata-change permission. Validates all values before insertion, allocates keys under a resource lock and returns the list with 201. |
| `PUT /api/v4/metadata/instances/{resource-id}/sparse/bulk/` | Replaces the object value for each supplied row ID, only when all IDs belong to the same resource's `extra_` fields. The transaction rolls back on an invalid ID. |
| `DELETE /api/v4/metadata/instances/{resource-id}/sparse/bulk/` | Deletes 1–100 explicit `sparse-fields` IDs after a complete resource and ID preflight. Returns the remaining list. |
| `GET /api/v4/metadata/options/{kind}/` | One bounded, searchable option collection for metadata forms. Kinds: `users`, `resources`, `regions`, `keywords`, `groups`, `categories`, `licenses`, and `thesaurus-keywords`. |

The returned form schema rewrites configured legacy autocomplete URLs to the
matching v4 `metadata/options/{kind}/` route before returning it. This keeps
the installed form schema usable after the MapStore editor moves to v4.

Instance and sparse reads hide inaccessible resources with 404. Public resource
metadata remains readable to anonymous clients under `API_LOCKDOWN`; the
resource visibility and `view_resourcebase` checks still apply. The schema
instance is returned as `application/schema-instance+json`; the schema uses
`application/schema+json`. Sparse values retain the old `{ "value": ... }`
shape. Full/partial instance updates use GeoNode's existing metadata manager,
tracking context, handler/indexing behavior, and CSW update path. Handler or
side-effect errors are returned in `extraErrors` with status 422; verify the
complete handler set against GeoNode integration tests before cutover.

## Unified option collection

All former metadata autocomplete endpoints return the same JSON:API shape:
`data: [{type: "metadata-options", id, attributes: {label}}]`, bounded
pagination (`page[number]`, `page[size]`, maximum size 100), and the common
`filter[search]` search parameter. The established Select2 `q` parameter is a
compatibility alias with the same behavior; sending different values in both
parameters is rejected. The legacy parameter `sysid` is accepted as an alias
for `thesaurus`; clients
should use the explicit `thesaurus` parameter. `exclude` removes one resource
ID from resource suggestions. User and resource suggestions follow GeoNode's
existing visibility rules. Group suggestions are available to superusers and
current members and use `GroupProfile` IDs. Category IDs remain category identifiers;
thesaurus IDs remain the stable `about` URI. Other option IDs are model IDs.

| Old route | V4 route |
| --- | --- |
| `autocomplete/users` | `options/users/` |
| `autocomplete/resources` | `options/resources/` |
| `autocomplete/regions` | `options/regions/` |
| `autocomplete/hkeywords` | `options/keywords/` |
| `autocomplete/groups` | `options/groups/` |
| `autocomplete/categories` | `options/categories/` |
| `autocomplete/licenses` | `options/licenses/` |
| `autocomplete/thesaurus/{id}/keywords` | `options/thesaurus-keywords/?thesaurus={id}` |

This deliberately normalizes Select2's inconsistent `results` / string-list
shapes. The first-party MapStore adapter reads `data[].id` and
`data[].attributes.label`; its v4 client fixtures cover the option response
shape. External consumers of the legacy autocomplete routes must make the same
shape and parameter change before using v4.
The five inherited Select2 POST routes for users, resources, regions,
hierarchical keywords and groups have no configured `create_field`, so they do
not provide a working create operation. V4 options accept GET only and return
405 for POST. The old URLs and their behavior are untouched.
