from __future__ import annotations

import os
import stat
import sys
from pathlib import Path
from types import ModuleType, SimpleNamespace

import pytest
from django.core.files.base import ContentFile
from django.test import override_settings

from veogeo_geonode_storages import StorageAccess, StorageRef
from veogeo_geonode_storages.exceptions import (
    BackendNotConfigured,
    CapabilityNotSupported,
    StorageObjectNotFound,
)
from tests.backends import MemoryStorage


def test_django_filesystem_storage_supports_regular_object_operations(storage_settings):
    access = StorageAccess()
    ref = access.save(StorageRef("datasets", "nested/source.bin"), ContentFile(b"payload"))

    assert ref == StorageRef("datasets", "nested/source.bin")
    assert access.exists(ref)
    assert access.size(ref) == 7
    assert access.url(ref).endswith("nested/source.bin")
    assert access.listdir(StorageRef("datasets", "nested")) == ([], ["source.bin"])
    with access.open(ref) as stream:
        assert stream.read() == b"payload"
    access.delete(ref)
    assert not access.exists(ref)


def test_local_path_returns_persistent_filesystem_path(storage_settings):
    access = StorageAccess()
    ref = access.save(StorageRef("datasets", "source.tif"), ContentFile(b"raster"))

    with access.local_path(ref) as path:
        assert Path(path).read_bytes() == b"raster"
    assert Path(path).is_file()


def test_local_path_materializes_remote_object_privately_and_cleans_it(storage_settings):
    access = StorageAccess()
    ref = access.save(StorageRef("memory", "deep/source.tif"), ContentFile(b"remote"))

    with access.local_path(ref, purpose="unit-test") as path:
        assert Path(path).read_bytes() == b"remote"
        assert stat.S_IMODE(os.stat(path).st_mode) == 0o600
        assert Path(path).parent == Path(storage_settings / "temporary")
    assert not Path(path).exists()


def test_local_path_enforces_materialization_limit(storage_settings):
    access = StorageAccess()
    ref = access.save(StorageRef("memory", "large.bin"), ContentFile(b"12345"))

    with override_settings(VEOGEO_STORAGES_MAX_MATERIALIZE_BYTES=4):
        with pytest.raises(CapabilityNotSupported, match="exceeds temporary materialization limit"):
            with access.local_path(ref):
                pytest.fail("oversized object was materialized")


def test_local_path_cleans_remote_temp_even_when_consumer_fails(storage_settings):
    access = StorageAccess()
    ref = access.save(StorageRef("memory", "source.bin"), ContentFile(b"remote"))
    local_path = None

    with pytest.raises(RuntimeError, match="consumer failed"):
        with access.local_path(ref) as local_path:
            raise RuntimeError("consumer failed")
    assert not Path(local_path).exists()


def test_replace_overwrites_exact_key_and_preserves_old_value_on_failure(storage_settings):
    access = StorageAccess()
    ref = StorageRef("memory", "source.bin")
    access.save(ref, ContentFile(b"old"))

    access.replace(ref, ContentFile(b"new"))
    with access.open(ref) as stream:
        assert stream.read() == b"new"

    MemoryStorage.fail_next_target = ref.name
    with pytest.raises(OSError, match="injected storage write failure"):
        access.replace(ref, ContentFile(b"failed"))
    with access.open(ref) as stream:
        assert stream.read() == b"new"
    assert not any(name.startswith(".veogeo-restore/") for name in MemoryStorage.objects)


def test_missing_alias_and_object_have_typed_errors(storage_settings):
    access = StorageAccess()
    with pytest.raises(BackendNotConfigured):
        access.exists(StorageRef("unknown", "file.bin"))
    with pytest.raises(StorageObjectNotFound):
        access.open(StorageRef("memory", "missing.bin"))


def test_vsi_and_geoserver_mappings_are_explicit_and_credential_free(storage_settings):
    access = StorageAccess()
    ref = StorageRef("datasets", "resources/1/source.tif")
    with pytest.raises(CapabilityNotSupported):
        access.gdal_vsi_uri(ref)
    with pytest.raises(CapabilityNotSupported):
        access.gdal_vsi_uri(ref, operation="write")

    with override_settings(
        VEOGEO_STORAGES_VSI={"datasets": {"handler": "vsigs", "bucket": "bucket-1", "prefix": "data"}},
        VEOGEO_STORAGES_GEOSERVER={"datasets": {"uri_prefix": "/mnt/geoserver-data"}},
    ):
        assert access.gdal_vsi_uri(ref) == "/vsigs/bucket-1/data/resources/1/source.tif"
        assert access.geoserver_uri(ref) == "/mnt/geoserver-data/resources/1/source.tif"


def test_vsi_mapping_rejects_invalid_handler_and_bucket(storage_settings):
    access = StorageAccess()
    ref = StorageRef("datasets", "source.tif")
    with override_settings(VEOGEO_STORAGES_VSI={"datasets": {"handler": "vsigs/nested", "bucket": "b"}}):
        with pytest.raises(CapabilityNotSupported, match="Invalid GDAL VSI mapping"):
            access.gdal_vsi_uri(ref)


def test_gdal_dataset_uses_vsi_then_falls_back_to_local_materialization(storage_settings, monkeypatch):
    access = StorageAccess()
    ref = access.save(StorageRef("memory", "source.tif"), ContentFile(b"raster"))
    calls = []
    opened = SimpleNamespace(GetRasterBand=lambda _index: True)

    def open_ex(source, flags):
        calls.append((source, flags))
        if source.startswith("/vsigs/"):
            return None
        assert Path(source).read_bytes() == b"raster"
        return opened

    fake_gdal = SimpleNamespace(OF_READONLY=1, OF_RASTER=2, OpenEx=open_ex)
    monkeypatch.setitem(sys.modules, "osgeo", ModuleType("osgeo"))
    sys.modules["osgeo"].gdal = fake_gdal
    with override_settings(VEOGEO_STORAGES_VSI={"memory": {"handler": "vsigs", "bucket": "bucket"}}):
        with access.gdal_dataset(ref) as dataset:
            assert dataset is opened
            assert len(calls) == 2
            assert calls[0][0] == "/vsigs/bucket/source.tif"
            assert Path(calls[1][0]).exists()
        assert not Path(calls[1][0]).exists()
