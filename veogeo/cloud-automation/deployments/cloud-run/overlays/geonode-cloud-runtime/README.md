# GeoNode Cloud Run runtime overlay

## One locked build and runtime profile

[`environment.lock.json`](environment.lock.json) is the source of truth for
build provenance and the currently selected MapStore, GeoNode base, GeoServer
Cloud images, and GeoNoXT runtime tag. Run `verify-environment.py` before
changing a build or deployment. `build-local-image.sh` runs it automatically
and stops if any pinned input or profile differs. Update the lock only after
reviewing the exact upstream source, release/commit, artifact digest, and the
matching local Compose and Cloud Run configuration together.

For Cloud Run, build one local `linux/amd64` image from the active GeoNoXT
checkout and push that same image to Artifact Registry. Runtime verification is
performed in GCP; do not use Compose for tests or runtime checks. Keep the
existing Compose profile available for the developer workflow, but do not make
it a deployment gate. Do not use Cloud Build, select an alternate MapStore
package, or substitute classic GeoServer. The local storage profile uses Django
`FileSystemStorage`; Cloud Run GeoNoXT uses Django `GoogleCloudStorage`.
GeoServer Cloud's read-only dataset mount is a separate Java consumer interface
and does not make a bucket into Django storage.

The source checkout is never reset or replaced. The materializer builds from
its current `HEAD` archive plus the existing GeoNoXT patch/source overlays;
the preflight prints the exact `HEAD` commit. Changes made directly to
upstream files in the working tree are not silently included in the image:
they must first be represented in the established patch/overlay inputs.

Cloud Run does not mount GeoNoXT's local Compose overlay directory. This build
overlay applies the current `veogeo/patches/geonode-cloud-overlay.patch` to a
clean archive of the GeoNoXT checkout, adds the current `veogeo/src/geonoxt`
package, and bakes that materialized source into the existing GeoNode image.
It does not edit the GeoNode or GeoNoXT checkout.

`prepare_context.py` requires the active GeoNoXT repository path. It reads the
tracked GeoNode base from that checkout's `HEAD`, then applies the working-tree
overlay patch and copies the current overlay package. Local `.env` files and
Git metadata are excluded from the local Docker build context.

The Taskferry consumer overlay is applied to the staged source: the Cloud Run
profile selects Cloud Tasks, adds the authenticated webhook and durable media
job model, and routes GeoServer-created thumbnails through Django Tasks. The
Terraform configuration declares the queues, OIDC delivery identity, and
minimum queue/Cloud Run permissions. These settings become active only after
building an image from the materialized source and applying Terraform. Treat a
setting as active only after checking the deployed revision's image digest and
effective environment.

The materializer also applies the GeoNode consumer-side Django 6.1 permission
query patch from `overlays/veogeo-geonode-api-overlay/patches/`. Django 6.1
rejects the default ordering carried into GeoNode's resource permission
`UNION` querysets; clearing it keeps resource authorization working without
editing the GeoNoXT checkout.

WhiteNoise is the only `/static/...` handler. The Dockerfile runs
`collectstatic` into `/usr/src/geonode/staticfiles/` while building the image,
with a build-only manifest storage so its hashed filenames match Cloud Run's
`CompressedManifestStaticFilesStorage` alias. The MapStore wheel's CSS contains
a reference to an optional react-widgets GIF that it does not package, so the
build storage leaves CSS URLs intact while still writing the manifest and
hashed copies. Runtime continues using the standard WhiteNoise backend and its
environment stays unchanged. Each revision serves assets packaged with that
exact image.
`STATIC_ROOT` must stay inside the image and must never point into GCSFuse. The
private GCSFuse mount is only for `/uploaded/...` media and resource Assets;
those routes keep their existing authorization and database checks. The Cloud
Tasks consumer currently handles GeoServer dataset/map thumbnail jobs and the
management-command pilot; upload/import orchestration and harvesting still use
Celery Canvas and have no Cloud Run consumer.

The `veogeo-geonode-storages` overlay is materialized by this same
`prepare_context.py` and built by this existing runtime Dockerfile/local Docker
flow. It adds Django `STORAGES` aliases for `default`, `media`, `datasets`, and
`legacy_assets`; Cloud Run uses Django's Google Cloud Storage backend. GeoNoXT
does not mount a bucket. GeoServer Cloud keeps its separate read-only GCSFuse
mount for Java consumers that require filesystem paths. Local Compose uses
`FileSystemStorage` on local persistent Docker volumes.

The Cloud Run `extra_source/` package includes RP-initiated OIDC logout and
NetCDF export routes. The injected composition URLConf mounts them without
editing the existing GeoNoXT URL module. OIDC discovery advertises the logout
endpoint; logout requires explicit confirmation, revokes the current user's
OAuth access, refresh, and ID tokens, clears the Django session, and accepts
only the configured GeoServer WebUI post-logout URL. The discovery handler is a
DRF `APIView` with `JSONRenderer`; it preserves the OpenID Connect
`application/json` document and exposes one slash-terminated v4 route. It is
not a JSON:API resource and has no collection filters.

