from django.db import IntegrityError, transaction
from geonode.groups.models import GroupProfile
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView
from veogeo_geonode_api.bulk import bulk_items, creation_items
from veogeo_geonode_api.http import JSONAPIErrorMixin, JSONAPIRenderer

from .views import GroupConflict, GroupListView, _apply_group_write, _editable_group, _group_resource, _reload_group, _write_payload


class GroupBulkView(JSONAPIErrorMixin, APIView):
    permission_classes = [IsAuthenticated]
    renderer_classes = [JSONAPIRenderer]

    def post(self, request):
        GroupListView._create_permission(request)
        items = creation_items(request, "groups", relationships=True)
        payloads = [_write_payload({"data": item}) for item in items]
        with transaction.atomic():
            data = [
                _group_resource(GroupListView._create_group(request, attributes, categories))
                for attributes, categories in payloads
            ]
        return Response({"jsonapi": {"version": "1.1"}, "data": data}, status=201)

    @staticmethod
    def _targets(request, items, *, delete=False):
        for pk in items:
            _editable_group(request, pk, delete=delete)
        list(GroupProfile.objects.filter(pk__in=items).order_by("pk").select_for_update().values_list("pk", flat=True))
        return {pk: _editable_group(request, pk, delete=delete) for pk in items}

    def patch(self, request):
        items = bulk_items(request, "groups")
        payloads = {pk: _write_payload({"data": item}) for pk, item in items.items()}
        try:
            with transaction.atomic():
                groups = self._targets(request, items)
                for pk, (attributes, categories) in payloads.items():
                    _apply_group_write(groups[pk], attributes, categories, partial=True)
                data = [_group_resource(_reload_group(pk)) for pk in items]
        except IntegrityError as error:
            raise GroupConflict() from error
        return Response({"jsonapi": {"version": "1.1"}, "data": data})

    def delete(self, request):
        items = bulk_items(request, "groups", delete=True)
        with transaction.atomic():
            groups = self._targets(request, items, delete=True)
            for group in groups.values():
                group.delete()
        return Response(status=204)
