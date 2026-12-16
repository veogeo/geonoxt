from django.apps import AppConfig


class GeoNoxtConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "geonoxt"
    label = "geonoxt"
    verbose_name = "GeoNoXT integrations"


    def ready(self):
        from django.db.models.signals import post_save
        from geonode.services.models import Service
        from geonoxt.thumbnail_refresh import schedule_thumbnail

        def schedule_service_preview(sender, instance, created, **kwargs):
            if created:
                schedule_thumbnail(instance.pk, only_missing=True)

        post_save.connect(schedule_service_preview, sender=Service, dispatch_uid="geonoxt.service_thumbnail", weak=False)
