from __future__ import annotations

import datetime
import logging
import os
import shutil
import tempfile
import uuid
import zipfile
from pathlib import Path, PurePosixPath

from django.conf import settings
from django.http import FileResponse, HttpResponse
from django.urls import reverse

from geonode.assets.local import FORCE_DOWNLOAD_EXTENSIONS, LocalAssetHandler as UpstreamLocalAssetHandler
from geonode.assets.models import LocalAsset
from geonode.utils import build_absolute_uri
from veogeo_geonode_storages import StorageRef, storage_access

from .location import from_location, location_basename, to_location

logger = logging.getLogger(__name__)
DATASETS_ALIAS = getattr(settings, "VEOGEO_DATASETS_STORAGE_ALIAS", "datasets")
LEGACY_ASSETS_ALIAS = getattr(settings, "VEOGEO_LEGACY_ASSETS_STORAGE_ALIAS", "legacy_assets")
MANAGED_ALIASES = {DATASETS_ALIAS, LEGACY_ASSETS_ALIAS}


def _relative_asset_names(refs):
    names = [ref.name for ref in refs]
    common = PurePosixPath(os.path.commonpath(names))
    if any(name == common.as_posix() for name in names):
        common = common.parent
    return [PurePosixPath(name).relative_to(common).as_posix() for name in names]


class LocalAssetHandler(UpstreamLocalAssetHandler):
    """GeoNoXT LocalAsset handler backed by Django Storage references."""

    def get_storage_manager(self, asset=None):
        # Kept as the handler interface expected by GeoNode; callers should use
        # storage_access methods rather than expecting `.path()`.
        return storage_access

    def get_download_handler(self, asset=None):
        return LocalAssetDownloadHandler()

    def _asset_prefix(self):
        return f"assets/{uuid.uuid4().hex}"

    def _save_input(self, value, prefix: str, *, relative_name: str | None = None) -> list[str]:
        if isinstance(value, (StorageRef, dict)) or (
            isinstance(value, str) and value.startswith("storage://")
        ):
            source_ref = StorageRef.from_value(value)
            name = relative_name or PurePosixPath(source_ref.name).name
            target_ref = StorageRef(DATASETS_ALIAS, f"{prefix}/{name}")
            with storage_access.open(source_ref, "rb") as stream:
                return [to_location(storage_access.save(target_ref, stream))]

        if isinstance(value, (str, Path)):
            path = Path(value)
            if path.is_dir():
                files = sorted(item for item in path.rglob("*") if item.is_file())
                saved = []
                for item in files:
                    rel = item.relative_to(path).as_posix()
                    with item.open("rb") as stream:
                        saved.append(self._save_stream(stream, prefix, rel))
                return saved
            if not path.is_file():
                raise FileNotFoundError(path)
            with path.open("rb") as stream:
                return [self._save_stream(stream, prefix, relative_name or path.name)]

        name = relative_name or os.path.basename(getattr(value, "name", "upload.bin"))
        if hasattr(value, "seek"):
            value.seek(0)
        return [self._save_stream(value, prefix, name)]

    @staticmethod
    def _save_stream(stream, prefix: str, filename: str) -> str:
        clean_parts = [part for part in PurePosixPath(filename).parts if part not in ("", ".", "..", "/")]
        if not clean_parts:
            raise ValueError("An uploaded object must have a filename")
        ref = StorageRef(DATASETS_ALIAS, f"{prefix}/{'/'.join(clean_parts)}")
        return to_location(storage_access.save(ref, stream))

    def create(self, title, description, type, owner, files=None, clone_files=False, *args, **kwargs):
        if not files:
            raise ValueError("File(s) expected")
        prefix = self._asset_prefix()
        locations = []
        try:
            for item in files:
                locations.extend(self._save_input(item, prefix))
            asset = LocalAsset(
                title=title,
                description=description,
                type=type,
                owner=owner,
                created=datetime.datetime.now(datetime.timezone.utc),
                location=locations,
            )
            asset.save()
            return asset
        except Exception:
            for location in locations:
                try:
                    storage_access.delete(from_location(location))
                except Exception:
                    logger.exception("Could not clean up a partially written asset object")
            raise

    def remove_data(self, asset: LocalAsset):
        asset = self._force_real_instance(asset)
        for location in asset.location:
            try:
                ref = from_location(location)
            except Exception:
                logger.info("Leaving unmanaged legacy asset location in place: %s", location)
                continue
            if ref.storage not in MANAGED_ALIASES:
                continue
            try:
                storage_access.delete(ref)
            except Exception:
                logger.exception("Could not delete asset storage object %s", ref.name)

    def replace_data(self, asset: LocalAsset, files: list):
        asset = self._force_real_instance(asset)
        old_locations = list(asset.location)
        new_locations = []
        prefix = self._asset_prefix()
        try:
            for item in files:
                new_locations.extend(self._save_input(item, prefix))
            asset.location = new_locations
            asset.save(update_fields=["location"])
        except Exception:
            for location in new_locations:
                storage_access.delete(from_location(location))
            raise
        for location in old_locations:
            try:
                storage_access.delete(from_location(location))
            except Exception:
                logger.info("Leaving replaced unmanaged legacy asset location in place: %s", location)

    def clone(self, source: LocalAsset) -> LocalAsset:
        source = self._force_real_instance(source)
        cloned = LocalAsset.objects.get(pk=source.pk)
        prefix = self._asset_prefix()
        locations = []
        try:
            refs = []
            legacy_locations = []
            for location in source.location:
                try:
                    refs.append(from_location(location))
                    legacy_locations.append(None)
                except Exception:
                    refs.append(None)
                    legacy_locations.append(location)
            valid_refs = [ref for ref in refs if ref is not None]
            relative_names = iter(_relative_asset_names(valid_refs) if valid_refs else [])
            for old_ref, legacy in zip(refs, legacy_locations):
                if old_ref is None:
                    locations.append(legacy)
                    continue
                relative_name = next(relative_names)
                new_ref = StorageRef(DATASETS_ALIAS, f"{prefix}/{relative_name}")
                with storage_access.open(old_ref, "rb") as stream:
                    locations.append(to_location(storage_access.save(new_ref, stream)))
            cloned.pk = None
            cloned.id = None
            cloned.location = locations
            cloned.save()
            cloned.refresh_from_db()
            return cloned
        except Exception:
            for location in locations:
                try:
                    storage_access.delete(from_location(location))
                except Exception:
                    logger.exception("Could not clean up partially cloned asset")
            raise

    @staticmethod
    def _force_real_instance(asset):
        asset = asset.get_real_instance()
        if not isinstance(asset, LocalAsset):
            raise TypeError("Only LocalAsset instances are supported")
        return asset

    @classmethod
    def _is_file_managed(cls, file) -> bool:
        try:
            return from_location(file).storage in MANAGED_ALIASES
        except Exception:
            return False

    @classmethod
    def _are_files_managed(cls, asset: LocalAsset) -> bool:
        flags = {cls._is_file_managed(item) for item in asset.location}
        if len(flags) > 1:
            raise ValueError(f"Asset {asset.pk} mixes managed and unmanaged locations")
        return bool(flags and flags.pop())

    @classmethod
    def _get_managed_dir(cls, asset):
        if not asset.location:
            raise ValueError("Asset has no file locations")
        refs = [from_location(item) for item in asset.location]
        aliases = {ref.storage for ref in refs}
        parents = {PurePosixPath(ref.name).parent.as_posix() for ref in refs}
        if not aliases.issubset(MANAGED_ALIASES) or len(aliases) != 1 or len(parents) != 1:
            raise ValueError(f"Asset {asset.pk} does not refer to one managed object prefix")
        return f"storage://{next(iter(aliases))}/{next(iter(parents))}"

    def create_download_url(self, asset) -> str:
        return build_absolute_uri(reverse("assets-download", args=(asset.pk,)))

    def create_link_url(self, asset) -> str:
        asset = self._force_real_instance(asset)
        if asset.type == "3dtiles" and asset.location:
            return build_absolute_uri(reverse("assets-link", args=(asset.pk,))) + f"/{location_basename(asset.location[0])}"
        return build_absolute_uri(reverse("assets-link", args=(asset.pk,)))


