# GeoNode groups: v4 contract

## Canonical resource

Expose one JSON:API resource type, `groups`, backed by
`geonode.groups.models.GroupProfile`.

`GroupProfile.group` is a one-to-one `django.contrib.auth.models.Group` used by Django
and GeoNode authorization. Do not expose that backing model as another v4
resource and do not let API clients write it directly. The legacy Tastypie
`groups` resource (backing `auth.Group`) and `group_profile` resource
(`GroupProfile`) map to the same canonical v4 resource.

JSON:API `id` is the string form of the `GroupProfile` primary key. `slug` is
the public, unique group key and is exposed as an attribute. Never treat the
old `auth.Group` primary key, its `name`, the `GroupProfile` primary key, and its
`slug` as interchangeable. Migration code must resolve each legacy
identifier through the one-to-one relation and reject ambiguous or orphaned
records for operator review.

Categories are a JSON:API relationship with IDs linking to
`group-categories`. Group keywords use Taggit's separate flat tag model, so
the v4 group contract keeps them as an attribute list of names instead of
pretending they are the hierarchical resource keywords.

The collection accepts `filter[category]=slug`, `filter[category-ids]=1,2`,
and `filter[category-slugs]=research,climate` for category relationship
filtering. The first is an exact slug match; the other two are bounded unions
of IDs or slugs. All are ANDed with other filters and applied after the
group-visibility boundary. The Cloud Run UI overlay maps the legacy
multi-select `categories__slug__in` filter to `filter[category-slugs]`.
`filter[search]` performs a case-insensitive substring search over group title
and slug; it replaces the legacy UI's `title__icontains` and
`name__icontains` filters.

## Identity and writes

- Creation must go through `GroupProfile.save()` or an application service
  that preserves its backing `auth.Group` invariant.
- Do not use queryset `update()` for group identity fields.
- `slug` is immutable in the initial v4 contract. Changing it would rename the
  backing `auth.Group` and can affect membership and resource permissions; a
  future rename action must be explicit and transactional.
- Deletion must go through the model lifecycle and must reject deletion of the
  protected `anonymous` group.
- `categories` and `keywords` are explicit relations/attributes with validated
  input. Do not expose arbitrary nested writes.

The active GeoNoXT checkout supplies lifecycle hardening through
`veogeo/patches/geonode-cloud-overlay.patch`. The Cloud Run materializer
applies that patch as the source of truth. V4 creates a fresh authorization
group in the same transaction as the GroupProfile and joins the creator as
manager. A conflicting authorization group name fails creation.

## Visibility and permissions

The list queryset is the visibility boundary:

- Public and public-invite groups are visible according to GeoNode's current
  policy.
- Private groups are visible to members and superusers, preserving the
  current Tastypie `GroupProfileAuthorization` rule. Staff status alone does
  not grant visibility in that implementation.
- Apply the same visibility rule to detail lookup, filters, and included
  resources; do not fetch all groups and filter in Python.
- Creation and deletion require a staff or superuser account. Managers may
  `PATCH` their groups; only staff/superusers may `PUT`. All writes require an
  authenticated user, and a generic `IsAuthenticated` check alone is not
  sufficient.

The read visibility and write policy mirror the audited GeoNoXT snapshot.
Re-check this policy against the exact pinned GeoNode source before applying
the overlay to another release. Older resource authorization classes can
diverge.

Writes use JSON:API resource objects. Create accepts `title`, `description`,
`access`, optional `email` and `keywords`, and a `categories` relationship
whose IDs are GroupCategory primary keys. For a batch, send up to 25 new group
objects to `POST /api/v4/groups/bulk/`. PUT replaces those fields and clears
omitted optional relations; PATCH changes only supplied fields. Slug is
derived from the title on create, case-insensitive title/slug conflicts return
409/400 validation errors, and the creator is added as a manager through
`GroupProfile.join()` so the auth.Group and resource permission lifecycle runs.

## Membership

`GET /api/v4/groups/{id}/members/` and `.../managers/` are implemented as
read-only subresources. Both require authentication and membership in the
group as a member or manager, matching the old detail-action policy. Their
user representation uses local user IDs and withholds peer email.

Membership mutations remain separate security-sensitive operations because
`GroupMember.save()`, `delete()`, `promote()`, and
`demote()` update Django group membership, GeoNode resource permissions, and
permission caches. Do not use serializer bulk writes or direct queryset
updates for these changes.

Membership mutations are not part of generic group CRUD. If added later,
expose named actions with explicit manager checks, transaction boundaries,
audit events, and tests for resulting resource permissions. Never accept both
`members` and `managers` as unconstrained writable arrays.

## Legacy mapping

| Legacy surface | v4 destination | Migration rule |
| --- | --- | --- |
| Tastypie `group_profile` | `groups` | Resolve by `GroupProfile` ID or slug. |
| Tastypie `groups` (`auth.Group`) | `groups` | Resolve only through `GroupProfile.group`; hide the anonymous/system group. |
| v2/v3 group endpoints | `groups` | Preserve visibility and read fields; translate response and pagination shape. |
| Dynamic REST group create/update/delete | `POST /groups/`, `PATCH`/`PUT`/`DELETE /groups/{id}/` | Implemented with staff/manager authorization; `GroupProfile` ID canonical; slug rename deliberately unsupported. |
| Dynamic REST `members`, `managers` | `GET /groups/{id}/members/`, `GET /groups/{id}/managers/` | Implemented; membership-gated; no membership mutation is implied. |
| Dynamic REST `resources` | `GET /groups/{id}/resources/` | Implemented with visible-resource filtering; uses compact resource objects and bounded v4 pagination. |
| Member/manager UI actions | Dedicated membership operations | Keep out of generic group CRUD until authorization parity is proven. |

Before disabling old routes, produce a migration report for orphaned backing
groups, duplicate names/slugs, and clients that rely on either legacy ID.

## Queued resource grants

V4 stores group grants in `ExecutionRequest.input_params.permissions.groups`
keyed by `GroupProfile.pk`. The worker joins each profile to its stored
one-to-one relation. At the resource manager boundary, it supplies the
current linked authorization group name required by the existing manager.
A rename between dispatch and execution keeps the same target. A missing
profile fails the execution. Audience grants have their own payload key.

Translate Tastypie IDs using `GroupProfile.objects.get(group_id=legacy_id)`
or `GET /api/v4/groups/?filter[auth-group-ids]=10,20`. Consume the returned
`data[].id` for grants, members and group writes.
