# GeoNoXT cloud delivery

The canonical build inputs for this workflow are the bundled runtime overlays
and environment.lock.json. Changes go through pull requests into cn-vg.
The push event checks that its SHA belongs to a merged PR before publishing
or deploying. Direct pushes skip deployment. PRs verify provenance and
materialize the overlay without cloud credentials.

## Release order

1. Merge MapStore changes into veogeo/geonoxt-mapstore-client:apiv4. Wait
   for its wheel release and record the commit, tag and SHA-256.
2. Merge GeoServer Cloud changes into veogeo/geoserver-cloud:apiv4. Wait
   for the multi-architecture GHCR manifests. Record the immutable source
   tag and independently managed ACL image.
3. Open a GeoNoXT PR updating the lock, Dockerfile wheel checksum and
   deployment-profile.tfvars together. Verify the source overlays and
   Cloud Run settings. Merging into cn-vg builds GeoNoXT on GitHub,
   promotes changed GeoServer pins, then deploys the GeoNoXT image by
   digest. A GeoServer pin change builds and publishes a fresh GeoNoXT
   image. Unchanged GeoServer pins are left alone.

The workflow uses the GitHub commit SHA as the image tag. Deployment
summaries record the actual digest. The initial adoption retains the
already deployed GeoServer pins. GeoServer service updates attempt to
restore previously updated images on failure. Inspect Cloud Run revisions
and logs if a rollback fails. Review Cloud Run readiness after deployment.

## API v4 scope

The initial inspection of `veogeo/geoserver-cloud:apiv4` found no production
calls to GeoNoXT `/api/` or `/api/v2/` in its tracked application code,
configuration or VeoGeo overlays. Its GeoNode OAuth provider is independent
of those REST routes. API migration review therefore focuses on GeoNoXT and
MapStore; GeoServer Cloud remains in the build and runtime verification scope.

Local Compose examples and the legacy tag fields in `deployment-profile.tfvars`
use the moving GHCR `apiv4-latest` tag, so those files need no new SHA after each
GeoServer build. The current Cloud Run Terraform module does not consume those
tag fields. Cloud Run services use the immutable digests in
`environment.lock.json`; moving `apiv4-latest` does not update a running Cloud Run
revision. Promote a new GeoServer build through the verified release lock and
GeoNoXT PR before deploying it to Cloud Run.

## Access and secrets

Google authentication uses Workload Identity Federation restricted to
this repository, cn-vg, push events and cloud-run-on-merge.yml. The
deployment identity has Artifact Registry write, Cloud Run developer on
the existing services and service-account use on their runtime identities.
No service account key is stored in GitHub.

The repository secret NOXT_CLOUD_ENV contains the complete
.env.geoserver-cloud profile. It is not printed, built into images, or
automatically applied to Cloud Run. It contains local profile settings;
review individual values before using them for a deployment. Cloud Run
retains its existing environment and Secret Manager bindings.

## Cloud sessions

Select all three repositories in the Codex Cloud environment and allow
GitHub write access. Work in the matching checkout, preserve user changes,
and use PRs targeting cn-vg. Do not download datasets for menu verification.
Use GitHub Actions for builds; avoid local Docker builds and Cloud Build.
Read the repository's AGENTS.md and this document before changing release
inputs. Never print .env files or secrets. Track issues through confirmation.

Compose-based legacy tests are temporarily excluded for cn-vg. The cloud
workflow verifies the pinned overlays and builds the Docker image without
Compose. Other branches retain their existing tests. Restore the legacy
workflow when the project explicitly resumes Compose testing.
