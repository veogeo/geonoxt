"""Translate v4 sharing grants to GeoNode's private permission representation."""

import logging

from django.contrib.auth import get_user_model
from django.db import transaction
from django.db.models import Q
from django.http import Http404
from django.utils import timezone
from geonode.base.models import ResourceBase
from geonode.groups.conf import settings as groups_settings
from geonode.groups.models import GroupProfile
from geonode.resource.models import ExecutionRequest
from geonode.security.permissions import _to_compact_perms, _to_extended_perms
from geonode.security.registry import permissions_registry
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView
from veogeo_geonode_api.http import JSONAPIErrorMixin, JSONAPIRenderer

from ...tasks import PERMISSION_ACTION, apply_v4_resource_permissions
from .imports import execution_accepted
from .views import ResourceConflict, ResourceView, _resource_identifier_query

logger = logging.getLogger(__name__)
LEVELS = {"none", "view", "download", "edit", "manage"}
AUDIENCES = {
    "public": ("anonymous", "can_manage_anonymous_permissions", {"none", "view", "download"}),
    "registered-members": (groups_settings.REGISTERED_MEMBERS_GROUP_NAME,
                           "can_manage_registered_member_permissions", LEVELS),
}


def _state(resource):
    result = resource.get_all_level_info()
    public_keys = {name: key for key, (name, _, _) in AUDIENCES.items()}
    return {
        "users": {user.username: list(perms) for user, perms in result["users"].items()},
        "groups": {group.pk: list(perms) for group, perms in result["groups"].items() if group.name not in public_keys},
        "audiences": {public_keys[group.name]: list(perms) for group, perms in result["groups"].items()
                      if group.name in public_keys},
    }


def _level(resource, perms):
    return _to_compact_perms(perms, resource.resource_type, resource.subtype)


def _group_scope(caller):
    qs = GroupProfile.objects.all()
    if caller.is_superuser:
        return qs
    return qs.filter(Q(groupmember__user=caller) | ~Q(access="private")).distinct()


def _project(resource, state, caller):
    groups = state["groups"]
    users = get_user_model().objects.filter(Q(username__in=state["users"]) | Q(pk=resource.owner_id)).order_by("pk")
    profiles = _group_scope(caller).filter(group_id__in=groups).order_by("pk")
    return {
        "users": [
            {
                "id": str(user.pk),
                "level": "owner" if user.pk == resource.owner_id
                else "manage" if user.is_superuser else _level(resource, state["users"].get(user.username)),
            }
            for user in users if user.username != "AnonymousUser"
        ],
        "groups": [{"id": str(profile.pk), "level": _level(resource, groups[profile.group_id])} for profile in profiles],
        "audiences": {key: _level(resource, state["audiences"].get(key)) for key in AUDIENCES},
    }


def _grants(entries):
    result = {}
    if not isinstance(entries, list):
        raise ValidationError({"grants": "Expected an array of {id, level} grants."})
    for item in entries:
        if not isinstance(item, dict) or set(item) != {"id", "level"}:
            raise ValidationError({"grants": "Expected an array of {id, level} grants."})
        identifier = item["id"]
        level = item["level"]
        if (
            isinstance(identifier, bool) or not isinstance(identifier, (int, str))
            or not str(identifier).isascii() or not str(identifier).isdecimal() or len(str(identifier)) > 18
            or not isinstance(level, str) or level not in LEVELS | {"owner"}
        ):
            raise ValidationError({"grants": "Use a canonical ID and a supported access level."})
        identifier = int(identifier)
        if identifier in result:
            raise ValidationError({"grants": "Each principal may appear only once."})
        result[identifier] = level
    return result


