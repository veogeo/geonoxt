# Harvesting API v4 contract

Compared with GeoNoXT `3e6ffa003a21b340809e6723754f3655d605018e`.

## Canonical routes

| v4 route | Methods | Contract |
| --- | --- | --- |
| `/api/v4/harvesters/` | GET, POST | Paginated collection and superuser-only creation. |
| `/api/v4/harvesters/{id}/` | GET, PUT, PATCH, DELETE | Retrieve, update, or delete one harvester. |
| `/api/v4/harvesters/{id}/harvestable-resources/` | GET, PATCH | Paginated discovery results; PATCH atomically changes selection by public `unique_identifier`. |
| `/api/v4/harvesting-sessions/` | GET | Paginated session history; accepts `filter[harvester]` and `sort`. |
| `/api/v4/harvesting-sessions/{id}/` | GET | Session status and progress. |

Harvester and harvestable-resource routes require an authenticated superuser.
Session list and detail GET are public like the old read-only session view.
`/harvesters/schema/` and `/harvesting-sessions/schema/` publish the same
collection filters as OpenAPI and runtime validation. Harvester and session
detail routes reject collection filters, sorting, and pagination.
Anonymous session attributes are limited to the six fields of the legacy
brief serializer: ID, started, updated, ended, total records and records done.
Superusers additionally receive status, session type and the harvester
relationship. No session write route is exposed.

Harvester and session identifiers are local database IDs. Harvestable-resource
IDs are their stable remote `unique_identifier` strings; v4 does not expose the
internal row primary key. The harvester owner uses a JSON:API `default-owner`
relationship to the canonical v4 `users` resource. The response uses a common
JSON:API envelope; the old Dynamic REST envelope and `page_size` parameter are
not retained. Use `page[number]` and `page[size]` (one-based, default 25,
maximum 100), matching the other paginated JSON:API collections.

Legacy session lists accept Dynamic REST `sort[]=started` or
`sort[]=-started`. V4 maps these to JSON:API `sort=started` and
`sort=-started`; comma-separated fields may also sort by `id`, `updated`,
`ended`, `total-records-to-process`, and `records-done`. Unknown fields return
400; `filter[harvester]` requires a positive integer and returns 400 otherwise.
V4 adds the ID as a tie breaker so pages stay stable. The legacy
queryset does not declare a default order, while v4 defaults to most recent
first (`-started,-id`). Clients must request an explicit sort when comparing
or relying on page order. The original v2 route is unchanged.

## Writes and asynchronous work

Harvester create/update accepts JSON:API resource type `harvesters`; mutable
fields use kebab-case attributes. `default-owner` is a `users` relationship.
Worker configuration is validated by GeoNode's configured worker schema and
model validation. A worker type/configuration change clears stale discovery
rows and creates a discovery session after the database transaction commits.
Configuration cannot be changed in the same request as a status transition.

Setting `attributes.status` on PATCH to one of GeoNode's explicit action
states (`updating-harvestable-resources`, `harvesting-resources`, or
`checking-availability`) requests that operation. `ready` and other internal
or abort states are server-managed. Existing GeoNode task dispatch and session
models remain responsible for execution and progress; v4 does not invoke
Dynamic REST serializers or routers.

Harvestable-resource batch PATCH accepts `data` as an array of
`harvestable-resources`, each with its stable identifier in `id` and a boolean
`attributes.should-be-harvested`. The entire batch is validated and committed
atomically. Unknown IDs, duplicates, attempts to change server-owned fields,
and malformed booleans fail without partial updates.

## Legacy mapping and verification

| Old API | v4 | State |
| --- | --- | --- |
| `/api/v2/harvesters/` list/detail/create/update/delete | `/api/v4/harvesters/` | CRUD implemented; worker validation preserved; full task/transaction verification pending. |
| `/api/v2/harvesters/{id}/harvestable-resources/` GET/PATCH list | Same nested path | Implemented; IDs remain stable remote identifiers; batch selection is atomic. |
| `/api/v2/harvesting-sessions/` list/detail | `/api/v4/harvesting-sessions/` | Public read implemented with the same brief fields for anonymous clients; admin detail projection remains available to superusers. |

No old route is disabled. Validate Celery/task dispatch, worker plugins,
orphan-resource deletion behavior, and session progress in a running GeoNode
deployment before moving clients or considering route retirement.