API v4 source stays in separately installable packages. During context
materialization, the build installs those packages and copies two overlay-owned
modules: a settings extension and a root URLConf. Cloud Run selects the
extension through `DJANGO_SETTINGS_MODULE`; it imports the shared
`settings_gsxt_overlay` module and adds the API apps, DRF schema settings, and
the API v4 root URLConf. That URLConf composes `/api/v4/` ahead of the existing
GeoNoXT URLConf. The shared settings and existing GeoNode/GeoNoXT view and URL
files stay untouched by API v4 wiring.

The image exposes API v4 under `/api/v4/`, including
`/api/v4/openapi.json`, `/api/v4/swagger/`, and `/api/v4/redoc/`. It leaves
Tastypie, Dynamic REST, API v2, and API v3 enabled. The MapStore request-rule
overlay returns `Bearer ${securityToken}` and scopes it to the configured
`GEOSERVER_PUBLIC_LOCATION`. MapStore resolves it from the active security
state. The rule keeps its `expires` refresh deadline, and the `reqrules`
response no longer contains a minted JWT. Set
`NOXT_MAPSTORE_GEOSERVER_BEARER_ENABLED=false` to disable that rule in either
profile.

The ordered `api-v4-group-consumers.patch` switches the GeoNode group-category
list and category-detail group listing to `/api/v4/group-categories/` and
`/api/v4/groups/`. Its search adapter converts Tastypie query and pagination
parameters and normalizes JSON:API responses for the existing templates. The
groups API's `filter[search]` covers legacy title/name substring searches, and
the adapter uses the canonical GroupProfile ID returned by v4. The category
sidebar follows every v4 page, and the group detail keeps working if static
storage cannot resolve the optional default logo.

PR #429 moved the remaining API v4 settings wiring into the injected settings
extension. Its image build and 64 API v4 contract tests passed. PR #431 corrected
two stale expectations in the dependency gate: the canonical schema is public
under `API_LOCKDOWN`, and Swagger/ReDoc link to `/api/v4/openapi.json` while
`/api/v4/openapi-public.json` remains an alias. Its image build, Django checks
and all 64 API v4 contract tests passed. The post-merge acceptance run
`51527468956` then exposed the outdated documentation-link assertion in
`geonoxt-content-lab-5zfxt`. The service update did not run. This follow-up
updates that assertion and adds `geonoxt.tests.test_dependency_contracts` to
the pre-merge image suite; candidate acceptance and deployed route verification
remain pending.

Selected APIV4 MapStore wheel for the next GeoNoXT image (2027-01-01): client
PR #53 merged on `apiv4` as `5d4a3c0a1bbc916f509a630b5c1c27aeb5b0df28`. Actions run `53139775795` passed lint,
419 browser tests, production compile and wheel build, and published release
`mapstore-client-5.1.0.dev0-5d4a3c0a1bbc`, SHA-256 `f9649af322cc01772d3c381d1a160ee5a16bc27c842a222d1c469f0fc7dc20f7`. Both GeoNoXT locks and the runtime Dockerfile
checksum pin this artifact. This release normalizes the catalogue provider's
`config.params` query to v4 `filter[bbox]`, bounds and retries transient v4
resource/config reads, and preserves first-touch card navigation and active
highlight. GeoNoXT PR #491 pins this wheel and fixes v4 serialization of
`Service` resources without a registered resource manager. Its API v4 contract
build passed; known baseline failures in the unrelated main/upload suites are
recorded in PR #490. Merge, Cloud Run rollout and browser acceptance remain
pending.

GeoNoXT API/filter PR #470 is merged on `apiv4`. The current candidate branch
`codex/apiv4-group-category-browser-contract` adds a synthetic group-category
browser regression and pins this wheel. Its pull request and Cloud Run
acceptance are still pending. The last browser evidence from the deployed
client still showed `/api/groupcategory/` and `/api/group_profile/`; keep those
consumer issues open until a post-deploy browser check proves the v4 UI flow.
The legacy `deployment-profile.tfvars` image tag remains aligned with the
current deployed image until the candidate image digest is known. The
previous MapStore migration from `cn-vg` remains reverted there.

GeoServer Cloud's `apiv4` commit `9948204e1e3c9db1c3e12b316611e5b219b7db70`
passed Actions run `52195949483`; all eight service image digests are in the
runtime lock. This candidate does not change the GeoServer images.

Previous Cloud Run deployment (2026-12-14): GeoNoXT source
`e78e8e5c16d439194415bc30dfc1463e7d350fee` was rebuilt locally and deployed as
`thumbnail-persist-from-location-e78e8e5c-20261214`. The Artifact Registry OCI
index digest is `sha256:121e97f7f288c40a8f705fae789c3bd19b919a163ec2c43439760f9989e46a59`;
Cloud Run executes its linux/amd64 manifest `sha256:4bcb93329ac2df309a69178088e50d3aefac3208d45d59cf2dbaea30e6cc2348`.
MapStore client
commit `4410f320c22a615b88938c97f34656e0c1bf965b` was built by Actions run
`48969718151` and published as release `mapstore-client-5.1.0.dev0-4410f320c22a`;
wheel SHA-256 is `0b26599d6fd3dbfd876c40bf4c60252e22fdf9fce7cc1d96c347a042309086a2`.
MapStore2 remains at `de200ae0bce68bd24e146e84acd981d48115e5ea`.

