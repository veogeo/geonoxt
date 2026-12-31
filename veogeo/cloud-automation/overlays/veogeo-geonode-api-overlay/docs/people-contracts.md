# People API contracts: profiles, owners, and users

This comparison uses GeoNoXT commit
`3e6ffa003a21b340809e6723754f3655d605018e`. The records represent the same
local user table but do not have the same visibility, fields, or operations.

## Old surfaces

| Old route | Contract | Authorization and privacy |
| --- | --- | --- |
| Tastypie `/api/profiles/` | Read-only user profile collection. Filters include username, group slug, and legacy `name__icontains`; output includes profile URL, avatar, resource counts, current-user marker and organization. | `GeoNodePeopleAuthorization` returns no profiles to anonymous requests. Authenticated lists are restricted to `get_available_users`. Email is returned only to superusers; response trimming exposes selected profile fields to self/staff and a smaller public-visible projection to peers. |
| Tastypie `/api/owners/` | Read-only, lighter owner projection with resource `count`, full name, avatar-related values, and username filter. | Uses `get_available_users` for non-superusers. Other users are reduced to ID and username. Email is returned only to superusers. Count is based on resources visible to the requester. |
| Dynamic REST `/api/v2/owners/` | Read-only list/detail using `OwnerSerializer`: PK, username, first/last name, avatar, permissions, and visible-resource count. | `AllowAny`; queryset is owners of resources returned by `get_resources_with_perms`. This does not use the Tastypie `get_available_users` filter. |
| Dynamic REST `/api/v2/users/` | GET/POST/PATCH/DELETE with username, first/last name, avatar, permissions, staff/superuser flags, email, and link. Actions: resources, groups, remove-from-group-manager, transfer-resources. | Requires authentication; user list is `get_available_users`; object operations are owner/admin checked. Serializer suppresses `perms` for peers but currently leaves email present, which conflicts with the more restrictive Tastypie projections. Some actions mutate memberships, ownership, or user records. |

## V4 mapping implemented

One JSON:API resource type, `users`, is exposed at `/api/v4/users/` and
`/api/v4/users/{local-user-pk}/`.

The collection supports `GET` and `POST`; detail supports `GET`, `PATCH`, and
`DELETE`. Unsupported verbs return `405` and are excluded from OpenAPI. The
shared serializer implementation uses route-specific views so methods that
require a user ID cannot be accidentally exposed on the collection URL.

