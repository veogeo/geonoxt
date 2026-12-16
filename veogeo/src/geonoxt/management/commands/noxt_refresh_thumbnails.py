"""Backfill missing catalog thumbnails or refresh styled datasets through Taskferry."""

from django.core.management.base import BaseCommand

from geonoxt.thumbnail_refresh import schedule_thumbnail


class Command(BaseCommand):
    help = "Queue catalog thumbnail generation for missing thumbnails and optionally styled datasets."

    def add_arguments(self, parser):
        parser.add_argument("--styled", action="store_true", help="Also regenerate datasets with a default style.")
        parser.add_argument("--dry-run", action="store_true")
        parser.add_argument("--resource-id", type=int, action="append")

    def handle(self, *args, **options):
        from django.db.models import Q
        from geonode.base.models import ResourceBase

        selection = Q(thumbnail_path__isnull=True) | Q(thumbnail_path="")
        if options["styled"]:
            selection |= Q(dataset__default_style__isnull=False, dataset__subtype__in=["vector", "vector_time", "raster"])
        resources = ResourceBase.objects.filter(selection)
        if options["resource_id"]:
            resources = ResourceBase.objects.filter(pk__in=options["resource_id"])
        ids = list(resources.order_by("pk").values_list("pk", flat=True).distinct())
        if not options["dry_run"]:
            for resource_id in ids:
                schedule_thumbnail(resource_id, only_missing=not options["styled"])
        self.stdout.write(f"{'Selected' if options['dry_run'] else 'Queued'} {len(ids)} resources")
