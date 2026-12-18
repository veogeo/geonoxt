"""Focused tests for private media access and durable Taskferry delivery."""

from __future__ import annotations

import json
import tempfile
from datetime import datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from uuid import uuid4

from django.contrib.auth.models import AnonymousUser
from django.core.files.base import ContentFile
from django.db import transaction
from django.http import Http404
from django.test import RequestFactory, SimpleTestCase, TestCase, override_settings
from django.tasks.base import Task
from django.utils import timezone
from taskferry import FunctionRegistry
from taskferry.envelope import build_envelope
from taskferry.specs import TaskSpec
from taskferry_django.views import make_task_webhook

from geonode_taskferry_media.dispatch import (
    _cloud_tasks_provider_id,
    _dispatch,
    enqueue_geoserver_thumbnail,
)
from geonode_taskferry_media.media import serve_uploaded_media
from geonode_taskferry_media.models import TaskExecution
from geonode_taskferry_media.static import serve_cloud_static
from geonode_taskferry_media.tasks import (
    RETRY_POLICY,
    _claim,
    _stable_thumbnail_path,
    execute_media_job,
)
from geonode_taskferry_media.webhook import authenticate_cloud_tasks, task_webhook


class MediaPathTests(SimpleTestCase):
    def setUp(self):
        self.request = RequestFactory().get("/uploaded/thumbs/test.jpg")
        self.request.user = AnonymousUser()

    def test_rejects_traversal_absolute_paths_and_unmapped_media(self):
        for path in (
            "thumbs/../../settings.py",
            "thumbs/%2e%2e/private.jpg",
            "thumbs/%252e%252e/private.jpg",
            "/thumbs/private.jpg",
            "layers/private.zip",
        ):
            with self.subTest(path=path), self.assertRaises(Http404):
                serve_uploaded_media(self.request, path)
        with (
            patch("geonode.base.models.ResourceBase.objects.filter") as resources,
            patch("geonode.groups.models.GroupProfile.objects.filter") as groups,
            patch("geonode.themes.models.GeoNodeThemeCustomization.objects.filter") as themes,
        ):
            resources.return_value.first.return_value = None
            groups.return_value.first.return_value = None
            themes.return_value.first.return_value = None
            with self.assertRaises(Http404):
                serve_uploaded_media(self.request, "people_group/unregistered.png")

    def test_rejects_svg_and_methods_other_than_get(self):
        with self.assertRaises(Http404):
            serve_uploaded_media(self.request, "thumbs/active.svg")
        head = RequestFactory().head("/uploaded/thumbs/test.jpg")
        head.user = AnonymousUser()
        self.assertEqual(serve_uploaded_media(head, "thumbs/test.jpg").status_code, 405)


class CloudStaticFileTests(SimpleTestCase):
    def test_reads_collected_static_file_from_configured_root_and_honors_etag(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "mapstore" / "dist" / "js" / "plugins"
            path.mkdir(parents=True)
            asset = path / "save-plugin.207a11460f2015e5.chunk.js"
            asset.write_bytes(b"window.chunkLoaded = true;")
            with override_settings(STATIC_ROOT=directory):
                request = RequestFactory().get(
                    "/static/mapstore/dist/js/plugins/save-plugin.207a11460f2015e5.chunk.js"
                )
                response = serve_cloud_static(
                    request, "mapstore/dist/js/plugins/save-plugin.207a11460f2015e5.chunk.js"
                )
                self.assertEqual(
                    b"".join(response.streaming_content), b"window.chunkLoaded = true;"
                )
                self.assertTrue(response["Content-Type"].startswith("text/javascript"))
                self.assertEqual(response["Cache-Control"], "public, max-age=3600")
                self.assertEqual(response["X-Content-Type-Options"], "nosniff")
                etag = response["ETag"]

                conditional = RequestFactory().get(
                    "/static/mapstore/dist/js/plugins/save-plugin.207a11460f2015e5.chunk.js",
                    HTTP_IF_NONE_MATCH=etag,
                )
                not_modified = serve_cloud_static(
                    conditional, "mapstore/dist/js/plugins/save-plugin.207a11460f2015e5.chunk.js"
                )
                self.assertEqual(not_modified.status_code, 304)

    def test_rejects_traversal_and_missing_static_files(self):
        with tempfile.TemporaryDirectory() as directory, override_settings(STATIC_ROOT=directory):
            request = RequestFactory().get("/static/secret.js")
            for path in ("../secret.js", "%2e%2e/secret.js", "%252e%252e/secret.js"):
                with self.subTest(path=path), self.assertRaises(Http404):
                    serve_cloud_static(request, path)
            with self.assertRaises(Http404):
                serve_cloud_static(request, "mapstore/dist/js/missing.chunk.js")

    def test_allows_head_and_rejects_other_methods(self):
        with tempfile.TemporaryDirectory() as directory, override_settings(STATIC_ROOT=directory):
            path = Path(directory) / "mapstore" / "asset.css"
            path.parent.mkdir(parents=True)
            path.write_bytes(b".map { display: block; }")
            head = RequestFactory().head("/static/mapstore/asset.css")
            response = serve_cloud_static(head, "mapstore/asset.css")
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response["Content-Type"], "text/css")
            self.assertEqual(response["Content-Length"], str(path.stat().st_size))
            self.assertFalse(response.streaming)
            response.close()

            post = RequestFactory().post("/static/mapstore/asset.css")
            self.assertEqual(serve_cloud_static(post, "mapstore/asset.css").status_code, 405)