| V4 attribute/filter | Old field or behavior | Notes |
| --- | --- | --- |
| `id` | Tastypie/Dynamic REST PK | String form of the local user PK; never use username or email as identity. |
| `username`, `first-name`, `last-name`, `full-name` | Profile/owner projections | Visible according to the selected queryset. |
| `avatar-url`, `profile-url` | `avatar`, `avatar_100`, `profile_detail_url`, owner avatar | Canonicalized attribute names. |
| `current-user` | Tastypie `current_user` | Computed for the requester. |
| `resource-count`, `dataset-count`, `map-count`, `document-count`, `geoapp-count`, `service-count` | Tastypie owner count and profile resource counts; Dynamic REST owner `count` | Aggregated over GeoNode resources visible to the requester. Service rows are counted separately and never folded into GeoApps. |
| `email` | Tastypie email and Dynamic REST email | V4 returns it only to the user themself or staff/superusers. This intentionally closes the Dynamic REST peer-email leak and is more useful than Tastypie's superuser-only rule. |
| `is-staff`, `is-superuser` | Dynamic REST admin flags | Returned only to staff/superusers. |
| `filter[owners-only]=true` | Owners collections | Restricts to owners of resources visible to the requester; anonymous callers are always restricted to this scope. |
| `filter[owners-only]=false` | Profile/user list | Authenticated callers get the `get_available_users` scope; anonymous callers cannot widen their scope with this filter. |
| `filter[username]`, `filter[group]`, `filter[search]` | Legacy username/group/name filters and Dynamic REST search | `filter[group]` uses GroupProfile slug; `search` covers username and first/last name. |
| `filter[ids]`, `filter[exclude-ids]` | User ID inclusion/exclusion | Positive local-user IDs, comma-separated for the list filters. |
| `filter[owners-only]` | Owners collection scope | `true` restricts users to owners of resources visible to the caller; `false` uses the authenticated profile scope. Anonymous requests remain owner-scoped. |
| `filter[is-superuser]` | Admin user listing | Strict boolean filter. The `is-superuser` attribute remains private to staff/superusers. |
| `filter[resource-type]`, `filter[resource-title]` | Legacy `type` and `title__icontains` count options | They constrain visible-resource counts and, with `owners-only=true`, owner membership. Supported kinds are dataset/map/document/geoapp/service; `layer` is a dataset alias. |
| `GET /users/{id}/resources/`, `GET /users/{id}/groups/` | Dynamic REST user detail actions | Implemented as authenticated read-only subresources; resources are permission-filtered for both target and requester, groups are intersected with the requester's visible groups. |
| `POST /users/{id}/actions/remove-group-manager/` | Dynamic REST `remove_from_group_manager` | Staff-only; accepts canonical GroupProfile IDs or `all`; demotion uses `GroupProfile.demote()` inside a transaction. |
| `POST /users/{id}/actions/transfer-resources/` | Dynamic REST `transfer_resources` | Staff-only; accepts local user IDs and optional resource IDs; transfer uses GeoNode's resource manager inside a transaction. Staff can transfer only from the selected user; superusers may select another source. |
| `POST /users/`, `PATCH /users/{id}/`, `DELETE /users/{id}/` | Dynamic REST account CRUD | Staff create; owner/admin patch and delete; password validators and GeoNode deletion rules apply. Only superusers can grant staff/superuser flags. |
| `GET /userinfo/` | DRF `/api/v2/userinfo/` | `/api/v4/userinfo/` returns identity, canonical group slugs, and permissions; authenticated and `no-store`; deliberately omits the old `access_token` response field. |

The two management actions use explicit JSON:API payloads. Demote selected
groups with `data.type = "user-group-manager-removals"` and
`data.attributes.groups = ["<GroupProfile-id>"]`; set `all: true` instead to
demote the target user from every group they manage. Ownership transfer uses
`data.type = "resource-ownership-transfer"`, required `new-owner`, optional
`current-owner` (defaults to the user in the URL), and optional `resources`
(resource IDs; omit to transfer all resources from that owner). The old v2
action accepted backing auth.Group IDs for demotion; clients must resolve them
to canonical GroupProfile IDs before using v4.

Anonymous requests see owners of resources they can view, matching the legacy
`/api/v2/owners/` collection. `API_LOCKDOWN` does not silently empty this
public owner projection. The consolidated `/api/v4/users/` returns that owner
scope to anonymous callers even though legacy `/api/v2/users/` requires login;
clients requiring the old users collection must authenticate. Authenticated
requests default to the profile scope
`get_available_users`; clients can request `filter[owners-only]=true` to use
the owner scope. This is the v4 consolidation rule for the old route
differences.

The users contract exposes only identity, group, owner-scope, and related
resource-count filters. The collection discovery schema and OpenAPI share the
same complete filter set, including `exclude-ids` and `is-superuser`. Collection
filters and page/sort controls are not accepted on `/users/{id}/`; that route is
a single profile resource.

## Still pending before cutover

- Runtime permission-claim parity for userinfo, plus migration of clients that
  currently expect the old `access_token` field.
- Consumer changes for both old owner URLs and profile/user URLs.
- Comparison of avatar URL and profile links under the deployed URL prefixes.

No user-management old route is removed by this implementation. Account and
action writes are additive; they still require full GeoNode integration checks
and consumer migration before any legacy endpoint can be retired.
