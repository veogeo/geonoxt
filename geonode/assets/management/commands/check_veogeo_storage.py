from __future__ import annotations

import hashlib
import uuid
from pathlib import Path

from django.core.files.base import ContentFile
from django.core.management.base import BaseCommand, CommandError
from django.conf import settings

from veogeo_geonode_storages import StorageRef, storage_access


class Command(BaseCommand):
    help = "Check Django Storage, local materialization, GDAL VSI, and GeoServer file access."

    def add_arguments(self, parser):
        parser.add_argument(
            "--alias",
            action="append",
            help="Storage alias for the write/read/delete probe; may be repeated (default: datasets).",
        )
        parser.add_argument("--gdal-ref", help="Raster StorageRef to open using the configured GDAL access path.")
        parser.add_argument(
            "--require-vsi",
            action="store_true",
            help="Require the raster to open through its explicitly configured VSI URI without local fallback.",
        )
        parser.add_argument(
            "--geoserver-ref",
            help="StorageRef that must resolve to a readable GeoServer-visible filesystem path.",
        )

    def handle(self, *args, **options):
        if options["require_vsi"] and not options["gdal_ref"]:
            raise CommandError("--require-vsi requires --gdal-ref")

        aliases = options["alias"] or [getattr(settings, "VEOGEO_DATASETS_STORAGE_ALIAS", "datasets")]
        for alias in dict.fromkeys(aliases):
            self._probe_alias(alias)

        if options["gdal_ref"]:
            self._check_gdal(options["gdal_ref"], require_vsi=options["require_vsi"])

        if options["geoserver_ref"]:
            self._check_geoserver_path(options["geoserver_ref"])

    def _probe_alias(self, alias):
        probe_name = f".veogeo-healthcheck/{uuid.uuid4().hex}.bin"
        probe_ref = StorageRef(alias, probe_name)
        payload = f"veogeo-storage-smoke:{uuid.uuid4().hex}".encode("ascii")
        digest = hashlib.sha256(payload).hexdigest()
        saved = None
        try:
            saved = storage_access.save(probe_ref, ContentFile(payload, name="probe.bin"))
            if saved != probe_ref:
                raise CommandError(f"Storage backend changed the exact probe key: {saved.name}")
            with storage_access.open(saved, "rb") as stream:
                if hashlib.sha256(stream.read()).hexdigest() != digest:
                    raise CommandError("Storage probe checksum changed after save/read")
            with storage_access.local_path(saved, purpose="cloud-run-storage-smoke") as filename:
                if hashlib.sha256(Path(filename).read_bytes()).hexdigest() != digest:
                    raise CommandError("Local materialization checksum differs from stored object")
            storage_access.delete(saved)
            if storage_access.exists(saved):
                raise CommandError("Storage backend retained the deleted probe object")
        except Exception as exc:
            try:
                storage_access.delete(saved or probe_ref)
            except Exception:
                self.stderr.write(f"Cleanup failed for probe key {probe_ref.name}")
            if isinstance(exc, CommandError):
                raise
            raise CommandError(f"Django Storage probe failed for alias {probe_ref.storage!r}: {exc}") from exc

        self.stdout.write(self.style.SUCCESS(f"Django Storage probe passed for alias {probe_ref.storage!r}"))

    def _check_gdal(self, value, *, require_vsi):
        ref = StorageRef.from_value(value)
        try:
            from osgeo import gdal

            flags = gdal.OF_READONLY | gdal.OF_RASTER
            if require_vsi:
                uri = storage_access.gdal_vsi_uri(ref)
                dataset = gdal.OpenEx(uri, flags)
                if dataset is None:
                    raise CommandError(f"GDAL could not open the required VSI source {uri!r}")
                dataset = None
                self.stdout.write(self.style.SUCCESS(f"GDAL VSI probe passed for {ref.as_uri()}"))
            else:
                with storage_access.gdal_dataset(ref, open_flags=flags) as dataset:
                    if dataset is None:
                        raise CommandError(f"GDAL could not open {ref.as_uri()}")
                self.stdout.write(self.style.SUCCESS(f"GDAL raster probe passed for {ref.as_uri()}"))
        except CommandError:
            raise
        except Exception as exc:
            raise CommandError(f"GDAL probe failed for {ref.as_uri()}: {exc}") from exc

    def _check_geoserver_path(self, value):
        ref = StorageRef.from_value(value)
        try:
            path = Path(storage_access.geoserver_uri(ref))
            if not path.is_file():
                raise CommandError(f"GeoServer source path is not a readable file: {path}")
            with path.open("rb") as visible, storage_access.open(ref, "rb") as stored:
                if hashlib.sha256(visible.read()).digest() != hashlib.sha256(stored.read()).digest():
                    raise CommandError("GeoServer-visible source checksum differs from Django Storage")
        except CommandError:
            raise
        except Exception as exc:
            raise CommandError(f"GeoServer path probe failed for {ref.as_uri()}: {exc}") from exc
        self.stdout.write(self.style.SUCCESS(f"GeoServer-visible path probe passed for {ref.as_uri()}"))
