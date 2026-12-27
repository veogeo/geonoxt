# GeoNoXT GeoNode overlay

La conciliación de `cn-vg` con GeoNode `master` de diciembre de 2026, sus
referencias y verificaciones están documentadas en
[`deployment/upstream-sync-2026-12-27.md`](deployment/upstream-sync-2026-12-27.md).

This directory keeps GeoNoXT-specific code and integration changes outside
the GeoNode source tree. The patch is applied to a generated copy of `HEAD`
under the ignored `veogeo/target/reimplementation/source` directory. Django and
Celery mount that copy, leaving the checked-out upstream files untouched. If
an upstream update makes the patch stop applying, materialization stops before
replacing the current generated source.

## Contents

- `patches/order.txt`: the complete application order for the GeoNode patches.
  The materializer checks that each patch is listed exactly once.
- `src/veogeo_geonode_storage_overlay/`: the local/Compose consumer module.
  Its import path at repository root is a compatibility symlink. The isolated
  source generator copies the real files into its build tree.
- `cloud-automation/overlays/veogeo-geonode-storages/packages/veogeo-geonode-storages/src/veogeo_geonode_storages/`:
  the maintained storage adapter. The repository-root import path is also a
  compatibility symlink. Cloud Run installs this package as a separate wheel.
- `cloud-automation/overlays/README.md`: overlay ownership and Cloud Run
  composition order.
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
- `patches/geonode-thumbnail-storage-delivery.patch`: after the cloud overlay,
  writes thumbnails through `StorageRef` and the Django `media` alias, publishes
  the permission checked URL, and preserves the previous thumbnail on failure.
- `patches/geonode-thumbnail-storage-consumers.patch`: applied last, routes
  thumbnail checks and deletion through the same storage adapter. It removes
  filesystem and URL based lookup of managed thumbnail objects. Local profiles
  use the configured Django filesystem storage through the same adapter.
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

## Catalog thumbnail refresh

The final `geonode-styled-thumbnail-refresh.patch` adds Taskferry dispatch for
new 3D Tiles, COG and FlatGeobuf resources and rejects WMS responses without
a valid dataset image. The GeoServer REST overlay schedules a refresh after
a successful default-style edit or layer style selection. WMS requests use
the server's current default style. Failed renders retain the previous image.

Sources without a WMS renderer receive a labelled geographic extent preview
when bounds are available. The preview and WMS image both use the Django
media storage adapter and the authorized thumbnail delivery route.

After deployment, use `python manage.py noxt_refresh_thumbnails --dry-run
--styled` to inspect the selection and omit `--dry-run` to queue it. Without
`--styled`, only missing thumbnails are selected. Repeated `--resource-id`
options select specific resources for regeneration. Verify the stored image
and catalog response after the Taskferry jobs complete.

The subsequent `geonode-thumbnail-wms-response.patch` reads each WMS response
once, validates those bytes and returns them to the renderer. Reading the
stream twice left the renderer with an empty image. The regression test uses
a non-seekable-style response stream.

The render-validation patch checks the number of decoded images after
compositing. ArcGIS ImageServer and MapServer sources use their respective
export endpoints with the registered authentication and safe HTTP client.

Remote service resources receive a labelled preview with their name, type and host when no map thumbnail is available. Service creation schedules this through Taskferry.

## Browser static cache

The GSXT settings retain one year of freshness for public static files.
Content-hashed MapStore chunks and release-versioned MapStore JS/CSS receive
`immutable` for ten years. The versioned-entry middleware wraps WhiteNoise and
leaves private responses, errors and unversioned URLs unchanged.

Run `python3 -B -m unittest discover -s veogeo/tests -p test_static_cache.py`
for the middleware checks. Against Cloud Run, Firefox resource timing showed
zero transferred bytes for all 72 MapStore JS resources on two ordinary
`location.reload()` calls. WebDriver's forced refresh sent `Cache-Control:
no-cache` and still fetched parser-loaded resources. A forced refresh can
override browser caching.

## Document preview and GeoServer authentication

The document preview patch is applied after the thumbnail validation patches.
It targets the pinned GeoNode base in the environment lock. It replaces the
empty document template with an image, same-origin PDF frame, or download link.
The document view retains its permission check. PDF links receive the PDF MIME
type, inline disposition and nosniff only after a successful authorized read.
Other formats and attachment downloads retain their existing handling.
Verify with `geonoxt.tests.test_document_preview` and the deployed document
catalogue and PDF response headers. See GeoNoXT #152.

The dataset REST gateway forwards the caller's Bearer token or mints a token
for the authenticated GeoNode session. It fails closed when identity cannot
be established. The previous upstream Basic credentials were incompatible
with the deployed GeoServer Cloud Bearer contract. Verify with
`geonoxt.tests.test_gsxt_rest` and authenticated `/gsxt` requests.
