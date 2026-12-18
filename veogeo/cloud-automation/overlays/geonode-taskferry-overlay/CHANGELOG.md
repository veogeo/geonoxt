# GeoNoXT Taskferry overlay changelog

## 2026-12-01 — shared WhiteNoise runtime

The prior on-demand Django `/static/...` handler is superseded for the shared
Compose/Cloud Run image. Both profiles keep WhiteNoise enabled as the sole
static-file handler. Cloud Run continues mounting its private bucket at
`STATIC_ROOT`; Compose retains its existing Nginx static alias in front of the
same image.

## 2026-11-30 — private Cloud Run media and thumbnail delivery

### Problem

GeoServer-created dataset/map thumbnails were still submitted with Celery's
`apply_async`. Cloud Run has no Celery worker, so those tasks could remain
unprocessed. At the same time, Cloud Run mounted private GCS through
Cloud Storage FUSE at `MEDIA_ROOT`, but `DEBUG=False` meant Django's standard
development media route did not serve the mounted files. Making the bucket
public would have bypassed GeoNode's resource permissions.

### Changes and reasons

* The GeoServer signal overlay now writes a durable `TaskExecution` row and
  submits `execute_media_job` with `transaction.on_commit()`. The database is
  the durable source of truth; Cloud Tasks only delivers the HTTP request.
* `execute_media_job` is a Django Task routed through Taskferry. Cloud Run uses
  Cloud Tasks; the VM profile can route the same task through Taskferry's Celery
  adapter and the existing `geoserver.events` queue/Redis broker. With the
  profile disabled, the original Celery task remains the fallback.
* Job state records dispatch attempts, provider ID, submission generation,
  execution attempts, lease, expiration-before-first-start, terminal result,
  and sanitized error type. The admin list and
  `recover_taskferry_jobs --dry-run` expose inspection and recovery. A stale
  delivery uses a new Cloud Tasks name after the previous provider task is gone.
* Thumbnail object paths are deterministic per durable operation. If a worker
  writes the image and then loses its database transaction, a retry removes
  that operation's unreferenced object and reuses the same path. If the image
  and database row committed but task completion did not, the retry recognizes
  the referenced file and finishes without rendering it again.
* Cloud Run's authenticated `/_taskferry/execute` endpoint validates Google's
  signed OIDC token, the exact audience, and a dedicated delivery service
  account. Terraform creates the two queues, the delivery identity, narrowly
  scoped queue/task permissions, `iam.serviceAccountUser` bindings, and Cloud
  Run Invoker access. Dispatch is bounded to one active request per queue.
* Cloud Run's `/uploaded/...` handler reads through GeoNode's configured
  storage manager. It serves only database-referenced images: resource
  thumbnails after `view_resourcebase`, existing public user avatars, group
  logos after the group's own `can_view` rule, and files referenced by the
  active global theme. It rejects arbitrary object paths, nested percent-
  encoded traversal, non-images, and unreferenced files. It does not make GCS
  public. Dataset/document assets continue through GeoNode's permission-checked
  Assets API.
* Browser reports and Cloud Run request logs showed MapStore bundle 404s even
  though the exact JavaScript objects existed in the private bucket. WhiteNoise
  indexes files at application startup, which can become stale against a
  GCSFuse-backed `STATIC_ROOT`. Cloud Run now opts into a safe on-demand
  `/static/...` file view and removes WhiteNoise for that profile. The handler
  opens the collected file from the mounted root, sets JavaScript/CSS MIME,
  ETag/Last-Modified and `nosniff`, and uses short public caching. VM keeps
  Nginx and its existing static alias.
* Compose/VM keeps Nginx in front of the shared `statics` volume by default.
  Setting `NOXT_MEDIA_SERVING_MODE=django` selects the same permission-aware
  Django handler when the VM has no Nginx media alias.
* The VM integration Compose fixture now routes both `geoserver.events` and
  `management_commands_http` through Taskferry's existing Celery/Redis backend.
  When Taskferry is disabled, the original Celery thumbnail dispatch remains.
* The Taskferry Django backend dotted path is exposed through an explicitly
  named bridge module so Taskferry's published Django system check recognizes
  the subclass. The remaining check warning for unused `inline` and `job`
  execution kinds is intentional; this profile uses Django `task` only.
