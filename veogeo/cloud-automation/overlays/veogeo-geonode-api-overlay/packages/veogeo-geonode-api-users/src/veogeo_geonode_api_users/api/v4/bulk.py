from django.db import transaction
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from veogeo_geonode_api.bulk import creation_items

from .views import UserView


class UserBulkView(UserView):
    permission_classes = [IsAuthenticated]
    http_method_names = ["post", "options"]

    def post(self, request):
        self._admin_create_permission(request)
        items = creation_items(request, "users")
        payloads = [self._payload(request, {"data": item}, creating=True) for item in items]
        with transaction.atomic():
            users = [self._create_user(request, attributes) for attributes in payloads]
            counts = self.counts_by_user(request, users)
            data = [self.serialize_user(request, user, counts) for user in users]
        return Response({"jsonapi": {"version": "1.1"}, "data": data}, status=201)
