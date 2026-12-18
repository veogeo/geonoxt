import pytest

from veogeo_geonode_storages import StorageRef
from veogeo_geonode_storages.exceptions import InvalidStorageRef


def test_storage_ref_serializes_and_round_trips_reserved_characters():
    ref = StorageRef("datasets", "a folder/source #1.tif")

    assert ref.as_uri() == "storage://datasets/a%20folder/source%20%231.tif"
    assert StorageRef.from_value(ref.as_uri()) == ref
    assert StorageRef.from_value(ref.as_dict()) == ref


@pytest.mark.parametrize(
    "alias,name",
    [
        ("", "file.tif"),
        ("../datasets", "file.tif"),
        ("datasets", ""),
        ("datasets", "/absolute/file.tif"),
        ("datasets", "a/../file.tif"),
        ("datasets", "a//file.tif"),
        ("datasets", "a\\file.tif"),
        ("datasets", "a\x00b"),
    ],
)
def test_storage_ref_rejects_invalid_aliases_and_keys(alias, name):
    with pytest.raises(InvalidStorageRef):
        StorageRef(alias, name)


def test_storage_ref_requires_explicit_alias_for_bare_names():
    with pytest.raises(InvalidStorageRef):
        StorageRef.from_value("folder/file.tif")
    assert StorageRef.from_value("folder/file.tif", default_storage="datasets") == StorageRef(
        "datasets", "folder/file.tif"
    )
