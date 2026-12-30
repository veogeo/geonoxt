# GeoServer identity service

The identity plugin exposes a restricted service interface under
`/api/v4/identity/` alongside the caller's `/api/v4/userinfo/`.

| Legacy endpoint | v4 route | Response and differences |
| --- | --- | --- |
| `GET /api/roles` | `GET /identity/roles/` | `{"groups":[...]}` as expected by the GeoServer roles service. Values are authorization role names. |
| `GET /api/adminRole` | `GET /identity/admin-role/` | `{"adminRole":"admin"}`. |
| `GET /api/users/{username-or-email}` | `GET /identity/users/{identifier}/` | Same `users[].username` and `users[].groups` shape; active users only. The collection accepts canonical `page[number]`/`page[size]` parameters (size defaults to 100, max 100; page number max 1,000,000) and retains `page` as a deprecated alias for the page number. Both forms require one ASCII decimal value and reject repeated keys. |
| `POST /api/o/v4/tokeninfo` | `POST /identity/token-info/` | Form or JSON body with `token`. Unknown, expired, or inactive tokens return `{"active":false}`. Active local OAuth tokens return subject, scope, expiry, client and role claims, without echoing the access token. |

Each route requires an active Django superuser or a service key configured
with `VEOGEO_API_V4_IDENTITY_SERVICE_KEY`, sent through
`X-GeoNode-Identity-Key`. Responses are not cached. The protocol-specific
role strings are independent of the public `GroupProfile` IDs used for
group resources and sharing grants. The token check is for GeoNode's
own access tokens. For externally issued OIDC tokens, configure verification
against the issuing provider. The service adapter and the configured
GeoServer REST and Cloud clients still need deployment verification.
