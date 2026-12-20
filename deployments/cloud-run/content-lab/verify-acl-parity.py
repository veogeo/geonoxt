"""Exercise isolated ACL rule lifecycle and fail-closed batch behavior."""
import secrets
from unittest.mock import patch
from urllib.parse import urlsplit
from django.conf import settings
from django.contrib.gis.geos import GEOSGeometry
from geonoxt.geoserver.acl_client import Noxt_GeoServerACLClient, Noxt_GeoServerACLException
from geonoxt.geoserver.acl_rules import Noxt_ACLRule, Noxt_ACLRuleBatch
url=settings.NOXT_GEOSERVER_ACL_URL
print("ACL_ENDPOINT_PATH",urlsplit(url).path,flush=True)
client=Noxt_GeoServerACLClient(url,settings.NOXT_GEOSERVER_ACL_USER,settings.NOXT_GEOSERVER_ACL_PASSWORD)
workspace="noxt_probe_"+secrets.token_hex(10)
area="POLYGON ((-99.2 19.3, -99.1 19.3, -99.1 19.5, -99.2 19.5, -99.2 19.3))"
try:
 priority=client.get_first_available_priority()
 user=Noxt_ACLRule(Noxt_ACLRule.LIMIT,priority=priority,workspace=workspace,layer="probe",user=workspace,
                   service="WFS",request="GetFeature",geo_limit=area,catalog_mode=Noxt_ACLRule.CM_MIXED)
 group=Noxt_ACLRule(Noxt_ACLRule.LIMIT,priority=priority+1,workspace=workspace,layer="probe",group=workspace,
                    service="WMS",request="GetMap",geo_limit=area,catalog_mode=Noxt_ACLRule.CM_MIXED)
 batch=Noxt_ACLRuleBatch();batch.add_insert_rule(user);batch.add_insert_rule(group)
 assert client.run_batch(batch)
 rules=client.get_rules(workspace=workspace,layer="probe")["rules"]
 assert len(rules)==2,("created",len(rules))
 assert any(r.get("user")==workspace for r in rules),"user rule"
 assert any(r.get("role")=="ROLE_"+workspace.upper() for r in rules),"group rule"
 assert all(r.get("access")=="LIMIT" and r.get("limits",{}).get("spatialFilterType")=="INTERSECT"
            and r["limits"].get("catalogMode")=="MIXED"
            and GEOSGeometry(r["limits"]["allowedArea"]["wkt"]).geom_type == "MultiPolygon"
            and GEOSGeometry(r["limits"]["allowedArea"]["wkt"]).srid == 4326 for r in rules),"spatial limit"
 ids=[r["id"] for r in rules]
 # A failed deletion must prevent subsequent insertion in a replacement batch.
 replace=Noxt_ACLRuleBatch();replace.add_delete_rule(ids[0]);replace.add_insert_rule(user)
 with patch.object(client,"_request",side_effect=Noxt_GeoServerACLException("simulated outage",503)) as call:
  try: client.run_batch(replace)
  except Noxt_GeoServerACLException: pass
  else: raise AssertionError("failed delete was swallowed")
  assert call.call_count==1 and call.call_args.args[0]=="DELETE","fail closed"
 delete=Noxt_ACLRuleBatch()
 for rid in ids: delete.add_delete_rule(rid)
 assert client.run_batch(delete)
 assert client.run_batch(delete),"repeated deletion"
 assert not client.get_rules(workspace=workspace,layer="probe")["rules"],"rules remain"
 print("VERIFIED_ACL user, group, spatial limits, deletion, retry and fail-closed",flush=True)
finally:
 cleanup=Noxt_ACLRuleBatch()
 for rule in client.get_rules(workspace=workspace,layer="probe")["rules"]:
  if rule.get("workspace")==workspace and rule.get("layer")=="probe":cleanup.add_delete_rule(rule["id"])
 if cleanup.length():client.run_batch(cleanup)
