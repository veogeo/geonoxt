# Authentication and overlay transition notes

This note records the current authentication boundary and the path for moving GeoServer Cloud changes out of deployment overlays and into the maintained Cloud fork. It is an inventory and migration checklist, not a request to remove overlays now.

## Authentication inventory

| Component | Current location | Purpose | Deployment decision |
| --- | --- | --- | --- |
| Legacy `geonode-oauth2` | Upstream Cloud config retains `geonode-oauth2.enabled: ${geoserver.security.geonode.enabled:true}`. The local GeoNoxT Compose overlay sets `GEOSERVER_SECURITY_GEONODE_ENABLED=false`. The current Cloud images do not contain the legacy extension JAR. | Classic GeoServer integration that authenticated GeoServer requests through GeoNode OAuth2. | Keep the GeoNode-side `false` override while the upstream default is `true`. Do not delete or rewrite the upstream default as part of GeoNode deployment work. |
| OIDC WebUI login | `geoserver-cloud/veogeo/security/oidc-login`; enabled only for the `webui` service. Its stored filter is named `oidc` and uses GeoServer's `oauth2LoginAuthentication` XStream alias. | Browser login to GeoServer WebUI through an OIDC provider. OIDC uses OAuth 2.0 authorization flows; this is not the legacy GeoNode plugin. | Preserve the WebUI login. Because the catalog/security configuration is shared, any service reading that filter config must have the OIDC core provider available. |
| Service Bearer JWT | `geoserver-cloud/veogeo/security/service-bearer-auth`; enabled on the GeoServer services through the deployment environment. | Validates signed access JWTs on API and OGC requests. | Keep separate from browser login. The gateway forwards the `Authorization` header; service apps validate it. |

The warning `CannotResolveClassException: oauth2LoginAuthentication` in `restconfig` concerns the OIDC WebUI filter, not `geonode-oauth2`. The published Cloud image set at tag `cn-vg-4ac3c194e074307efdbdda32b3c6131377165cf3` was healthy, but its `restconfig` image could not deserialize that shared OIDC filter because the OIDC core provider was only packaged in WebUI. GeoServer Cloud now has a compatibility configuration and image overlay that make the core provider available to non-WebUI services without enabling the interactive login initializer there. GeoNoXT's SLDService mount must use a separate loader directory and append it to `LOADER_PATH`; mounting over `/opt/additional_libs` hides libraries baked into the Cloud image.

## Moving from overlays to a maintained Cloud fork

The goal is to carry Cloud-wide behavior in the GeoServer Cloud repository and keep only GeoNode deployment choices in GeoNoXT. Move features deliberately and remove overlay machinery only after the replacement is built and verified.

1. Inventory each overlay file and patch. Mark it as Cloud-wide, GeoNode-specific, or temporary migration glue.
2. Move Cloud-wide behavior into tracked GeoServer Cloud modules, image builds, configuration, or workflows. Keep GeoNode-specific values such as the shared PostgreSQL host, the disabled legacy plugin override, and GeoNode mounts in GeoNoXT.
3. Build and publish one immutable Cloud image tag containing the moved behavior. Update the local stack to that tag and confirm each affected service runs it.
4. Check behavior that overlays currently supply: Bearer validation, OIDC WebUI login, OGC routing, SLDService registration, ACL, shared catalog access, and uploaded-file mounts.
5. Remove an overlay, patch, bind mount, or generated copy only after the corresponding behavior has a tracked Cloud implementation and the local deployment no longer references it. Keep the previous image tag and persistent data for rollback; do not remove database or upload volumes as part of code cleanup.

Do not copy GeoNode application code into GeoServer Cloud to complete this transition. Cloud owns generic GeoServer Cloud behavior; GeoNoXT owns the configuration and patches required only to integrate GeoNode.
