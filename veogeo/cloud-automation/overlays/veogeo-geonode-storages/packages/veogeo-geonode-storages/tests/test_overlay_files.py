from pathlib import Path
from types import SimpleNamespace

import pytest
from django.core.files.base import ContentFile
from django.core.files.uploadedfile import SimpleUploadedFile
from veogeo_geonode_storage_overlay.location import (
    from_location,
    location_basename,
    to_location,
)
from veogeo_geonode_storage_overlay.request_files import RequestFileStage
from veogeo_geonode_storage_overlay.task_files import (
    ExecutionFileContext,
    _active_context,
    enqueue_import_task,
    geoserver_purge_mode,
    importer_tasks_active,
    persist_task_payload,
    prepare_geoserver_raster_source,
    publish_geoserver_cog,
    repoint_geoserver_raster_asset,
    upload_task_execution_id,
    upload_task_hook_args,
)
from veogeo_geonode_storages import StorageRef, storage_access
from veogeo_geonode_storages.exceptions import CapabilityNotSupported, InvalidStorageRef


def test_location_helpers_round_trip_storage_uris_and_reject_outside_legacy_roots(storage_settings):
    ref = StorageRef("datasets", "assets/one/source.tif")
    assert from_location(to_location(ref)) == ref
    assert location_basename(to_location(ref)) == "source.tif"

    with pytest.raises(InvalidStorageRef):
        from_location("/etc/passwd")


def test_request_file_stage_uses_private_temp_and_sanitizes_names(storage_settings):
    upload = SimpleUploadedFile("../../source.xml", b"<metadata />")
    stage = RequestFileStage({"metadata_file": upload})
    paths = stage.create()
    path = Path(paths["metadata_file"])

    assert path.name == "source.xml"
    assert path.read_bytes() == b"<metadata />"
    assert path.parent.parent == storage_settings / "temporary"
    assert path.parent.stat().st_mode & 0o777 == 0o700
    stage.close()
    assert not path.parent.exists()


def test_request_file_stage_disambiguates_duplicate_filenames(storage_settings):
    stage = RequestFileStage(
        {
            "primary": SimpleUploadedFile("source.bin", b"one"),
            "secondary": SimpleUploadedFile("source.bin", b"two"),
        }
    )
    paths = stage.create()
    assert paths["primary"] != paths["secondary"]
    assert Path(paths["primary"]).read_bytes() == b"one"
    assert Path(paths["secondary"]).read_bytes() == b"two"
    stage.close()


def test_execution_file_context_hydrates_and_persists_per_worker(storage_settings):
    original = StorageRef("datasets", "inputs/source.tif")
    stored = storage_access.save(original, ContentFile(b"input bytes"))
    context = ExecutionFileContext("execution-123", [{"file": to_location(stored)}])
    try:
        hydrated = context.hydrate({"files": [to_location(stored)]})
        staged_input = Path(hydrated["files"][0])
        assert staged_input.read_bytes() == b"input bytes"
        assert staged_input.parent.name == "inputs"

        derived = Path(context.tempdir) / "output" / "converted.gpkg"
        derived.parent.mkdir()
        derived.write_bytes(b"derived bytes")
        durable = context.persist({"files": [str(derived)]})
        derived_ref = StorageRef.from_value(durable["files"][0])

        assert derived_ref.storage == "datasets"
        assert derived_ref.name.startswith("imports/execution-123/")
        with storage_access.open(derived_ref) as stream:
            assert stream.read() == b"derived bytes"
    finally:
        tempdir = Path(context.tempdir)
        context.close()
    assert not tempdir.exists()


def test_enqueue_import_task_uses_taskferry_without_celery_apply_async(monkeypatch):
    import sys
    from types import ModuleType

    from django.test import override_settings

    calls = {}

    def enqueue_taskferry(task, *args, **kwargs):
        calls.update(task=task, args=args, kwargs=kwargs)
        return "cloud-task-id"

    taskferry_support = ModuleType("geonode.taskferry_support")
    taskferry_support.enqueue_taskferry = enqueue_taskferry
    monkeypatch.setitem(sys.modules, "geonode.taskferry_support", taskferry_support)

    task = SimpleNamespace(name="import_orchestrator")
    payload = {"layer_key": "municipios:execution"}
    # Even if the Django setting was not populated from the Cloud Run env,
    # Taskferry's wrapper type is detectable because it has no apply_async.
    with override_settings(GEONODE_TASKFERRY_ENABLED=False):
        result = enqueue_import_task(task, ("execution-1", "raster"), payload)

    assert result == "cloud-task-id"
    assert calls == {
        "task": task,
        "args": ("execution-1", "raster"),
        "kwargs": {"expires": None, "_taskferry_payload_kwargs": payload},
    }


