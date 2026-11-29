# GeoNode + GeoServer Cloud local deployment

This local Compose deployment is maintained under `veogeo/deployment`; it does not edit upstream GeoNode Compose files. The launcher makes an isolated copy of upstream `docker-compose.yml` under the ignored `veogeo/target` directory and renames only its monolithic GeoServer service there. The Cloud services use persistent PostGIS volumes and `pgconfig` as their only GeoServer catalog. The generated Compose excludes the monolithic GeoServer service.

GeoNode and GeoServer Cloud share the existing GeoNode PostGIS server. GeoNode keeps its `geonode` and `geonode_data` databases; GeoServer Cloud keeps its catalog and ACL in the separate `geoserver` database, under the `pgconfig` and `acl` schemas. GeoServer Cloud’s JNDI PostGIS datasource points to GeoNode’s `geonode_data` database. The launcher materializes and adjusts ignored local copies of GeoServer Cloud Compose files, leaving the upstream checkout untouched.

The `NOXT_GEOSERVER_CLOUD_TAG` value in `.env.geoserver-cloud` selects one immutable GeoServer Cloud build for all Cloud images. The local stack is pinned to `cn-vg-4ac3c194e074307efdbdda32b3c6131377165cf3`, published by the successful [manual Actions build](https://github.com/veogeo/geoserver-cloud/actions/runs/45054234518). Bearer JWT validation is packaged in each GeoServer service image and is controlled by `NOXT_GEOSERVER_CLOUD_BEARER_AUTH_ENABLED`; the local `.env.geoserver-cloud` opts in with `true`.

Authentication components are separate: the inherited `geonode-oauth2` setting is forced off by this deployment; interactive OIDC login is enabled only in WebUI; and service-side Bearer JWT validation protects API and OGC requests. Keep the `GEOSERVER_SECURITY_GEONODE_ENABLED=false` override while the upstream Cloud default remains `true`. See [authentication and overlay transition notes](OVERLAY-TO-HARD-FORK.md) before removing or replacing deployment overlays.

The GeoNode Compose layer mounts SLDService JARs only into restconfig; compose.sh up asks the GeoServer Cloud checkout to build its Cloud-owned SLDService module into the ignored Cloud veogeo/target directory before starting services. Those JARs are mounted at `/opt/sldservice_libs` and added through `LOADER_PATH` so they do not mask image libraries under `/opt/additional_libs`. The authenticated `/gsxt/rest/sldservice/capabilities.{json,xml}` endpoint exposes only global, read-only classifier metadata. Layer-specific `/gsxt/datasets/{id}/rest/sldservice/...` requests remain restricted by the dataset's `view_resourcebase` permission.

The Cloud Compose overlay selects `geonoxt.settings_gsxt_overlay` for Django and Celery. That settings wrapper keeps GeoNode routes and adds `/gsxt/rest/sldservice/capabilities.{json,xml}`, `/gsxt/datasets/{id}/rest/...`, and `/gsxt/pdf/...`; GeoServer OGC layer routes remain direct. The launcher materializes the GeoNoXT overlay into the ignored
`veogeo/target/reimplementation/source` directory and mounts that copy into
Django and Celery. The former `veogeo/target/geonode-cloud/source` directory is
kept as a rollback copy; deployment never removes database or uploaded-data
volumes.

From the GeoNode repository root, start the stack with:

```sh
./veogeo/deployment/compose.sh up -d
```

After a new GeoServer Cloud image build has been published and its tag is set in `.env.geoserver-cloud`, refresh the Cloud services from GHCR without restarting their dependencies:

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
