from django.core.management import call_command
from django.core.management.base import BaseCommand


class Command(BaseCommand):
    help = "Migrate legacy LocalAsset locations to configured Django STORAGES."

    def add_arguments(self, parser):
        parser.add_argument("--dry-run", action="store_true")
        parser.add_argument("--manifest", required=True)
        parser.add_argument("--asset-id", action="append", type=int)
        parser.add_argument("--rollback", action="store_true")

    def handle(self, *args, **options):
        call_command(
            "migrate_asset_storage",
            dry_run=options["dry_run"],
            manifest=options["manifest"],
            asset_id=options["asset_id"],
            rollback=options["rollback"],
        )