def test_enqueue_import_task_uses_taskferry_when_enabled_even_if_task_has_apply_async(monkeypatch):
    import sys
    from types import ModuleType

    from django.test import override_settings

    calls = []
    taskferry_support = ModuleType("geonode.taskferry_support")
    taskferry_support.enqueue_taskferry = lambda task, *args, **kwargs: calls.append((task, args, kwargs)) or "taskferry-id"
    monkeypatch.setitem(sys.modules, "geonode.taskferry_support", taskferry_support)

    celery_calls = []
    task = SimpleNamespace(
        name="import_orchestrator",
        apply_async=lambda *args, **kwargs: celery_calls.append((args, kwargs)),
    )
    with override_settings(GEONODE_TASKFERRY_ENABLED=True):
        result = enqueue_import_task(task, ("execution-1", "raster"), {"layer_key": "layer"})

    assert result == "taskferry-id"
    assert len(calls) == 1
    assert calls[0][0] is task
    assert calls[0][2]["_taskferry_payload_kwargs"] == {"layer_key": "layer"}
    assert celery_calls == []


def test_enqueue_import_task_uses_taskferry_for_every_profile(monkeypatch):
    import sys
    from types import ModuleType

    from django.test import override_settings

    calls = []
    taskferry_support = ModuleType("geonode.taskferry_support")
    taskferry_support.enqueue_taskferry = lambda task, *args, **kwargs: calls.append((task, args, kwargs)) or "taskferry-id"
    monkeypatch.setitem(sys.modules, "geonode.taskferry_support", taskferry_support)

    celery_calls = []
    task = SimpleNamespace(apply_async=lambda *args, **kwargs: celery_calls.append((args, kwargs)))
    payload = {"layer_key": "municipios:execution"}
    with override_settings(GEONODE_TASKFERRY_ENABLED=False):
        result = enqueue_import_task(task, ("execution-1", "raster"), payload)

    assert result == "taskferry-id"
    assert calls[0][0] is task
    assert calls[0][1] == ("execution-1", "raster")
    assert calls[0][2]["_taskferry_payload_kwargs"] == payload
    assert celery_calls == []


def test_raster_publish_materializes_remote_raster_as_cog_in_gcs(storage_settings, monkeypatch):
    import sys

    from django.test import override_settings

    class FakeDataset:
        def FlushCache(self):
            pass

    class FakeGdal:
        OF_READONLY = 0
        OF_RASTER = 0

        @staticmethod
        def GetDriverByName(name):
            return object() if name == "COG" else None

        @staticmethod
        def Translate(destination, source, **kwargs):
            Path(destination).write_bytes(b"cog raster")
            return FakeDataset()

    monkeypatch.setitem(sys.modules, "osgeo", SimpleNamespace(gdal=FakeGdal))
    with override_settings(VEOGEO_STORAGES_GEOSERVER={"datasets": {"uri_prefix": "gs://dataset-bucket"}}):
        stored = storage_access.save(StorageRef("datasets", "imports/upload-1/source.tif"), ContentFile(b"raster"))
        context = ExecutionFileContext("execution-raster", [[to_location(stored)]])
        token = _active_context.set(context)
        try:
            staged = context.hydrate(to_location(stored))
            assert staged.startswith(context.tempdir)
            source, store_type = prepare_geoserver_raster_source(staged, "execution-raster", "source")
            assert source == "gs://dataset-bucket/imports/upload-1/source.tif"
            assert store_type == "COG"
            assert Path(staged).read_bytes() == b"cog raster"
            with storage_access.open(stored) as stream:
                assert stream.read() == b"cog raster"
        finally:
            _active_context.reset(token)
            context.close()


def test_raster_publish_rejects_unmapped_worker_local_path(storage_settings):
    context = ExecutionFileContext("execution-raster", [])
    token = _active_context.set(context)
    try:
        with pytest.raises(CapabilityNotSupported, match="worker-local staging"):
            prepare_geoserver_raster_source(context.tempdir + "/missing.tif", "execution-raster", "missing")
    finally:
        _active_context.reset(token)
        context.close()