class MediaStorageAndAuthorizationTests(SimpleTestCase):
    @override_settings(MEDIA_ROOT="/tmp/geonode-media-test")
    def test_serves_bytes_read_back_from_the_configured_storage(self):
        from geonode.storage.manager import FileSystemStorageManager, StorageManager

        with tempfile.TemporaryDirectory() as directory:
            storage = StorageManager(concrete_storage_manager=FileSystemStorageManager(location=directory))
            storage.save("thumbs/test.jpg", ContentFile(b"jpeg-data"))
            request = RequestFactory().get("/uploaded/thumbs/test.jpg")
            request.user = object()
            resource = SimpleNamespace(
                thumbnail_path="thumbs/test.jpg",
                get_real_instance=lambda: object(),
            )
            with (
                patch("geonode.base.models.ResourceBase.objects.filter") as filter_resources,
                patch("geonode.security.registry.permissions_registry.user_has_perm", return_value=True),
                patch("geonode.storage.manager.storage_manager", storage),
            ):
                filter_resources.return_value.first.return_value = resource
                response = serve_uploaded_media(request, "thumbs/test.jpg")
                self.assertEqual(b"".join(response.streaming_content), b"jpeg-data")

            self.assertEqual(response["Content-Type"], "image/jpeg")
            self.assertEqual(response["Cache-Control"], "private, no-store")
            self.assertEqual(response["X-Content-Type-Options"], "nosniff")
            self.assertIn("Authorization", response["Vary"])

    def test_serves_a_database_referenced_public_group_logo(self):
        request = RequestFactory().get("/uploaded/people_group/public.png")
        request.user = AnonymousUser()
        group = SimpleNamespace(can_view=lambda user: True)
        storage = SimpleNamespace(open=lambda path, mode: ContentFile(b"group-logo"))
        with (
            patch("geonode.base.models.ResourceBase.objects.filter") as resources,
            patch("geonode.groups.models.GroupProfile.objects.filter") as groups,
            patch("geonode.storage.manager.storage_manager", storage),
        ):
            resources.return_value.first.return_value = None
            groups.return_value.first.return_value = group
            response = serve_uploaded_media(request, "people_group/public.png")
        self.assertEqual(b"".join(response.streaming_content), b"group-logo")

    def test_serves_only_database_referenced_user_avatars(self):
        request = RequestFactory().get("/uploaded/avatars/user-1.jpg")
        request.user = AnonymousUser()
        storage = SimpleNamespace(open=lambda path, mode: ContentFile(b"avatar"))
        with (
            patch("geonode.base.models.ResourceBase.objects.filter") as resources,
            patch("avatar.models.Avatar.objects.filter") as avatars,
            patch("geonode.storage.manager.storage_manager", storage),
        ):
            resources.return_value.first.return_value = None
            avatars.return_value.exists.return_value = True
            response = serve_uploaded_media(request, "avatars/user-1.jpg")
        self.assertEqual(b"".join(response.streaming_content), b"avatar")
        avatars.assert_called_once_with(avatar="avatars/user-1.jpg")

    def test_hides_private_group_logo_from_non_members(self):
        request = RequestFactory().get("/uploaded/people_group/private.png")
        request.user = AnonymousUser()
        group = SimpleNamespace(can_view=lambda user: False)
        with (
            patch("geonode.base.models.ResourceBase.objects.filter") as resources,
            patch("geonode.groups.models.GroupProfile.objects.filter") as groups,
            patch("geonode.storage.manager.storage_manager.open") as open_file,
        ):
            resources.return_value.first.return_value = None
            groups.return_value.first.return_value = group
            with self.assertRaises(Http404):
                serve_uploaded_media(request, "people_group/private.png")
        open_file.assert_not_called()

    def test_serves_only_active_theme_images(self):
        request = RequestFactory().get("/uploaded/img/logo.png")
        request.user = AnonymousUser()
        theme = SimpleNamespace(
            logo=SimpleNamespace(name="img/logo.png"),
            jumbotron_bg=SimpleNamespace(name=""),
            jumbotron_slide_show=SimpleNamespace(filter=lambda **kwargs: SimpleNamespace(exists=lambda: False)),
        )
        storage = SimpleNamespace(open=lambda path, mode: ContentFile(b"theme-logo"))
        with (
            patch("geonode.base.models.ResourceBase.objects.filter") as resources,
            patch("geonode.groups.models.GroupProfile.objects.filter") as groups,
            patch("geonode.themes.models.GeoNodeThemeCustomization.objects.filter") as themes,
            patch("geonode.storage.manager.storage_manager", storage),
        ):
            resources.return_value.first.return_value = None
            groups.return_value.first.return_value = None
            themes.return_value.first.return_value = theme
            response = serve_uploaded_media(request, "img/logo.png")
        self.assertEqual(b"".join(response.streaming_content), b"theme-logo")

    def test_serves_generated_thumbnail_of_an_active_theme_slide(self):
        request = RequestFactory().get("/uploaded/img/cache/slide-thumb.jpg")
        request.user = AnonymousUser()
        slide = SimpleNamespace(
            jumbotron_slide_image=SimpleNamespace(name="img/2026/11/slide.png"),
            jumbotron_slide_image_thumbnail=SimpleNamespace(name="img/cache/slide-thumb.jpg"),
        )
        theme = SimpleNamespace(
            logo=SimpleNamespace(name=""),
            jumbotron_bg=SimpleNamespace(name=""),
            jumbotron_slide_show=SimpleNamespace(filter=lambda **kwargs: [slide]),
        )
        storage = SimpleNamespace(open=lambda path, mode: ContentFile(b"slide-thumbnail"))
        with (
            patch("geonode.base.models.ResourceBase.objects.filter") as resources,
            patch("geonode.groups.models.GroupProfile.objects.filter") as groups,
            patch("geonode.themes.models.GeoNodeThemeCustomization.objects.filter") as themes,
            patch("geonode.storage.manager.storage_manager", storage),
        ):
            resources.return_value.first.return_value = None
            groups.return_value.first.return_value = None
            themes.return_value.first.return_value = theme
            response = serve_uploaded_media(request, "img/cache/slide-thumb.jpg")
        self.assertEqual(b"".join(response.streaming_content), b"slide-thumbnail")

    def test_unauthorized_user_cannot_discover_or_read_thumbnail(self):
        request = RequestFactory().get("/uploaded/thumbs/private.jpg")
        request.user = object()
        resource = SimpleNamespace(get_real_instance=lambda: object())
        with (
            patch("geonode.base.models.ResourceBase.objects.filter") as filter_resources,
            patch("geonode.security.registry.permissions_registry.user_has_perm", return_value=False),
            patch("geonode.storage.manager.storage_manager.open") as open_file,
        ):
            filter_resources.return_value.first.return_value = resource
            with self.assertRaises(Http404):
                serve_uploaded_media(request, "thumbs/private.jpg")
        open_file.assert_not_called()


