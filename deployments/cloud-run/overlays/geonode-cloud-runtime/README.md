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
with deployments/cloud-run/overlays/geonode-cloud-runtime/build-local-image.sh geonoxt:cloudrun-802bc75-f7a4286-b3d4859-20261216.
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


The canonical lock is compared with the shared runtime lock before building.
The local build entry point delegates to the existing shared runtime build.
Set `MAPSTORE_SOURCE_REPO_ROOT` and `MAPSTORE_CLIENT_WHEEL_PATH` to the pinned
source checkout and verified release wheel. Local and Cloud Run release
references are updated together after a new image is verified.

The Python constraints are the package versions observed in the active
Cloud Run revision. The shared Docker build uses them for runtime and build
dependencies. Local source packages, the checksum-verified MapStore wheel and
the pinned PyCSW archive retain their existing sources. The build uses the
current Git checkout; the lock's GeoNoXT commits identify the deployed baseline.

### 3D Tiles geodetic projection

The GeoNoXT base is pinned in `environment.lock.json`. The overlay applies
`geonode-3dtiles-geodetic-convergence.patch` immediately after
`geonode-3dtiles-globe-placement.patch`. It corrects the convergence test in
`scaleToGeodeticSurface`, bounds iteration, rejects invalid ECEF positions and
uses a complete identity matrix for untransformed volumes. This prevents a
surface-level ECEF center from occupying an upload worker indefinitely.
The patch adds focused projection tests. Cloud Run's
`verify-3d-placement.py` checks a real synthetic upload, its WGS84 extent,
stored GLB and completed execution, then removes the test resource.
