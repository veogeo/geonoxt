"""Operations that require GeoNode's catalog or GIS backend."""

import math
import re

from django.conf import settings
from django.db import transaction
from django.db.models import Count
from django.http import Http404, HttpResponse
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, extend_schema
from geonode.geoserver.helpers import get_time_info
from geonode.layers.api.serializers import DatasetTimeSeriesSerializer
from geonode.resource.registry import resource_manager_registry
from geonode.documents.models import Document
from geonode.geoapps.models import GeoApp
from geonode.groups.conf import settings as groups_settings
from geonode.layers.models import Dataset
from geonode.maps.models import Map
from geonode.security.permissions import get_compact_perms_list
from geonode.security.registry import permissions_registry
from rest_framework.exceptions import APIException, PermissionDenied, ValidationError
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.renderers import BaseRenderer
from rest_framework.response import Response
from rest_framework.views import APIView
from veogeo_geonode_api.http import JSONAPIErrorMixin, JSONAPIRenderer
from veogeo_geonode_api.parameters import validate_query_parameters

from .views import ResourceView


class BackendFailure(APIException):
    status_code = 502
    default_detail = "The GeoNode backend could not complete the operation."


class XMLRenderer(BaseRenderer):
    media_type = "application/xml"
    format = "xml"
    charset = None

    def render(self, data, accepted_media_type=None, renderer_context=None):
        # Success is returned as HttpResponse; errors keep the JSON:API media type.
        return JSONAPIRenderer().render(data, accepted_media_type, renderer_context)


class ResourceISOView(JSONAPIErrorMixin, APIView):
    permission_classes = [AllowAny]
    renderer_classes = [JSONAPIRenderer, XMLRenderer]

    def handle_exception(self, exc):
        response = super().handle_exception(exc)
        self.request.accepted_renderer = JSONAPIRenderer()
        self.request.accepted_media_type = JSONAPIRenderer.media_type
        return response

    def get(self, request, pk):
        validate_query_parameters(request.query_params, allowed={"format"})
        resource = ResourceView()._writable_resource(request, pk, "view_resourcebase", check_site=False)
        if not resource.metadata_xml:
            raise Http404("ISO metadata is not available for this resource.")
        response = HttpResponse(resource.metadata_xml, content_type="application/xml")
        response["X-Content-Type-Options"] = "nosniff"
        response["Content-Disposition"] = 'attachment; filename="metadata.xml"'
        return response


class ResourceTypesView(JSONAPIErrorMixin, APIView):
    permission_classes = [AllowAny]
    renderer_classes = [JSONAPIRenderer]

    @staticmethod
    def _allowed_permissions(permissions, resource_type, subtype, labels):
        if not permissions:
            return {"perms": {}, "compact": {}}
        compact = {}
        for audience, extended in permissions.items():
            owner = audience not in {"anonymous", groups_settings.REGISTERED_MEMBERS_GROUP_NAME}
            compact[audience] = get_compact_perms_list(
                extended, resource_type, subtype, is_owner=owner,
                is_none_allowed=not owner, compact_perms_labels=labels or {},
            )
        return {"perms": permissions, "compact": compact}

    def get(self, request):
        validate_query_parameters(request.query_params)
        qs = ResourceView().get_queryset(request).order_by()
        models = {"dataset": Dataset, "document": Document, "map": Map}
        types = {name: [name, 0, model] for name, model in models.items()}
        if getattr(settings, "GEONODE_APPS_ENABLE", True):
            configured = getattr(settings, "VEOGEO_API_V4_GEOAPP_TYPES", getattr(settings, "CLIENT_APP_LIST", ()))
            for name in configured:
                types.setdefault(name, ["geoapp", 0, GeoApp])
        counts = qs.values("polymorphic_ctype__model", "resource_type").annotate(count=Count("pk", distinct=True))
        for row in counts:
            kind = row["polymorphic_ctype__model"]
            if kind in {"resourcebase", "service"}:
                continue
            name = row["resource_type"] if kind == "geoapp" and row["resource_type"] else kind
            if name not in types or types[name][0] == kind:
                types.setdefault(name, [kind, 0, GeoApp if kind == "geoapp" else None])[1] += row["count"]
        configured_permissions = {}
        for entry in getattr(settings, "CLIENT_APP_ALLOWED_PERMS_LIST", ()) or ():
            if isinstance(entry, dict):
                configured_permissions.update(entry)
        configured_labels = getattr(settings, "CLIENT_APP_COMPACT_PERM_LABELS", {}) or {}
        return Response({"jsonapi": {"version": "1.1"}, "data": [
            {"type": "resource-types", "id": name, "attributes": {
                "kind": kind, "count": count,
                "allowed-perms": self._allowed_permissions(
                    configured_permissions.get(name, getattr(model, "allowed_permissions", {})),
                    "layer" if name == "dataset" else name,
                    "layer" if name == "dataset" else name,
                    configured_labels.get(name, getattr(model, "compact_permission_labels", {})),
                ),
            }}
            for name, (kind, count, model) in sorted(types.items())
        ]})