class ThumbnailSignalRoutingTests(SimpleTestCase):
    @override_settings(GEONODE_TASKFERRY_ENABLED=True, GEONODE_TASKFERRY_PROVIDER="celery")
    def test_vm_profile_routes_geoserver_thumbnails_through_taskferry(self):
        from geonode.geoserver.signals import _schedule_geoserver_thumbnail

        with patch("geonode_taskferry_media.dispatch.enqueue_geoserver_thumbnail") as enqueue:
            _schedule_geoserver_thumbnail(42, overwrite=False, check_bbox=True)

        enqueue.assert_called_once_with(42, overwrite=False, check_bbox=True)

    @override_settings(GEONODE_TASKFERRY_ENABLED=False)
    def test_legacy_vm_profile_keeps_the_existing_celery_dispatch(self):
        from geonode.geoserver.signals import _schedule_geoserver_thumbnail

        with patch("geonode.geoserver.signals.geoserver_create_thumbnail.apply_async") as enqueue:
            _schedule_geoserver_thumbnail(42, overwrite=True, check_bbox=False)

        enqueue.assert_called_once_with(args=(42, True, False), expiration=30)


class TaskExecutionTests(TestCase):
    def make_job(self, **overrides):
        values = {
            "kind": "thumbnail_geoserver",
            "target_id": "42",
            "payload": {
                "resource_id": 42,
                "overwrite": False,
                "check_bbox": True,
                "last_updated": "2026-11-30T12:00:00+00:00",
            },
            "operation_key": uuid4().hex + uuid4().hex,
        }
        values.update(overrides)
        return TaskExecution.objects.create(**values)

    @staticmethod
    def context(*, attempt=1, result_id=None):
        return SimpleNamespace(
            task_result=SimpleNamespace(id=result_id or str(uuid4()), attempts=attempt)
        )

    @override_settings(GEONODE_TASKFERRY_PROVIDER="cloudtasks")
    def test_dispatch_happens_after_commit_and_persists_both_ids(self):
        result = SimpleNamespace(id="portable-id", provider_id="projects/p/locations/r/queues/q/tasks/t")
        last_updated = timezone.now()
        with (
            patch("geonode.base.models.ResourceBase.objects.get") as get_resource,
            patch.object(Task, "enqueue", autospec=True, return_value=result) as enqueue,
            self.captureOnCommitCallbacks(execute=True) as callbacks,
        ):
            get_resource.return_value.last_updated = last_updated
            with transaction.atomic():
                job = enqueue_geoserver_thumbnail(42, overwrite=False)
                self.assertEqual(enqueue.call_count, 0)

        self.assertEqual(len(callbacks), 1)
        job.refresh_from_db()
        enqueue.assert_called_once_with(execute_media_job, str(job.pk), 1)
        self.assertEqual(job.taskferry_execution_id, "portable-id")
        self.assertEqual(job.provider_id, result.provider_id)
        self.assertEqual(job.dispatch_attempt_count, 1)

    @override_settings(GEONODE_TASKFERRY_PROVIDER="cloudtasks")
    def test_repeated_signal_for_same_resource_revision_reuses_the_job(self):
        result = SimpleNamespace(id="portable-id", provider_id="provider-id")
        last_updated = timezone.now()
        with (
            patch("geonode.base.models.ResourceBase.objects.get") as get_resource,
            patch.object(Task, "enqueue", autospec=True, return_value=result) as enqueue,
            self.captureOnCommitCallbacks(execute=True),
        ):
            get_resource.return_value.last_updated = last_updated
            first = enqueue_geoserver_thumbnail(42, overwrite=False)
            second = enqueue_geoserver_thumbnail(42, overwrite=False)
        self.assertEqual(first.pk, second.pk)
        enqueue.assert_called_once()

    @override_settings(
        GEONODE_TASKFERRY_PROVIDER="cloudtasks",
        TASKFERRY={
            "backends": {
                "geonode-cloud": {
                    "factory": "cloudtasks",
                    "options": {"project": "example-project", "location": "us-central1"},
                }
            },
            "routes": [{"kind": "task", "queue": "geoserver.events", "backend": "geonode-cloud"}],
        },
    )
    def test_ambiguous_already_exists_dispatch_recovers_named_provider_id(self):
        job = self.make_job()

        class AlreadyExists(Exception):
            pass

        error = RuntimeError("submit response was ambiguous")
        error.__cause__ = AlreadyExists()
        with patch.object(Task, "enqueue", autospec=True, side_effect=error):
            _dispatch(job.pk)

        job.refresh_from_db()
        self.assertEqual(job.state, TaskExecution.QUEUED)
        self.assertEqual(
            job.provider_id,
            f"projects/example-project/locations/us-central1/queues/geonode-media/tasks/geonode-media-{job.pk}-g1",
        )

    def test_claim_removes_queue_expiration_after_first_execution(self):
        job = self.make_job(expires_at=timezone.now() + timedelta(hours=1))
        claimed = _claim(self.context(), str(job.pk), 1)
        self.assertIsNotNone(claimed)
        job.refresh_from_db()
        self.assertIsNone(job.expires_at)

    def test_thumbnail_object_name_is_stable_across_delivery_attempts(self):
        job = self.make_job()
        first_path = _stable_thumbnail_path(job, "dataset-abc-thumb.png")
        second_path = _stable_thumbnail_path(job, "dataset-abc-thumb.png")
        self.assertEqual(first_path, second_path)
        self.assertTrue(first_path.startswith("thumbs/dataset-abc-thumb-"))
        self.assertTrue(first_path.endswith(".jpg"))

    def test_retry_reuses_the_same_persisted_thumbnail_object(self):
        job = self.make_job(state=TaskExecution.RUNNING, lease_expires_at=timezone.now() + timedelta(minutes=5))
        stored = set()
        resource = SimpleNamespace(
            last_updated=datetime.fromisoformat(job.payload["last_updated"]),
            thumbnail_path="",
            resource_type="dataset",
            set_processing_state=lambda state: None,
            set_dirty_state=lambda: None,
            clear_dirty_state=lambda: None,
            refresh_from_db=lambda **kwargs: None,
        )
        storage = SimpleNamespace(
            exists=lambda name: name in stored,
            delete=lambda name: stored.discard(name),
        )

        def create_thumbnail(instance, **kwargs):
            from geonode.base.models import get_unique_upload_path

            instance.thumbnail_path = get_unique_upload_path("dataset-test-thumb.png")
            stored.add(instance.thumbnail_path)

        with (
            patch("geonode.base.models.ResourceBase.objects.select_for_update") as resources,
            patch("geonode_taskferry_media.tasks._default_thumbnail_name", return_value="dataset-test-thumb.png"),
            patch("geonode.geoserver.helpers.create_gs_thumbnail", side_effect=create_thumbnail) as create,
            patch("geonode.storage.manager.storage_manager", storage),
        ):
            resources.return_value.get.return_value.get_real_instance.return_value = resource
            from geonode_taskferry_media.tasks import _run_geoserver_thumbnail

            _run_geoserver_thumbnail(job)
            _run_geoserver_thumbnail(job)

        create.assert_called_once()
        self.assertEqual(len(stored), 1)
        self.assertEqual(resource.thumbnail_path, next(iter(stored)))

    def test_duplicate_delivery_is_a_noop_and_cloudtasks_retry_updates_attempt(self):
        job = self.make_job(state=TaskExecution.RETRYING)
        with patch("geonode_taskferry_media.tasks._run_geoserver_thumbnail") as run:
            execute_media_job.call(self.context(attempt=2), str(job.pk), 1)
            execute_media_job.call(self.context(attempt=2), str(job.pk), 1)
        run.assert_called_once()
        job.refresh_from_db()
        self.assertEqual(job.state, TaskExecution.SUCCEEDED)
        self.assertEqual(job.attempt_count, 2)

    def test_failed_attempt_is_persisted_and_retried(self):
        job = self.make_job()
        with patch(
            "geonode_taskferry_media.tasks._run_geoserver_thumbnail",
            side_effect=[RuntimeError("temporary failure"), None],
        ) as run:
            with self.assertRaises(RuntimeError):
                execute_media_job.call(self.context(attempt=1), str(job.pk), 1)
            job.refresh_from_db()
            self.assertEqual(job.state, TaskExecution.RETRYING)
            self.assertEqual(job.last_error, "builtins.RuntimeError")
            execute_media_job.call(self.context(attempt=2), str(job.pk), 1)
        run.assert_called()
        job.refresh_from_db()
        self.assertEqual(job.state, TaskExecution.SUCCEEDED)
        self.assertEqual(job.attempt_count, 2)

    def test_pending_job_expires_and_live_lease_blocks_overlapping_attempt(self):
        expired = self.make_job(expires_at=timezone.now() - timedelta(seconds=1))
        self.assertIsNone(_claim(self.context(), str(expired.pk), 1))
        expired.refresh_from_db()
        self.assertEqual(expired.state, TaskExecution.EXPIRED)

        live = self.make_job(state=TaskExecution.RUNNING, lease_expires_at=timezone.now() + timedelta(minutes=5))
        self.assertIsNone(_claim(self.context(attempt=2), str(live.pk), 1))
        live.refresh_from_db()
        self.assertEqual(live.state, TaskExecution.RUNNING)

    def test_expired_resource_revision_is_marked_superseded(self):
        job = self.make_job(state=TaskExecution.RUNNING, lease_expires_at=timezone.now() + timedelta(minutes=5))
        resource = SimpleNamespace(last_updated=timezone.now())
        base_resource = SimpleNamespace(get_real_instance=lambda: resource)
        with (
            patch("geonode.base.models.ResourceBase.objects.select_for_update") as resources,
            patch("geonode.geoserver.helpers.create_gs_thumbnail") as create_thumbnail,
        ):
            resources.return_value.get.return_value = base_resource
            from geonode_taskferry_media.tasks import _run_geoserver_thumbnail

            _run_geoserver_thumbnail(job)
        create_thumbnail.assert_not_called()
        job.refresh_from_db()
        self.assertEqual(job.state, TaskExecution.SUPERSEDED)


