"""Durable input files and per-task local staging for GeoNoXT importer jobs."""

from __future__ import annotations

import os
import re
import shutil
import tempfile
import uuid
from contextlib import contextmanager
from contextvars import ContextVar
from pathlib import Path, PurePosixPath
from urllib.parse import quote
from xml.sax.saxutils import escape

from django.conf import settings

from veogeo_geonode_storages import StorageRef, storage_access
from veogeo_geonode_storages.exceptions import CapabilityNotSupported

from .location import from_location, to_location

_active_context: ContextVar["ExecutionFileContext | None"] = ContextVar("veogeo_execution_file_context", default=None)


def _walk(value):
    if isinstance(value, dict):
        for key, child in value.items():
            yield from _walk(child)
    elif isinstance(value, (list, tuple)):
        for child in value:
            yield from _walk(child)
    elif isinstance(value, str):
        yield value


def _map_tree(value, transform):
    if isinstance(value, dict):
        return {key: _map_tree(child, transform) for key, child in value.items()}
    if isinstance(value, list):
        return [_map_tree(child, transform) for child in value]
    if isinstance(value, tuple):
        return tuple(_map_tree(child, transform) for child in value)
    return transform(value)


class ExecutionFileContext:
    def __init__(self, execution_id, initial_values):
        self.execution_id = str(execution_id)
        temp_root = getattr(settings, "VEOGEO_STORAGES_TEMP_ROOT", tempfile.gettempdir())
        os.makedirs(temp_root, mode=0o700, exist_ok=True)
        self.tempdir = tempfile.mkdtemp(prefix=f"veogeo-import-{self.execution_id[:8]}-", dir=temp_root)
        os.chmod(self.tempdir, 0o700)
        self.uri_to_path = {}
        self.path_to_uri = {}
        self.created_refs = []
        refs = {
            StorageRef.from_value(item).as_uri(): StorageRef.from_value(item)
            for value in initial_values
            for item in _walk(value)
            if item.startswith("storage://")
        }
        try:
            max_bytes = getattr(settings, "VEOGEO_STORAGES_MAX_MATERIALIZE_BYTES", None)
            total_size = sum(storage_access.size(ref) for ref in refs.values())
            if max_bytes is not None and total_size > max_bytes:
                raise CapabilityNotSupported(
                    f"Importer input set of {total_size} bytes exceeds the local staging limit of {max_bytes} bytes"
                )
            for ref in refs.values():
                self.materialize(ref)
        except Exception:
            self.close()
            raise

    def materialize(self, ref):
        ref = StorageRef.from_value(ref)
        uri = ref.as_uri()
        if uri in self.uri_to_path:
            return self.uri_to_path[uri]
        target = Path(self.tempdir).joinpath(*PurePosixPath(ref.name).parts)
        target.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        with storage_access.open(ref, "rb") as source, target.open("wb") as destination:
            shutil.copyfileobj(source, destination, length=1024 * 1024)
        target.chmod(0o600)
        self.uri_to_path[uri] = str(target)
        self.path_to_uri[str(target)] = uri
        return str(target)

    def hydrate(self, value):
        def convert(item):
            if isinstance(item, str) and item.startswith("storage://"):
                return self.materialize(StorageRef.from_value(item))
            return item

        return _map_tree(value, convert)

    def persist(self, value):
        paths = sorted({
            os.path.realpath(item)
            for item in _walk(value)
            if isinstance(item, str) and os.path.isabs(item) and os.path.isfile(item)
        })
        missing = [path for path in paths if path not in self.path_to_uri]
        if not missing:
            return _map_tree(
                value,
                lambda item: self.path_to_uri.get(os.path.realpath(item), item)
                if isinstance(item, str) and os.path.isabs(item)
                else item,
            )

        common = Path(os.path.commonpath(missing))
        if common.is_file():
            common = common.parent
        batch = uuid.uuid4().hex
        alias = getattr(settings, "VEOGEO_DATASETS_STORAGE_ALIAS", "datasets")
        created_now = []
        try:
            for local_path in missing:
                path = Path(local_path)
                try:
                    relative = path.relative_to(common).as_posix()
                except ValueError:
                    relative = path.name
                name = f"imports/{self.execution_id}/{batch}/{relative}"
                ref = StorageRef(alias, name)
                with path.open("rb") as source:
                    stored = storage_access.save(ref, source)
                uri = to_location(stored)
                self.path_to_uri[local_path] = uri
                self.uri_to_path[uri] = local_path
                self.created_refs.append(uri)
                created_now.append((uri, local_path))
        except Exception:
            for uri, local_path in created_now:
                try:
                    storage_access.delete(StorageRef.from_value(uri))
                except Exception:
                    pass
                self.created_refs.remove(uri)
                self.path_to_uri.pop(local_path, None)
                self.uri_to_path.pop(uri, None)
            raise
        return _map_tree(
            value,
            lambda item: self.path_to_uri.get(os.path.realpath(item), item)
            if isinstance(item, str) and os.path.isabs(item)
            else item,
        )

    def close(self):
        shutil.rmtree(self.tempdir, ignore_errors=True)