class ThumbnailFromExtentView(JSONAPIErrorMixin, APIView):
    permission_classes = [IsAuthenticated]
    renderer_classes = [JSONAPIRenderer]

    def post(self, request, pk):
        view = ResourceView()
        resource = view._writable_resource(request, pk, "change_resourcebase")
        kind = view._kind(resource)
        if kind not in {"dataset", "map"}:
            raise Http404
        body = request.data
        if not isinstance(body, dict) or set(body) - {"bbox", "crs", "zoom"}:
            raise ValidationError({"bbox": "Supply bbox, crs and optional zoom."})
        bbox, crs, zoom = body.get("bbox"), body.get("crs"), body.get("zoom")
        if (
            not isinstance(bbox, list) or len(bbox) != 4
            or any(type(v) not in {float, int} or abs(v) > 1e15 or not math.isfinite(v) for v in bbox)
            or bbox[0] >= bbox[2] or bbox[1] >= bbox[3]
        ):
            raise ValidationError({"bbox": "Use finite coordinates [xmin, ymin, xmax, ymax] with positive area."})
        if not isinstance(crs, str) or re.fullmatch(r"EPSG:[1-9][0-9]{0,7}", crs) is None:
            raise ValidationError({"crs": "Use an EPSG authority code."})
        if zoom is not None and (type(zoom) is not int or not 0 <= zoom <= 22):
            raise ValidationError({"zoom": "Use an integer between 0 and 22."})
        xmin, ymin, xmax, ymax = bbox
        if not resource_manager_registry.get_for_instance(resource).set_thumbnail(
            resource.uuid, instance=resource, bbox=[xmin, xmax, ymin, ymax, crs],
            background_zoom=zoom, overwrite=True, map_thumb_from_bbox=kind == "map",
        ):
            raise BackendFailure()
        resource.refresh_from_db()
        return Response({"jsonapi": {"version": "1.1"}, "data": view.serialize(request, resource)})


