# Style API v4 contract

The old Tastypie `/api/styles/` collection and detail routes are projected at
`/api/v4/styles/` and `/api/v4/styles/{id}/`.

| Old field/filter | V4 contract |
| --- | --- |
| `name`, `title`, `version`, `style_url`, `workspace`, `type` | `attributes.name`, `title`, `version`, `style-url`, `workspace`, `type` |
| detail-only `body` | `attributes.body` on detail only; omitted from collections to avoid large SLD payloads |
| `layer` relation | `relationships.datasets`; filter by dataset ID with `filter[layer]` or `filter[dataset]` |
| `dataset__...` translation | Explicit dataset ID filters; unsupported query fields return JSON:API 400 |

Style visibility follows visible dataset permissions. Styles without a visible
dataset association are not exposed. An anonymous caller can read styles of
publicly visible datasets even when `API_LOCKDOWN` is enabled; the permission
boundary is the associated dataset. The legacy collection currently returns
HTTP 400 in the dev deployment because one style has an empty `sld_url`; v4
serializes that optional field without the legacy Tastypie serialization error.
`type` remains `sld` for compatibility
with the old GeoServer-backed resource. This increment is read-only; style
creation and updates require GeoServer lifecycle operations and a dedicated
mutation contract. Pagination is bounded at 100 items.

Full permission behavior must be integration-tested with GeoNode's configured
security backend and GeoServer deployment.
