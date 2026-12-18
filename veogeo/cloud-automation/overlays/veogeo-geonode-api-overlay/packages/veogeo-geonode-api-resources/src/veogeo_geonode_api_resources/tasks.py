"""Worker boundary for v4 grants addressed by GroupProfile PK."""

import logging

from django.db import transaction
from django.utils import timezone
from geonode.base.models import ResourceBase
from geonode.celery_app import app
from geonode.groups.models import GroupProfile
from geonode.resource.models import ExecutionRequest
from geonode.resource.registry import resource_manager_registry

logger = logging.getLogger(__name__)
PERMISSION_ACTION = "apply_v4_resource_permissions"


@app.task(queue="geonode", time_limit=600)
def apply_v4_resource_permissions(execution_id):
    from .api.v4.grants import AUDIENCES

    requests = ExecutionRequest.objects.filter(exec_id=execution_id, func_name=PERMISSION_ACTION)
    if not requests.filter(status=ExecutionRequest.STATUS_READY).update(status=ExecutionRequest.STATUS_RUNNING):
        return
    execution = requests.get()
    try:
        with transaction.atomic():
            ResourceBase.objects.non_polymorphic().select_for_update().get(pk=execution.geonode_resource_id)
            resource = ResourceBase.objects.get(pk=execution.geonode_resource_id)
            payload = execution.input_params["permissions"]
            requested = {int(pk): permissions for pk, permissions in payload["groups"].items()}
            profiles = (
                GroupProfile.objects.filter(pk__in=requested).select_related("group")
                .order_by("group_id").select_for_update(of=("group",)).in_bulk()
            )
            if profiles.keys() != requested.keys():
                raise ValueError("A GroupProfile from this permission request no longer exists.")

            # Preserve auth groups that have no public GroupProfile.
            current = resource.get_all_level_info()["groups"]
            managed = set(GroupProfile.objects.filter(group_id__in=[group.pk for group in current]).values_list("group_id", flat=True))
            audience_names = {name for name, _, _ in AUDIENCES.values()}
            groups = {group.name: list(permissions) for group, permissions in current.items()
                      if group.pk not in managed and group.name not in audience_names}
            groups.update({profiles[pk].group.name: permissions for pk, permissions in requested.items()})
            groups.update({AUDIENCES[key][0]: permissions for key, permissions in payload["audiences"].items()})
            manager = resource_manager_registry.get_for_instance(resource)
            permissions = {"users": payload["users"], "groups": groups}
            if not manager.set_permissions(str(resource.uuid), instance=resource, permissions=permissions):
                raise RuntimeError("GeoNode rejected the permission update.")
            ResourceBase.objects.filter(pk=resource.pk).update(dirty_state=False)
            requests.update(status=ExecutionRequest.STATUS_FINISHED, finished=timezone.now())
    except Exception:
        logger.exception("V4 permission update %s failed", execution_id)
        with transaction.atomic():
            ResourceBase.objects.filter(pk=execution.geonode_resource_id).update(dirty_state=False)
            requests.update(
                status=ExecutionRequest.STATUS_FAILED, finished=timezone.now(), log="GeoNode could not apply the permission update."
            )
