# Harvesting API v4 contract

Compared with GeoNoXT `3e6ffa003a21b340809e6723754f3655d605018e`.

## Canonical routes

| v4 route | Methods | Contract |
| --- | --- | --- |
| `/api/v4/harvesters/` | GET, POST | Paginated collection and superuser-only creation. |
| `/api/v4/harvesters/{id}/` | GET, PUT, PATCH, DELETE | Retrieve, update, or delete one harvester. |
| `/api/v4/harvesters/{id}/harvestable-resources/` | GET, PATCH | Paginated discovery results; PATCH atomically changes selection by public `unique_identifier`. |
| `/api/v4/harvesting-sessions/` | GET | Paginated session history; accepts `filter[harvester]`. |
| `/api/v4/harvesting-sessions/{id}/` | GET | Session status and progress. |

Every route requires an authenticated superuser, matching the harvester and
harvestable-resource viewsets. The old session view was less restrictive; v4
keeps operational status behind the same administrative boundary as its
harvester configuration.

Harvester and session identifiers are local database IDs. Harvestable-resource
IDs are their stable remote `unique_identifier` strings; v4 does not expose the
internal row primary key. The harvester owner uses a JSON:API `default-owner`
relationship to the canonical v4 `users` resource. The response uses a common
JSON:API envelope; the old Dynamic REST envelope and `page_size` parameter are
not retained. Use `page[number]` and `page[size]` (maximum 100).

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
| `/api/v2/harvesting-sessions/` list/detail | `/api/v4/harvesting-sessions/` | Read implemented; now superuser-only. |

No old route is disabled. Validate Celery/task dispatch, worker plugins,
orphan-resource deletion behavior, and session progress in a running GeoNode
deployment before moving clients or considering route retirement.