class CloudTasksWebhookTests(TestCase):
    def test_rejects_missing_or_wrong_cloud_tasks_identity(self):
        request = RequestFactory().post("/_taskferry/execute", data="{}", content_type="application/json")
        self.assertFalse(authenticate_cloud_tasks(request))

        with patch.dict(
            "os.environ",
            {
                "GEONODE_TASKFERRY_AUDIENCE": "https://geonode.example",
                "GEONODE_TASKFERRY_SERVICE_ACCOUNT": "tasks@example.iam.gserviceaccount.com",
            },
        ):
            request.META["HTTP_AUTHORIZATION"] = "Bearer bad-token"
            with patch("google.auth.transport.requests.Request"), patch(
                "google.oauth2.id_token.verify_oauth2_token", return_value={"email": "other@example"}
            ):
                self.assertFalse(authenticate_cloud_tasks(request))

    def test_requires_google_signed_token_with_expected_email_and_verified_claim(self):
        request = RequestFactory().post("/_taskferry/execute", data="{}", content_type="application/json")
        request.META["HTTP_AUTHORIZATION"] = "Bearer signed-token"
        with (
            patch.dict(
                "os.environ",
                {
                    "GEONODE_TASKFERRY_AUDIENCE": "https://geonode.example",
                    "GEONODE_TASKFERRY_SERVICE_ACCOUNT": "tasks@example.iam.gserviceaccount.com",
                },
            ),
            patch("google.auth.transport.requests.Request"),
            patch(
                "google.oauth2.id_token.verify_oauth2_token",
                return_value={
                    "email": "tasks@example.iam.gserviceaccount.com",
                    "email_verified": True,
                },
            ) as verify,
        ):
            self.assertTrue(authenticate_cloud_tasks(request))
        verify.assert_called_once()
        self.assertEqual(verify.call_args.kwargs["audience"], "https://geonode.example")

    def test_webhook_rejects_request_when_oidc_authentication_fails(self):
        request = RequestFactory().post("/_taskferry/execute", data="{}", content_type="application/json")
        with patch("geonode_taskferry_media.webhook.authenticate_cloud_tasks", return_value=False):
            response = task_webhook(request)
        self.assertEqual(response.status_code, 403)

    def test_duplicate_webhook_delivery_runs_thumbnail_once(self):
        job = TaskExecution.objects.create(
            kind="thumbnail_geoserver",
            target_id="42",
            payload={"resource_id": 42, "overwrite": False, "check_bbox": True},
            operation_key=uuid4().hex + uuid4().hex,
        )
        spec = TaskSpec(
            task="taskferry_django.execute:run_task",
            args=(execute_media_job.module_path, [str(job.pk), 1], {}),
            retry=RETRY_POLICY,
            execution_id=str(uuid4()),
        )
        payload = build_envelope(spec)
        view = make_task_webhook(
            registry=FunctionRegistry(allowed_modules=["taskferry_django.execute"]),
            authenticate=lambda request: True,
        )
        request_factory = RequestFactory()
        with patch("geonode_taskferry_media.tasks._run_geoserver_thumbnail") as run:
            for _ in range(2):
                request = request_factory.post(
                    "/_taskferry/execute",
                    data=json.dumps(payload),
                    content_type="application/json",
                    HTTP_X_CLOUDTASKS_TASKRETRYCOUNT="0",
                )
                self.assertEqual(view(request).status_code, 204)
        run.assert_called_once()
        job.refresh_from_db()
        self.assertEqual(job.state, TaskExecution.SUCCEEDED)
