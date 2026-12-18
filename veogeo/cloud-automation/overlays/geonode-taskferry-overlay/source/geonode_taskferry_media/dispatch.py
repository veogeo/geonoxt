"""Post-commit dispatch and durable retry records for media work."""

from __future__ import annotations

import hashlib
import json
import logging
from datetime import timedelta

from django.core.serializers.json import DjangoJSONEncoder
from django.db import transaction
from django.db.models import F
from django.utils import timezone

from .models import TaskExecution

logger = logging.getLogger("geonode.taskferry.media")
THUMBNAIL_PENDING_TTL = timedelta(hours=24)
CLOUD_TASKS_QUEUE = "geonode-media"


def _json_value(value):
    return json.loads(json.dumps(value, cls=DjangoJSONEncoder, sort_keys=True, separators=(",", ":")))


def _operation_key(kind: str, target_id: str, payload: dict) -> str:
    encoded = json.dumps(
        {"kind": kind, "target_id": str(target_id), "payload": payload},
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _dispatch(job_id) -> None:
    """Submit one durable job after commit; preserve failures for recovery."""
    job = TaskExecution.objects.filter(pk=job_id).first()
    if job is None or job.state != TaskExecution.QUEUED:
        return

    TaskExecution.objects.filter(pk=job.pk, state=TaskExecution.QUEUED).update(
        dispatch_attempt_count=F("dispatch_attempt_count") + 1,
        last_dispatch_at=timezone.now(),
    )

    try:
        from .tasks import execute_media_job

        result = execute_media_job.enqueue(str(job.pk), job.submission_generation)
    except Exception as exc:
        if _is_cloud_tasks_duplicate(exc):
            # The previous create_task may have succeeded while its response was
            # lost. The provider idempotency key makes this an accepted delivery.
            provider_id = _cloud_tasks_provider_id(job)
            TaskExecution.objects.filter(
                pk=job.pk,
                state__in=(TaskExecution.QUEUED, TaskExecution.RUNNING, TaskExecution.RETRYING),
            ).update(
                provider_id=provider_id,
                last_error="Cloud Tasks already has this idempotent delivery.",
                updated_at=timezone.now(),
            )
            logger.info("Taskferry delivery already exists for GeoNode media job %s", job_id)
            return
        error_type = f"{type(exc).__module__}.{type(exc).__name__}"
        logger.error("Taskferry could not dispatch GeoNode media job %s (%s)", job_id, error_type)
        TaskExecution.objects.filter(pk=job.pk, state=TaskExecution.QUEUED).update(
            state=TaskExecution.DISPATCH_FAILED,
            last_error=error_type[:4000],
            updated_at=timezone.now(),
        )
        return

    # A fast worker can claim the row before enqueue() returns. Keep the
    # provider ID in that case without reverting its RUNNING/SUCCEEDED state.
    TaskExecution.objects.filter(
        pk=job.pk,
        state__in=(TaskExecution.QUEUED, TaskExecution.RUNNING, TaskExecution.RETRYING),
    ).update(
        taskferry_execution_id=str(result.id),
        provider_id=str(result.provider_id or ""),
        updated_at=timezone.now(),
    )


def _is_cloud_tasks_duplicate(exc: Exception) -> bool:
    """Recognize an idempotent Cloud Tasks name collision in wrapped errors."""
    from django.conf import settings

    if getattr(settings, "GEONODE_TASKFERRY_PROVIDER", "") != "cloudtasks":
        return False
    current = exc
    seen = set()
    while current is not None and id(current) not in seen:
        seen.add(id(current))
        if type(current).__name__ == "AlreadyExists":
            return True
        code = getattr(current, "code", None)
        try:
            code = code() if callable(code) else code
        except Exception:
            code = None
        if "ALREADY_EXISTS" in str(code):
            return True
        current = current.__cause__ or current.__context__
    return False


def _cloud_tasks_provider_id(job: TaskExecution) -> str:
    """Rebuild the named Cloud Task path after an ambiguous duplicate response."""
    from django.conf import settings

    config = getattr(settings, "TASKFERRY", {}) or {}
    routes = config.get("routes", [])
    route = next(
        (
            entry
            for entry in routes
            if entry.get("kind") == "task" and entry.get("queue") == "geoserver.events"
        ),
        None,
    )
    backend_name = (route or {}).get("backend") or config.get("defaults", {}).get("task")
    backend = config.get("backends", {}).get(backend_name, {})
    options = backend.get("options", {})
    project = options.get("project")
    location = options.get("location")
    if not project or not location:
        return ""

    # This string is also supplied as TaskSpec.idempotency_key by the consumer
    # backend. It uses only Cloud Tasks-safe characters, so no lossy sanitizing
    # step is needed here.
    task_name = f"geonode-media-{job.pk}-g{job.submission_generation}"
    return (
        f"projects/{project}/locations/{location}/queues/{CLOUD_TASKS_QUEUE}"
        f"/tasks/{task_name}"
    )


def redrive_job(job_id) -> None:
    """Retry a persisted dispatch from the operator recovery command."""
    _dispatch(job_id)


def _create_and_schedule(*, kind, target_id, payload, expires_at=None):
    normalized = _json_value(payload)
    key = _operation_key(kind, str(target_id), normalized)
    with transaction.atomic():
        job, created = TaskExecution.objects.get_or_create(
            operation_key=key,
            defaults={
                "kind": kind,
                "target_id": str(target_id),
                "payload": normalized,
                "expires_at": expires_at,
            },
        )
        retry_dispatch = not created and job.state == TaskExecution.DISPATCH_FAILED
        if retry_dispatch:
            TaskExecution.objects.filter(pk=job.pk).update(
                state=TaskExecution.QUEUED,
                last_error="",
                expires_at=expires_at,
            )
        if created or retry_dispatch:
            transaction.on_commit(lambda job_id=job.pk: _dispatch(job_id))
    return job


def enqueue_geoserver_thumbnail(resource_id, *, overwrite=False, check_bbox=True):
    """Queue one idempotent thumbnail refresh for a dataset or map."""
    from geonode.base.models import ResourceBase

    resource = ResourceBase.objects.get(pk=resource_id)
    payload = {
        "resource_id": int(resource_id),
        "overwrite": bool(overwrite),
        "check_bbox": bool(check_bbox),
        "last_updated": resource.last_updated.isoformat() if resource.last_updated else "",
    }
    return _create_and_schedule(
        kind="thumbnail_geoserver",
        target_id=resource_id,
        payload=payload,
        expires_at=timezone.now() + THUMBNAIL_PENDING_TTL,
    )
