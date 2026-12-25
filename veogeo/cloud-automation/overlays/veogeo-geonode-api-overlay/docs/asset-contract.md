# Asset response contract

The v4 asset endpoints use JSON:API resource objects. The legacy `/api/v2/`
asset detail uses Dynamic REST's `asset` envelope and sideloads the owner under
`users`; that envelope is not reproduced in v4.

For `/api/v4/assets/{id}/`:

- `attributes.type` is the asset's content type, such as `pdf`.
- `attributes.asset-type` is the concrete GeoNode model class, such as
  `LocalAsset`. It is more specific than the legacy base-class projection.
- `relationships.owner.data` identifies the owner. When the users plugin is
  installed, `relationships.owner.links.related` points to
  `/api/v4/users/{owner-id}/`, where the permission-filtered user document can
  be read.
- `links.download` and `links.link` are the client-facing file URLs. The
  backend storage location is intentionally omitted; storage references can
  vary by deployment and are not public file URLs.
- `attributes.deletable` describes whether GeoNode considers the asset
  protected. It does not grant permission to delete it.

Use `/api/v4/resources/{resource-id}/assets/` to list assets attached to a
resource. That response includes the resource relationship and applies the
resource's visibility and write permissions.

The API v4 source audit found no other asset-style storage-location attribute.
Execution records are a separate, authenticated owner-scoped status contract;
their task input/output values and logs are intentionally available to the
task owner and superusers. User email remains limited to the user themself,
staff, or superusers; group email is the group's contact field.