The active GeoNode revision is `geonoxt-dev-geonode-1a7cdd94-f0f3ab` and
receives 100% of traffic. Post-deploy checks confirmed its startup probe and
HTTP 200 for read-only GETs to `/`, `/catalogue/`, `/api/v2/reqrules`,
`/gsxt/pdf/info.json`, and `/api/v2/resources/7/thumbnail` (58,465-byte JPEG,
`private, no-store`). No new authenticated thumbnail write was performed, so an
end-to-end save remains unverified after this deployment. See
`overlays/CHANGELOG.md` for the patch rationale and build provenance.

The served catalogue bundle contains the dataset-scoped style REST builder and
no `/ows/rest/sldservice` URL. GeoNode HTML config sets `geoserverStyleRestUrl`
to `/gsxt`; the anonymous dataset-scoped capability and classification routes
return 401 as expected. The signed-in browser rendered the dataset using direct
GeoServer `/ows` requests, but authenticated style save/classification was not
repeated after this deployment. Earlier runtime checks returned HTTP 200 for
`/static/mapstore/version.txt` and both GADAS raster GetMap requests; the raster
PNGs each contained 7,020 visible pixels. Thumbnail responses carry
`Cache-Control: private, no-store`.

The active GeoServer Cloud revision is `geonoxt-dev-geoserver-00042-ngl`, with
minimum 1 and maximum 2 instances and 100% of traffic. GeoNoXT revision
`geonoxt-dev-geonode-1a7cdd94-f0f3ab` also receives 100%. The 2026-12-14 deploy
plan changed two services in place and destroyed no resources. Direct GCP GETs
to GeoNoXT `/`, `/catalogue/`, and `/api/v2/reqrules`, and GeoServer WMS, WFS,
and WCS GetCapabilities returned HTTP 200. Firefox opened the catalogue
dataset, rendered it using direct browser requests to GeoServer `/ows`, and
received HTTP 200 for its WMS requests. Initial WMS requests during cold start
took about 6–8 seconds; subsequent requests took under one second.

The new GeoServer revision emitted repeated `CannotGetJdbcConnectionException`
and `global_datadir_lock` errors during scale-out; one WMS container exited with
code 255, and one Cloud Run request returned 503 after 187 seconds. The
revision recovered, became Ready, and continued to receive 100% of traffic;
the last observed pgconfig error was at 2026-12-14 07:08 UTC. Cloud SQL was
`RUNNABLE`, but this pass did not establish why one pgconfig pool temporarily
had no connections. There are 157 anonymous GeoServer Pub/Sub subscriptions:
136 retain their prior 31-day TTL and 21 have the new 8-day TTL. Existing
subscriptions and messages were preserved; TTL does not retroactively alter
them. Continue monitoring JDBC/lock errors and cold-start behavior. This is not
proof that authenticated style classification or thumbnail writes work in this
revision; those mutation paths were not exercised in this verification.

The resulting image carries both Taskferry providers;
`GEONODE_TASKFERRY_PROVIDER=cloudtasks` is used on Cloud Run. Application tasks
are dispatched through Taskferry.

Cloud Run uses WhiteNoise to serve static files from the image. GCSFuse is only
for uploaded media and resource Assets, never `STATIC_ROOT` or the MapStore
bundle.

Build the runtime image once on the local Docker host. When deploying Cloud
Run, tag that same image for Artifact Registry, push it, set `geonode_image_tag` in
`deployments/cloud-run/terraform.auto.tfvars` to the pushed tag, and apply the
Cloud Run revision. Set `NOXT_GEONODE_REPO_ROOT` and `IMAGE` to choose the
checkout and local image tag. The local no-cache build starts from the official
GeoNode base image and includes both VM/Celery and Cloud Run/Cloud Tasks
dependencies; environment variables select the provider at runtime.
The GeoNode service explicitly sends 100% of traffic to the latest ready
revision; keep this `traffic` rule so a deployment cannot leave the service
pinned to an older revision.

### Corrección pendiente del selector de descargas

MapStore `1ae6e2152f6cf0a86a740546306c9d8d52ec5e7e` publicó el paquete
`mapstore-client-5.1.0.dev0-1ae6e2152f6c` mediante
[Actions](https://github.com/veogeo/geonoxt-mapstore-client/actions/runs/50389687189).
SHA-256 `a544026f9d373ce40fe66bfab0b55e25ad08f726958fd93f3817047db7b1f9b2`.
La versión publicada aún no se incorpora al entorno de ejecución. El lock
continúa describiendo la versión desplegada. Falta reconstruir GeoNoXT con el
script local, publicar en Artifact Registry y verificar el selector en Cloud Run.
