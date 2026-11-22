# GeoNode + GeoServer Cloud local deployment

This local Compose deployment is maintained under `veogeo/deployment`; it does not edit upstream GeoNode Compose files. The launcher makes an isolated copy of upstream `docker-compose.yml` under the ignored `veogeo/target` directory and renames only its monolithic GeoServer service there. The Cloud services use persistent PostGIS volumes and `pgconfig` as their only GeoServer catalog. The generated Compose excludes the monolithic GeoServer service.

The GeoNode PostGIS initialization script creates the separate `geonode_data` database on first initialization. GeoServer Cloud stores its catalog in the persistent `pgconfig` schema of its own PostgreSQL database.

The `NOXT_GEOSERVER_CLOUD_TAG` value in `.env.geoserver-cloud` selects one immutable GeoServer Cloud build for all Cloud images. It is pre-pinned to `cn-vg-12ee9b3bfc1b8a94947833caac0bd02f0f186e02`, the current `cn-vg` HEAD. If the manual Actions build publishes this exact commit, no tag edit is needed; if it builds another commit, set the variable to that run's `cn-vg-<commit SHA>` tag. Bearer JWT validation is packaged in each GeoServer service image and is controlled by `NOXT_GEOSERVER_CLOUD_BEARER_AUTH_ENABLED`; the sample sets it to `false`, so it must be changed to `true` to activate it. The local `.env.geoserver-cloud` currently opts in with `true`.

The Cloud Compose overlay selects `geonoxt.settings_gsxt_overlay` for Django and Celery. That settings wrapper keeps GeoNode routes and adds `/gsxt/datasets/{id}/rest/...` and `/gsxt/pdf/...`; GeoServer OGC layer routes remain direct. The launcher materializes the GeoNoXT overlay into the ignored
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
./veogeo/deployment/compose.sh up -d --pull always --no-deps config geoserver webui wfs wms wcs wps restconfig gwc
```

Validate the resolved services without starting them:

```sh
./veogeo/deployment/compose.sh config --services
```

Stop it without deleting its persistent data with:

```sh
./veogeo/deployment/compose.sh down
```
