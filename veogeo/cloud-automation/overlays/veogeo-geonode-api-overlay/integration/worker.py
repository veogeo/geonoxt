import django

django.setup()

# Importer tasks live in celery_tasks.py, outside the default task autodiscovery.
from geonode.celery_app import app  # noqa: E402
from geonode.resource.api import tasks as resource_tasks  # noqa: E402, F401
from geonode.upload import celery_tasks as importer_tasks  # noqa: E402, F401
from geonode.upload.celery_app import importer_app  # noqa: E402
from geonode.upload.handlers.common import document, raster, vector  # noqa: E402, F401

assert not app.conf.task_always_eager
for name, task in importer_app.tasks.items():
    if not name.startswith("celery.") and name not in app.tasks:
        app.register_task(task)
queues = {"celery", "geonode", app.conf.task_default_queue}
queues.update(
    queue.name
    for queue in (app.conf.task_queues or ())
    if getattr(queue, "name", None)
)
queues.update(task.queue for task in app.tasks.values() if getattr(task, "queue", None))
# The upload overlay exposes Django Tasks, not Celery tasks. Their logical
# queue names are therefore absent from app.tasks; Taskferry forwards each
# queue name to Celery when it sends taskferry:dispatch. Include those queues
# explicitly so the integration worker can receive the full import pipeline.
for module in (importer_tasks, document, raster, vector):
    queues.update(
        task.queue_name
        for task in vars(module).values()
        if isinstance(getattr(task, "queue_name", None), str)
    )
print(f"Integration worker subscribed queues: {', '.join(sorted(queues))}", flush=True)
app.worker_main(["worker", "--pool=solo", "--loglevel=INFO", "-Q", ",".join(sorted(queues))])
