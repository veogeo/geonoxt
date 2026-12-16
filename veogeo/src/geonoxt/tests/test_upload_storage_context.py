"""Regression tests for storage staging at the Taskferry boundary."""

from contextlib import contextmanager
from types import SimpleNamespace
from unittest.mock import patch

from django.test import SimpleTestCase, override_settings

from geonode.upload import taskferry


class UploadStorageContextTests(SimpleTestCase):
    def test_task_stages_arguments_before_invoking_handler(self):
        events = []

        @contextmanager
        def stage(execution_id, args, kwargs):
            events.append(("enter", execution_id))
            try:
                yield None, ("id", "/temporary/input"), kwargs
            finally:
                events.append(("exit", execution_id))

        def decorator(**options):
            return lambda function: function

        with patch("geonode.taskferry_support.taskferry_task", decorator), patch.object(
            taskferry, "execution_file_context", stage
        ):
            @taskferry.taskferry_upload_task(name="geonode.upload.import_resource")
            def handler(execution_id, source):
                events.append(("handler", source))
                return source

            self.assertEqual(handler(None, "id", "storage://datasets/input"), "/temporary/input")
        self.assertEqual(events, [("enter", "id"), ("handler", "/temporary/input"), ("exit", "id")])

    def test_orchestrator_uses_second_argument_as_execution_id(self):
        @contextmanager
        def stage(execution_id, args, kwargs):
            self.assertEqual(execution_id, "id")
            yield None, args, kwargs

        with patch("geonode.taskferry_support.taskferry_task", lambda **options: lambda function: function), patch.object(
            taskferry, "execution_file_context", stage
        ):
            @taskferry.taskferry_upload_task(name="geonode.upload.import_orchestrator")
            def handler(files, execution_id):
                return execution_id

            self.assertEqual(handler(None, {}, "id"), "id")

    @override_settings(GEONODE_TASKFERRY_ENABLED=True)
    def test_dispatch_persists_staged_paths(self):
        with patch.object(taskferry, "current_context", return_value=SimpleNamespace(execution_id="id")), patch.object(
            taskferry, "persist_file_values", return_value=(("storage://datasets/input",), {})
        ) as persist, patch.object(taskferry, "resolve_upload_task", return_value="task"), patch.object(
            taskferry, "enqueue_taskferry"
        ) as enqueue:
            taskferry.enqueue_upload_task("task", ("/temporary/input",))
        persist.assert_called_once_with("id", (("/temporary/input",), {}))
        enqueue.assert_called_once_with(
            "task", "storage://datasets/input", expires=None, countdown=None, _taskferry_payload_kwargs={}
        )

    def test_vector_continuation_binds_legacy_placeholder(self):
        @contextmanager
        def stage(execution_id, args, kwargs):
            self.assertEqual(execution_id, "id")
            yield None, args, kwargs

        with patch("geonode.taskferry_support.taskferry_task", lambda **options: lambda function: function), patch.object(
            taskferry, "execution_file_context", stage
        ):
            @taskferry.taskferry_upload_task(name="geonode.upload.import_next_step", base=SimpleNamespace)
            def handler(_, execution_id, module, step, layer, alternate):
                return execution_id, layer

            self.assertEqual(handler(None, "id", "module", "step", "layer", "alternate"), ("id", "layer"))
