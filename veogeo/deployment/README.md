# GeoNode + GeoServer Cloud local deployment

This local Compose deployment is maintained under `veogeo/deployment`; it does not edit upstream GeoNode Compose files. The launcher makes an isolated copy of upstream `docker-compose.yml` under the ignored `veogeo/target` directory and renames only its monolithic GeoServer service there. The Cloud services use persistent PostGIS volumes and `pgconfig` as their only GeoServer catalog. The generated Compose excludes the monolithic GeoServer service.

GeoNode and GeoServer Cloud share the existing GeoNode PostGIS server. GeoNode keeps its `geonode` and `geonode_data` databases; GeoServer Cloud keeps its catalog and ACL in the separate `geoserver` database, under the `pgconfig` and `acl` schemas. GeoServer Cloud’s JNDI PostGIS datasource points to GeoNode’s `geonode_data` database. The launcher materializes and adjusts ignored local copies of GeoServer Cloud Compose files, leaving the upstream checkout untouched.

The local Compose samples set `NOXT_GEOSERVER_CLOUD_TAG=latest`, the moving multi-architecture GHCR tag published after a successful `cn-vg` build. Pull the images again to pick up a newer build; an existing container does not update when the tag moves. Set `NOXT_GEOSERVER_CLOUD_TAG=cn-vg-<full SHA>` and the matching gateway image when you need a reproducible local run. Cloud Run uses the independently verified image digests in `environment.lock.json`. Bearer JWT validation is packaged in each GeoServer service image and is controlled by `NOXT_GEOSERVER_CLOUD_BEARER_AUTH_ENABLED`; the tracked example and overlay default to `false`. Set it to `true` in your local `.env.geoserver-cloud` to enable validation with a configured JWT issuer.

Authentication components are separate: the inherited `geonode-oauth2` setting is forced off by this deployment; interactive OIDC login is enabled only in WebUI; and service-side Bearer JWT validation protects API and OGC requests. Keep the `GEOSERVER_SECURITY_GEONODE_ENABLED=false` override while the upstream Cloud default remains `true`. See [authentication and overlay transition notes](OVERLAY-TO-HARD-FORK.md) before removing or replacing deployment overlays.

The GeoNode Compose layer mounts SLDService JARs only into restconfig; compose.sh up asks the GeoServer Cloud checkout to build its Cloud-owned SLDService module into the ignored Cloud veogeo/target directory before starting services. Those JARs are mounted at `/opt/sldservice_libs` and added through `LOADER_PATH` so they do not mask image libraries under `/opt/additional_libs`. The authenticated `/gsxt/rest/sldservice/capabilities.{json,xml}` endpoint exposes only global, read-only classifier metadata. Layer-specific `/gsxt/datasets/{id}/rest/sldservice/...` requests remain restricted by the dataset's `view_resourcebase` permission.

The Cloud Compose overlay selects `geonoxt.settings_gsxt_overlay` for Django and Celery. That settings wrapper keeps GeoNode routes and adds `/gsxt/rest/sldservice/capabilities.{json,xml}`, `/gsxt/datasets/{id}/rest/...`, and `/gsxt/pdf/...`; GeoServer OGC layer routes remain direct. The launcher materializes the GeoNoXT overlay into the ignored
`veogeo/target/reimplementation/source` directory and mounts that copy into
Django and Celery. The former `veogeo/target/geonode-cloud/source` directory is
kept as a rollback copy; deployment never removes database or uploaded-data
volumes.

Media delivery is selectable without changing upstream code. Compose/VM defaults
to `NOXT_MEDIA_SERVING_MODE=nginx`; Nginx proxies `/uploaded/` to GeoNode so the
same permission check runs as in Cloud Run. Set
`NOXT_MEDIA_SERVING_MODE=django` when no Nginx proxy is in front of the
application, as in Cloud Run. Both use the same `/uploaded/` URL and read from
`MEDIA_ROOT`, so GCS FUSE persists Cloud Run writes while the shared Compose
volume continues to work on VM. The route serves only files registered as
resource thumbnails and checks `view_resourcebase`; dataset and document files
continue through GeoNode's permission-checked asset download endpoints.

Cloud Run uses a separate static-file path: the image build runs `collectstatic`
into `/usr/src/geonode/staticfiles/`, and WhiteNoise serves `/static/` from that
image directory. Do not mount `STATIC_ROOT` in GCSFuse or run `invoke statics`
to publish files into the bucket. The Cloud Run GCSFuse mount is only for
`MEDIA_ROOT` and `ASSETS_ROOT`; Compose's existing local Nginx/static-volume
routing remains unchanged.

From the GeoNode repository root, start the stack with:

```sh
./veogeo/deployment/compose.sh up -d
```

After a new GeoServer Cloud image build has been published, refresh the Cloud services from GHCR without restarting their dependencies:

```sh
./veogeo/deployment/compose.sh up -d --pull always --no-deps config acl geoserver webui wfs wms wcs wps restconfig gwc
```

Validate the resolved services without starting them:

```sh
./veogeo/deployment/compose.sh config --services
```

Stop it without deleting its persistent data with:

```sh
./veogeo/deployment/compose.sh down
```

Taskferry pilot notes, provider profiles, build instructions, and compatibility boundaries are in [TASKFERRY.md](taskferry/README.md). The Taskferry integration is disabled by default and must be enabled explicitly in `.env.geoserver-cloud`.

## Seguimiento de incidencias

Consulte [el índice de incidencias y el procedimiento de seguimiento](ISSUE-TRACKING.md).


### Silent OIDC authorization

The Cloud profile handles anonymous authorization-code requests with `prompt=none` in `geonoxt.oidc_authorize.CloudAuthorizationView`. The toolkit validates the client and redirect URI before a `login_required` response is sent. The existing provider handles interactive, authenticated and non-Cloud requests.

The final overlay patch `geonode-oidc-silent-authorization.patch` targets the GeoNoXT source at `ea7c50ef20a10c7593948b6b20a35faf2e284548`, after the thumbnail validation patch. It inserts the route before the toolkit include. The original namespaced route remains available for URL reversing. Run `python manage.py test geonoxt.tests.test_oidc_authorize` against a materialized runtime. See [#117](https://github.com/veogeo/geonoxt/issues/117) for runtime verification and deployment status.
