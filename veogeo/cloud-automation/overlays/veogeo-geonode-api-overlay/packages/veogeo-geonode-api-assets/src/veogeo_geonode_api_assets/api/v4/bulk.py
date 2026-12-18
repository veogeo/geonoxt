from django.db import transaction
from geonode.assets.models import Asset
from rest_framework.exceptions import NotFound
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from veogeo_geonode_api.bulk import bulk_items, deletion_results

from .views import AssetDetailView, _serialize


class AssetBulkView(AssetDetailView):
    permission_classes = [IsAuthenticated]
    http_method_names = ["patch", "delete", "options"]

    def patch(self, request):
        items = bulk_items(request, "assets")
        with transaction.atomic():
            for pk in items:
                self._writable_asset(request, pk)
            list(
                Asset.objects.non_polymorphic().filter(pk__in=items)
                .order_by("pk").select_for_update().values_list("pk", flat=True)
            )
            assets = {pk: self._writable_asset(request, pk) for pk in items}
            for pk, item in items.items():
                self._validate_update({"data": item}, assets[pk], partial=True)
            for asset in assets.values():
                asset.save()
            data = [_serialize(request, asset) for asset in assets.values()]
        return Response({"jsonapi": {"version": "1.1"}, "data": data})

    def delete(self, request):
        items = bulk_items(request, "assets", delete=True)
        for pk in items:
            self._writable_asset(request, pk)

        def delete_one(pk):
            with transaction.atomic():
                if not Asset.objects.non_polymorphic().select_for_update().filter(pk=pk).exists():
                    raise NotFound("Asset is unavailable.")
                self._writable_asset(request, pk).delete()

        return Response(deletion_results("assets", items, delete_one))
