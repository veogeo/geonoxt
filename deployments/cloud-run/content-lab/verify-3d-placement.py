"""Upload a georeferenced, synthetic 3D tile through the real importer and remove it."""
import io,json,math,secrets,struct,time,zipfile
from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client
from django.urls import reverse
from geonode.layers.models import Dataset
from geonode.resource.models import ExecutionRequest
from geonode.resource.registry import resource_manager_registry

name="noxt3dprobe"+secrets.token_hex(8)
owner=get_user_model().objects.get(username="admin")
lon,lat=map(math.radians,(-99.15,19.4))
a=6378137.0;e2=6.69437999014e-3
n=a/math.sqrt(1-e2*math.sin(lat)**2)
origin=[n*math.cos(lat)*math.cos(lon),n*math.cos(lat)*math.sin(lon),n*(1-e2)*math.sin(lat)]
east=[-math.sin(lon),math.cos(lon),0]
north=[-math.sin(lat)*math.cos(lon),-math.sin(lat)*math.sin(lon),math.cos(lat)]
up=[math.cos(lat)*math.cos(lon),math.cos(lat)*math.sin(lon),math.sin(lat)]
transform=east+[0]+north+[0]+up+[0]+origin+[1]
region=[lon-.00001,lat-.00001,lon+.00001,lat+.00001,0,100]
tileset={"asset":{"version":"1.1"},"geometricError":0,"root":{"geometricError":0,
         "boundingVolume":{"sphere":[0,0,0,10]},"transform":transform,"content":{"uri":"tile.glb"}}}
positions=struct.pack("<9f",0,0,0,10,0,0,0,10,0)
gltf={"asset":{"version":"2.0"},"scene":0,"scenes":[{"nodes":[0]}],"nodes":[{"mesh":0}],
      "meshes":[{"primitives":[{"attributes":{"POSITION":0},"mode":4}]}],
      "buffers":[{"byteLength":len(positions)}],"bufferViews":[{"buffer":0,"byteLength":len(positions)}],
      "accessors":[{"bufferView":0,"componentType":5126,"count":3,"type":"VEC3","min":[0,0,0],"max":[10,10,0]}]}
js=json.dumps(gltf,separators=(",",":")).encode();js+=b" "*((-len(js))%4)
glb=struct.pack("<4sII",b"glTF",2,12+8+len(js)+8+len(positions))
glb+=struct.pack("<II",len(js),0x4e4f534a)+js+struct.pack("<II",len(positions),0x004e4942)+positions
archive=io.BytesIO()
with zipfile.ZipFile(archive,"w",zipfile.ZIP_DEFLATED) as z:
 z.writestr("tileset.json",json.dumps(tileset));z.writestr("tile.glb",glb)
client=Client();client.force_login(owner)
try:
 response=client.post(reverse("importer_upload"),{"base_file":SimpleUploadedFile(name+".zip",archive.getvalue(),"application/zip"),
                      "action":"upload","skip_existing_layers":"true"})
 assert response.status_code==201,("upload",response.status_code)
 execution_id=response.json()["execution_id"]
 print("PROBE_EXECUTION",execution_id,flush=True)
 for i in range(90):
  d=Dataset.objects.filter(owner=owner,subtype="3dtiles").filter(name=name).first()
  if d:break
  e=ExecutionRequest.objects.filter(exec_id=execution_id).first()
  if e and (i % 10 == 0 or e.status==ExecutionRequest.STATUS_FAILED):
   print("PROBE_STATE",e.status,str(e.log)[:1200],flush=True)
  if e and e.status==ExecutionRequest.STATUS_FAILED:raise AssertionError("3D import failed: "+str(e.log)[:1000])
  time.sleep(3)
 else:raise AssertionError("3D dataset was not created")
 assert d.bbox_polygon is not None,"Missing geographic extent"
 bbox=d.bbox_polygon.extent
 assert abs((bbox[0]+bbox[2])/2+99.15)<.01 and abs((bbox[1]+bbox[3])/2-19.4)<.01,("bbox",bbox)
 print("VERIFIED_3D upload",d.pk,d.subtype,tuple(round(x,5) for x in bbox),flush=True)
finally:
 for d in Dataset.objects.filter(owner=owner,subtype="3dtiles").filter(name=name):
  resource_manager_registry.get_for_instance(d).delete(d.uuid,instance=d)
 print("CLEANED_3D",name,flush=True)
