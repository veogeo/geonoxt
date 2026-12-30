from copy import copy

from django.db import transaction
from geonode.base.models import ResourceBase
from rest_framework.exceptions import NotFound
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from veogeo_geonode_api.bulk import bulk_items, creation_items, deletion_results

from .subtype import save_geoapp, validate_geoapp
from .views import ResourceView


class ResourceBulkView(ResourceView):
    permission_classes = [IsAuthenticated]
    http_method_names = ["post", "patch", "delete", "options"]

    def post(self, request):
        self._create_permission(request)
        items = creation_items(request, "resources")
        if self.resource_kind == "geoapp":
            defaults = [validate_geoapp(item.get("attributes", {})) for item in items]
            with transaction.atomic():
                data = [self.serialize(request, save_geoapp(request, item)) for item in defaults]
            return Response({"jsonapi": {"version": "1.1"}, "data": data}, status=201)
        defaults = [self._map_defaults(request, item.get("attributes", {})) for item in items]
        with transaction.atomic():
            data = [self._enqueue_map(request, item) for item in defaults]
        return Response({"jsonapi": {"version": "1.1"}, "data": data}, status=202)

    def _targets(self, request, items, permission):
        self._check_write_site()
        return {
            pk: self._writable_resource(request, pk, permission, check_site=False)
            for pk in items
        }

    def patch(self, request):
        items = bulk_items(request, "resources")
        self._check_write_site()
        with transaction.atomic():
            self._targets(request, items, "view_resourcebase")
            # Acquire base row locks in a consistent order and read the objects afterwards.
            locked = list(
                ResourceBase.objects.non_polymorphic().filter(pk__in=items)
                .order_by("pk").select_for_update().values_list("pk", flat=True)
            )
            if len(locked) != len(items):
                raise NotFound("One or more resources are unavailable.")
            resources = self._targets(request, items, "view_resourcebase")
            changes = {
                pk: self._metadata_payload({"data": item}, resources[pk], partial=True, user=request.user)
                for pk, item in items.items()
            }
            for pk, change in changes.items():
                self._check_metadata_permissions(request, resources[pk], change)
                self._validate_metadata(copy(resources[pk]), change)
            updated = [
                self._apply_metadata(request, resources[pk], change)
                for pk, change in changes.items()
            ]
            data = [self.serialize(request, resource) for resource in updated]
        return Response({"jsonapi": {"version": "1.1"}, "data": data})

    def delete(self, request):
        items = bulk_items(request, "resources", delete=True)
        self._targets(request, items, "delete_resourcebase")

        def delete_one(pk):
            # Recheck after earlier deletions, which can affect subsequent items.
            with transaction.atomic():
                if not ResourceBase.objects.non_polymorphic().select_for_update().filter(pk=pk).exists():
                    raise NotFound("Resource is unavailable.")
                resource = self._writable_resource(request, pk, "delete_resourcebase")
                self._delete_resource(resource)

        return Response(deletion_results("resources", items, delete_one))
