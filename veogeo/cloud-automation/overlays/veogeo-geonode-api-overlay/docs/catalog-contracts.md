# Reference catalog contracts: old API to v4

Source comparison is against GeoNoXT commit
`3e6ffa003a21b340809e6723754f3655d605018e`. The new module is read-only and
mounts these collections at the API root through the discovered catalog
plugin. Old routes remain enabled.

## Canonical route and shape

All collections use JSON:API 1.1 and the same v4 rules:

- Resource IDs are stringified primary keys of their actual model.
- Collection and detail responses use the same resource type and attributes.
- `page[number]` is one-based and `page[size]` defaults to 25, with a maximum
  of 100, matching the other JSON:API collections.
- `sort` accepts only declared fields; prefix a field with `-` to reverse it.
- `filter[field]` is the new public filter syntax. Unsupported filters fail
  with a JSON:API error.
- `filter[search]` is an allow-listed case-insensitive search for each
  resource. `filter[resource-type]` and `filter[resource-title]` constrain
  resource-association counts. `filter[with-resources]=true|false` filters by
  associations visible to the requesting user.
- Filters, sorting, and page controls are collection-only. Detail routes accept
  no collection query parameters and return the selected catalog resource.
- `count` is computed from GeoNode's permission-filtered visible resources,
  not by exposing private, unpublished, or unapproved associations.
- Anonymous collection and detail reads remain available for public catalog
  records, matching the legacy API. Association counts still use GeoNode's
  resource visibility rules. `API_LOCKDOWN` does not silently empty these
  public collections.
- The hierarchical keyword collection uses GeoNode's
  `resource_keywords_tree(request.user)` visibility rule. It returns keywords
  attached to resources visible to the requester, including tagged nested
  nodes, and omits unused system keywords.

The v4 schema deliberately uses kebab-case for multiword JSON:API attributes.
It does not accept Dynamic REST's `filter{field...}` syntax or Tastypie's
`field__lookup` syntax; clients must switch to the listed v4 filter names.

## Endpoint and field mapping

| Old route(s) | V4 route | Old contract → v4 fields | Known behavior difference / status |
| --- | --- | --- | --- |
| Tastypie `/api/categories/`; Dynamic REST `/api/v2/categories/` | `/api/v4/categories/` | `id`, `identifier`, `description`, `gn_description`, `is_choice`, `fa_class`, `count` → same ID and `identifier`, `description`, `gn-description`, `is-choice`, `fa-class`, `count` | MapStore uses the v4 adapter. V4 count is always present; legacy Tastypie region-count setting only gated region count. Dynamic REST `with_resources` is supported but now permission-filtered. |
| Tastypie `/api/regions/`; Dynamic REST `/api/v2/regions/` | `/api/v4/regions/` | `id`, `code`, `name`, parent and bbox fields, `srid`, `count` → same ID and `code`, `name`, `parent-id`, `bbox-x0`, `bbox-x1`, `bbox-y0`, `bbox-y1`, `srid`, `count` | MapStore uses the v4 adapter. Parent is exposed as an ID attribute rather than a nested relationship. |
| Tastypie `/api/keywords/`; Dynamic REST `/api/v2/keywords/` | `/api/v4/keywords/` | `id`, `name`, `slug`, tree data and `count` → same ID and `name`, `slug`, `path`, `depth`, `numchild`, `count` | MapStore uses the v4 adapter. V4 follows `resource_keywords_tree(request.user)`: it includes tagged nodes attached to resources visible to the requester and omits unused system terms. `resource-type` and `resource-title` scope the visible-resource counts; `with-resources` can then include or exclude terms with matches in that scoped set. |
| Tastypie `/api/thesaurus/keywords/`; Dynamic REST `/api/v2/tkeywords/` | `/api/v4/thesaurus-keywords/` | `id`, `about`, `alt_label`, thesaurus identifier, localized label and i18n → same ID and `about`, `alt-label`, `label`, `label-id`, `image`, `thesaurus-identifier`, `thesaurus-title`, `thesaurus-uri`, `i18n`, `count` | MapStore uses v4 metadata options for autocomplete. Localized labels follow active Django language, falling back to `alt_label`. Other callers must adapt to the JSON:API shape. |
| Tastypie `/api/groupcategory/` | `/api/v4/group-categories/` | `id`, `name`, `slug`, `description`, `member_count`, `resource_counts`, `detail_url` → same category IDs, `group-count`, `resource-counts`, and `detail-url` | GET list/detail includes visible `group-count` (the legacy `member_count` is a count of groups, not people), permission-filtered per-type `resource-counts`, and `detail-url`; GeoApp subtypes roll up into `geoapp` and services have a separate `service` bucket. Private groups and resources follow GeoNode visibility. |
| Resource serializer/autocomplete license options | `/api/v4/licenses/` | `identifier`, `name`, `name_long`, `abbreviation`, `description`, `url` | GET list/detail is implemented. MapStore uses the `metadata/options/licenses/` projection for autocomplete; long license text stays outside list responses. |
| Resource serializer metadata code lists | `/api/v4/restriction-code-types/`, `/spatial-representation-types/` | `identifier`, `description`, `gn_description`, `is_choice` → kebab-case equivalent names | Initial GET list/detail implemented for metadata forms; not standalone Tastypie/DREST routes in the audited route table. |

## Corrections made during comparison

1. Categories and regions can use Dynamic REST's `with_resources` filter.
   V4 implements it against resources the caller can see, instead of using a
   raw relation-exists check that could disclose private associations.
2. Keyword lists use GeoNode's visible-resource tree, including tagged nested
   nodes while omitting unused system terms. Their counts are computed from
   visible resources and can be further scoped with `resource-type` and
   `resource-title`; `with-resources` filters the resulting association set.
3. Thesaurus labels were localized by serializer logic. V4 keeps that behavior
   and prefetches labels to avoid a query per keyword.
4. Catalog endpoints are installed as a root-mount plugin and are ordered
   after named-prefix plugins. This keeps `/categories/` and `/groups/` at
   stable v4 paths without a shared mutable router.

## Scope not covered by this package

Group-category reads and visibility-aware counts are implemented.
MapStore's category, region, keyword, thesaurus-option and group-category
consumers have moved to v4 and are covered by client contract fixtures. The
live configured provider and user-permission behavior still needs runtime
verification. This module does not replace
Tastypie `/api/styles/`, `/api/owners/`, or `/api/profiles/` (the people package
has the initial owner/profile projection). It also does not replace the
`/api/v2/groups`, resource mutations, user actions, assets, harvesting,
metadata, facets, management-command, execution, upload-limit, or userinfo
surfaces. Each is tracked in the migration register.

## Verification record

- Python source compilation and the overlay routing patch check pass.
- Synthetic v4 tests cover query validation, shared paging/filter schema and
  resource serialization. Full Django endpoint tests run in GitHub Actions;
  the local workspace has no Django runtime, so no local endpoint request is
  claimed.
- MapStore unit tests assert its v4 request and response adapter contracts.
