# GeoNoXT Cloud Run OpenTofu

This root manages the existing development deployment in geonoxt-dev-1.
The imported configuration was checked against the existing state and live
Cloud Run revisions. Source file hashes and the state lineage are recorded in
source-manifest.json. State, plans and credentials must remain private.

The release inputs come from overlays/geonode-cloud-runtime/environment.lock.json.
The web service and bootstrap job use the same GeoNoXT image tag. GeoServer
uses the published Artifact Registry digests and the existing ACL digest. Build and publish
the GeoNoXT image and the GeoServer overlay images before planning.

Use OpenTofu 1.13.11 and the providers in .terraform.lock.hcl. Initialize with
tofu init -lockfile=readonly. Supply the existing verified local state using
-state with its absolute path. Keep a protected backup and never commit it.
For example, set STATE to the existing state path and PLAN to a private path.
Run the release verifier, then tofu plan -state="$STATE" -out="$PLAN".
Review the entire plan for unexpected changes or replacements before applying
that saved plan with tofu apply "$PLAN". The plan and state can contain secrets.

The current service groups the GeoServer containers on localhost and scales
them together. The medium profile caps the group at two instances, with
separate container limits and shared PostgreSQL pools. Splitting WMS and WFS
into independently scaled services requires a routing migration.

### Independent GeoServer Cloud services

The existing public GeoServer URL serves the gateway. ACL, REST, Web UI and the
OGC services run as separate Cloud Run services with internal ingress. The
gateway routes to their Cloud Run URLs through the runtime VPC. Internal ingress
is the network boundary and GeoServer authentication remains enabled. Internal
services allow invocation within that boundary without Cloud Run IAM tokens.

All services scale to zero. GeoServer clients allow up to 180 seconds for
ACL to start. When enabled, Cloud Scheduler requests the internal liveness
endpoints of ACL, REST, WMS, WFS, WPS, WCS and GWC directly. Requests are
staggered by two minutes and each service repeats every 16 minutes by default.
Cron jobs are grouped by their minute and hour patterns to preserve the interval
across hour boundaries. Scheduler can reach the default Cloud Run URL of an
internal service in the same project. Gateway and Web UI are excluded.
These requests reduce cold starts without setting minimum instances. Cold starts
and delivery of background catalog events depend on service lifecycle and
Pub/Sub behavior. Monitor catalog synchronization and SQL connections when
changing instance limits.
