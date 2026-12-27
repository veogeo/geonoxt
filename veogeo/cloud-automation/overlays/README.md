# Overlay map for cn-vg

The maintained GeoNode source is assembled without editing the upstream
checkout. `veogeo/deployment/materialize_overlay.py` first applies every
`veogeo/patches/*.patch` in the exact order recorded in
`veogeo/patches/order.txt`, then copies the GeoNoXT modules and both storage
packages into an isolated tree. A missing, duplicate, or unlisted patch stops
materialization.

The Cloud Run build adds these overlays through
`deployments/cloud-run/overlays/geonode-cloud-runtime/prepare_context.py`:

| Overlay | Maintained content | Cloud Run use |
| --- | --- | --- |
| `geonode-taskferry-overlay/` | Taskferry consumer, profile requirements | Source module and requirements |
| `geoserver-cloud-runtime-overlay/` | GeoServer runtime settings, Compose profiles | GeoNoXT runtime settings module |
| `veogeo-geonode-api-overlay/` | API v4 packages, wiring patches, contracts | API packages and route wiring |
| `veogeo-geonode-storages/` | Storage adapter, Cloud Run consumer, management commands | Consumer source, package, and runtime patches |

The Cloud Run materializer copies the overlay source modules first, then
applies its runtime patches in the order written in `prepare_context.py`.
Storage's Taskferry payload patch runs after API wiring and before the current
source compatibility patch. It checks for the storage behavior already present
in the pinned GeoNoXT base. The storage adapter is installed from its own
`packages/veogeo-geonode-storages/` project during the image build.

The local/Compose consumer under `veogeo/src/veogeo_geonode_storage_overlay/`
is deliberately different from the Cloud Run consumer under
`veogeo-geonode-storages/source/veogeo_geonode_storage_overlay/`: Cloud Run
adds Taskferry handoff, thumbnails, and 3D Tiles staging. Both use the same
adapter API. The repository-root `veogeo_geonode_storage_overlay` and
`veogeo_geonode_storages` paths are compatibility symlinks for existing Python
imports and packaging. Do not edit the links' targets through the root path;
edit the maintained files under `veogeo/`.

See each overlay's README for its contracts. Changes to an integration patch
must retain its place in the documented sequence and pass materialization
against the pinned base before a release PR targeting `cn-vg`.
