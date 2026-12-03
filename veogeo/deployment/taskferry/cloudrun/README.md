# Taskferry en Cloud Run

Este overlay administra solo Cloud Tasks y sus permisos sobre recursos GeoNode
existentes. El estado de OpenTofu queda bajo `veogeo/target/` para no versionar
credenciales ni mezclarlo con otros despliegues. La sesión usa la configuración
gcloud `geonoxt-dev-deploy`; ninguno de estos comandos cambia la configuración
global.

Desde la raíz del checkout:

```sh
export GCLOUD_CONFIGURATION=geonoxt-dev-deploy
export GCP_PROJECT_ID=geonoxt-dev-1
export GCP_REGION=us-central1
export GEONODE_RUN_SERVICE=geonoxt-dev-geonode
export GEONODE_BOOTSTRAP_JOB=geonoxt-dev-geonode-bootstrap
export GEONODE_RUNTIME_SERVICE_ACCOUNT=geonoxt-dev-geonode@geonoxt-dev-1.iam.gserviceaccount.com
export GEONODE_TASKFERRY_QUEUE=management-commands-http
export TF_DATA_DIR="$PWD/veogeo/target/taskferry-cloudrun/tfdata"
mkdir -p "$PWD/veogeo/target/taskferry-cloudrun"
export TF_VAR_project_id="$GCP_PROJECT_ID"
export TF_VAR_region="$GCP_REGION"
export TF_VAR_queue_name="$GEONODE_TASKFERRY_QUEUE"
export TF_VAR_run_service_name="$GEONODE_RUN_SERVICE"
export TF_VAR_runtime_service_account="$GEONODE_RUNTIME_SERVICE_ACCOUNT"
export TF_VAR_access_token="$(gcloud --configuration="$GCLOUD_CONFIGURATION" auth print-access-token)"
tofu -chdir=veogeo/deployment/taskferry/cloudrun init
tofu -chdir=veogeo/deployment/taskferry/cloudrun plan -out=../../../target/taskferry-cloudrun/cloudrun.tfplan
tofu -chdir=veogeo/deployment/taskferry/cloudrun apply ../../../target/taskferry-cloudrun/cloudrun.tfplan
```

Cloud Run static files are collected during the local Docker build into
`/usr/src/geonode/staticfiles/` and served by WhiteNoise. The Cloud Run service
sets `STATIC_ROOT` to that image path and `NOXT_STATIC_COLLECT_MODE=image`, so
`invoke statics` is a no-op at runtime. GCSFuse remains mounted only for uploaded
media and resource Assets. Compose keeps its existing local static-volume/Nginx
routing because it does not set the image-only collection mode.

The Cloud SQL instance `geonoxt-dev-postgres` in project `geonoxt-dev-1` uses
PostgreSQL `max_connections=45` (verified 2026-12-02 after exhausting the previous 35). This changes the connection
limit only; it does not resize the instance. The Cloud Run OpenTofu module does
not manage this database flag.


Build one versioned AMD64 image locally. Run it through the Compose smoke check
before publishing. The publish script pushes that same local image, using a
temporary Docker config so it does not change the user's global Docker or gcloud
configuration. Deploy only after OpenTofu succeeds and the local Compose check
passes:

```sh
export GEONODE_TASKFERRY_IMAGE_TAG=cloudrun-taskferry-YYYYMMDD
export GEONODE_TASKFERRY_IMAGE="us-central1-docker.pkg.dev/geonoxt-dev-1/geonoxt-dev-images/geonoxt:$GEONODE_TASKFERRY_IMAGE_TAG"
veogeo/deployment/taskferry/cloudrun/build-image.sh
# Set NOXT_GEONODE_CLOUD_IMAGE to GEONODE_TASKFERRY_IMAGE and verify the
# django, celery and taskferry-scheduler services in Compose here.
veogeo/deployment/taskferry/cloudrun/push-image.sh
veogeo/deployment/taskferry/cloudrun/deploy-service.sh
```

The queue uses the valid Google ID `management-commands-http`. GeoNode keeps
its logical queue names in VM and maps them to this one physical Cloud Tasks
queue only when that provider is selected. The queue is capped at one concurrent
dispatch and one dispatch per second. Cloud Run remains at zero minimum
instances and a single maximum instance; the service timeout is set to ten
minutes to match Cloud Tasks' default HTTP dispatch deadline.

The apply does not delete or replace the GeoNode or GeoServer services, databases,
volumes, secrets, or Artifact Registry images. The Cloud Run update adds only
Taskferry variables and preserves the current service environment and secret
references. Cloud Scheduler is not created here; its harvesting schedule is
separate so enabling it cannot unexpectedly start existing harvesters.

`deploy-service.sh` also updates the existing GeoNode bootstrap job with the
same immutable image and Taskferry settings. This is required because the
`taskferry` Django app is added to `INSTALLED_APPS` only when Taskferry is
enabled. Without that setting on the migration job, `invoke migrations` skips
`taskferry.0001_initial`; the web service then fails when rate-limited uploads
look up `taskferry_rate_limit_bucket`.
