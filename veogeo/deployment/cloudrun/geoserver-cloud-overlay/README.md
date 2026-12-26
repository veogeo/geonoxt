# GeoNoXT Cloud Run GeoServer overlay

GeoServer Cloud's GHCR images stay product-agnostic. This directory applies
GeoNoXT's GWC security/cache configuration while preparing the complete image
set for this deployment's Artifact Registry. It mirrors all eight images from
one immutable GeoServer Cloud Actions tag, then layers `gwc-gs.xml` onto the
seven GeoServer service images. The gateway remains the upstream build.

After the matching `manual-cn-vg-ghcr.yml` run succeeds, authenticate Docker to
GHCR and set these variables to the exact full SHA tag and this Cloud Run
project, region, and Artifact Registry repository:

- `NOXT_GEOSERVER_CLOUD_TAG=cn-vg-<full-40-character-SHA>`
- `GCP_PROJECT=geonoxt-dev-1`
- `GCP_REGION=us-central1`
- `ARTIFACT_REPOSITORY=geonoxt-dev-images`

Then run `veogeo/deployment/cloudrun/geoserver-cloud-overlay/build-and-push.sh`.
It targets `linux/amd64` for Cloud Run, publishes all eight images under the
same immutable tag, and verifies the GeoNoXT file in each service image.
The tag fields in `veogeo/cloud-automation/deployments/cloud-run/deployment-profile.tfvars`
are rolling local/legacy preferences. The maintained Cloud Run configuration
uses the image digests in `deployments/cloud-run/overlays/geonode-cloud-runtime/environment.lock.json`.
Promote a new GeoServer build by verifying its source tag and updating that
release lock through a GeoNoXT PR before applying the Cloud Run plan.
