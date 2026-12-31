# Facets API v4 contract

The installed GeoNode `FACET_PROVIDERS` remain the extension mechanism; v4
adapts their results without depending on the old Dynamic REST resource
viewset. The v4 query filters are applied through the canonical resource
filtering and permission scope.

| Route | Behavior |
| --- | --- |
| `GET /api/v4/facets/` | Lists configured facet providers. `include-topics=true` adds the first topic page; `include-config=true` exposes provider config; `include-links=true` adds links to each facet. |
| `GET /api/v4/facets/{name}/` | Returns one facet's topic page, counts, labels, and provider metadata. |

Detail query parameters are `page[number]` (one-based), `page[size]` (default
25, maximum 100), `lang`, repeated `key`, `topic-contains`, and
`include-config`. Resource filters use the canonical v4 `filter[field]=value`
syntax; existing Dynamic REST `filter{field.in}` parameters are not accepted.
`/facets/schema/` and OpenAPI expose the resource filter set used by facet topic
queries. The collection accepts those filters only when `include-topics=true`,
and detail topic pages report one-based page numbers.
Facet responses use a JSON:API resource envelope (`type: facets`, `id` equal to
the provider name); provider metadata stays in `attributes`, while the topic
page and optional provider configuration are in `meta`.

The provider implementations still own facet semantics and counts. The plugin
does not remove or modify them. A full GeoNode runtime must verify every
configured provider, custom provider, and cross-facet filter before clients
cut over.
