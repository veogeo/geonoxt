# GeoNoXT GeoNode overlay

This directory keeps GeoNoXT-specific code and integration changes outside
the GeoNode source tree. The patch is applied to a generated copy of `HEAD`
under the ignored `veogeo/target/reimplementation/source` directory. Django and
Celery mount that copy, leaving the checked-out upstream files untouched. If
an upstream update makes the patch stop applying, materialization stops before
replacing the current generated source.

## Contents

- `src/geonoxt/`: installable Cloud authentication, token/session, ACL, and
  management-command implementation.
- `src/geonoxt/gsxt_rest.py`, `urls_gsxt_overlay.py`, and
  `settings_gsxt_overlay.py`: the dataset-authorized GeoServer REST and PDF
  gateway, plus an authenticated read-only SLDService capabilities route.
  This GeoNode-specific gateway stays here. The GeoServer Cloud checkout owns
  the generic SLDService registration module; GeoNode Compose only builds and
  mounts that module for the local stack.
- `src/docker/`: isolated GeoServer Cloud service-discovery, ACL, WPS, GWC,
  and Nginx configuration mounted by the local Cloud stack.
- `src/docker/noxt_cloud_test_state.py`, `src/docker/noxt_seed_cloud_demo.py`,
  and `src/seed-cloud-demo.sh`: optional clean-state checks and demo seeding.
- `patches/geonode-cloud-overlay.patch`: settings, authentication/ACL adapters,
  test coverage, Docker Compose/runtime configuration, and related project
  integration changes.
- `patches/geonode-cog-publication.patch`: ordered after the Taskferry upload
  patch, this adds verified COG conversion/publication for GCS-backed GeoTIFFs
  while preserving Django-owned objects during GeoServer replacement.
- `patches/geonode-thumbnail-storage-delivery.patch`: stores generated
  thumbnails through the configured Django `media` storage and exposes them
  through the permission-checked GeoNoXT route. It avoids GCS URL signing with
  Cloud Run workload identity, preserves the previous thumbnail on write
  failure, and makes regeneration report success only after persistence. It
  applies after `geonode-cloud-overlay.patch` to the GeoNode source pinned by
  `environment.lock.json`; verify with focused API regression coverage and
  authenticated Cloud Run thumbnail regeneration.
- `apply-overlay.sh`: builds the isolated GeoNode source tree from `HEAD`, the
  integration patch, and the files under `src/`. It leaves the source checkout
  untouched and can be run again safely.

## Build or run the Cloud stack

From the repository root on `cn-vg`, run:

```sh
./veogeo/apply-overlay.sh
```

The launcher generates the patched source tree and mounts it into Django and
Celery. The overlay includes the PGConfig-backed GeoServer Cloud configuration
and keeps demo seeding opt-in through `seed-cloud-demo.sh`.

Keep GeoNode-specific changes in this directory: `src/` for new or replaced
modules and `patches/geonode-cloud-overlay.patch` for integrations that must
modify upstream extension points. The patch is generated against `HEAD`; review
its changes whenever the upstream base is updated.

## GroupProfile and Django auth.Group

`GroupProfile` is GeoNode's group entity. Its one-to-one `group` relation points
to Django's `auth.Group`, which Django uses for membership and permissions.
The `GroupProfile` primary key is the group ID for APIs and task payloads.
The related `auth.Group` ID is internal and must be resolved through the
foreign-key relation.

The Tastypie `/api/groups/` route returns `auth.Group` IDs. Tastypie
`/api/group_profile/`, Dynamic REST `/api/v2/groups/`, and API v4 use
`GroupProfile` IDs. To migrate an ID from `/api/groups/`, look up
`GroupProfile.objects.get(group_id=legacy_id)`. Do not infer the relationship
from matching names or pass the legacy ID directly to v4.

The overlay makes `GroupProfile.save()` update its existing Django group
through the stored relation in one transaction. It makes deletion operate on
that related group, preserving Django's cascade and GeoNode's protection for
the `anonymous` group. Membership changes still go through `GroupMember` so
GeoNode permission updates and cache invalidation run.

Asynchronous tasks that identify a GeoNode group carry the `GroupProfile` ID.
They use `profile.group` only when calling Django authorization APIs. Dispatch
follow-up work with `transaction.on_commit()` after database changes commit.
