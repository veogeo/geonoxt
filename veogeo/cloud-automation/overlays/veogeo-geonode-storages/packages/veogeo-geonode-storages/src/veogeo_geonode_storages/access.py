from __future__ import annotations

import logging
import os
import shutil
import tempfile
import uuid
from contextlib import contextmanager
from pathlib import Path
from typing import BinaryIO, Iterator

from django.conf import settings
from django.core.files.storage import storages

from .exceptions import BackendNotConfigured, CapabilityNotSupported, StorageObjectNotFound
from .references import StorageRef

logger = logging.getLogger(__name__)


class StorageAccess:
    """Resolve logical refs through Django Storage and explicit capabilities."""

    def storage(self, ref: StorageRef):
        try:
            return storages[ref.storage]
        except (KeyError, InvalidStorageAlias) as exc:
            raise BackendNotConfigured(f"Django storage alias is not configured: {ref.storage}") from exc

    def open(self, ref: StorageRef, mode: str = "rb"):
        ref = StorageRef.from_value(ref)
        backend = self.storage(ref)
        if not backend.exists(ref.name):
            raise StorageObjectNotFound(f"Storage object does not exist: {ref.storage}:{ref.name}")
        return backend.open(ref.name, mode)

    def save(self, ref: StorageRef, content: BinaryIO) -> StorageRef:
        ref = StorageRef.from_value(ref)
        name = self.storage(ref).save(ref.name, content)
        return StorageRef(ref.storage, name)

    def replace(self, ref: StorageRef, content: BinaryIO) -> StorageRef:
        """Replace an exact key while retaining a verified staging copy."""
        ref = StorageRef.from_value(ref)
        staging_ref = StorageRef(ref.storage, f".veogeo-restore/{uuid.uuid4().hex}")
        backup_ref = StorageRef(ref.storage, f".veogeo-restore/{uuid.uuid4().hex}")
        backend = self.storage(ref)
        staging_name = backend.save(staging_ref.name, content)
        staging_ref = StorageRef(ref.storage, staging_name)
        had_original = backend.exists(ref.name)
        restored_original = False
        if had_original:
            with backend.open(ref.name, "rb") as original:
                backup_ref = StorageRef(ref.storage, backend.save(backup_ref.name, original))
        replaced = False
        try:
            if had_original:
                backend.delete(ref.name)
            with backend.open(staging_ref.name, "rb") as staged:
                stored_name = backend.save(ref.name, staged)
            if stored_name != ref.name:
                backend.delete(stored_name)
                raise CapabilityNotSupported(
                    f"Storage backend did not restore the requested exact key {ref.name!r}"
                )
            replaced = True
        except Exception:
            if had_original:
                if backend.exists(ref.name):
                    backend.delete(ref.name)
                with backend.open(backup_ref.name, "rb") as original:
                    restored_name = backend.save(ref.name, original)
                if restored_name != ref.name:
                    raise CapabilityNotSupported(
                        f"Storage backend could not restore the previous object at {ref.name!r}"
                    )
                restored_original = True
            raise
        finally:
            backend.delete(staging_ref.name)
            if not had_original or replaced or restored_original:
                backend.delete(backup_ref.name)
        return ref

    def delete(self, ref: StorageRef) -> None:
        ref = StorageRef.from_value(ref)
        self.storage(ref).delete(ref.name)

    def exists(self, ref: StorageRef) -> bool:
        ref = StorageRef.from_value(ref)
        return self.storage(ref).exists(ref.name)

    def size(self, ref: StorageRef) -> int:
        ref = StorageRef.from_value(ref)
        return self.storage(ref).size(ref.name)

    def url(self, ref: StorageRef) -> str:
        ref = StorageRef.from_value(ref)
        return self.storage(ref).url(ref.name)

    def listdir(self, ref: StorageRef) -> tuple[list[str], list[str]]:
        ref = StorageRef.from_value(ref)
        backend = self.storage(ref)
        try:
            return backend.listdir(ref.name)
        except (AttributeError, NotImplementedError) as exc:
            raise CapabilityNotSupported(
                f"Storage backend does not support directory listing for alias {ref.storage!r}"
            ) from exc

    @contextmanager
    def local_path(self, ref: StorageRef, *, purpose: str = "storage-consumer") -> Iterator[str]:
        """Yield a stable local filename, materializing remote objects as needed."""
        ref = StorageRef.from_value(ref)
        backend = self.storage(ref)
        if not backend.exists(ref.name):
            raise StorageObjectNotFound(f"Storage object does not exist: {ref.storage}:{ref.name}")

        try:
            path = backend.path(ref.name)
        except (NotImplementedError, AttributeError):
            path = None
        if path and os.path.isfile(path):
            yield path
            return

        root = getattr(settings, "VEOGEO_STORAGES_TEMP_ROOT", tempfile.gettempdir())
        os.makedirs(root, mode=0o700, exist_ok=True)
        max_bytes = getattr(settings, "VEOGEO_STORAGES_MAX_MATERIALIZE_BYTES", None)
        if max_bytes is not None and backend.size(ref.name) > max_bytes:
            raise CapabilityNotSupported(
                f"Object exceeds temporary materialization limit for purpose {purpose!r}"
            )

        suffix = Path(ref.name).suffix[:32]
        fd, local_name = tempfile.mkstemp(prefix="veogeo-storage-", suffix=suffix, dir=root)
        try:
            os.fchmod(fd, 0o600)
            with os.fdopen(fd, "wb") as destination, backend.open(ref.name, "rb") as source:
                shutil.copyfileobj(source, destination, length=1024 * 1024)
            logger.info(
                "Materialized storage object for local-path consumer",
                extra={"storage_alias": ref.storage, "purpose": purpose},
            )
            yield local_name
        finally:
            try:
                os.unlink(local_name)
            except FileNotFoundError:
                pass

    def gdal_vsi_uri(self, ref: StorageRef, *, operation: str = "read") -> str:
        """Return an explicitly configured VSI URI; never infer from backend type."""
        ref = StorageRef.from_value(ref)
        if operation != "read":
            raise CapabilityNotSupported("GDAL VSI write access is not enabled by this adapter")

        mapping = getattr(settings, "VEOGEO_STORAGES_VSI", {})
        config = mapping.get(ref.storage)
        if not config:
            raise CapabilityNotSupported(f"No GDAL VSI mapping configured for alias {ref.storage!r}")

        handler = str(config.get("handler", "")).strip("/")
        bucket = str(config.get("bucket", "")).strip("/")
        if not handler or not bucket or "/" in handler or "/" in bucket:
            raise CapabilityNotSupported(f"Invalid GDAL VSI mapping for alias {ref.storage!r}")
        prefix = str(config.get("prefix", "")).strip("/")
        key = "/".join(part for part in (prefix, ref.name) if part)
        return f"/{handler}/{bucket}/{key}"

    def geoserver_uri(self, ref: StorageRef) -> str:
        """Resolve a source URI for GeoServer's independent storage adapter."""
        ref = StorageRef.from_value(ref)
        mappings = getattr(settings, "VEOGEO_STORAGES_GEOSERVER", {})
        config = mappings.get(ref.storage, {})
        prefix = config.get("uri_prefix")
        if prefix:
            return f"{str(prefix).rstrip('/')}/{ref.name}"
        backend = self.storage(ref)
        try:
            return backend.path(ref.name)
        except (NotImplementedError, AttributeError) as exc:
            raise CapabilityNotSupported(
                f"No GeoServer URI mapping configured for storage alias {ref.storage!r}"
            ) from exc

    @contextmanager
    def gdal_dataset(
        self,
        ref: StorageRef,
        *,
        open_flags: int | None = None,
        local_fallback_path: str | None = None,
    ):
        """Open a GDAL dataset via VSI when explicitly supported, else a local path."""
        from osgeo import gdal

        ref = StorageRef.from_value(ref)
        flags = open_flags if open_flags is not None else gdal.OF_READONLY | gdal.OF_RASTER
        try:
            source = self.gdal_vsi_uri(ref, operation="read")
        except CapabilityNotSupported:
            if local_fallback_path and os.path.isfile(local_fallback_path):
                try:
                    dataset = gdal.OpenEx(local_fallback_path, flags)
                except Exception as exc:
                    raise CapabilityNotSupported(
                        f"GDAL could not open local fallback for {ref.name!r}"
                    ) from exc
                if dataset is None:
                    raise CapabilityNotSupported(f"GDAL could not open local fallback for {ref.name!r}")
                try:
                    yield dataset
                finally:
                    dataset = None
                return
            with self.local_path(ref, purpose="gdal-read") as local_name:
                try:
                    dataset = gdal.OpenEx(local_name, flags)
                except Exception as exc:
                    raise CapabilityNotSupported(
                        f"GDAL could not open local materialization for {ref.name!r}"
                    ) from exc
                if dataset is None:
                    raise CapabilityNotSupported(f"GDAL could not open local materialization for {ref.name!r}")
                try:
                    yield dataset
                finally:
                    dataset = None
            return

        try:
            dataset = gdal.OpenEx(source, flags)
        except Exception:
            dataset = None
        if dataset is None:
            logger.info(
                "GDAL VSI could not open the object; falling back to a local materialization",
                extra={"storage_alias": ref.storage, "object_name": ref.name},
            )
            if local_fallback_path and os.path.isfile(local_fallback_path):
                dataset = gdal.OpenEx(local_fallback_path, flags)
                if dataset is None:
                    raise CapabilityNotSupported(
                        f"GDAL could not open configured VSI source or local fallback for {ref.name!r}"
                    )
                try:
                    yield dataset
                finally:
                    dataset = None
                return
            with self.local_path(ref, purpose="gdal-read-fallback") as local_name:
                dataset = gdal.OpenEx(local_name, flags)
                if dataset is None:
                    raise CapabilityNotSupported(
                        f"GDAL could not open VSI or local materialization for {ref.name!r}"
                    )
                try:
                    yield dataset
                finally:
                    dataset = None
            return
        try:
            yield dataset
        finally:
            dataset = None


try:
    from django.core.files.storage import InvalidStorageError as InvalidStorageAlias
except ImportError:  # pragma: no cover - compatibility with supported Django versions
    InvalidStorageAlias = KeyError


storage_access = StorageAccess()
