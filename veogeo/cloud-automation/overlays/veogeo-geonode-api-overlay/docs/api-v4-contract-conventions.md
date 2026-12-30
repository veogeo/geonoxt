# API v4 contract conventions

This page defines the shared wire conventions for the first-party GeoNoXT API
at `/api/v4/`. The generated `/api/v4/openapi.json` and each collection schema
are the endpoint-by-endpoint source of truth for supported filters, sorts,
attributes, relationships, and methods. Domain-specific behavior is described
in the linked contract pages below.

## Versioned resource collections

Resource, catalog, group, user, asset, style, facet, execution,
harvesting, upload-setting, and metadata-option collections use one-based
`page[number]` and bounded `page[size]` pagination. JSON:API collections default
to 25 rows and accept 1–100. They return `data`, `links` (`self`, `first`,
`last`, and nullable `prev`/`next`) and `meta.page` (`number`, `size`, `total`,
`pages`). Detail resources keep the same JSON:API `data` envelope. Errors use
the JSON:API `errors` array; successful deletes with no representation return
204.

Query conventions are shared:

| Purpose | Canonical form | Rule |
| --- | --- | --- |
| Filtering | `filter[field]=value` | Filters are endpoint-specific and listed in OpenAPI. Unknown or malformed filter names fail with 400; they never silently widen a query. |
| Sorting | `sort=field,-other` | Comma-separated, endpoint allow-listed fields; `-` means descending. Empty, duplicate, and unsupported field names fail with 400. |
| Pagination | `page[number]=1&page[size]=25` | One-based page number; page size 1–100; duplicate, non-decimal, zero, and out-of-range values fail with 400. The shared parser applies the same validation to every JSON:API collection. Stable ID tie-breaking is used where a collection sorts rows. |
| Sparse resource fields | `fields[resources]=title,owner` | Supported on resource projections and documented resource relationships. |
| Relationship expansion | `include=owner,category,executions` | Supported on resource projections. The relationship linkage remains present and the expanded objects are in `included`. `executions` returns only unfinished requests owned by the authenticated caller. |
| Named projection | `preset=basic` | Supported on resources where documented; explicit fields take precedence. |
| Boolean filters | `filter[field]=true` or `false` | Case-insensitive `true`/`false`; other spellings fail with 400. `filter[metadata-only]` is the documented string-valued exception: it accepts `true`, `false`, or `any`. |
| Multiple values | comma-separated values in one `filter[...]` | The endpoint schema documents which filters accept multiple values. Empty tokens and invalid identifiers fail with 400. |

`filter[search]` is the common free-text filter where a collection supports
search. Metadata autocomplete additionally accepts its established `q` alias
because the configured GeoNode form schema uses Select2's `q` request key; the
two names share the same search behavior. The metadata option response is
always JSON:API.

Resource IDs in JSON:API `data.id` and relationship linkage are strings.
Resource group relationships, permission grants, and group APIs use
`GroupProfile` IDs; only the resource manager boundary translates to the
backing Django `auth.Group` ID. Errors, content type, and status codes are
documented by the relevant OpenAPI operation.

## Explicit protocol exceptions

These routes are part of the v4 URL tree but are not JSON:API resource
collections because they serve protocol-specific consumers:

| Route family | Contract |
| --- | --- |
| `/identity/*` | Restricted machine-to-machine response shapes used by role synchronization and token checks. `identity/users/` accepts canonical `page[number]`/`page[size]` plus the historical `page` alias. It stays non-JSON:API for consumer compatibility. |
| `/userinfo/`, `/oidc/config/`, `/o/*` | OAuth/OIDC protocol documents or public client configuration; use the media types and schemas shown in OpenAPI. |
| `/assets/{id}/download/`, `/assets/{id}/link/`, `/resources/{id}/iso-metadata/` | Binary or XML downloads; they use their declared media types and do not return JSON:API envelopes. |
| `/metadata/form-schema/` and `/metadata/instances/{id}/` | JSON Schema and schema-instance documents, not resource collections. Sparse-field CRUD remains JSON:API. |
| `/uploads/upload/` | Handler-specific multipart or JSON import request. It returns a JSON:API execution resource. |
| `/executions/{id}/status/` | Execution status resource, with the same JSON:API `data` envelope as the execution collection. |

Other collection and resource actions follow the shared JSON:API conventions.
The non-JSON:API `/identity/users/` protocol collection is an explicit paging
exception: it defaults to 100 rows and keeps its historical `page` alias.

## Endpoint contracts

| Contract | Scope |
| --- | --- |
| [Resource API](resource-contracts.md) | Resources, typed projections, metadata edits, relationships, permissions, assets, thumbnails, configuration, timeseries, imports, and copy. |
| [Catalog API](catalog-contracts.md) | Categories, keywords, regions, licenses, and related code lists. |
| [Group API](groups-contract.md) | Groups, group categories, visibility, membership, and resource counts. |
| [People API](people-contracts.md) | Users, profiles, and user relationships. |
| [Metadata API](metadata-contracts.md) | Schemas, instances, sparse values, and autocomplete options. |
| [Asset API](asset-contracts.md) | Standalone asset collection, mutation, and file delivery. |
| [Facet API](facets-contract.md) | Search facets and configured facet data. |
| [Execution API](execution-contracts.md) | Execution requests, status, and filters. |
| [Harvesting API](harvesting-contracts.md) | Harvesters, sessions, and harvestable resources. |
| [Upload settings](upload-settings-contracts.md) | Upload limits and validation settings. |
| [Styles API](styles-contract.md) | Dataset styles and representations. |
| [Identity service](identity-service-contract.md) | Restricted machine-to-machine identity routes. |
| [Operations API](operations-contract.md) | Administrative job operations. |

## Client migration rule

The first-party MapStore adapter translates the normalized JSON:API contract
to the legacy MapStore resource shape at the UI boundary. Active first-party
calls use `/api/v4/`; the v2 module remains only as a compatibility surface for
external or unported callers. It is not a fallback used by the migrated UI.
When changing a serializer, update the OpenAPI schema, contract page, client
adapter, and corresponding API and client tests together.
