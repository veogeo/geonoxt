"""Create a small synthetic raster and verify bounded COG and NetCDF exports."""
import time
from pathlib import Path
from tempfile import TemporaryDirectory
from osgeo import gdal, osr
from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client
from django.urls import reverse
from geonode.layers.models import Dataset
from geonode.resource.models import ExecutionRequest

gdal.UseExceptions()
owner=get_user_model().objects.get(username="admin")
client=Client()
client.force_login(owner)
name="lab_cdmx_superficie"
dataset=Dataset.objects.filter(name=name).first()
if not dataset:
    driver=gdal.GetDriverByName("GTiff")
    ds=driver.Create("/vsimem/noxt-lab.tif",256,256,1,gdal.GDT_Byte)
    ds.SetGeoTransform((-99.23,0.0006,0,19.46,0,-0.0005))
    crs=osr.SpatialReference()
    crs.ImportFromEPSG(4326)
    ds.SetProjection(crs.ExportToWkt())
    ds.GetRasterBand(1).WriteRaster(0,0,256,256,bytes((x+y)%256 for y in range(256) for x in range(256)))
    ds=None
    data=bytes(gdal.VSIGetMemFileBuffer_unsafe("/vsimem/noxt-lab.tif"))
    gdal.Unlink("/vsimem/noxt-lab.tif")
    response=client.post(reverse("importer_upload"),{
        "base_file":SimpleUploadedFile(name+".tif",data,"image/tiff"),
        "action":"upload","skip_existing_layers":"true"})
    print("RASTER_UPLOAD",response.status_code,flush=True)
    if response.status_code!=201: raise RuntimeError("Raster upload failed")
    eid=response.json().get("execution_id")
    for _ in range(240):
        dataset=Dataset.objects.filter(name=name).first()
        if dataset: break
        if eid and ExecutionRequest.objects.filter(pk=eid,status="failed").exists():
            raise RuntimeError("Raster import failed")
        time.sleep(5)
if not dataset: raise RuntimeError("Raster not ready")
print("RASTER_DATASET",dataset.pk,dataset.is_raster,flush=True)
params={"bbox":"-99.22,19.35,-99.10,19.45","crs":"EPSG:4326","outputCrs":"EPSG:3857","width":64,"height":64}
with TemporaryDirectory() as tmp:
    for fmt,version in (("cog",None),("netcdf","classic"),("netcdf","4")):
        q=dict(params)
        if version: q["version"]=version
        response=client.get("/gsxt/datasets/%s/%s/"%(dataset.pk,fmt),q)
        print("RASTER_EXPORT",fmt,version,response.status_code,response.get("Content-Type"),flush=True)
        if response.status_code!=200:
            raise RuntimeError("Raster export failed: "+fmt+" "+str(response.status_code))
        path=Path(tmp)/(fmt+str(version)+(".tif" if fmt=="cog" else ".nc"))
        with path.open("wb") as f:
            for chunk in response.streaming_content: f.write(chunk)
        check=gdal.Open(str(path))
        if not check or check.RasterXSize!=64 or check.RasterYSize!=64:
            raise RuntimeError("Invalid raster dimensions")
        if fmt=="cog" and check.GetMetadataItem("LAYOUT","IMAGE_STRUCTURE")!="COG":
            raise RuntimeError("Not a COG")
        if fmt=="netcdf" and check.GetDriver().ShortName!="netCDF":
            raise RuntimeError("Not a NetCDF")
        spatial=check.GetSpatialRef()
        if not spatial or spatial.GetAuthorityCode(None)!="3857":
            raise RuntimeError("Raster was not reprojected to EPSG:3857")
        if fmt=="netcdf":
            with path.open("rb") as stream:
                magic=stream.read(8)
            if version=="classic" and not magic.startswith(b"CDF"):
                raise RuntimeError("Not classic NetCDF")
            if version=="4" and magic!=b"\x89HDF\r\n\x1a\n":
                raise RuntimeError("Not NetCDF-4")
        check=None
print("RASTER_COMPLETE",flush=True)