class DatasetTimeView(JSONAPIErrorMixin, APIView):
    permission_classes = [IsAuthenticated]
    renderer_classes = [JSONAPIRenderer]

    @staticmethod
    def _instance(request, pk, permission, check_site=True):
        instance = ResourceView(resource_kind="dataset")._writable_resource(
            request, pk, permission, check_site=check_site
        ).get_real_instance()
        if not instance.supports_time:
            raise Http404("This dataset does not support a time dimension.")
        return instance

    @staticmethod
    def _response(instance, fields):
        return Response({"jsonapi": {"version": "1.1"}, "data": {
            "type": "dataset-timeseries", "id": str(instance.pk),
            "attributes": {key.replace("_", "-"): val for key, val in fields.items()},
        }})

    def get(self, request, pk):
        validate_query_parameters(request.query_params)
        instance = self._instance(request, pk, "view_resourcebase", check_site=False)
        if not instance.has_time:
            return self._response(instance, {"has_time": False})
        info = get_time_info(instance)
        if not info:
            raise BackendFailure("GeoServer did not return time configuration for this dataset.")
        return self._response(instance, {**info, "has_time": True})

    def put(self, request, pk):
        layer = self._instance(request, pk, "change_resourcebase")
        data = request.data.get("data") if isinstance(request.data, dict) else None
        attrs = data.get("attributes") if isinstance(data, dict) else None
        allowed = {"has-time", "attribute", "end-attribute", "presentation", "precision-value", "precision-step"}
        if (
            not isinstance(attrs, dict) or set(attrs) - allowed or type(attrs.get("has-time")) is not bool
            or data.get("type") != "dataset-timeseries" or str(data.get("id")) != str(layer.pk)
        ):
            raise ValidationError({"data": "Provide a matching dataset-timeseries object and a has-time boolean."})
        serializer = DatasetTimeSeriesSerializer(
            data={key.replace("-", "_"): value for key, value in attrs.items()}, context={"layer": layer}
        )
        serializer.is_valid(raise_exception=True)
        fields = serializer.validated_data
        enabled = fields["has_time"]
        attributes = layer.attributes.in_bulk([value for value in (fields["attribute"], fields["end_attribute"]) if value])
        if enabled and not attributes:
            raise ValidationError({"attribute": "Select at least one temporal attribute from this dataset."})
        time_info = {key: fields.get(key) for key in ("presentation", "precision_value", "precision_step")}
        time_info.update({
            "enabled": enabled,
            **{key: getattr(attributes.get(fields[key]), "attribute", None) for key in ("attribute", "end_attribute")},
        })
        manager = resource_manager_registry.get_for_instance(layer)
        with transaction.atomic():
            if manager.exec("set_time_info", layer.uuid, instance=layer, time_info=time_info) is None:
                raise BackendFailure()
            layer.has_time = enabled
            layer.save(update_fields=["has_time"])
        return self._response(layer, fields if enabled else {"has_time": False})


class DatasetAttributesView(JSONAPIErrorMixin, APIView):
    permission_classes = [AllowAny]
    renderer_classes = [JSONAPIRenderer]

    @extend_schema(parameters=[OpenApiParameter(
        "include", OpenApiTypes.STR, enum=["statistics"],
        description="Include dataset-wide attribute statistics; owner or administrator only.",
    )])
    def get(self, request, pk):
        validate_query_parameters(request.query_params, allowed={"include"})
        resource = ResourceView(resource_kind="dataset")._writable_resource(
            request, pk, "view_resourcebase", check_site=False
        ).get_real_instance()
        include_hidden = permissions_registry.user_has_perm(
            request.user, resource.get_self_resource(), "change_resourcebase_metadata"
        )
        fields = resource.attributes.order_by("display_order", "pk")
        if not include_hidden:
            fields = fields.filter(visible=True)
        statistics = request.query_params.get("include") == "statistics"
        if "include" in request.query_params and not statistics:
            raise ValidationError({"include": "Use include=statistics."})
        if statistics and not (
            request.user.is_authenticated and (request.user.is_superuser or resource.owner_id == request.user.pk)
        ):
            raise PermissionDenied("Dataset-wide attribute statistics are available to the owner and administrators.")

        field_names = ("description", "attribute_label", "attribute_type", "visible", "display_order", "featureinfo_type")
        stats_fields = ("count", "min", "max", "average", "median", "stddev", "sum", "unique_values", "last_stats_updated")
        data = []
        for field in fields:
            attributes = {
                "name": field.attribute,
                **{name.replace("_", "-"): getattr(field, name) for name in field_names},
            }
            if statistics:
                attributes["statistics"] = {name.replace("_", "-"): getattr(field, name) for name in stats_fields}
            data.append({"type": "dataset-attributes", "id": str(field.pk), "attributes": attributes})
        return Response({"jsonapi": {"version": "1.1"}, "data": data})