* The materializer applies the new GeoServer signal patch, copies the consumer
  package, and patches only the staged GeoNoXT URL overlay. No upstream
  checkout is edited.

### Task scope and remaining Celery work

GeoServer-created dataset/map thumbnail jobs and the existing management
command pilot use Taskferry when the selected profile enables it. Document
thumbnail rendering, user-supplied resource thumbnail writes, and the
GeoNode upload/import and harvesting Canvas workflows remain synchronous or
Celery-backed as in GeoNode. Cloud Run still has no general Celery worker, so
those unconverted Celery workflows are **not** processed by Cloud Tasks. This
change does not claim that all uploads/imports have migrated.

### Verification and deployment boundary

The focused suite passed all 28 tests, covering storage save/read, resource and
avatar authorization, Cloud Run static file reads and validators, synchronous
and queued media paths, post-commit dispatch,
duplicate delivery, retry/recovery state, deterministic thumbnail object
naming, webhook rejection without a valid identity, and duplicate authenticated
webhook execution. The existing GeoNode document-thumbnail regression test
also passed (1 test); its fixture logged an expected GeoServer name-resolution
error while exercising the fallback path. The overlay materializer, staged
Python compilation, Compose YAML/configuration check, and `tofu fmt -check`
passed.

An isolated OpenTofu provider initialization, `tofu fmt -check`, and
`tofu validate` passed. `tofu plan -refresh=false` could not instantiate the
Google provider because its plugin handshake returned “Unrecognized remote
plugin message”; therefore no provider-backed plan was produced. No apply was
run. A local filesystem-backed `StorageManager` round trip is not proof of the
mounted GCS bucket; that final persistence/serving check requires the new image
in Cloud Run and a live GCSFuse mount. The webhook tests use a test
authenticator and do not verify Google's live signed OIDC delivery.

This change-set did not publish an image or apply Terraform. A later read-only
inspection found GeoNode revision `geonoxt-dev-geonode-00013-nus` serving 100%
of traffic with image digest
`sha256:9dbcde5841bc89150b4859ff0a6d0f8a6b85183ff26e0821b26153dd2d5b1a89`.
A HEAD request for the affected MapStore chunk now returns HTTP 200, but its
`max-age=60` response does not match this view's one-hour cache header. That
proves the asset is reachable now, not that the newly materialized direct-file
view is present in the running image. The ready revision has
`NOXT_MEDIA_SERVING_MODE=django`, `MEDIA_ROOT=/mnt/volumes/statics/uploaded/`,
and no `NOXT_STATIC_SERVING_MODE` value. A public resource thumbnail read
returned HTTP 200, `image/jpeg`, and 38,290 bytes. This verifies a live read
through the current upload-serving path; it does not verify a fresh write to
GCSFuse. No live GCS write or Cloud Tasks push was performed; those checks
require an explicitly approved deployment or a controlled runtime job.

The focused GeoNode document-thumbnail regression test passed in an earlier
run. A repeat after the static-route edit was terminated with exit code 137
before producing a test result; the container did not report an OOM kill. Do
not count that repeat as a pass.

The final materializer run and Python AST checks passed. `tofu fmt -check`
passed; the latest `tofu validate` attempt could not load the cached Google
provider because its plugin handshake failed with “Unrecognized remote plugin
message”. No provider-backed plan or apply was run. The current Cloud Run image
and Terraform variables were inspected but not modified.

### Local image build and route smoke check

The first local image build exposed a real Cloud Build context defect: the
Cloud Tasks requirements file includes `-r requirements.txt`, but the Dockerfile
copied only the including file. `pip` therefore looked for `/tmp/requirements.txt`
and failed. The Cloud Run Dockerfile now copies the shared requirements file
to that referenced path. A local build then completed successfully using the
already available GeoNode/MapStore base image; the image was not pushed.

An isolated container smoke check with Cloud Tasks settings resolved both
`/static/...` and `/uploaded/...` to their overlay handlers, reported
`NOXT_STATIC_SERVING_MODE=django`, and confirmed WhiteNoise was absent from the
middleware. The first offline-only image build had also failed earlier because
pip's editable install needed the uncached `setuptools` build dependency; this
was a validation-network constraint, not a second source defect.
