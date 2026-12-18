"""Client configuration and GeoApp creation through the resource managers."""

from django.conf import settings
from django.db import transaction
from django.urls import reverse
from geonode.geoapps.models import GeoApp
from geonode.resource.registry import resource_manager_registry
from rest_framework.exceptions import ValidationError
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView
from veogeo_geonode_api.http import JSONAPIErrorMixin, JSONAPIRenderer

from .views import ResourceConflict, ResourceView


def validate_geoapp(attributes):
    if not isinstance(attributes, dict):
        raise ValidationError({"data.attributes": "Must be an object."})
    allowed = {"resource-type", "title", "abstract", "name", "configuration"}
    if set(attributes) - allowed:
        raise ValidationError({"data.attributes": "Unsupported GeoApp attribute."})
    kind = attributes.get("resource-type")
    registered = getattr(settings, "VEOGEO_API_V4_GEOAPP_TYPES", getattr(settings, "CLIENT_APP_LIST", ()))
    if not isinstance(kind, str) or kind not in registered or kind in {"map", "dataset", "document", "layer"}:
        raise ValidationError({"resource-type": "Choose a registered GeoApp type."})
    title = attributes.get("title")
    name = attributes.get("name")
    abstract = attributes.get("abstract", "")
    configuration = attributes.get("configuration", {})
    limit = GeoApp._meta.get_field("title").max_length
    if not isinstance(title, str) or not title.strip() or len(title.strip()) > limit:
        raise ValidationError({"title": f"Use a non-empty title of at most {limit} characters."})
    if not isinstance(name, str) or not name.strip() or len(name.strip()) > 255:
        raise ValidationError({"name": "Use a non-empty name of at most 255 characters."})
    if not isinstance(abstract, str) or not isinstance(configuration, dict):
        raise ValidationError({"data.attributes": "Abstract must be a string and configuration an object."})
    return {
        "name": name.strip(), "title": title.strip(), "abstract": abstract,
        "resource_type": kind, "blob": configuration,
    }


def save_geoapp(request, defaults):
    with transaction.atomic():
        if GeoApp.objects.filter(name=defaults["name"]).exists():
            raise ResourceConflict("A GeoApp with this name already exists.")
        return resource_manager_registry.get_for_model(GeoApp).create(
            None, resource_type=GeoApp, user=request.user, defaults={**defaults, "owner": request.user},
        )


def create_geoapp(request, attributes):
    instance = save_geoapp(request, validate_geoapp(attributes))
    url = reverse("veogeo_resources_v4:geoapp-detail", kwargs={"pk": instance.pk})
    return Response(
        {"jsonapi": {"version": "1.1"}, "data": ResourceView().serialize(request, instance)},
        status=201, headers={"Location": url},
    )


class ResourceConfigurationView(JSONAPIErrorMixin, APIView):
    permission_classes = [AllowAny]
    renderer_classes = [JSONAPIRenderer]
    kind = None

    def _resource_view(self):
        return ResourceView(resource_kind=self.kind)

    @staticmethod
    def _response(instance):
        return Response({"jsonapi": {"version": "1.1"}, "data": {
            "type": "resource-configurations", "id": str(instance.pk),
            "attributes": {"configuration": instance.blob},
        }})

    def get(self, request, pk):
        instance = self._resource_view()._writable_resource(
            request, pk, "view_resourcebase", check_site=False
        )
        return self._response(instance)

    def put(self, request, pk):
        resource_view = self._resource_view()
        instance = resource_view._writable_resource(request, pk, "change_resourcebase").get_real_instance()
        data = request.data.get("data") if isinstance(request.data, dict) else None
        attributes = data.get("attributes") if isinstance(data, dict) else None
        if (
            not isinstance(attributes, dict) or set(attributes) != {"configuration"}
            or not isinstance(attributes["configuration"], dict)
            or data.get("type") != "resource-configurations" or str(data.get("id")) != str(instance.pk)
        ):
            raise ValidationError({"data": "Provide a matching resource-configurations object and a configuration object."})
        with transaction.atomic():
            manager = resource_manager_registry.get_for_instance(instance)
            kwargs = {}
            real_instance = instance.get_real_instance()
            if self.kind == "map" or hasattr(real_instance, "datasets"):
                kwargs["dataset_names_before_changes"] = list(instance.datasets.values_list("alternate", flat=True))
            result = manager.update(
                instance.uuid, instance=instance, vals={"blob": attributes["configuration"]}, user=request.user, **kwargs
            )
        return self._response(result)