def current_context(execution_id=None):
    context = _active_context.get()
    if context and (execution_id is None or str(execution_id) == context.execution_id):
        return context
    return None


def reference_for_local_path(path, execution_id=None):
    """Return the durable ref backing a task-local materialized path, if any."""
    context = current_context(execution_id)
    if not context or not isinstance(path, (str, os.PathLike)):
        return None
    uri = context.path_to_uri.get(os.path.realpath(path))
    return StorageRef.from_value(uri) if uri else None


def _translate_to_verified_cog(source_path, destination_path, gdal):
    """Convert a raster and refuse to publish it unless GDAL confirms COG layout."""
    if gdal.GetDriverByName("COG") is None:
        raise CapabilityNotSupported("GDAL in the GeoNode runtime does not provide the COG driver")

    dataset = gdal.Translate(
        os.fspath(destination_path),
        os.fspath(source_path),
        format="COG",
        creationOptions=["COMPRESS=DEFLATE", "BLOCKSIZE=512"],
    )
    if dataset is None:
        raise CapabilityNotSupported(f"GDAL could not convert raster {source_path!r} to COG")
    dataset.FlushCache()
    dataset = None

    verified = gdal.Open(os.fspath(destination_path))
    if verified is None:
        raise CapabilityNotSupported(f"GDAL could not reopen converted COG {destination_path!r}")
    try:
        layout = verified.GetMetadataItem("LAYOUT", "IMAGE_STRUCTURE")
        if not layout:
            layout = (verified.GetMetadata("IMAGE_STRUCTURE") or {}).get("LAYOUT")
    finally:
        verified = None
    if str(layout or "").upper() != "COG":
        raise CapabilityNotSupported(
            f"GDAL output {destination_path!r} does not report IMAGE_STRUCTURE LAYOUT=COG"
        )
    return os.fspath(destination_path)


def prepare_geoserver_raster_source(path, execution_id, layer_name):
    """Prepare GeoServer's source, converting GCS-backed uploads to verified COGs."""
    if path is None:
        return None, None

    ref = reference_for_local_path(path, execution_id)
    if ref is None:
        context = current_context(execution_id)
        local_path = os.path.realpath(path)
        if context:
            try:
                if os.path.commonpath((os.path.realpath(context.tempdir), local_path)) == os.path.realpath(
                    context.tempdir
                ):
                    raise CapabilityNotSupported(
                        "Raster source is in worker-local staging but has no durable storage reference"
                    )
            except ValueError:
                pass
        return os.fspath(path), "GeoTIFF"

    source_uri = storage_access.geoserver_uri(ref)
    if not source_uri.startswith("gs://"):
        return source_uri, "GeoTIFF"

    context = current_context(execution_id)
    if context is None:
        raise CapabilityNotSupported("GCS raster conversion requires an active execution file context")

    from osgeo import gdal

    safe_name = "".join(char if char.isalnum() or char in "-_" else "_" for char in layer_name)
    cog_path = os.path.join(context.tempdir, f"{safe_name or 'raster'}-cog.tif")
    _translate_to_verified_cog(path, cog_path, gdal)

    # Replace the durable source only after the local output passed GDAL's COG check.
    with open(cog_path, "rb") as cog_stream:
        storage_access.replace(ref, cog_stream)
    shutil.copyfile(cog_path, os.fspath(path))
    return storage_access.geoserver_uri(ref), "COG"


def geoserver_purge_mode(store):
    """Keep GeoServer from deleting objects owned by Django Storage."""
    return "metadata" if str(getattr(store, "url", "")).startswith("gs://") else "all"


