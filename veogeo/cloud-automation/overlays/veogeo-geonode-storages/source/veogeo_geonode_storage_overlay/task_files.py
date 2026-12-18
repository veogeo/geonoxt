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


def enqueue_import_task(task_object, args, kwargs=None):
    """Continue an import through Taskferry for every runtime profile."""
    task_kwargs = kwargs or {}
    from geonode.taskferry_support import enqueue_taskferry

    return enqueue_taskferry(
        task_object,
        *args,
        expires=None,
        _taskferry_payload_kwargs=task_kwargs,
    )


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
        expected_size = storage_access.size(ref)
        descriptor, staged_name = tempfile.mkstemp(prefix=f".{target.name}.", suffix=".part", dir=target.parent)
        try:
            os.fchmod(descriptor, 0o600)
            with os.fdopen(descriptor, "wb") as destination, storage_access.open(ref, "rb") as source:
                shutil.copyfileobj(source, destination, length=1024 * 1024)
                destination.flush()
                os.fsync(destination.fileno())
                actual_size = destination.tell()
            if actual_size != expected_size:
                raise OSError(
                    f"Materialized object {uri} has {actual_size} bytes; storage reports {expected_size} bytes"
                )
            os.replace(staged_name, target)
            target.chmod(0o600)
        except Exception:
            try:
                os.close(descriptor)
            except OSError:
                pass
            try:
                os.unlink(staged_name)
            except FileNotFoundError:
                pass
            raise
        self.uri_to_path[uri] = str(target)
        # Normalize the key because macOS resolves /tmp through /private/tmp.
        # Consumers such as reference_for_local_path() also canonicalize their
        # input before lookup; keeping the same form here makes the durable
        # reference survive that resolution.
        self.path_to_uri[os.path.realpath(target)] = uri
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


def persist_task_payload(args=(), kwargs=None):
    """Replace task-local file paths with durable refs before a worker handoff."""
    context = current_context()
    if not context:
        return args, kwargs or {}

    durable_args = context.persist(args or ())
    durable_kwargs = context.persist(kwargs or {})
    temp_root = os.path.realpath(context.tempdir)
    for value in _walk((durable_args, durable_kwargs)):
        if not isinstance(value, str) or not os.path.isabs(value):
            continue
        try:
            if os.path.commonpath((temp_root, os.path.realpath(value))) == temp_root:
                raise CapabilityNotSupported(
                    "Task handoff contains a path inside a worker-local staging directory; "
                    "pass a durable storage reference instead"
                )
        except ValueError:
            continue
    return durable_args, durable_kwargs


def upload_task_execution_id(task_name, args):
    """Return the execution UUID from a Taskferry upload task's positional args.

    Celery chord callbacks prepend the completed group's result list before the
    callback signature. ``import_next_step`` therefore receives its execution
    UUID at position 1; other upload tasks use position 0, except the
    orchestrator which receives it at position 1.
    """
    positions = {
        "geonode.upload.import_orchestrator": 1,
        "geonode.upload.import_next_step": 1,
    }
    index = positions.get(task_name, 0)
    if not args or index >= len(args):
        return None
    candidate = args[index]
    return str(candidate) if isinstance(candidate, (str, uuid.UUID)) else None


def upload_task_hook_args(task_name, args):
    """Normalize callback args for legacy importer lifecycle hooks."""
    if task_name == "geonode.upload.import_next_step" and len(args) > 1:
        return args[1:]
    return args


def importer_tasks_active(execution):
    """Keep shared upload inputs until every registered importer task is terminal."""
    task_statuses = getattr(execution, "tasks", None) or {}
    active_statuses = {"PENDING", "RECEIVED", "RUNNING", "STARTED", "RETRY"}
    return any(
        str(status).upper() in active_statuses
        for statuses_by_layer in task_statuses.values()
        if isinstance(statuses_by_layer, dict)
        for status in statuses_by_layer.values()
    )


def reference_for_local_path(path, execution_id=None):
    """Return the durable ref backing a task-local materialized path, if any."""
    context = current_context(execution_id)
    if not context or not isinstance(path, (str, os.PathLike)):
        return None
    uri = context.path_to_uri.get(os.path.realpath(path))
    return StorageRef.from_value(uri) if uri else None


def prepare_geoserver_raster_source(path, execution_id, layer_name):
    """Return a GeoServer source and store type without shared filesystem mounts.

    Cloud GeoServer reads COG objects directly from GCS. Convert the staged
    upload with GDAL and replace the durable object at its existing key so the
    GeoNode asset and GeoServer catalog continue to refer to one object.
    Local FileSystemStorage profiles keep using their configured filesystem
    path and the ordinary GeoTIFF store.
    """
    if path is None:
        return None, None

    ref = reference_for_local_path(path, execution_id)
    if ref is None:
        local_path = os.path.realpath(path)
        context = current_context(execution_id)
        if context:
            temp_root = os.path.realpath(context.tempdir)
            try:
                if os.path.commonpath((temp_root, local_path)) == temp_root:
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

    if gdal.GetDriverByName("COG") is None:
        raise CapabilityNotSupported("GDAL in the GeoNode runtime does not provide the COG driver")

    safe_name = "".join(char if char.isalnum() or char in "-_" else "_" for char in layer_name)
    cog_path = os.path.join(context.tempdir, f"{safe_name or 'raster'}-cog.tif")
    dataset = gdal.Translate(
        cog_path,
        os.fspath(path),
        format="COG",
        creationOptions=["COMPRESS=DEFLATE", "BLOCKSIZE=512"],
    )
    if dataset is None:
        raise CapabilityNotSupported(f"GDAL could not convert raster {ref.name!r} to COG")
    dataset.FlushCache()
    dataset = None

    with open(cog_path, "rb") as cog_stream:
        storage_access.replace(ref, cog_stream)
    shutil.copyfile(cog_path, os.fspath(path))
    return storage_access.geoserver_uri(ref), "COG"