def _updated_state(resource, state, attrs, caller, *, partial):
    if set(attrs) - {"users", "groups", "audiences"}:
        raise ValidationError({"attributes": "Use users, groups, or audiences."})
    users = _grants(attrs.get("users", []))
    groups = _grants(attrs.get("groups", []))
    audiences = attrs.get("audiences", {})
    if not isinstance(audiences, dict) or set(audiences) - set(AUDIENCES):
        raise ValidationError({"audiences": "Use public or registered-members."})
    db_users = get_user_model().objects.filter(pk__in=users).in_bulk()
    profiles = _group_scope(caller).filter(pk__in=groups).select_related("group").in_bulk()
    if set(db_users) != set(users) or set(profiles) != set(groups):
        raise ValidationError({"grants": "An unknown user or group ID was supplied."})
    updated = {key: values.copy() for key, values in state.items()}

    def apply(bucket, key, level):
        old = state[bucket].get(key)
        if level == "none":
            updated[bucket].pop(key, None)
        elif _level(resource, old) != level:
            updated[bucket][key] = _to_extended_perms(level, resource.resource_type, resource.subtype)

    for pk, level in users.items():
        user = db_users[pk]
        if user.username == "AnonymousUser" or (level == "owner" and pk != resource.owner_id):
            raise ValidationError({"users": "Use audiences for public access. Ownership is read-only."})
        if pk == resource.owner_id or user.is_superuser:
            if (pk == resource.owner_id and level != "owner") or (user.is_superuser and level != "manage" and pk != resource.owner_id):
                raise ValidationError({"users": "Owner and administrator access is managed by GeoNode."})
            continue
        apply("users", user.username, level)

    special = {item[0] for item in AUDIENCES.values()}
    for pk, level in groups.items():
        name = profiles[pk].group.name
        if level == "owner" or name in special:
            raise ValidationError({"groups": "Ownership and audience access are managed separately."})
        apply("groups", profiles[pk].group_id, level)

    if not partial:
        for user in get_user_model().objects.filter(username__in=state["users"]):
            if user.pk not in users and user.pk != resource.owner_id and not user.is_superuser:
                updated["users"].pop(user.username, None)
        for group_id in _group_scope(caller).filter(group_id__in=state["groups"]).exclude(
            pk__in=groups
        ).values_list("group_id", flat=True):
            updated["groups"].pop(group_id, None)

    caller_perms = set(permissions_registry.get_perms(instance=resource, user=caller))
    for key, level in audiences.items():
        _, permission, allowed = AUDIENCES[key]
        if not isinstance(level, str) or level not in allowed:
            raise ValidationError({"audiences": f"Unsupported access level for {key}."})
        if level != _level(resource, state["audiences"].get(key)):
            if permission not in caller_perms:
                raise PermissionDenied(f"The caller cannot change access for {key}.")
            apply("audiences", key, level)
    return updated


def _execution_permissions(state):
    profiles = GroupProfile.objects.filter(group_id__in=state["groups"]).values_list("pk", "group_id")
    return {
        "users": state["users"],
        "groups": {str(pk): state["groups"][group_id] for pk, group_id in profiles},
        "audiences": state["audiences"],
    }


def _dispatch(execution_id, resource_id):
    try:
        apply_v4_resource_permissions.delay(str(execution_id))
    except Exception:
        logger.exception("Could not dispatch permission update %s", execution_id)
        with transaction.atomic():
            ExecutionRequest.objects.filter(exec_id=execution_id).update(
                status=ExecutionRequest.STATUS_FAILED, finished=timezone.now(), log="Could not enqueue the permission update."
            )
            ResourceBase.objects.filter(pk=resource_id).update(dirty_state=False)


class ResourcePermissionsView(JSONAPIErrorMixin, APIView):
    permission_classes = [IsAuthenticated]
    renderer_classes = [JSONAPIRenderer]

    @staticmethod
    def _response(resource, state, caller):
        return Response({"jsonapi": {"version": "1.1"}, "data": {
            "type": "resource-permissions", "id": str(resource.pk), "attributes": _project(resource, state, caller),
        }})

    def get(self, request, pk):
        resource = ResourceView()._writable_resource(request, pk, "change_resourcebase_permissions", check_site=False)
        return self._response(resource, _state(resource), request.user)

    def put(self, request, pk):
        return self._write(request, pk, partial=False)

    def patch(self, request, pk):
        return self._write(request, pk, partial=True)

    def delete(self, request, pk):
        return self._write(request, pk, partial=False, reset=True)

    @transaction.atomic
    def _write(self, request, pk, *, partial, reset=False):
        resource = ResourceView()._writable_resource(request, pk, "change_resourcebase_permissions")
        try:
            locked = ResourceBase.objects.non_polymorphic().select_for_update().get(_resource_identifier_query(resource.pk))
        except ResourceBase.DoesNotExist as error:
            raise Http404 from error
        if locked.dirty_state:
            raise ResourceConflict()
        resource = ResourceView()._writable_resource(request, resource.pk, "change_resourcebase_permissions")
        state = _state(resource)
        attrs = {}
        if not reset:
            data = request.data.get("data") if isinstance(request.data, dict) else None
            if (
                not isinstance(data, dict) or data.get("type") != "resource-permissions"
                or str(data.get("id")) != str(resource.pk) or not isinstance(data.get("attributes"), dict)
            ):
                raise ValidationError({"data": "Provide the matching resource-permissions object."})
            attrs = data["attributes"]
        updated = _updated_state(resource, state, attrs, request.user, partial=partial)
        if updated == state:
            return self._response(resource, state, request.user)
        locked.set_dirty_state()
        execution = ExecutionRequest.objects.create(
            user=request.user, func_name=PERMISSION_ACTION, geonode_resource=resource,
            action="permissions", input_params={"permissions": _execution_permissions(updated)},
        )
        transaction.on_commit(lambda: _dispatch(execution.exec_id, resource.pk))
        return execution_accepted(request, execution.exec_id)
