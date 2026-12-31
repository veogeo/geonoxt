from urllib.parse import urlencode

from django.conf import settings
from django.core.exceptions import ValidationError as DjangoValidationError
from django.http import Http404
from django.urls import NoReverseMatch, reverse
from drf_spectacular.utils import extend_schema
from geonode.assets.handlers import asset_handler_registry
from geonode.assets.models import Asset
from geonode.assets.utils import get_perms_response, is_asset_deletable
from geonode.security.registry import permissions_registry
from rest_framework.exceptions import APIException, PermissionDenied, ValidationError
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView
from veogeo_geonode_api.http import JSONAPIErrorMixin, JSONAPIRenderer
from veogeo_geonode_api.parameters import DEFAULT_PAGE_SIZE as PAGE_SIZE, filter_parameters, pagination_parameters, parse_page, validate_query_parameters
from veogeo_geonode_api.query import IDS_FILTER, filter_ids

ASSET_FILTERS = frozenset({"ids", "title", "type"})


class AssetConflict(APIException):
    status_code = 409
    default_detail = "This asset is protected and cannot be deleted."
    default_code = "asset_protected"


def _serialize(request, asset):
    real = asset.get_real_instance()
    attributes = {
        "title": asset.title, "description": asset.description, "type": asset.type,
        "asset-type": type(real).__name__, "created": asset.created,
        "deletable": is_asset_deletable(asset),
    }
    owner = {"data": {"type": "users", "id": str(asset.owner_id)}}
    try:
        owner_path = reverse("veogeo_users_v4:user-detail", kwargs={"pk": asset.owner_id})
    except NoReverseMatch:
        # The asset plugin can be installed without the optional users plugin.
        pass
    else:
        owner["links"] = {"related": request.build_absolute_uri(owner_path)}
    detail_path = reverse("veogeo_assets_v4:asset-detail", kwargs={"pk": asset.pk})
    return {
        "type": "assets", "id": str(asset.pk), "attributes": attributes,
        "relationships": {"owner": owner},
        "links": {
            "self": request.build_absolute_uri(detail_path),
            "download": request.build_absolute_uri(reverse("veogeo_assets_v4:asset-download", kwargs={"pk": asset.pk})),
            "link": request.build_absolute_uri(reverse("veogeo_assets_v4:asset-link", kwargs={"pk": asset.pk})),
        },
    }