def repoint_geoserver_raster_asset(catalog, workspace, layer_name, asset_location):
    """Point GeoServer at the persistent asset after publishing from import staging."""
    source_ref = from_location(asset_location)
    source_uri = storage_access.geoserver_uri(source_ref)
    payload = f"<coverageStore><url>{escape(source_uri)}</url></coverageStore>"
    store_collection = f"{catalog.service_url.rstrip('/')}/workspaces/{workspace}/coveragestores"
    if source_uri.startswith("gs://"):
        # GCS COGs use a dedicated store; the temporary imports object must not
        # remain the source once the import request reaches cleanup.
        store_url = f"{store_collection}/{layer_name}_cog"
        existing = catalog.http_request(url=f"{store_url}.json", method="GET")
        existing.raise_for_status()
        response = catalog.http_request(
            url=f"{store_url}.xml",
            data=payload,
            method="PUT",
            headers={"Content-Type": "application/xml"},
        )
    else:
        store_url = f"{store_collection}/{layer_name}"
        response = catalog.http_request(
            url=f"{store_url}.xml",
            data=payload,
            method="PUT",
            headers={"Content-Type": "application/xml"},
        )
    response.raise_for_status()
    # The REST PUT publishes a catalog event; an explicit global reload is not
    # needed and triggers GeoWebCache's disabled disk-quota reload path.
    return store_url


def geoserver_purge_mode(store):
    """Do not let GeoServer delete a source object owned by Django Storage."""
    return "metadata" if str(getattr(store, "url", "")).startswith("gs://") else "all"


def publish_geoserver_cog(catalog, workspace, store_name, coverage_name, source_uri, crs=None):
    """Register a GCS-backed COG through GeoServer Cloud's object store reader.

    GeoServer Cloud's Tileverse COG store reads private ``gs://`` objects with
    the service's workload identity. Keep the older GeoTIFF store untouched if
    a failed import left one behind; its type cannot safely be changed in
    place, so use a stable, dedicated store name for the COG.
    """
    # GeoNode's DataPublisher passes a geoserver-restconfig Workspace object
    # here. Its __str__ includes both the workspace name and catalog URL
    # ("geonode @ https://..."), which must never be interpolated into REST
    # paths. Local tests and callers may also provide the plain workspace name.
    workspace_value = getattr(workspace, "name", workspace)
    workspace_value = str(workspace_value)
    store_value = f"{store_name}_cog"
    coverage_value = str(coverage_name)
    # COG stores can be listed before GeoServer has resolved the object-backed
    # coverage metadata. Publish the declared authority code with the coverage
    # so GeoNode's immediate projection sanity check is deterministic.
    srs = str(crs or "").strip().upper()
    if srs and not srs.startswith("EPSG:") and srs.isdigit():
        srs = f"EPSG:{srs}"
    if srs and not re.fullmatch(r"EPSG:[0-9]+", srs):
        srs = ""
    workspace = quote(workspace_value, safe="")
    store_name = quote(store_value, safe="")
    coverage_name = quote(coverage_value, safe="")
    base = catalog.service_url.rstrip("/")
    collection = f"{base}/workspaces/{workspace}/coveragestores"
    store_url = f"{collection}/{store_name}"
    if not source_uri.startswith("gs://"):
        raise CapabilityNotSupported("GeoServer Cloud COG publication requires a GCS storage URI")
    source_url = source_uri
    connection_parameters = (
        "<connectionParameters>"
        '<entry key="storage.provider">gcs</entry>'
        "</connectionParameters>"
    )
    store_xml = (
        "<coverageStore>"
        f"<name>{escape(store_value)}</name>"
        f"<workspace><name>{escape(workspace_value)}</name></workspace>"
        "<type>COG</type><enabled>true</enabled>"
        f"<url>{escape(source_url)}</url>"
        f"{connection_parameters}"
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
        # A single-file COG store discovers its native coverage from the object
        # key. Its native name may differ from GeoNode's layer name.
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

    # Listing a COG store discovers native coverages; it does not publish
    # them in the catalog. Probe the published detail endpoint separately
    # before choosing POST (create) or PUT (update).
    coverage_url = f"{coverage_collection}/{coverage_name}"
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
            # Repair an already-published coverage with a missing CRS. Never
            # PUT unless the published detail endpoint confirmed it exists.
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
