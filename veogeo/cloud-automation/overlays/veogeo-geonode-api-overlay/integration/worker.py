import django

django.setup()

# Importer tasks live in celery_tasks.py, outside the default task autodiscovery.
from geonode.celery_app import app  # noqa: E402
from geonode.resource.api import tasks as resource_tasks  # noqa: E402, F401
from geonode.upload import celery_tasks as importer_tasks  # noqa: E402, F401
from geonode.upload.celery_app import importer_app  # noqa: E402

assert not app.conf.task_always_eager
for name, task in importer_app.tasks.items():
    if not name.startswith("celery.") and name not in app.tasks:
        app.register_task(task)
queues = {"celery", "geonode", app.conf.task_default_queue}
queues.update(task.queue for task in app.tasks.values() if getattr(task, "queue", None))
app.worker_main(["worker", "--pool=solo", "--loglevel=INFO", "-Q", ",".join(sorted(queues))])
