"""Django Tasks wrapper for Cloud Run and VM GeoServer thumbnails."""

from __future__ import annotations

import logging
from datetime import timedelta
from pathlib import Path
from unittest.mock import patch

from django.db import transaction
from django.db.models import F
from django.tasks import task
from django.utils import timezone
from taskferry import Backoff, BackendOptions, RetryPolicy

from .dispatch import CLOUD_TASKS_QUEUE
from .models import TaskExecution

logger = logging.getLogger("geonode.taskferry.media")
MAX_ATTEMPTS = 5
# Cloud Tasks gives one HTTP attempt up to 30 minutes. Leave five minutes for
# Cloud Run shutdown and clock skew before an operator may recover the lease.
LEASE_SECONDS = 35 * 60
DISPATCH_DEADLINE = "1800s"
RETRY_POLICY = RetryPolicy(
    max_attempts=MAX_ATTEMPTS,
    backoff=Backoff.EXPONENTIAL,
    initial_delay=3,
    max_delay=30,
    jitter=True,
)
MEDIA_BACKEND_OPTIONS = BackendOptions(
    {
        "celery": {"time_limit": 1800},
        "cloudtasks": {"dispatch_deadline": DISPATCH_DEADLINE, "queue": CLOUD_TASKS_QUEUE},
    }
)


def _attempt(context) -> int:
    """Read the provider-neutral current attempt supplied by Taskferry 0.5."""
    result = context.task_result
    return max(1, int(getattr(result, "attempts", 1) or 1))


def _claim(context, job_id: str, submission_generation: int):
    attempt = _attempt(context)
    now = timezone.now()
    with transaction.atomic():
        job = TaskExecution.objects.select_for_update().get(pk=job_id)
        if job.submission_generation != submission_generation:
            return None
        if job.kind != "thumbnail_geoserver":
            raise ValueError(f"Unexpected GeoNode media job kind for {job_id}")
        if job.state in {
            TaskExecution.SUCCEEDED,
            TaskExecution.FAILED,
            TaskExecution.EXPIRED,
            TaskExecution.SUPERSEDED,
        }:
            return None
        if job.expires_at and now >= job.expires_at and job.state != TaskExecution.RUNNING:
            job.state = TaskExecution.EXPIRED
            job.finished_at = now
            job.lease_expires_at = None
            job.last_error = "The thumbnail delivery expired before it could complete."
            job.updated_at = now
            job.save(
                update_fields=["state", "finished_at", "lease_expires_at", "last_error", "updated_at"]
            )
            return None
        if job.state == TaskExecution.RUNNING and job.lease_expires_at and job.lease_expires_at > now:
            # Cloud Tasks is at-least-once. A duplicate or overlapping retry is
            # acknowledged without running the same resource side effect twice.
            return None

        job.state = TaskExecution.RUNNING
        job.attempt_count = max(job.attempt_count + 1, attempt)
        job.taskferry_execution_id = str(context.task_result.id)
        job.started_at = job.started_at or now
        job.lease_expires_at = now + timedelta(seconds=LEASE_SECONDS)
        # Expiration bounds how long a job can wait before its first start.
        # Once claimed, recovery is governed by the lease, not queue TTL.
        job.expires_at = None
        job.last_error = ""
        job.updated_at = now
        job.save(
            update_fields=[
                "state",
                "attempt_count",
                "taskferry_execution_id",
                "started_at",
                "lease_expires_at",
                "expires_at",
                "last_error",
                "updated_at",
            ]
        )
        return job


def _finish(job_id: str, *, state=TaskExecution.SUCCEEDED, message="") -> None:
    now = timezone.now()
    TaskExecution.objects.filter(pk=job_id, state=TaskExecution.RUNNING).update(
        state=state,
        finished_at=now,
        lease_expires_at=None,
        last_error=message,
        updated_at=now,
    )


