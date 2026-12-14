from __future__ import annotations

import hashlib
import json
import logging
import os
from pathlib import Path
from collections import defaultdict
from contextlib import ExitStack

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from geonode.assets.models import LocalAsset
from veogeo_geonode_storage_overlay.location import to_location
from veogeo_geonode_storages import StorageRef, storage_access

logger = logging.getLogger(__name__)


def sha256_stream(source):
    digest = hashlib.sha256()
    for chunk in iter(lambda: source.read(1024 * 1024), b""):
        digest.update(chunk)
    return digest.hexdigest()


class Command(BaseCommand):
    help = "Copy legacy LocalAsset files into Django STORAGES and replace their locations."

    def add_arguments(self, parser):
        parser.add_argument("--dry-run", action="store_true")
        parser.add_argument("--manifest", type=Path, required=True)
        parser.add_argument("--asset-id", action="append", type=int)
        parser.add_argument("--rollback", action="store_true")

    def handle(self, *args, **options):
        manifest_path = options["manifest"]
        if options["rollback"]:
            self._rollback(manifest_path)
            return
        if options["dry_run"]:
            manifest_path = manifest_path.with_suffix(manifest_path.suffix + ".dry-run")
        elif manifest_path.exists():
            raise CommandError(f"Manifest already exists: {manifest_path}")
        manifest_path.parent.mkdir(parents=True, exist_ok=True)
        ids = options.get("asset_id")
        assets = LocalAsset.objects.filter(pk__in=ids) if ids else LocalAsset.objects.all()
        mode = "w"
        with manifest_path.open(mode, encoding="utf-8") as manifest:
            for asset in assets.iterator():
                old_locations = list(asset.location or [])
                if not old_locations:
                    continue
                staged_refs = []
                try:
                    if all(
                        isinstance(item, str)
                        and item.startswith(f"storage://{settings.VEOGEO_DATASETS_STORAGE_ALIAS}/")
                        for item in old_locations
                    ):
                        continue
                    new_locations = []
                    for old in old_locations:
                        if isinstance(old, str) and old.startswith("storage://"):
                            source_ref = StorageRef.from_value(old)
                            if source_ref.storage == settings.VEOGEO_DATASETS_STORAGE_ALIAS:
                                new_locations.append(old)
                                continue
                            source_name = source_ref.name
                            parent_identity = f"{source_ref.storage}/{Path(source_name).parent.as_posix()}"
                        elif isinstance(old, str) and os.path.isfile(old):
                            source_ref = None
                            source_path = Path(old)
                            source_name = source_path.name
                            parent_identity = os.path.realpath(source_path.parent)
                        else:
                            raise CommandError(
                                f"Asset {asset.pk} location is not a readable file or storage reference: {old!r}"
                            )

                        parent_id = hashlib.sha256(parent_identity.encode()).hexdigest()[:12]
                        name = f"assets/{asset.pk}/migrated/{parent_id}/{Path(source_name).name}"
                        new_ref = StorageRef(settings.VEOGEO_DATASETS_STORAGE_ALIAS, name)
                        destination_created = False
                        with ExitStack() as stack:
                            source = (
                                stack.enter_context(storage_access.open(source_ref, "rb"))
                                if source_ref
                                else stack.enter_context(source_path.open("rb"))
                            )
                            size = storage_access.size(source_ref) if source_ref else source_path.stat().st_size
                            digest = sha256_stream(source)
                            try:
                                source.seek(0)
                            except (AttributeError, OSError) as exc:
                                raise CommandError(f"Source cannot be rewound for verified migration: {old!r}") from exc
                            if options["dry_run"]:
                                stored = new_ref
                            elif storage_access.exists(new_ref):
                                stored = new_ref
                                with storage_access.open(stored, "rb") as target:
                                    target_hash = sha256_stream(target)
                                if target_hash != digest:
                                    raise CommandError(f"Destination key already exists with different content: {name}")
                            else:
                                stored = storage_access.save(new_ref, source)
                                if stored.name != new_ref.name:
                                    storage_access.delete(stored)
                                    raise CommandError(f"Storage backend changed the deterministic target key: {name}")
                                staged_refs.append(stored)
                                destination_created = True
                                if storage_access.size(stored) != size:
                                    raise CommandError(f"Size mismatch after copying asset {asset.pk}: {old}")
                                with storage_access.open(stored, "rb") as target:
                                    target_hash = sha256_stream(target)
                                if target_hash != digest:
                                    raise CommandError(f"Checksum mismatch after copying asset {asset.pk}: {old}")
                        new_locations.append(to_location(stored))
                        manifest.write(json.dumps({
                            "asset_id": asset.pk,
                            "old_location": old,
                            "new_location": to_location(stored),
                            "sha256": digest,
                            "destination_created": destination_created,
                        }) + "\n")
                        manifest.flush()
                    if options["dry_run"]:
                        self.stdout.write(f"Would migrate LocalAsset {asset.pk} ({len(new_locations)} objects)")
                        continue
                    with transaction.atomic():
                        current = LocalAsset.objects.select_for_update().get(pk=asset.pk)
                        if current.location != old_locations:
                            raise CommandError(f"Asset {asset.pk} changed during migration; stopping safely")
                        current.location = new_locations
                        current.save(update_fields=["location"])
                    self.stdout.write(f"Migrated LocalAsset {asset.pk} ({len(new_locations)} objects)")
                except Exception:
                    for ref in staged_refs:
                        try:
                            storage_access.delete(ref)
                        except Exception:
                            logger.exception("Could not clean up staged migration object %s", ref.name)
                    logger.exception("Failed migrating LocalAsset %s", asset.pk)
                    raise

    def _rollback(self, manifest_path):
        if not manifest_path.is_file():
            raise CommandError(f"Migration manifest not found: {manifest_path}")
        grouped = defaultdict(list)
        with manifest_path.open(encoding="utf-8") as manifest:
            for line in manifest:
                if line.strip():
                    record = json.loads(line)
                    grouped[record["asset_id"]].append(record)
        for asset_id, records in grouped.items():
            replacements = {record["new_location"]: record["old_location"] for record in records}
            with transaction.atomic():
                asset = LocalAsset.objects.select_for_update().get(pk=asset_id)
                current = list(asset.location or [])
                if not all(
                    new_location in current or old_location in current
                    for new_location, old_location in replacements.items()
                ):
                    raise CommandError(f"Asset {asset_id} no longer matches the migration manifest; refusing rollback")
                asset.location = [replacements.get(location, location) for location in current]
                asset.save(update_fields=["location"])
            for record in records:
                if not record.get("destination_created", True):
                    continue
                ref = StorageRef.from_value(record["new_location"])
                try:
                    storage_access.delete(ref)
                except Exception:
                    logger.exception("Could not remove migrated object during rollback: %s", ref.name)
            self.stdout.write(f"Rolled back LocalAsset {asset_id}")
