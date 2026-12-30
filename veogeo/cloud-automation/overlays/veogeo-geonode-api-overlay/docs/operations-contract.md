# Optional operations API

Install `veogeo-geonode-api-operations` and add
`veogeo_geonode_api_operations.apps.VeoGeoGeoNodeApiOperationsConfig` to
`INSTALLED_APPS` alongside the v4 host. The host discovers the plugin under
`/api/v4/management/`. All operations require an active superuser. The module
uses GeoNode's existing job table and management command worker queue.

Configure named operations in the server settings. The default is an empty
configuration. For example:

```python
VEOGEO_API_V4_OPERATIONS = {
    "health-check": {
        "command": "ping_mngmt_commands_http",
        "label": "Check management command worker",
        "args": [],
        "kwargs": {},
    },
}
```

| Legacy operation | v4 operation |
| --- | --- |
| Discover commands or get help | `GET /management/commands/` or `GET /management/commands/{name}/` returns configured operation keys and labels. |
| Create a job on the collection or on a command | `POST /management/jobs/` accepts a JSON:API `management-jobs` document with `attributes.command` (the configured operation key) and optional boolean `autostart`, default true. |
| List and retrieve jobs | `GET /management/jobs/` and `GET /management/jobs/{id}/`. |
| Check worker state | `GET /management/jobs/{id}/status/` returns the job and its worker status when available. |
| Start or stop a job | `POST /management/jobs/{id}/start/` or `POST /management/jobs/{id}/stop/`, restricted to the caller's jobs matching the current configuration. Returns `202` when accepted. |

The jobs collection uses `filter[command]` and the shared JSON:API pagination
contract: one-based `page[number]`, `page[size]` default 25 and maximum 100.
Responses include `links` and `meta.page` with number, size, total and pages.

The client never sends command-line arguments. The configured values are copied
to the job record on creation. The API does not expose arguments, command
output, tracebacks, or worker identity. Starting a job locks the record and
dispatches after commit. The stop endpoint requests termination of a running
task through the existing GeoNode helper; poll status to observe the result.