def _fail(job_id: str, attempt: int, exc: Exception) -> None:
    now = timezone.now()
    state = TaskExecution.FAILED if attempt >= MAX_ATTEMPTS else TaskExecution.RETRYING
    # Keep provider messages/URLs out of the durable error field. The request
    # log records the job ID and error class; the Django error logger captures
    # the HTTP failure that Cloud Tasks will retry.
    error = f"{type(exc).__module__}.{type(exc).__name__}"
    TaskExecution.objects.filter(pk=job_id, state=TaskExecution.RUNNING).update(
        state=state,
        finished_at=now if state == TaskExecution.FAILED else None,
        lease_expires_at=None,
        last_error=error[:512],
        updated_at=now,
    )


def _run_geoserver_thumbnail(job: TaskExecution) -> None:
    from geonode.base.models import ResourceBase
    from geonode.geoserver.helpers import create_gs_thumbnail
    from geonode.storage.manager import storage_manager
    from geonode.thumbs.utils import thumb_path

    resource_id = int(job.payload["resource_id"])
    with transaction.atomic():
        resource = ResourceBase.objects.select_for_update().get(pk=resource_id).get_real_instance()
        expected_update = job.payload.get("last_updated") or ""
        actual_update = resource.last_updated.isoformat() if resource.last_updated else ""
        if expected_update and actual_update != expected_update:
            _finish(
                job.pk,
                state=TaskExecution.SUPERSEDED,
                message="A newer resource revision replaced this thumbnail request.",
            )
            return

        resource.set_processing_state("RUNNING")
        try:
            resource.set_dirty_state()
            default_name = _default_thumbnail_name(resource)
            stable_path = _stable_thumbnail_path(job, default_name)
            resource.refresh_from_db(fields=["thumbnail_path"])
            if resource.thumbnail_path == stable_path and storage_manager.exists(stable_path):
                # The file and model row committed, but the worker may have
                # died before it could mark this delivery successful.
                return

            # save_thumbnail writes files outside the DB transaction. Remove
            # only this job's deterministic, unreferenced prior attempt so a
            # retry reuses one object key rather than leaving one orphan/file
            # per delivery attempt.
            if storage_manager.exists(stable_path):
                storage_manager.delete(stable_path)
            with patch("geonode.base.models.get_unique_upload_path", return_value=stable_path):
                create_gs_thumbnail(
                    resource,
                    overwrite=bool(job.payload.get("overwrite", True)),
                    check_bbox=bool(job.payload.get("check_bbox", True)),
                )
        finally:
            resource.set_processing_state("PROCESSED")
            resource.clear_dirty_state()

        resource.refresh_from_db(fields=["thumbnail_path"])
        if resource.thumbnail_path:
            if storage_manager.exists(resource.thumbnail_path):
                return
        # Empty maps have no renderable thumbnail by design. Other resources
        # must either retain a valid thumbnail or persist a new one to storage.
        if resource.resource_type == "map" and not resource.maplayers.exists():
            return
        raise RuntimeError("Thumbnail generation completed without a persisted file.")


def _default_thumbnail_name(resource) -> str:
    from geonode.thumbs.thumbnails import _generate_thumbnail_name

    name = _generate_thumbnail_name(resource)
    return name or "empty-map.png"


def _stable_thumbnail_path(job: TaskExecution, default_name: str) -> str:
    from geonode.thumbs.utils import thumb_path

    stem = Path(default_name).stem
    return thumb_path(f"{stem}-{job.operation_key[:24]}.jpg")


def execute_geoserver_thumbnail(context, job_id: str, submission_generation: int) -> None:
    attempt = _attempt(context)
    job = _claim(context, job_id, submission_generation)
    if job is None:
        return
    try:
        _run_geoserver_thumbnail(job)
    except Exception as exc:
        logger.error(
            "GeoNode thumbnail job %s failed on attempt %d (%s.%s)",
            job.pk,
            attempt,
            type(exc).__module__,
            type(exc).__name__,
        )
        _fail(job.pk, attempt, exc)
        raise
    else:
        _finish(job.pk)


@task(
    takes_context=True,
    # Keep the existing GeoNode Celery queue for Compose/VM deployments.
    queue_name="geoserver.events",
    retry_policy=RETRY_POLICY,
    backend_options=MEDIA_BACKEND_OPTIONS,
)
def execute_media_job(context, job_id: str, submission_generation: int) -> None:
    """Generate a dataset/map thumbnail with durable job state and retries."""
    execute_geoserver_thumbnail(context, job_id, submission_generation)
