"""Permission-checked NetCDF export of a two-dimensional WCS view."""

import logging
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
from geonoxt.gsxt_rest import _has_permission, _print_auth_header
from geonoxt.cog_export import coverage_parameters, MAX_SOURCE_BYTES
from geonoxt.oauth import GeoNodeCloudJWTAuthentication

logger = logging.getLogger(__name__)


class TemporaryNetCDFResponse(FileResponse):
    def __init__(self, path, directory, filename):
        self.directory = directory
        super().__init__(open(path, "rb"), as_attachment=True, filename=filename, content_type="application/x-netcdf")

    def close(self):
        try:
            super().close()
        finally:
            self.directory.cleanup()


class DatasetNetCDFExportView(APIView):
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

        variant = request.query_params.get("version", "4")
        if variant not in {"classic", "4"}:
            return HttpResponse("Unsupported NetCDF version.", status=400)

        if gdal.GetDriverByName("netCDF") is None:
            return HttpResponse("GDAL NetCDF driver is unavailable.", status=503)
        location = settings.OGC_SERVER["default"].get("LOCATION")
        if not location:
            return HttpResponse("GeoServer is unavailable.", status=503)

        directory = tempfile.TemporaryDirectory(prefix="noxt-netcdf-")
        source = Path(directory.name) / "coverage.tif"
        result = Path(directory.name) / "export.nc"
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
            raster = gdal.Open(str(source))
            if raster is None:
                raise ValueError("Invalid TIFF coverage.")
            types = {raster.GetRasterBand(i).DataType for i in range(1, raster.RasterCount + 1)}
            if variant == "classic" and types.intersection({gdal.GDT_Int64, gdal.GDT_UInt64}):
                raise ValueError("Classic NetCDF cannot preserve 64-bit integer samples.")
            output_type = gdal.GDT_Float64 if variant == "classic" and gdal.GDT_UInt32 in types else gdal.GDT_Unknown
            raster = None
            output = gdal.Translate(str(result), str(source), format="netCDF", outputType=output_type,
                                    creationOptions=["FORMAT=" + ("NC4" if variant == "4" else "NC")])
            if output is None:
                raise ValueError("NetCDF conversion failed.")
            output.FlushCache()
            output = None
            check = gdal.Open(str(result))
            if check is None or check.GetDriver().ShortName != "netCDF":
                check = None
                raise ValueError("NetCDF validation failed.")
            check = None
            source.unlink()
            filename = re.sub(r"[^A-Za-z0-9_-]", "_", dataset.name) + ".nc"
            return TemporaryNetCDFResponse(result, directory, filename)
        except (requests.RequestException, OSError, ValueError, RuntimeError):
            logger.exception("NetCDF export failed for dataset %s", dataset_id)
            directory.cleanup()
            return HttpResponse("NetCDF export failed or exceeded its limits.", status=502)
