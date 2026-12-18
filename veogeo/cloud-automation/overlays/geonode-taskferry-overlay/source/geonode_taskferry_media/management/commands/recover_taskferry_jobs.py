from datetime import timedelta

from django.conf import settings
from django.core.management.base import BaseCommand
from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from geonode_taskferry_media.dispatch import redrive_job
from geonode_taskferry_media.models import TaskExecution


def _cloud_task_exists(provider_id):
    from google.api_core.exceptions import NotFound
    from google.cloud import tasks_v2

    try:
        tasks_v2.CloudTasksClient().get_task(request={"name": provider_id})
    except NotFound:
        return False
    return True


class Command(BaseCommand):
    help = "Recover failed Taskferry submissions and stale GeoNode thumbnail executions."

    def add_arguments(self, parser):
        parser.add_argument("--include-failed", action="store_true")
        parser.add_argument("--stale-after-seconds", type=int, default=35 * 60)
        parser.add_argument("--dry-run", action="store_true")

    def handle(self, *args, **options):
        now = timezone.now()
        stale_before = now - timedelta(seconds=options["stale_after_seconds"])
        query = Q(state=TaskExecution.DISPATCH_FAILED)
        query |= Q(state=TaskExecution.RUNNING, lease_expires_at__lte=now)
        if getattr(settings, "GEONODE_TASKFERRY_PROVIDER", "") == "cloudtasks":
            query |= Q(state=TaskExecution.RETRYING, updated_at__lte=stale_before)
            query |= Q(
                state=TaskExecution.QUEUED,
                provider_id="",
                last_dispatch_at__lte=stale_before,
            )
            query |= Q(
                state=TaskExecution.QUEUED,
                provider_id="",
                last_dispatch_at__isnull=True,
                created_at__lte=stale_before,
            )
        if options["include_failed"]:
            query |= Q(state=TaskExecution.FAILED)

        selected = list(TaskExecution.objects.filter(query).order_by("created_at"))
        recovered = 0
        skipped = 0
        for candidate in selected:
            if (
                candidate.expires_at
                and candidate.attempt_count == 0
                and candidate.expires_at <= now
            ):
                if not options["dry_run"]:
                    TaskExecution.objects.filter(pk=candidate.pk).update(
                        state=TaskExecution.EXPIRED,
                        finished_at=now,
                        updated_at=now,
                        last_error="The thumbnail delivery expired before first execution.",
                    )
                self.stdout.write(f"expired {candidate.pk} {candidate.kind}")
                continue

            if candidate.provider_id and getattr(settings, "GEONODE_TASKFERRY_PROVIDER", "") == "cloudtasks":
                if _cloud_task_exists(candidate.provider_id):
                    self.stdout.write(f"still queued at provider {candidate.pk}")
                    skipped += 1
                    continue
                # The old Cloud Tasks resource is gone. A fresh generation uses
                # a new native task name, avoiding Google's recently-deleted-name
                # deduplication window and rejecting stale deliveries in Django.
                next_generation = candidate.submission_generation + 1
                provider_missing = True
            else:
                next_generation = candidate.submission_generation
                provider_missing = False

            self.stdout.write(f"recover {candidate.pk} {candidate.kind} {candidate.state}")
            if options["dry_run"]:
                recovered += 1
                continue

            with transaction.atomic():
                job = TaskExecution.objects.select_for_update().get(pk=candidate.pk)
                if job.state != candidate.state:
                    skipped += 1
                    continue
                if provider_missing:
                    job.submission_generation = next_generation
                job.state = TaskExecution.QUEUED
                job.taskferry_execution_id = ""
                job.provider_id = ""
                job.lease_expires_at = None
                job.started_at = None
                job.finished_at = None
                job.last_error = ""
                job.updated_at = now
                job.save(
                    update_fields=[
                        "submission_generation",
                        "state",
                        "taskferry_execution_id",
                        "provider_id",
                        "lease_expires_at",
                        "started_at",
                        "finished_at",
                        "last_error",
                        "updated_at",
                    ]
                )
                transaction.on_commit(lambda job_id=job.pk: redrive_job(job_id))
            recovered += 1

        self.stdout.write(f"Jobs selected: {len(selected)}; recovered: {recovered}; still active: {skipped}")
