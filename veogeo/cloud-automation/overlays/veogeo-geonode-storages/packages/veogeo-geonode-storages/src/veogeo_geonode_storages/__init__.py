"""Django Storage access adapters used by GeoNoXT overlays."""

from .access import StorageAccess, storage_access
from .exceptions import (
    BackendNotConfigured,
    CapabilityNotSupported,
    InvalidStorageRef,
    StorageObjectNotFound,
)
from .references import StorageRef

__all__ = [
    "BackendNotConfigured",
    "CapabilityNotSupported",
    "InvalidStorageRef",
    "StorageAccess",
    "StorageObjectNotFound",
    "StorageRef",
    "storage_access",
]
