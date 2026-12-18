from django.contrib.auth.models import Group
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema
from geonode.groups.models import GroupProfile
from geonode.security.registry import permissions_registry
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView
from veogeo_geonode_api.http import V4ExceptionMixin


class UserInfoView(V4ExceptionMixin, APIView):
    """Return identity and authorization claims for the authenticated caller."""

    permission_classes = [IsAuthenticated]

    @extend_schema(responses={200: OpenApiTypes.OBJECT})
    def get(self, request):
        user = request.user
        group_ids = Group.objects.filter(user=user).values("pk")
        groups = list(
            GroupProfile.objects.filter(group_id__in=group_ids)
            .order_by("slug")
            .values_list("slug", flat=True)
        )
        if user.is_superuser:
            groups.append("admin")

        claims = {
            "sub": str(user.pk),
            "name": " ".join(filter(None, (user.first_name, user.last_name))),
            "given_name": user.first_name,
            "family_name": user.last_name,
            "email": user.email,
            "preferred_username": user.get_username(),
            "groups": groups,
            "perms": permissions_registry.get_perms(user=user, use_cache=True),
        }
        response = Response(claims)
        response["Cache-Control"] = "no-store"
        response["Pragma"] = "no-cache"
        return response
