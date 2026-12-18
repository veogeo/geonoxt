# GeoNode Taskferry consumer overlay

This overlay is the GeoNode consumer integration point. It keeps changes out of
the GeoNode and GeoNoXT checkouts. The division is:

* Taskferry owns generic provider adapters, delivery/routing contracts, and
  provider capability reporting that any Django application can reuse.
* This overlay owns GeoNode's Celery-to-Django-Tasks migration, task workflow
  orchestration, GeoNode status/progress persistence, and deployment profiles.
  It must not add GeoNode models, harvest/upload rules, or domain names to
  Taskferry.

GeoNode group tasks use `GroupProfile.pk` as their domain identifier. A Django
`auth.Group.pk` is only used when calling Django authorization APIs and must be
resolved through `GroupProfile.group`. Keep the operation and dispatch in the
same transaction boundary, then enqueue follow-up work with
`transaction.on_commit()`. Taskferry canvas groups/chords do not identify
GeoNode groups. The model lifecycle rules live in
`../geonode-groups-overlay/README.md`.

## Dependency layer

The build patch updates the staged GeoNode project metadata to Django 6.1.3,
adjusts the Tastypie and Guardian pins, and adds Taskferry 0.2.3 plus
`taskferry-django==0.5.0`.
The staged build also pins `django-autocomplete-light==5.0.0` because 3.11.0
imports `django.utils.itercompat`, which Django 6 removed. See the
[upstream migration notes](https://pypi.org/project/django-autocomplete-light/5.0.0/).
The
provider-specific dependencies are split by profile: `requirements-celery.txt`
keeps Celery/Redis available for VM, while `requirements-cloudtasks.txt` selects
Cloud Tasks for Cloud Run. The Cloud Run materializer applies the patch to its
clean source archive and installs only the Cloud Tasks profile. No source
checkout is edited.

The common versions are pinned so deployment profiles use the same Django Tasks
API and Taskferry contract. The VM profile can install the Celery adapter with
the existing Redis broker; the Cloud Run profile can install Cloud Tasks. Other
Taskferry adapters remain selectable by adding a profile-specific requirements
file. Installing the packages alone does not activate either profile.

## Compatibility boundary

Installing these packages does not make GeoNode's Celery task code portable by
itself. GeoNode currently relies on Celery task decorators and request context,
Canvas `group`/`chord`, result lookups, task controls, and periodic scheduling.
Those operations need a consumer-side compatibility layer before changing the
runtime to `django.tasks`:

| Existing Celery behavior | Reusable layer | GeoNode consumer overlay |
| --- | --- | --- |
| `delay` / `apply_async` dispatch | Taskferry provider API and Django Tasks bridge | Migrate call sites and preserve GeoNode routing/queue intent |
| Task decorator and portable task context/provider IDs/attempts | Taskferry's Django Tasks bridge and generic provider capabilities | Adapt GeoNode call sites that read `self.request` and persist domain-specific status |
| Canvas `group` / `chord` callbacks and error links | Generic workflow primitives belong in Taskferry only if provider-neutral and reusable | Replace harvest/upload workflows and persist barriers/callback state in GeoNode DB |
| `AsyncResult`, result state and revocation | Provider capability reporting; do not promise unsupported semantics | Keep GeoNode operation status in its own records; replace polling/termination logic |
| retries, expiration, time limits, rate limits | Translate supported options and report unsupported ones in Taskferry | Select safe per-task policies and handle terminal workflow state |
| Celery Beat and dynamic harvest schedules | A generic scheduler integration may belong in Taskferry | Keep Beat for VM; connect Cloud schedules and GeoNode's dynamic harvest schedule |

Cloud Tasks has no per-task result store or guaranteed interruption of a running
handler. Taskferry exposes its retained delivery count and a best-effort
`delete_pending()` operation as separate capabilities. The GeoNode database
must remain the source of truth for GeoNode operation status; provider delivery
metadata must not be mistaken for the job's result.

Compose/VM keeps the legacy Celery path by default. When explicitly enabled,
Taskferry's Celery adapter uses the existing Celery app, Redis broker, and
worker; the Cloud Run profile selects the Cloud Tasks adapter. The migrated
management-command and GeoServer-thumbnail tasks use Django Tasks through that
single configuration switch. Other GeoNode task flows are not silently
redirected: their Celery canvas workflows still require migration and a real
Cloud Run consumer before Cloud Run can process them.

The audited GeoNode call sites include `group`/`chord` workflows in
`geonode/upload/handlers/{csv,common/vector,empty_dataset,xlsx}.py` and
`geonode/harvesting/tasks.py`; bound-task IDs in upload, GeoServer and harvesting
tasks; and result/termination logic in
`geonode/management_commands_http/utils/jobs.py`. Harvesting also registers a
dynamic Celery Beat schedule. These consumer workflows are the first migration
targets; changing only the task decorator or package configuration would leave
them broken.

## Management-command pilot

`management-command-taskferry.patch` adds a Django Tasks entry point for
`run_management_command_async`, keeps the legacy Celery task for deployments
where the profile is off, and routes job submission after the current database
transaction commits. The existing `ManagementCommandJob` row stores the
portable execution ID, native provider ID, backend, last observed attempt,
execution status, output, and cancellation outcome. This is an additive
migration to the existing model; it does not introduce a second task-history
model. The portable ID comes from Django's `TaskResult.id`; the native ID is
stored directly from Taskferry's `TaskResult.provider_id` at enqueue time.

The runner atomically claims only a `QUEUED` row before calling the management
command. Duplicate deliveries then become no-ops instead of running the
command twice in parallel. A command exception is stored as
`FAILED` and acknowledged after that durable state is confirmed, so Cloud Tasks
does not retry a known command failure and repeat its side effects. If a worker
process dies after the row becomes `STARTED`, a later delivery will not rerun
the command; that row needs explicit operator reconciliation. This pilot does
not invent a lease or claim automatic recovery for arbitrary management
commands.

The status API keeps the existing `celery_task_meta` response key and adds the
provider-neutral `task_meta` alias. GeoNode execution states remain
`CREATED`, `QUEUED`, `STARTED`, `FINISHED`, `FAILED`, and `CANCELLED` in the
database. Cancellation has its own durable state: `NOT_REQUESTED`, `REQUESTED`,
`CONFIRMED`, `TOO_LATE`, `UNSUPPORTED`, or `FAILED`, with timestamps and an
explanation. For a queued Taskferry job, GeoNode records `REQUESTED`, attempts
provider cancellation (Cloud Tasks uses `delete_pending()`), then confirms
cancellation only if the worker has not atomically claimed the row. The worker
also checks the request at claim time, closing the delete-versus-delivery race.
If the command is already `STARTED`, GeoNode reports `TOO_LATE`: arbitrary
management commands do not have cooperative cancellation checkpoints. The
stop endpoint returns HTTP 409 unless cancellation is confirmed. Old Celery
jobs keep their existing stop and metadata path.

The status response always includes the database attempt count and may include
the provider's live dispatch count while that provider still retains the task.
GeoNode persists the highest provider count it observes when the status endpoint
is polled. Cloud Tasks deletes completed tasks, so provider-side inspection is
temporary; Taskferry 0.5.0 also forwards Cloud Tasks retry headers into the
portable task context, which lets this consumer persist the attempt observed by
the handler itself.

`runtime-profiles.patch` adds an opt-in setting and connects the consumer to
both runtime profiles. It registers the Taskferry dispatcher on the existing
Celery app for VM, or exposes an authenticated Cloud Tasks webhook for Cloud
Run. The webhook validates Google's signed OIDC token, checks the configured
service account and audience, and allows only Taskferry's Django task
dispatcher module.

Enable with `GEONODE_TASKFERRY_ENABLED=true`, choose
`GEONODE_TASKFERRY_PROVIDER=celery` or `cloudtasks`, and provide
`TASKFERRY_CONFIG` as JSON. Example backend mappings are in `profiles/`. The VM
profile continues to use GeoNode's existing Celery broker. The Cloud Run
Terraform configuration creates its queues and delivery identity and grants
the queue creator and webhook invoker permissions. Cloud Tasks can delete a
pending delivery, but it cannot interrupt a handler that has already started.
The Taskferry profile currently routes Django `task` executions only; system
check warning `taskferry.W001` is expected for unused `inline` and `job` kinds.
The custom backend subclasses `TaskferryBackend`; its dotted path includes the
bridge module so the published package's bridge check recognizes it.

The Cloud Run context builder applies the source patches to the clean GeoNoXT
archive after applying its existing integration and dependency overlays. The
Cloud Run Terraform configuration now selects Cloud Tasks and provisions its
delivery resources; this is not active until an image containing the overlay
is built and Terraform is applied. Applying the overlay runs the additive
`management_commands_http.0002_managementcommandjob_taskferry`,
`management_commands_http.0003_managementcommandjob_taskferry_delivery`, and
`geonode_taskferry_media.0001_initial` / `0002_media_delivery_recovery`
migrations.

## Uploaded images and thumbnails

The `/uploaded/...` URL remains unchanged. In Cloud Run, the staged GeoNoXT
URL overlay routes it to `serve_uploaded_media`, which opens files through
GeoNode's configured `storage_manager` (the GCSFuse-mounted `MEDIA_ROOT`). The
handler permits only image files referenced by a current database record:
resource thumbnails (including user-uploaded thumbnails for datasets, maps,
and documents), existing user avatars, group logos after
`GroupProfile.can_view`, and active theme images and slide derivatives. It
rejects traversal (including repeated percent-encoding), non-images,
unreferenced objects, and unauthorized private resources. Responses use
private/no-store caching. The GCS bucket remains private. Dataset and document
files continue through GeoNode's permission-checked Assets API; they are not
exposed through this image route.

GeoServer-created dataset/map thumbnails now have a durable `TaskExecution`
record and are enqueued with `transaction.on_commit()`. Atomic database claims
and a resource row lock prevent duplicate work from racing. Each job uses one
deterministic thumbnail object key, so a retry reuses the same GCSFuse object;
the job is also marked successful if the file and resource row committed before
the first delivery lost its acknowledgement. The record stores dispatch and
execution attempts, provider ID, lease, first-start expiration, final state,
and sanitized error type. Django admin exposes these jobs, and
`recover_taskferry_jobs` can redrive failed dispatches and stale leases.

Document-thumbnail generation is called synchronously by the current
GeoNode document/resource paths. User-supplied resource thumbnails are saved
inline through `ResourceBase.save_thumbnail`. Those paths need working storage,
but no Celery worker. In contrast, dataset upload/import orchestration and
harvesting still use Celery Canvas (`group`/`chord`); the Cloud Tasks webhook
does not consume those workflows. Cloud Run must not be described as processing
them until they are migrated and have a consumer.

`check_geonode_media_storage` performs a write/read/delete probe through the
configured storage manager. It proves the mounted GCSFuse path only when run
inside the new Cloud Run image; a local filesystem-backed test cannot prove
live bucket persistence.

The VM integration Compose profile routes both `geoserver.events` and
`management_commands_http` through the existing Celery/Redis Taskferry backend.
With Taskferry disabled, the thumbnail signal keeps its prior direct Celery
dispatch. Import/upload and harvesting workflows remain on their existing
Celery Canvas paths.

## Cloud Run static assets

Cloud Run and Compose keep WhiteNoise enabled. Cloud Run's private GCSFuse
mount supplies `STATIC_ROOT`; WhiteNoise is the sole `/static/...` handler in
both environments. Do not add a Django static-file URL route or remove
WhiteNoise to work around mount/index timing. Keep the protected `/uploaded/...`
handler separate from public static assets.

## Apply

`deployments/cloud-run/overlays/geonode-cloud-runtime/prepare_context.py` applies
the dependency, management-command, runtime-profile, and thumbnail-task patches
to a temporary archive of the GeoNoXT checkout's tracked GeoNode base. It then
copies the consumer package, patches the staged `/uploaded` route, and installs
`requirements-cloudtasks.txt`. The working checkout remains untouched. A VM
image can install `requirements-celery.txt`; when Taskferry is enabled, it uses
the existing Celery worker and Redis broker.

## Compatibility verification

On 2026-11-26, an isolated end-to-end pilot ran the actual GeoNode task wrapper
and management-command runner on Django 6.1.3 through both Taskferry provider
paths. The Celery adapter used a fake Celery app; the Cloud Tasks adapter used a
fake client that delivered its request to the real Taskferry Django webhook
with a test authenticator. Both paths dispatched the task, captured command
output, and persisted the GeoNode status and Taskferry execution id. The Celery
path also persisted its native provider id and reported its state. Those runs
predate the delivery-claim and cancellation-state additions, so they do not
verify those newer semantics.

These are adapter and application-flow checks, not live broker or GCP tests:
they do not validate Redis, a running Celery worker, Google's signed OIDC token
verification, Cloud Tasks retries, or Cloud Run IAM. Cloud Tasks delivery is at
least once. The updated focused GeoNode tests cover the database claim, attempt
and provider-ID persistence, cancellation outcomes, and command failure
acknowledgement. Commands still need review for partial side effects if a worker
dies mid-command; a `STARTED` row is not replayed automatically.

On 2026-11-26, an isolated Python 3.14 environment with Django 6.1.3 ran the
published django-guardian 3.5.2 suite: 503 passed, 1 skipped, and 6 subtests
passed. Tastypie 0.15.1's upstream non-GIS suite ran 490 tests successfully with
4 skipped. Its system checks and migrations also passed, and a model-backed
Tastypie API GET returned HTTP 200. The Tastypie GIS suite could not start
because GDAL is not installed in the test environment.

These checks show no package-level blocker for these pins on Django 6.1.3; the
missing classifiers alone were not a reason to reject them. They do not verify
GeoNode's full integration with every dependency. Before promoting an image,
still run the full GeoNode suite and application startup against the resolved
dependency set, including GIS behavior in an environment with GDAL.

The focused GeoNode tests in `management-command-taskferry.patch` cover the
legacy Celery path, opt-in Django Tasks enqueue, successful and failed command
execution, duplicate delivery protection, attempt and provider-ID persistence,
provider metadata, confirmed pending cancellation, and a running job whose
cancellation is too late. Run them with GeoNode's test settings after
materializing the overlays. The isolated lab above exercises the flow with
provider fakes, but is not a substitute for that GeoNode test run.
This pilot does not convert harvesting, uploads, Canvas workflows, tasks that
depend on Celery request context, or periodic schedules.

No image is built or deployed by this overlay change.
