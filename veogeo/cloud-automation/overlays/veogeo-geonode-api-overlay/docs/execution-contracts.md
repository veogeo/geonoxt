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

Deletion returns 204 and is scoped to the record owner or a superuser. The old
serializer may expose additional fields as the model evolves; compare the
source serializer whenever the pinned GeoNode revision changes. Do not expose
execution status by guessing IDs: every detail lookup is owner-scoped, with a
specific superuser exception.

Verification so far is static Python parsing only. Request-level authorization
and serialization checks require the GeoNode Django runtime.
