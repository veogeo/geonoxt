# Asset API v4 contract

The asset plugin replaces the read and download/link portions of the v2 asset
router under `/api/v4/assets/`.

| Route | V4 behavior |
| --- | --- |
| `GET /assets/` | Authenticated users list their assets; superusers list all assets. Anonymous users receive an empty collection. Supports `filter[ids]`, `filter[title]`, and exact `filter[type]`, plus bounded pagination. These filters are published by `/assets/schema/` and OpenAPI. |
| `GET /assets/{id}/` | Calls GeoNode's `permissions_registry.user_has_asset_perm()` for the asset before returning it. |
| `GET /assets/{id}/download/{path?}` | Uses `get_perms_response()` and the registered asset handler's download response in attachment mode. |
| `GET /assets/{id}/link/{path?}` | Uses the same permission and handler path in inline/link mode. |
| `PATCH /assets/{id}/` | Changes title, description, or asset type after GeoNode's asset permission check. |
| `PUT /assets/{id}/` | Replaces title, description, and asset type; owner and concrete storage fields are immutable. |
| `DELETE /assets/{id}/` | Checks GeoNode's asset permission and protected-title policy, then invokes model deletion signals that call the registered storage handler. |

The representation includes the asset ID, title, description, type, concrete
asset class, creation time, deletability, local-asset location when present,
and an owner relationship. Handler output remains a streamed/file response,
not JSON:API; the collection/detail resources use JSON:API.

Asset mutations are limited to metadata fields and handler-backed deletion.
The resource-scoped upload, link, and unlink workflows remain separate
operations because they require file validation and resource permissions.

Collection filters and pagination apply to `GET /assets/` only. Asset detail,
download, and link routes reject collection query parameters.

Static Python and host checks pass. Full permission and storage-handler tests
must run with GeoNode's installed applications and configured storage.
