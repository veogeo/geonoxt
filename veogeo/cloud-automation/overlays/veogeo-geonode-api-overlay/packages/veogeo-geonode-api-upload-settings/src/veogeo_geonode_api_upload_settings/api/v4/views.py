from urllib.parse import urlencode

from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import IntegrityError, transaction
from django.http import Http404
from django.urls import reverse
from drf_spectacular.utils import extend_schema
from geonode.upload.models import UploadParallelismLimit, UploadSizeLimit
from rest_framework.exceptions import (
    APIException,
    MethodNotAllowed,
    PermissionDenied,
    ValidationError,
)
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView
from veogeo_geonode_api.http import JSONAPIErrorMixin, JSONAPIRenderer
from veogeo_geonode_api.parameters import DEFAULT_PAGE_SIZE, pagination_parameters, parse_page, validate_query_parameters


class UploadLimitConflict(APIException):
    status_code = 409
    default_detail = "An upload limit with this slug already exists."
    default_code = "conflict"


class UploadLimitView(JSONAPIErrorMixin, APIView):
    permission_classes = [AllowAny]
    renderer_classes = [JSONAPIRenderer]
    model = None
    resource_type = None
    order_field = "slug"
    writable_fields = ()

    def serialize(self, request, item):
        attributes = {"slug": item.slug, "description": item.description}
        if self.resource_type == "upload-size-limits":
            attributes.update({"max-size": item.max_size, "max-size-label": item.max_size_label})
        else:
            attributes["max-number"] = item.max_number
        pk = request.resolver_match.kwargs.get("pk") if request.resolver_match else None
        detail_path = request.path if pk is not None else f"{request.path.rstrip('/')}/{item.pk}/"
        return {
            "type": self.resource_type, "id": str(item.pk), "attributes": attributes,
            "links": {"self": request.build_absolute_uri(detail_path)},
        }

    @extend_schema(parameters=pagination_parameters())
    def get(self, request, pk=None):
        validate_query_parameters(request.query_params, allowed=() if pk is not None else {"page[number]", "page[size]"})
        queryset = self.model.objects.all().order_by(self.order_field)
        if pk is not None:
            try:
                item = queryset.get(pk=pk)
            except self.model.DoesNotExist as error:
                raise Http404 from error
            return Response({"jsonapi": {"version": "1.1"}, "data": self.serialize(request, item)})
        number, size = parse_page(request.query_params, default_size=DEFAULT_PAGE_SIZE)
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
            "data": [self.serialize(request, item) for item in items],
            "meta": {"page": {"number": number, "size": size, "total": total, "pages": pages}},
        })

    def post(self, request, pk=None):
        if pk is not None:
            raise MethodNotAllowed("POST")
        user = request.user
        if not user.is_authenticated or not (user.is_staff or user.is_superuser):
            raise PermissionDenied("Only staff users may create upload limits.")
        if not isinstance(request.data, dict):
            raise ValidationError({"detail": "The request body must be a JSON object."})
        unknown = set(request.data) - set(self.writable_fields)
        if unknown:
            raise ValidationError({key: "This field is not writable." for key in sorted(unknown)})
        if not request.data.get("slug"):
            raise ValidationError({"slug": "This field is required."})
        field_map = {"max-size": "max_size", "max-number": "max_number"}
        payload = {field_map.get(key, key): value for key, value in request.data.items()}
        if self.model.objects.filter(pk=payload["slug"]).exists():
            raise UploadLimitConflict({"slug": "A limit with this slug already exists."})
        item = self.model(**payload)
        try:
            item.full_clean()
            with transaction.atomic():
                item.save(force_insert=True)
        except DjangoValidationError as error:
            if self.model.objects.filter(pk=payload["slug"]).exists():
                raise UploadLimitConflict({"slug": "A limit with this slug already exists."}) from error
            raise ValidationError(error.message_dict if hasattr(error, "message_dict") else error.messages) from error
        except IntegrityError as error:
            raise UploadLimitConflict({"slug": "A limit with this slug already exists."}) from error
        detail_path = reverse(
            (
                "veogeo_upload_settings_v4:size-limit-detail"
                if self.resource_type == "upload-size-limits"
                else "veogeo_upload_settings_v4:parallelism-limit-detail"
            ),
            kwargs={"pk": item.pk},
        )
        location = request.build_absolute_uri(detail_path)
        return Response(
            {"jsonapi": {"version": "1.1"}, "data": self.serialize(request, item)},
            status=201,
            headers={"Location": location},
        )


class SizeLimitView(UploadLimitView):
    model = UploadSizeLimit
    resource_type = "upload-size-limits"
    writable_fields = ("slug", "description", "max-size")


class ParallelismLimitView(UploadLimitView):
    model = UploadParallelismLimit
    resource_type = "upload-parallelism-limits"
    writable_fields = ("slug", "description", "max-number")


class SizeLimitDetailView(SizeLimitView):
    def get(self, request, pk):
        if request.query_params:
            raise ValidationError({"query": "Upload limit detail does not accept query parameters."})
        return super().get(request, pk)


class ParallelismLimitDetailView(ParallelismLimitView):
    def get(self, request, pk):
        if request.query_params:
            raise ValidationError({"query": "Upload limit detail does not accept query parameters."})
        return super().get(request, pk)
