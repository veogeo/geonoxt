from dataclasses import dataclass, field
from typing import Any

from django.conf import settings
from django.tasks.base import Task
from taskferry import BackendOptions
from taskferry_django import TaskferryBackend, TaskferryTask


@dataclass(frozen=True, slots=True, kw_only=True)
class GeoNodeTask(TaskferryTask):
    """Taskferry task with declared provider options, without provider coupling in callers."""

    backend_options: BackendOptions = field(default_factory=BackendOptions)


class GeoNodeTaskferryBackend(TaskferryBackend):
    task_class = GeoNodeTask

    def build_spec(self, task: Task, args: list[Any], kwargs: dict[str, Any]):
        spec = super().build_spec(task, args, kwargs)
        options = getattr(task, "backend_options", None)
        changes: dict[str, Any] = {"backend_options": options or BackendOptions()}
        if (
            getattr(settings, "GEONODE_TASKFERRY_PROVIDER", "") == "cloudtasks"
            and task.module_path == "geonode_taskferry_media.tasks.execute_media_job"
            and len(args) >= 2
        ):
            # Cloud Tasks names are retained by Google for a deduplication
            # window. Retrying create_task after a lost response reuses this ID.
            changes["idempotency_key"] = f"geonode-media-{args[0]}-g{args[1]}"
        return spec.evolve(**changes)

