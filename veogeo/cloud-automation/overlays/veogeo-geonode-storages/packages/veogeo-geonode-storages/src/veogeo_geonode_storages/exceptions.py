class StorageAdapterError(Exception):
    """Base error for storage adapter failures."""


class InvalidStorageRef(StorageAdapterError, ValueError):
    """The storage alias or relative object name is invalid."""


class BackendNotConfigured(StorageAdapterError, LookupError):
    """The requested Django STORAGES alias is not configured."""


class CapabilityNotSupported(StorageAdapterError, NotImplementedError):
    """The selected backend cannot provide the requested access capability."""


class StorageObjectNotFound(StorageAdapterError, FileNotFoundError):
    """The referenced object does not exist."""
