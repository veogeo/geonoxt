# GeoNoXT Cloud Run release inputs

The lock records the intended release, not the state of a deployed service.
It pins the GeoServer Actions build, the previously published MapStore wheel,
GeoNode base digest, maintained overlay commit and shared image tag and digest.
Local and Cloud Run use the same GeoServer and GeoNode release identifiers;
Cloud Run deploys GeoNode by digest.
ACL is separate: the Actions build does not publish ACL, so retain the digest
observed in the active Cloud Run revision.

Run python3 deployments/cloud-run/overlays/geonode-cloud-runtime/verify-environment-lock.py
before any build or deployment. Build locally from a clean committed checkout
with deployments/cloud-run/overlays/geonode-cloud-runtime/build-local-image.sh geonoxt:cloudrun-802bc75-f7a4286-cc9ece0-20261216.
The script materializes maintained patches in the ignored target directory,
checks COG and MapStore inputs, and pins the Docker base in that generated
context. Record the resulting registry digest in the deployment plan.

The source of the live OpenTofu state and root for geonoxt-dev-geoserver and
geonoxt-dev-geonode was not found in the connected repositories. Do not
apply a replacement root. Recover the original backend and root, compare
state with live revisions and inspect the full plan before changing traffic.
The current GeoServer revision groups nine containers and scales them together;
independent WMS/WFS scaling requires a routing and service migration in that
root. The requested cap is three instances per service, with 1 CPU and 1 GiB as
the initial reference. Preserve database and storage bindings. The live group
has maxScale 2 and concurrency 4; see the deployment changelog for pool estimates.
No infrastructure changes are made by this profile.

The MapStore wheel declares Django <5.3. The Dockerfile installs the pinned wheel with --no-deps after installing GeoNoXT, which requires Django 6.1.3. Verify runtime compatibility in Cloud Run.
