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

Build and push a versioned AMD64 image locally, then deploy it after
OpenTofu succeeds. The deployment can use the unique tag produced by the script
or the digest printed by Artifact Registry. Registry credentials use a temporary Docker config and do not
change the user's global Docker or gcloud configuration:

```sh
export GEONODE_TASKFERRY_IMAGE_TAG=cloudrun-taskferry-YYYYMMDD
veogeo/deployment/taskferry/cloudrun/build-image.sh
export GEONODE_TASKFERRY_IMAGE="us-central1-docker.pkg.dev/geonoxt-dev-1/geonoxt-dev-images/geonoxt:$GEONODE_TASKFERRY_IMAGE_TAG"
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