def test_repoint_geoserver_cog_store_to_persistent_asset():
    from django.test import override_settings

    calls = []

    class Response:
        status_code = 200

        def raise_for_status(self):
            return None

    class Catalog:
        service_url = "https://geoserver.example/ows/rest"

        def http_request(self, **kwargs):
            calls.append(kwargs)
            return Response()

    with override_settings(VEOGEO_STORAGES_GEOSERVER={"datasets": {"uri_prefix": "gs://dataset-bucket"}}):
        result = repoint_geoserver_raster_asset(
            Catalog(),
            "geonode",
            "gadas_43262",
            to_location(StorageRef("datasets", "assets/4821/gadas_43262.tiff")),
        )

    assert result.endswith("/coveragestores/gadas_43262_cog")
    assert calls[0] == {
        "url": "https://geoserver.example/ows/rest/workspaces/geonode/coveragestores/gadas_43262_cog.json",
        "method": "GET",
    }
    assert calls[1]["url"].endswith("/gadas_43262_cog.xml")
    assert "gs://dataset-bucket/assets/4821/gadas_43262.tiff" in calls[1]["data"]
    assert len(calls) == 2


def test_geoserver_purge_preserves_django_managed_gcs_objects():
    class Store:
        url = "gs://dataset-bucket/assets/4821/source.tif"

    class LocalStore:
        url = "/mnt/geoserver-data/source.tif"

    assert geoserver_purge_mode(Store()) == "metadata"
    assert geoserver_purge_mode(LocalStore()) == "all"


def test_repoint_geoserver_cog_requires_existing_cog_store():
    from django.test import override_settings

    class Response:
        status_code = 404

        def raise_for_status(self):
            raise RuntimeError("missing COG store")

    class Catalog:
        service_url = "https://geoserver.example/ows/rest"

        def http_request(self, **kwargs):
            return Response()

    with override_settings(VEOGEO_STORAGES_GEOSERVER={"datasets": {"uri_prefix": "gs://dataset-bucket"}}):
        with pytest.raises(RuntimeError, match="missing COG store"):
            repoint_geoserver_raster_asset(
                Catalog(),
                "geonode",
                "gadas_43262",
                to_location(StorageRef("datasets", "assets/4821/gadas_43262.tiff")),
            )


def test_publish_geoserver_cog_creates_store_and_coverage():
    class Response:
        def __init__(self, status_code, payload=None):
            self.status_code = status_code
            self.payload = payload or {}

        def raise_for_status(self):
            if self.status_code >= 400:
                raise RuntimeError(self.status_code)

        def json(self):
            return self.payload

    class Catalog:
        service_url = "https://geoserver.test/rest"

        def __init__(self):
            self.calls = []
            self.coverage_created = False

        def http_request(self, url, method="GET", data=None, headers=None):
            self.calls.append((method, url, data, headers))
            if method == "GET" and url.endswith("/coveragestores/cog-layer_cog.json"):
                return Response(404)
            if method == "GET" and url.endswith("/coverages.json?list=all"):
                return Response(200, {"list": {"string": ["cog-layer"]}})
            if method == "GET" and url.endswith("/coverages/cog-layer.json"):
                return Response(200 if self.coverage_created else 404)
            if method == "POST" and url.endswith("/coveragestores/cog-layer_cog/coverages"):
                self.coverage_created = True
            return Response(201)

    class Workspace:
        name = "geonode"

        def __str__(self):
            return "geonode @ https://geoserver.test/rest"

    catalog = Catalog()
    publish_geoserver_cog(
        catalog, Workspace(), "cog-layer", "cog-layer", "gs://bucket/path/source.tif", crs="EPSG:4326"
    )
    assert [call[0] for call in catalog.calls] == ["GET", "POST", "GET", "GET", "POST", "GET"]
    assert all("/workspaces/geonode/" in call[1] for call in catalog.calls)
    assert all("%40" not in call[1] for call in catalog.calls)
    store_xml = catalog.calls[1][2]
    coverage_xml = catalog.calls[4][2]
    assert "<name>cog-layer_cog</name>" in store_xml
    assert "<workspace><name>geonode</name></workspace>" in store_xml
    assert "<type>COG</type>" in store_xml
    assert "<srs>EPSG:4326</srs>" in coverage_xml
    assert "<url>gs://bucket/path/source.tif</url>" in store_xml
    assert '<entry key="storage.provider">gcs</entry>' in store_xml
    assert "CogRangeReader" not in store_xml


