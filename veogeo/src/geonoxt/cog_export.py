"""Bounded, permission-checked COG export of a requested WCS coverage."""

import logging
import math
import re
import tempfile
from pathlib import Path

import requests
from django.conf import settings
from django.http import FileResponse, HttpResponse
from rest_framework.authentication import SessionAuthentication
from rest_framework.permissions import IsAuthenticated
from rest_framework.views import APIView

from geonode.layers.models import Dataset
from geonoxt.gsxt_rest import _dataset_typename, _has_permission, _print_auth_header
from geonoxt.oauth import GeoNodeCloudJWTAuthentication

logger = logging.getLogger(__name__)
MAX_SIDE = 2048
MAX_SOURCE_BYTES = 128 * 1024 * 1024
EPSG = re.compile(r"EPSG:[0-9]{1,6}", re.IGNORECASE)


def coverage_parameters(dataset, query):
    """Accept only bounded numeric view parameters, never a remote URL."""
    bbox = [float(v) for v in query.get("bbox", "").split(",")]
    if len(bbox) != 4 or not all(math.isfinite(v) for v in bbox):
        raise ValueError("A finite bounding box is required.")
    if bbox[0] >= bbox[2] or bbox[1] >= bbox[3]:
        raise ValueError("Invalid bounding box.")
    width, height = int(query.get("width", 1024)), int(query.get("height", 1024))
    if not (1 <= width <= MAX_SIDE and 1 <= height <= MAX_SIDE):
        raise ValueError("Width and height must be between 1 and 2048.")
    crs = query.get("crs", "").upper()
    output_crs = query.get("outputCrs", crs).upper()
    if not EPSG.fullmatch(crs) or not EPSG.fullmatch(output_crs):
        raise ValueError("An EPSG input and output CRS are required.")
    return {
        "service": "WCS", "version": "1.0.0", "request": "GetCoverage",
        "coverage": _dataset_typename(dataset), "bbox": ",".join(map(str, bbox)),
        "crs": crs, "response_crs": output_crs, "width": width, "height": height,
        "format": "GeoTIFF",
    }


class TemporaryCOGResponse(FileResponse):
    def __init__(self, path, directory, filename):
        self.directory = directory
        super().__init__(open(path, "rb"), as_attachment=True, filename=filename, content_type="image/tiff")

    def close(self):
        try:
            super().close()
        finally:
            self.directory.cleanup()


class DatasetCOGExportView(APIView):
    authentication_classes = (GeoNodeCloudJWTAuthentication, SessionAuthentication)
    permission_classes = (IsAuthenticated,)

    def get(self, request, dataset_id):
        if not getattr(settings, "NOXT_GEOSERVER_CLOUD_ENABLED", False):
            return HttpResponse("GeoServer Cloud is required.", status=503)
        try:
            dataset = Dataset.objects.get(pk=dataset_id)
        except Dataset.DoesNotExist:
            return HttpResponse(status=404)
        if not all(_has_permission(dataset, request.user, p) for p in ("view_resourcebase", "download_resourcebase")):
            return HttpResponse(status=403)
        if not getattr(dataset, "is_raster", False):
            return HttpResponse("A raster dataset is required.", status=400)
        try:
            params = coverage_parameters(dataset, request.query_params)
            authorization = _print_auth_header(request)
        except (ValueError, TypeError):
            return HttpResponse("Invalid coverage parameters or authentication.", status=400)

        from osgeo import gdal

        if gdal.GetDriverByName("COG") is None:
            return HttpResponse("GDAL COG driver is unavailable.", status=503)
        location = settings.OGC_SERVER["default"].get("LOCATION")
        if not location:
            return HttpResponse("GeoServer is unavailable.", status=503)

        directory = tempfile.TemporaryDirectory(prefix="noxt-cog-")
        source = Path(directory.name) / "coverage.tif"
        result = Path(directory.name) / "export.tif"
        try:
            with requests.get(
                location.rstrip("/") + "/wcs", params=params,
                headers={"Authorization": authorization}, stream=True,
                timeout=(10, 60), allow_redirects=False,
            ) as upstream:
                if upstream.status_code != 200 or "tiff" not in upstream.headers.get("Content-Type", "").lower():
                    directory.cleanup()
                    return HttpResponse("GeoServer did not return a TIFF coverage.", status=502)
                total = 0
                with source.open("wb") as stream:
                    for chunk in upstream.iter_content(1024 * 1024):
                        total += len(chunk)
                        if total > MAX_SOURCE_BYTES:
                            raise ValueError("Coverage exceeds the export limit.")
                        stream.write(chunk)
            output = gdal.Translate(str(result), str(source), format="COG",
                                    creationOptions=["COMPRESS=DEFLATE", "BLOCKSIZE=512"])
            if output is None:
                raise ValueError("COG conversion failed.")
            output.FlushCache()
            output = None
            check = gdal.Open(str(result))
            if check is None or check.GetMetadataItem("LAYOUT", "IMAGE_STRUCTURE") != "COG":
                check = None
                raise ValueError("COG structure validation failed.")
            check = None
            source.unlink()
            filename = re.sub(r"[^A-Za-z0-9_-]", "_", dataset.name) + ".tif"
            return TemporaryCOGResponse(result, directory, filename)
        except (requests.RequestException, OSError, ValueError, RuntimeError):
            logger.exception("COG export failed for dataset %s", dataset_id)
            directory.cleanup()
            return HttpResponse("COG export failed or exceeded its limits.", status=502)
