"""Restricted machine-to-machine compatibility for GeoServer role and token calls."""

import hmac

from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, extend_schema
from oauth2_provider.models import get_access_token_model
from rest_framework.exceptions import ValidationError
from rest_framework.parsers import FormParser, JSONParser
from rest_framework.permissions import BasePermission
from rest_framework.renderers import BrowsableAPIRenderer, JSONRenderer
from rest_framework.response import Response
from rest_framework.views import APIView
from veogeo_geonode_api.http import V4ExceptionMixin
from veogeo_geonode_api.parameters import pagination_parameters, parse_page, validate_query_parameters


class IsIdentityService(BasePermission):
    def has_permission(self, request, view):
        user = request.user
        if user.is_authenticated and user.is_active and user.is_superuser:
            return True
        expected = getattr(settings, "VEOGEO_API_V4_IDENTITY_SERVICE_KEY", "")
        supplied = request.headers.get("X-GeoNode-Identity-Key", "")
        return bool(expected and supplied and hmac.compare_digest(expected.encode(), supplied.encode()))


class IdentityServiceView(V4ExceptionMixin, APIView):
    permission_classes = [IsIdentityService]
    renderer_classes = [JSONRenderer, BrowsableAPIRenderer]

    def finalize_response(self, request, response, *args, **kwargs):
        response = super().finalize_response(request, response, *args, **kwargs)
        response["Cache-Control"] = "no-store"
        return response


def _role_names(user):
    names = sorted({group.name for group in user.groups.all()})
    if user.is_superuser and "admin" not in names:
        names.append("admin")
    return names


class RolesView(IdentityServiceView):
    @extend_schema(responses={200: OpenApiTypes.OBJECT})
    def get(self, request):
        return Response({"groups": sorted(set(Group.objects.values_list("name", flat=True)) | {"admin"})})


class AdminRoleView(IdentityServiceView):
    @extend_schema(responses={200: OpenApiTypes.OBJECT})
    def get(self, request):
        return Response({"adminRole": "admin"})


class ServiceUsersView(IdentityServiceView):
    @extend_schema(
        parameters=[OpenApiParameter(
            "page", {"type": "integer", "minimum": 1, "maximum": 1000000, "default": 1}, default=1,
            description="Deprecated alias for page[number], retained for identity-service callers.",
            deprecated=True,
        ), *pagination_parameters(default_size=100, max_number=1000000)],
        responses={200: OpenApiTypes.OBJECT},
    )
    def get(self, request, identifier=None):
        users = get_user_model().objects.filter(is_active=True).order_by("username").prefetch_related("groups")
        if identifier:
            users = users.filter(username=identifier)
            if not users.exists():
                users = get_user_model().objects.filter(is_active=True, email=identifier).order_by("username").prefetch_related("groups")
        else:
            if "page" in request.query_params and "page[number]" in request.query_params:
                raise ValidationError({"page": "Use page[number] instead of sending both page and page[number]."})
            query = request.query_params.copy()
            if "page" in query:
                if len(query.getlist("page")) > 1:
                    raise ValidationError({"page": "Send this pagination parameter once."})
                query["page[number]"] = query["page"]
                query.pop("page")
            validate_query_parameters(query, allowed={"page[number]", "page[size]"})
            page, page_size = parse_page(query, default_size=100)
            if page > 1_000_000:
                raise ValidationError({"page[number]": "Use a page number from 1 to 1000000."})
            users = users[(page - 1) * page_size:page * page_size]
        return Response({"users": [{"username": user.get_username(), "groups": _role_names(user)} for user in users]})


class ServiceUserDetailView(ServiceUsersView):
    @extend_schema(responses={200: OpenApiTypes.OBJECT})
    def get(self, request, identifier):
        if request.query_params:
            raise ValidationError({"query": "Identity service user detail does not accept query parameters."})
        return super().get(request, identifier)


class TokenInfoView(IdentityServiceView):
    parser_classes = [FormParser, JSONParser]

    @extend_schema(request=OpenApiTypes.OBJECT, responses={200: OpenApiTypes.OBJECT})
    def post(self, request):
        token = request.data.get("token") if hasattr(request.data, "get") else None
        if not isinstance(token, str) or not token or len(token) > 4096:
            raise ValidationError({"token": "Provide an access token."})
        record = get_access_token_model().objects.select_related("application", "user").filter(token=token).first()
        if record is None or not record.is_valid() or record.user is None or not record.user.is_active:
            return Response({"active": False})
        user = record.user
        return Response({
            "active": True, "sub": user.get_username(), "username": user.get_username(),
            "preferred_username": user.get_username(), "user_id": user.pk,
            "client_id": record.application.client_id if record.application else None,
            "exp": int(record.expires.timestamp()), "scope": record.scope,
            "roles": [f"ROLE_{name.upper()}" for name in _role_names(user)],
        })
