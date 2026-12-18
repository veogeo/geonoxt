import uuid

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.core.files.base import ContentFile
from django.utils._os import safe_join

from geonode.storage.manager import storage_manager


class Command(BaseCommand):
    help = "Write, read, and remove a small probe through GeoNode's configured media storage."

    def handle(self, *args, **options):
        name = f".health/media-{uuid.uuid4().hex}.probe"
        expected = b"geonode-media-storage-probe-v1"
        try:
            safe_join(settings.MEDIA_ROOT, name)
            saved_name = storage_manager.save(name, ContentFile(expected))
            with storage_manager.open(saved_name, "rb") as media_file:
                actual = media_file.read()
            if actual != expected:
                raise CommandError("Media storage probe returned different bytes.")
        except Exception as exc:
            raise CommandError(f"Configured media storage write/read failed: {type(exc).__name__}") from exc
        finally:
            if "saved_name" in locals():
                storage_manager.delete(saved_name)
        self.stdout.write(self.style.SUCCESS("Configured media storage write/read/delete succeeded."))