class LocalAssetDownloadHandler:
    def create_response(self, asset, attachment=False, basename=None, path=None):
        asset = asset.get_real_instance()
        if not isinstance(asset, LocalAsset):
            raise TypeError("Only LocalAsset instances are supported")
        if not asset.location:
            return HttpResponse("Asset does not contain any data", status=404)

        refs = [from_location(value) for value in asset.location]
        selected = refs[0]
        if path:
            safe_path = PurePosixPath(path)
            if safe_path.is_absolute() or ".." in safe_path.parts:
                return HttpResponse("Invalid asset path", status=400)
            by_name = {
                candidate: ref
                for ref in refs
                for candidate in (PurePosixPath(ref.name).name, ref.name.split("/", 2)[-1])
            }
            selected = by_name.get(safe_path.as_posix()) or by_name.get(safe_path.name)
            if selected is None:
                return HttpResponse("File not found", status=404)

        if attachment:
            return self._zip_response(asset, refs, basename=basename)

        fileobj = storage_access.open(selected, "rb")
        filename = basename or PurePosixPath(selected.name).name
        response = FileResponse(
            fileobj,
            as_attachment=PurePosixPath(filename).suffix.lower().lstrip(".") in FORCE_DOWNLOAD_EXTENSIONS,
            filename=filename,
        )
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Content-Security-Policy"] = "default-src 'none'; style-src 'unsafe-inline'; sandbox"
        return response

    @staticmethod
    def _zip_response(asset, refs, basename=None):
        limit = getattr(settings, "VEOGEO_STORAGES_MAX_MATERIALIZE_BYTES", 20 * 1024 * 1024 * 1024)
        total_size = sum(storage_access.size(ref) for ref in refs)
        if limit is not None and total_size > limit:
            return HttpResponse("Asset archive exceeds the configured temporary storage limit", status=413)

        root = getattr(settings, "VEOGEO_STORAGES_TEMP_ROOT", tempfile.gettempdir())
        os.makedirs(root, mode=0o700, exist_ok=True)
        tempdir = tempfile.mkdtemp(prefix=f"asset-{asset.pk}-", dir=root)
        filename = basename or f"asset-{asset.pk}.zip"
        archive = os.path.join(tempdir, f"asset-{asset.pk}.zip")
        try:
            with zipfile.ZipFile(archive, "w", compression=zipfile.ZIP_DEFLATED) as output:
                for ref, member_name in zip(refs, _relative_asset_names(refs)):
                    with storage_access.open(ref, "rb") as stream, output.open(
                        member_name, "w"
                    ) as member:
                        shutil.copyfileobj(stream, member, length=1024 * 1024)
            response = FileResponse(open(archive, "rb"), as_attachment=True, filename=filename)
            response._resource_closers.append(lambda: shutil.rmtree(tempdir, ignore_errors=True))
            return response
        except Exception:
            shutil.rmtree(tempdir, ignore_errors=True)
            raise