def repoint_geoserver_raster_asset(catalog, workspace, layer_name, asset_location):
    """Point the published store at the persistent asset rather than import staging."""
    source_ref = from_location(asset_location)
    source_uri = storage_access.geoserver_uri(source_ref)
    workspace_value = getattr(workspace, "name", workspace)
    workspace_value = str(workspace_value)
    store_name = f"{layer_name}_cog" if source_uri.startswith("gs://") else str(layer_name)
    store_url = (
        f"{catalog.service_url.rstrip('/')}/workspaces/{quote(workspace_value, safe='')}"
        f"/coveragestores/{quote(store_name, safe='')}"
    )
    payload = f"<coverageStore><url>{escape(source_uri)}</url></coverageStore>"
    if source_uri.startswith("gs://"):
        existing = catalog.http_request(url=f"{store_url}.json", method="GET")
        existing.raise_for_status()
    response = catalog.http_request(
        url=f"{store_url}.xml",
        data=payload,
        method="PUT",
        headers={"Content-Type": "application/xml"},
    )
    response.raise_for_status()
    return store_url


def publish_geoserver_cog(catalog, workspace, store_name, coverage_name, source_uri, crs=None):
    """Create or update a GCS-backed COG store and publish its native coverage."""
    if not str(source_uri).startswith("gs://"):
        raise CapabilityNotSupported("GeoServer Cloud COG publication requires a GCS storage URI")

    workspace_value = str(getattr(workspace, "name", workspace))
    store_value = f"{store_name}_cog"
    coverage_value = str(coverage_name)
    srs = str(crs or "").strip().upper()
    if srs and not srs.startswith("EPSG:") and srs.isdigit():
        srs = f"EPSG:{srs}"
    if srs and not re.fullmatch(r"EPSG:[0-9]+", srs):
        srs = ""

    workspace_path = quote(workspace_value, safe="")
    store_path = quote(store_value, safe="")
    coverage_path = quote(coverage_value, safe="")
    base = catalog.service_url.rstrip("/")
    collection = f"{base}/workspaces/{workspace_path}/coveragestores"
    store_url = f"{collection}/{store_path}"
    store_xml = (
        "<coverageStore>"
        f"<name>{escape(store_value)}</name>"
        f"<workspace><name>{escape(workspace_value)}</name></workspace>"
        "<type>COG</type><enabled>true</enabled>"
        f"<url>{escape(str(source_uri))}</url>"
        "<connectionParameters><entry key=\"storage.provider\">gcs</entry></connectionParameters>"
        "</coverageStore>"
    )

    existing_store = catalog.http_request(url=f"{store_url}.json", method="GET")
    if existing_store.status_code == 404:
        response = catalog.http_request(
            url=collection,
            method="POST",
            data=store_xml,
            headers={"Content-Type": "text/xml"},
        )
    else:
        existing_store.raise_for_status()
        response = catalog.http_request(
            url=f"{store_url}.xml",
            method="PUT",
            data=store_xml,
            headers={"Content-Type": "text/xml"},
        )
    response.raise_for_status()

    coverage_collection = f"{store_url}/coverages"
    listed = catalog.http_request(url=f"{coverage_collection}.json?list=all", method="GET")
    listed.raise_for_status()
    native_names = listed.json().get("list", {}).get("string", [])
    if isinstance(native_names, str):
        native_names = [native_names]
    native_names = [str(name) for name in native_names if name]
    if coverage_value in native_names:
        native_name = coverage_value
    elif len(native_names) == 1:
        native_name = native_names[0]
    else:
        raise CapabilityNotSupported(
            f"GeoServer COG store {store_value!r} did not expose one unambiguous native coverage; "
            f"requested {coverage_value!r}, discovered {native_names!r}"
        )

    coverage_xml = (
        "<coverage>"
        f"<name>{escape(coverage_value)}</name>"
        f"<nativeName>{escape(native_name)}</nativeName>"
        "<enabled>true</enabled>"
        f"{f'<srs>{escape(srs)}</srs>' if srs else ''}"
        "</coverage>"
    )
    coverage_url = f"{coverage_collection}/{coverage_path}"
    existing_coverage = catalog.http_request(url=f"{coverage_url}.json", method="GET")
    if existing_coverage.status_code == 404:
        response = catalog.http_request(
            url=coverage_collection,
            method="POST",
            data=coverage_xml,
            headers={"Content-Type": "text/xml"},
        )
        response.raise_for_status()
        created_coverage = catalog.http_request(url=f"{coverage_url}.json", method="GET")
        created_coverage.raise_for_status()
    else:
        existing_coverage.raise_for_status()
        if srs:
            response = catalog.http_request(
                url=f"{coverage_url}.xml",
                method="PUT",
                data=f"<coverage><srs>{escape(srs)}</srs></coverage>",
                headers={"Content-Type": "text/xml"},
            )
            response.raise_for_status()


