# Execution API v4 contract

The package exposes execution records at `/api/v4/executions/` and
`/api/v4/executions/{exec-id}/`. A status-compatible alias is available at
`/api/v4/executions/{exec-id}/status/`.

| Legacy surface | V4 behavior |
| --- | --- |
| Dynamic REST `/api/v2/executionrequest/` | Authenticated, paginated records belonging to the caller |
| Dynamic REST execution detail/delete | Retrieve or delete the caller's record; superusers may inspect another user's record |
| `/api/v2/resource-service/execution-status/{id}` | Owner/superuser-only status retrieval with the execution state and payload |

The JSON:API representation includes execution ID, state, action, function,
timestamps, input/output payloads, resource ID, progress step, log, name, task
status, and a local user relationship. Creation remains an internal operation
of the resource/import services; this API does not let clients invent or start
arbitrary execution records.

The collection accepts the shared `page[number]`/`page[size]` contract and
these documented filters and sorts:

| Parameter | Meaning |
| --- | --- |
| `filter[resource]` | Positive numeric GeoNode resource ID |
| `filter[action]` | One action or a comma-separated list, such as `replace,upsert` |
| `sort` | Comma-separated allow-list: `action`, `created`, `finished`, `function-name`, `last-updated`, `status`; prefix `-` for descending |

The default order is `-created`; `exec_id` is appended as a stable tie-breaker.
Unknown filters, malformed IDs, empty action tokens, duplicate sort fields,
and unsupported sort names return the shared JSON:API 400 error envelope.
The same filter set is exposed by `/executions/schema/` and OpenAPI; detail and
status routes accept no collection filters, sorting, or pagination.
All collection results remain scoped to the authenticated caller. The
first-party operation panel passes its configured legacy filter spellings
through the client adapter, which maps `filter{action}`, `filter{action.in}`,
and `filter{geonode_resource}` to these canonical names.

Deletion returns 204 and is scoped to the record owner or a superuser. The old
serializer may expose additional fields as the model evolves; compare the
source serializer whenever the pinned GeoNode revision changes. Do not expose
execution status by guessing IDs: every detail lookup is owner-scoped, with a
specific superuser exception.

Synthetic request tests cover the owner-scoped collection, multi-action and
resource filters, the client's `sort=-created` request, JSON:API serialization,
and the read-only status alias. The complete contract suite runs inside the
GeoNode image in GitHub Actions; a local checkout without the GeoNode Django
runtime cannot execute those request tests.
