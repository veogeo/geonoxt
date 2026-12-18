from django.apps import AppConfig


class GeoNodeTaskferryMediaConfig(AppConfig):
    name = "geonode_taskferry_media"
    label = "geonode_taskferry_media"
    verbose_name = "GeoNode Taskferry media and upload jobs"

    def ready(self):
        from . import tasks  # noqa: F401