def test_publish_geoserver_cog_creates_discovered_coverage_when_not_published():
    class Response:
        def __init__(self, status_code, payload=None):
            self.status_code = status_code
            self.payload = payload or {}

        def raise_for_status(self):
            if self.status_code >= 400:
                raise RuntimeError(self.status_code)

        def json(self):
            return self.payload

    class Catalog:
        service_url = "https://geoserver.test/rest"

        def __init__(self):
            self.calls = []
            self.coverage_created = False

        def http_request(self, url, method="GET", data=None, headers=None):
            self.calls.append((method, url, data, headers))
            if method == "GET" and url.endswith("/coveragestores/cog-layer_cog.json"):
                return Response(200)
            if method == "GET" and url.endswith("/coverages.json?list=all"):
                return Response(200, {"list": {"string": ["source-object"]}})
            if method == "GET" and url.endswith("/coverages/cog-layer.json"):
                # Discovery does not mean the layer is already published.
                return Response(200 if self.coverage_created else 404)
            if method == "POST" and url.endswith("/coveragestores/cog-layer_cog/coverages"):
                self.coverage_created = True
            return Response(200)

    catalog = Catalog()
    publish_geoserver_cog(
        catalog,
        "geonode",
        "cog-layer",
        "cog-layer",
        "gs://bucket/path/source-object.tif",
        crs="EPSG:4326",
    )

    assert [call[0] for call in catalog.calls] == ["GET", "PUT", "GET", "GET", "POST", "GET"]
    create_xml = catalog.calls[4][2]
    assert "<name>cog-layer</name>" in create_xml
    assert "<nativeName>source-object</nativeName>" in create_xml
    assert "<srs>EPSG:4326</srs>" in create_xml


def test_materialized_geopackage_is_complete_and_openable(storage_settings):
    import sqlite3

    source_db = storage_settings / "source.gpkg"
    source_db.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(source_db) as database:
        database.execute("CREATE TABLE features (id INTEGER PRIMARY KEY, name TEXT)")
        database.execute("INSERT INTO features (name) VALUES ('municipio')")

    with source_db.open("rb") as source:
        stored = storage_access.save(StorageRef("datasets", "imports/upload/source.gpkg"), source)
    context = ExecutionFileContext("execution-gpkg", [[to_location(stored)]])
    try:
        local_path = Path(context.hydrate(to_location(stored)))
        assert local_path.stat().st_size == source_db.stat().st_size
        assert local_path.stat().st_mode & 0o777 == 0o600
        with sqlite3.connect(local_path) as database:
            assert database.execute("SELECT name FROM features").fetchone() == ("municipio",)
    finally:
        context.close()


def test_task_payload_handoff_rehydrates_geopackage_for_an_independent_worker(storage_settings):
    import sqlite3

    source_db = storage_settings / "handoff.gpkg"
    with sqlite3.connect(source_db) as database:
        database.execute("CREATE TABLE features (id INTEGER PRIMARY KEY, name TEXT)")
        database.execute("INSERT INTO features (name) VALUES ('municipio')")
    with source_db.open("rb") as source:
        stored = storage_access.save(StorageRef("datasets", "imports/upload/handoff.gpkg"), source)

    first_worker = ExecutionFileContext("execution-handoff", [[to_location(stored)]])
    first_token = _active_context.set(first_worker)
    first_path = None
    try:
        first_path = first_worker.hydrate(to_location(stored))
        queued_args, queued_kwargs = persist_task_payload(({"base_file": first_path},), {})
        durable_ref = queued_args[0]["base_file"]
        assert durable_ref.startswith("storage://datasets/")
        assert queued_kwargs == {}
    finally:
        _active_context.reset(first_token)
        first_worker.close()

    second_worker = ExecutionFileContext("execution-handoff", [queued_args, queued_kwargs])
    try:
        task_args = second_worker.hydrate(queued_args)
        second_path = Path(task_args[0]["base_file"])
        assert str(second_path) != first_path
        with sqlite3.connect(second_path) as database:
            assert database.execute("SELECT name FROM features").fetchone() == ("municipio",)
    finally:
        second_worker.close()


def test_taskferry_chord_callback_uses_execution_id_after_group_results():
    execution_id = "b2d6d4cd-02d7-47c6-977d-be5bc7cbd055"
    group_results = [["dynamic_model", "municipios_cdmx", execution_id], ["ogr2ogr", "layer", execution_id]]

    assert upload_task_execution_id("geonode.upload.import_next_step", [group_results, execution_id]) == execution_id
    assert upload_task_execution_id("geonode.upload.import_resource", [execution_id]) == execution_id
    assert upload_task_hook_args("geonode.upload.import_next_step", [group_results, execution_id, "handler"]) == [execution_id, "handler"]


@pytest.mark.parametrize(
    "statuses,expected",
    [
        ({"layer-a": {"import_with_ogr2ogr": "PENDING"}}, True),
        ({"layer-a": {"import_with_ogr2ogr": "RUNNING"}}, True),
        ({"layer-a": {"import_with_ogr2ogr": "SUCCESS"}}, False),
        ({"layer-a": {"import_with_ogr2ogr": "FAILED"}}, False),
        ({}, False),
    ],
)
def test_import_cleanup_waits_for_all_layer_tasks(statuses, expected):
    assert importer_tasks_active(SimpleNamespace(tasks=statuses)) is expected
