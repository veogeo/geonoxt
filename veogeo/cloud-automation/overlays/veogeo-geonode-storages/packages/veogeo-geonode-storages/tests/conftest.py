from __future__ import annotations

import sys
from pathlib import Path

import pytest
from django.conf import settings


PACKAGE_ROOT = Path(__file__).resolve().parents[1]
OVERLAY_ROOT = PACKAGE_ROOT.parents[1]
sys.path.insert(0, str(PACKAGE_ROOT / "src"))
sys.path.insert(0, str(OVERLAY_ROOT / "source"))

if not settings.configured:
    settings.configure(
        SECRET_KEY="veogeo-storage-tests",
        INSTALLED_APPS=[],
        DEFAULT_AUTO_FIELD="django.db.models.AutoField",
        STORAGES={
            "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
            "media": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
            "datasets": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
            "legacy_assets": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
            "staticfiles": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
            "memory": {"BACKEND": "tests.backends.MemoryStorage"},
        },
        VEOGEO_STORAGES_TEMP_ROOT="/tmp/veogeo-storage-tests",
        VEOGEO_STORAGES_MAX_MATERIALIZE_BYTES=1024 * 1024,
        VEOGEO_STORAGES_VSI={},
        VEOGEO_STORAGES_GEOSERVER={},
        VEOGEO_DATASETS_STORAGE_ALIAS="datasets",
    )
    import django

    django.setup()


@pytest.fixture(autouse=True)
def clean_memory_storage():
    from tests.backends import MemoryStorage

    MemoryStorage.objects.clear()
    MemoryStorage.fail_next_target = None
    yield
    MemoryStorage.objects.clear()


@pytest.fixture
def storage_settings(tmp_path):
    from django.test import override_settings

    storages = {
        "default": {
            "BACKEND": "django.core.files.storage.FileSystemStorage",
            "OPTIONS": {"location": str(tmp_path / "default")},
        },
        "media": {
            "BACKEND": "django.core.files.storage.FileSystemStorage",
            "OPTIONS": {"location": str(tmp_path / "media")},
        },
        "datasets": {
            "BACKEND": "django.core.files.storage.FileSystemStorage",
            "OPTIONS": {"location": str(tmp_path / "datasets")},
        },
        "legacy_assets": {
            "BACKEND": "django.core.files.storage.FileSystemStorage",
            "OPTIONS": {"location": str(tmp_path / "legacy")},
        },
        "staticfiles": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
        "memory": {"BACKEND": "tests.backends.MemoryStorage"},
    }
    with override_settings(
        STORAGES=storages,
        VEOGEO_STORAGES_TEMP_ROOT=str(tmp_path / "temporary"),
        VEOGEO_STORAGES_MAX_MATERIALIZE_BYTES=1024 * 1024,
        VEOGEO_STORAGES_VSI={},
        VEOGEO_STORAGES_GEOSERVER={},
        VEOGEO_DATASETS_STORAGE_ALIAS="datasets",
    ):
        yield tmp_path
