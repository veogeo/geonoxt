"""JSON:API batch operations for the legacy ExtraMetadata sparse-field use case.

Only ``extra_`` fields participate. The old URL and its payloads stay untouched.
"""

import json

from django.db import transaction
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema
from geonode.base.models import ResourceBase
from geonode.metadata.models import SparseField
from geonode.security.registry import permissions_registry
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView
from veogeo_geonode_api.http import JSONAPIErrorMixin, JSONAPIRenderer

from .views import _metadata_resource


PREFIX = "extra_"
MAX_ITEMS = 100
MAX_VALUE_LENGTH = 1024


def _document(field):
    try:
        value = json.loads(field.value or "{}")
    except (TypeError, ValueError):
        value = {}
    if not isinstance(value, dict):
        value = {}
    return {
        "type": "sparse-fields", "id": str(field.pk),
        "attributes": {"key": field.name, "value": value},
    }


class SparseMetadataBulkView(JSONAPIErrorMixin, APIView):
    """List, create, update and delete resource-owned extra metadata rows."""

    permission_classes = [AllowAny]
    renderer_classes = [JSONAPIRenderer]

    @staticmethod
    def _list(resource):
        rows = SparseField.objects.filter(resource=resource, name__startswith=PREFIX).order_by("pk")
        return Response({"jsonapi": {"version": "1.1"}, "data": [_document(row) for row in rows]})

    @staticmethod
    def _items(request, operation):
        data = request.data.get("data") if isinstance(request.data, dict) else None
        if not isinstance(data, list) or not 1 <= len(data) <= MAX_ITEMS:
            raise ValidationError({"data": f"Provide 1 to {MAX_ITEMS} sparse-fields objects."})
        ids = []
        cleaned = []
        for item in data:
            if not isinstance(item, dict) or item.get("type") != "sparse-fields":
                raise ValidationError({"data": "Every item must have type sparse-fields."})
            if operation == "post":
                if set(item) != {"type", "attributes"}:
                    raise ValidationError({"data": "Create items contain only type and attributes."})
            else:
                identifier = item.get("id")
                if not isinstance(identifier, (str, int)) or not str(identifier).isdigit() or int(identifier) < 1:
                    raise ValidationError({"data.id": "Provide a positive sparse-field ID."})
                ids.append(int(identifier))
                allowed = {"type", "id", "attributes"} if operation == "put" else {"type", "id"}
                if set(item) != allowed:
                    raise ValidationError({"data": "Unexpected fields in sparse-fields item."})
            if operation != "delete":
                attrs = item.get("attributes")
                if not isinstance(attrs, dict) or set(attrs) != {"value"} or not isinstance(attrs["value"], dict):
                    raise ValidationError({"data.attributes.value": "Provide a metadata object."})
                serialized = json.dumps(attrs["value"], ensure_ascii=False)
                if len(serialized) > MAX_VALUE_LENGTH:
                    raise ValidationError({"data.attributes.value": "Serialized value exceeds 1024 characters."})
                cleaned.append(serialized)
        if len(ids) != len(set(ids)):
            raise ValidationError({"data.id": "Duplicate sparse-field IDs are not allowed."})
        return ids, cleaned

    @staticmethod
    def _resource(request, pk, write=False):
        resource = _metadata_resource(request, pk)
        if write and not permissions_registry.user_has_perm(request.user, resource, "change_resourcebase_metadata"):
            raise PermissionDenied("You do not have permission to edit this resource's metadata.")
        return resource

    @extend_schema(responses={200: OpenApiTypes.OBJECT})
    def get(self, request, pk):
        return self._list(self._resource(request, pk))

    @extend_schema(request=OpenApiTypes.OBJECT, responses={201: OpenApiTypes.OBJECT})
    @transaction.atomic
    def post(self, request, pk):
        resource = self._resource(request, pk, write=True)
        _, values = self._items(request, "post")
        ResourceBase.objects.select_for_update().get(pk=resource.pk)
        existing = SparseField.objects.filter(resource=resource, name__startswith=PREFIX).values_list("name", flat=True)
        next_id = max((int(name[len(PREFIX):]) for name in existing if name[len(PREFIX):].isdigit()), default=0)
        for value in values:
            next_id += 1
            SparseField.objects.create(resource=resource, name=f"{PREFIX}{next_id}", value=value)
        response = self._list(resource)
        response.status_code = 201
        return response

    @extend_schema(request=OpenApiTypes.OBJECT, responses={200: OpenApiTypes.OBJECT})
    @transaction.atomic
    def put(self, request, pk):
        resource = self._resource(request, pk, write=True)
        ids, values = self._items(request, "put")
        rows = {row.pk: row for row in SparseField.objects.select_for_update().filter(
            pk__in=ids, resource=resource, name__startswith=PREFIX
        )}
        if len(rows) != len(ids):
            raise ValidationError({"data.id": "Every ID must belong to this resource's extra metadata."})
        for identifier, value in zip(ids, values):
            row = rows[identifier]
            row.value = value
            row.save(update_fields=["value"])
        return self._list(resource)

    @extend_schema(request=OpenApiTypes.OBJECT, responses={200: OpenApiTypes.OBJECT})
    @transaction.atomic
    def delete(self, request, pk):
        resource = self._resource(request, pk, write=True)
        ids, _ = self._items(request, "delete")
        rows = SparseField.objects.select_for_update().filter(
            pk__in=ids, resource=resource, name__startswith=PREFIX
        )
        if rows.count() != len(ids):
            raise ValidationError({"data.id": "Every ID must belong to this resource's extra metadata."})
        rows.delete()
        return self._list(resource)