@contextmanager
def execution_file_context(execution_id, args=(), kwargs=None, input_params=None):
    """Materialize durable task inputs, then persist any derived local files."""
    kwargs = kwargs or {}
    if input_params is None:
        from geonode.resource.models import ExecutionRequest

        input_params = (
            ExecutionRequest.objects.filter(exec_id=execution_id).values_list("input_params", flat=True).first() or {}
        )
    context = ExecutionFileContext(execution_id, [args, kwargs, input_params or {}])
    token = _active_context.set(context)
    try:
        yield context, context.hydrate(args), context.hydrate(kwargs)
    finally:
        try:
            from geonode.resource.models import ExecutionRequest

            row = ExecutionRequest.objects.filter(exec_id=execution_id).values_list("input_params", flat=True).first()
            if row:
                durable = persist_execution_params(execution_id, row)
                if durable != row:
                    ExecutionRequest.objects.filter(exec_id=execution_id).update(input_params=durable)
        finally:
            context.close()
            _active_context.reset(token)


def hydrate_execution(execution):
    context = current_context(getattr(execution, "exec_id", None))
    if not context:
        return execution
    params = dict(execution.input_params or {})
    if "files" in params:
        params["files"] = context.hydrate(params["files"])
    execution.input_params = params
    return execution


def persist_execution_params(execution_id, params):
    """Store paths created in this task as durable references in JSON fields."""
    context = current_context(execution_id)
    if not context or not isinstance(params, dict):
        return params
    durable = dict(params)
    newly_created = []
    for key in ("files", "temporary_files"):
        if key in durable:
            before = set(context.created_refs)
            durable[key] = context.persist(durable[key])
            newly_created.extend(ref for ref in context.created_refs if ref not in before)
    if newly_created:
        existing = durable.get("temporary_files") or []
        if isinstance(existing, dict):
            previous = existing.get("_veogeo_generated", [])
            existing["_veogeo_generated"] = list(dict.fromkeys([*previous, *newly_created]))
            durable["temporary_files"] = existing
        else:
            existing = list(existing) if isinstance(existing, (list, tuple)) else [existing]
            durable["temporary_files"] = list(dict.fromkeys([*existing, *newly_created]))
    return durable


def persist_file_values(execution_id, value):
    context = current_context(execution_id)
    if context:
        before = set(context.created_refs)
        result = context.persist(value)
        created = [ref for ref in context.created_refs if ref not in before]
        if created:
            from geonode.resource.models import ExecutionRequest

            row = ExecutionRequest.objects.filter(exec_id=execution_id).values_list("input_params", flat=True).first() or {}
            temporary = row.get("temporary_files") or []
            if isinstance(temporary, dict):
                temporary["_veogeo_generated"] = list(
                    dict.fromkeys([*temporary.get("_veogeo_generated", []), *created])
                )
            else:
                temporary = list(temporary) if isinstance(temporary, (list, tuple)) else [temporary]
                temporary = list(dict.fromkeys([*temporary, *created]))
            row["temporary_files"] = temporary
            ExecutionRequest.objects.filter(exec_id=execution_id).update(input_params=row)
        return result
    return value


def persist_local_input_files(value, execution_id, *, alias=None):
    """Copy request-stage files to durable storage before queuing importer tasks."""
    paths = sorted({
        os.path.realpath(item)
        for item in _walk(value)
        if isinstance(item, str) and os.path.isabs(item) and os.path.isfile(item)
    })
    if not paths:
        return value, []
    common = Path(os.path.commonpath(paths))
    if common.is_file():
        common = common.parent
    batch = uuid.uuid4().hex
    alias = alias or getattr(settings, "VEOGEO_DATASETS_STORAGE_ALIAS", "datasets")
    path_to_uri = {}
    refs = []
    try:
        for local_path in paths:
            path = Path(local_path)
            try:
                relative = path.relative_to(common).as_posix()
            except ValueError:
                relative = path.name
            ref = StorageRef(alias, f"imports/{execution_id}/{batch}/{relative}")
            with path.open("rb") as source:
                stored = storage_access.save(ref, source)
            uri = to_location(stored)
            path_to_uri[local_path] = uri
            refs.append(uri)
    except Exception:
        for uri in refs:
            try:
                storage_access.delete(StorageRef.from_value(uri))
            except Exception:
                pass
        raise
    result = _map_tree(
        value,
        lambda item: path_to_uri.get(os.path.realpath(item), item)
        if isinstance(item, str) and os.path.isabs(item)
        else item,
    )
    return result, refs
