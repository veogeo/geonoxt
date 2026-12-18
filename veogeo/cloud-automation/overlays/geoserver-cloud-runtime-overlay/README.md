# GeoServer Cloud runtime overlay

This deployment overlay configures the public GeoServer base path and the
gateway's global CORS origin allowlist for the combined GeoNode + GeoServer
Cloud Compose stack. There, the gateway service is named `geoserver`. The
overlay changes container environment only; it does not modify upstream
source trees.

## Path contract

| Deployment | `GEOSERVER_BASE_PATH` | Public URL shape |
| --- | --- | --- |
| VM | `/geoserver` | `https://host/geoserver/...` |
| Kubernetes | `/geoserver` | `https://host/geoserver/...` |
| Cloud Run | empty string | `https://service-url/...` |

The Cloud Run value is empty because that service owns its hostname and serves
GeoServer from its root. For VM and Kubernetes, the gateway and GeoServer
service containers must receive the same base path so generated URLs agree
with gateway routing.

No Kubernetes manifests are included yet. When that deployment is added, keep
these values in its Kubernetes overlay (for example, a ConfigMap or Helm
values), rather than copying changes into upstream charts or source.

## CORS

The gateway's upstream global CORS configuration allows `*` by default. This
overlay makes the allowed origins configurable through
`GEOSERVER_CORS_ALLOWED_ORIGINS` while retaining that default. To limit access
to GeoNode, set the exact browser origin, for example:

```dotenv
GEOSERVER_CORS_ALLOWED_ORIGINS=https://maps.example.org
```

Multiple origins can be comma-separated. Include the scheme and port if the
browser uses a non-default port. This controls browser cross-origin access; it
does not replace authentication or GeoServer authorization.

## Compose use on a VM

Copy `.env.vm.example` to a local runtime env file, then include the reference
overlay when using `cloud-reference-compose.yml`:

```sh
cp overlays/geoserver-cloud-runtime-overlay/.env.vm.example .env.cloud.runtime
docker compose \
  --env-file .env.cloud \
  --env-file .env.cloud.runtime \
  -f cloud-reference-compose.yml \
  -f overlays/geoserver-cloud-runtime-overlay/compose.reference.override.yml \
  config --quiet
```

Use the same two env files and compose files for `pull`, `up`, `ps`, `logs`, and
`down`. Set `GEOSERVER_BASE_PATH=` in the runtime env file only when composing a
Cloud Run-oriented local configuration; the Cloud Run service itself should
receive that empty value directly as an environment variable.

## Kubernetes and Cloud Run contract

The deployment-specific runtime config must set `GEOSERVER_BASE_PATH` on the
gateway and every GeoServer service. The gateway additionally receives
`SPRING_APPLICATION_JSON` with
`spring.cloud.gateway.server.webmvc.globalcors.cors-configurations.[/**].allowedOrigins`
set from `GEOSERVER_CORS_ALLOWED_ORIGINS` (default `*`). The Kubernetes overlay
can render these settings when its manifests are introduced; Cloud Run service
definitions should inject them directly.

The combined stack already gives the gateway the `geoserver` DNS name expected
by GeoNode and Nginx. Use `compose.runtime.override.yml` for that stack; use
`compose.reference.override.yml` for the standalone reference stack, whose
gateway service is named `gateway`. Both pin the eight published GeoServer
Cloud service images together through `GEOSERVER_CLOUD_IMAGE_NAMESPACE` and
`GEOSERVER_CLOUD_VERSION`. The checked-in VM example currently selects the
multi-architecture build from workflow run 48921649528.