class AssetListView(JSONAPIErrorMixin, APIView):
    permission_classes = [AllowAny]
    renderer_classes = [JSONAPIRenderer]

    @extend_schema(parameters=[
        *filter_parameters(ASSET_FILTERS, {
            "ids": "Comma-separated positive asset IDs.",
            "title": "Case-insensitive substring of the asset title.",
            "type": "Exact asset type value.",
        }),
        *pagination_parameters(),
    ])
    def get(self, request):
        validate_query_parameters(
            request.query_params, allowed={"page[number]", "page[size]"}, filter_names=ASSET_FILTERS,
        )
        queryset = Asset.objects.all().select_related("owner", "polymorphic_ctype").order_by("-created", "pk")
        user = request.user
        if not user.is_authenticated:
            queryset = queryset.none()
        elif not user.is_superuser:
            queryset = queryset.filter(owner=user)
        if getattr(settings, "API_LOCKDOWN", False) and not user.is_authenticated:
            queryset = queryset.none()
        queryset = filter_ids(queryset, request.query_params)
        title = request.query_params.get("filter[title]")
        if title:
            queryset = queryset.filter(title__icontains=title)
        asset_type = request.query_params.get("filter[type]")
        if asset_type:
            queryset = queryset.filter(type=asset_type)
        allowed_filters = {IDS_FILTER, *(f"filter[{name}]" for name in ASSET_FILTERS - {"ids"})}
        unknown = [key for key in request.query_params if key.startswith("filter[") and key not in allowed_filters]
        if unknown:
            raise ValidationError({key: "Unsupported asset filter." for key in unknown})
        number, size = parse_page(request.query_params, default_size=PAGE_SIZE)
        total = queryset.count()
        items = list(queryset[(number - 1) * size:number * size])
        pages = max(1, (total + size - 1) // size)
        query = {key: value for key, value in request.query_params.items() if key not in {"page[number]", "page[size]"}}
        def link(page):
            return request.build_absolute_uri(request.path + "?" + urlencode({
                **query, "page[number]": page, "page[size]": size,
            }))
        return Response({
            "jsonapi": {"version": "1.1"},
            "links": {"self": request.build_absolute_uri(), "first": link(1), "last": link(pages),
                      "prev": link(number - 1) if number > 1 else None,
                      "next": link(number + 1) if number < pages else None},
            "data": [_serialize(request, asset) for asset in items],
            "meta": {"page": {"number": number, "size": size, "total": total, "pages": pages}},
        })


class AssetDetailView(JSONAPIErrorMixin, APIView):
    permission_classes = [AllowAny]
    renderer_classes = [JSONAPIRenderer]

    def get(self, request, pk):
        validate_query_parameters(request.query_params)
        try:
            asset = Asset.objects.select_related("owner", "polymorphic_ctype").get(pk=pk)
        except Asset.DoesNotExist as error:
            raise Http404 from error
        if not permissions_registry.user_has_asset_perm(request.user, asset, method="GET"):
            raise PermissionDenied("You do not have permission to view this asset.")
        return Response({"jsonapi": {"version": "1.1"}, "data": _serialize(request, asset)})

    def put(self, request, pk):
        return self._update(request, pk, partial=False)

    def patch(self, request, pk):
        return self._update(request, pk, partial=True)

    def _update(self, request, pk, *, partial):
        asset = self._writable_asset(request, pk)
        self._validate_update(request.data, asset, partial=partial)
        asset.save()
        return Response({"jsonapi": {"version": "1.1"}, "data": _serialize(request, asset)})

    @staticmethod
    def _writable_asset(request, pk):
        try:
            asset = Asset.objects.select_related("owner", "polymorphic_ctype").get(pk=pk)
        except Asset.DoesNotExist as error:
            raise Http404 from error
        if not permissions_registry.user_has_asset_perm(request.user, asset, method=request.method):
            raise PermissionDenied("You do not have permission to modify this asset.")
        if request.method == "DELETE" and not is_asset_deletable(asset):
            raise AssetConflict
        return asset

    @staticmethod
    def _validate_update(body, asset, *, partial):
        data = body.get("data") if isinstance(body, dict) else None
        if not isinstance(data, dict) or data.get("type") != "assets" or str(data.get("id")) != str(asset.pk):
            raise ValidationError({"data": "Send the matching JSON:API asset resource."})
        attrs = data.get("attributes", {})
        if not isinstance(attrs, dict):
            raise ValidationError({"data.attributes": "Must be an object."})
        if data.get("relationships"):
            raise ValidationError({"data.relationships": "Asset ownership is immutable through this endpoint."})
        unknown = set(attrs) - {"title", "description", "type"}
        if unknown:
            raise ValidationError({f"attributes.{field}": "This field is read-only or unsupported." for field in sorted(unknown)})
        if not partial and not {"title", "type"}.issubset(attrs):
            raise ValidationError({"attributes": "PUT requires title and type."})
        if not partial and "description" not in attrs:
            attrs["description"] = ""
        for field in ("title", "type"):
            if field in attrs and (not isinstance(attrs[field], str) or not attrs[field].strip()):
                raise ValidationError({f"attributes.{field}": "Must be a non-empty string."})
        if "description" in attrs and attrs["description"] is not None and not isinstance(attrs["description"], str):
            raise ValidationError({"attributes.description": "Must be a string or null."})
        for field, value in attrs.items():
            setattr(asset, field, value)
        try:
            asset.full_clean()
        except DjangoValidationError as error:
            raise ValidationError(error.message_dict if hasattr(error, "message_dict") else error.messages) from error
    def delete(self, request, pk):
        asset = self._writable_asset(request, pk)
        # Asset deletion signals invoke the registered concrete handler so that
        # local storage is cleaned up together with linked rows.
        asset.delete()
        return Response(status=204)


class AssetDownloadView(JSONAPIErrorMixin, APIView):
    permission_classes = [AllowAny]
    renderer_classes = [JSONAPIRenderer]
    attachment = False
    openapi_response_serializers = {
        (200, "application/octet-stream"): {"type": "string", "format": "binary"},
    }

    def __init__(self, attachment=False, **kwargs):
        super().__init__(**kwargs)
        self.attachment = attachment

    def get(self, request, pk, path=None):
        try:
            asset = Asset.objects.get(pk=pk)
        except Asset.DoesNotExist as error:
            raise Http404 from error
        if denied := get_perms_response(request, asset):
            return denied
        handler = asset_handler_registry.get_handler(asset)
        return handler.get_download_handler(asset).create_response(
            asset, path=path, attachment=self.attachment
        )
