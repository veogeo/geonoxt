# veogeo-geonode-storages

Django Storage adapter and explicit file access capabilities for GeoNode
overlays. It does not implement cloud providers; configure Django `STORAGES`
with the provider package appropriate to the deployment.

```python
from veogeo_geonode_storages import StorageRef, storage_access

ref = StorageRef("datasets", "resource/123/source.tif")
with storage_access.local_path(ref, purpose="gdal-import") as filename:
    ...  # call a library that requires an OS filename

vsi_uri = storage_access.gdal_vsi_uri(ref, operation="read")
```

VSI mappings are explicit `VEOGEO_STORAGES_VSI` settings, keyed by Django
storage alias. Do not put credentials in these mappings or returned URIs. GDAL
authentication is configured on the process identity/environment.

See the parent overlay's design and implementation plan before integrating
consumer patches.

The package's focused tests are in `tests/` and run with:

```bash
python -m pip install -e '.[test]'
python -m pytest
```

After applying the overlay to a GeoNoXT checkout, the
`check_veogeo_storage` Django management command probes a configured alias by
writing, reading, locally materializing, checksumming, and deleting a unique
object. It can also verify a raster through GDAL and a storage object through
the filesystem path visible to GeoServer. Run it inside the same image,
identity, and mounts used by the target runtime; a Cloud Run Job is the intended
way to run the command without exposing a diagnostic HTTP endpoint.
