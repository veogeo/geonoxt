from urllib.parse import urlencode

from django.db import transaction
from django.http import Http404
from drf_spectacular.utils import extend_schema
from geonode.resource.models import ExecutionRequest
from rest_framework.exceptions import APIException, ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView
from veogeo_geonode_api.http import JSONAPIErrorMixin, JSONAPIRenderer
from veogeo_geonode_api.parameters import DEFAULT_PAGE_SIZE as PAGE_SIZE, filter_parameters, pagination_parameters, parse_page, sort_parameter, validate_query_parameters
from veogeo_geonode_api.query import csv_values, parse_sort_fields, positive_id

EXECUTION_FILTERS = frozenset({"resource", "action"})
SORT_FIELDS = {
    "action": "action",
    "created": "created",
    "finished": "finished",
    "function-name": "func_name",
    "last-updated": "last_updated",
    "status": "status",
}


def _serialize(instance):
    return {
        "type": "executions", "id": str(instance.exec_id), "attributes": {
            "status": instance.status, "function-name": instance.func_name, "created": instance.created,
            "finished": instance.finished, "last-updated": instance.last_updated,
            "input-parameters": instance.input_params, "output-parameters": instance.output_params,
            "resource-id": instance.geonode_resource_id, "step": instance.step, "log": instance.log,
            "name": instance.name, "action": instance.action, "tasks": instance.tasks,
        },
        "relationships": {"user": {"data": {
            "type": "users", "id": str(instance.user_id),
        } if instance.user_id else None}},
    }


class ExecutionListView(JSONAPIErrorMixin, APIView):
    permission_classes = [IsAuthenticated]
    renderer_classes = [JSONAPIRenderer]

    @extend_schema(parameters=[
        *filter_parameters(EXECUTION_FILTERS, {
            "resource": "Positive numeric GeoNode resource ID.",
            "action": "Exact GeoNode execution action, such as upload, or a comma-separated list of actions.",
        }),
        sort_parameter(SORT_FIELDS, default="-created"),
        *pagination_parameters(),
    ])
    def get(self, request):
        validate_query_parameters(
            request.query_params,
            allowed={"page[number]", "page[size]", "sort"},
            filter_names=EXECUTION_FILTERS,
        )
        resource_id = request.query_params.get("filter[resource]")
        if resource_id is not None:
            try:
                resource_id = positive_id(resource_id)
            except ValueError as error:
                raise ValidationError({"filter[resource]": "Use a positive numeric resource ID."}) from error

        queryset = ExecutionRequest.objects.filter(user=request.user)
        if resource_id is not None:
            queryset = queryset.filter(geonode_resource_id=resource_id)
        action = request.query_params.get("filter[action]")
        if action is not None:
            actions = csv_values(request.query_params, "filter[action]", max_length=128)
            queryset = queryset.filter(action__in=actions)
        sort_fields = parse_sort_fields(request.query_params.get("sort"), default="-created")
        unknown_sort_fields = {field.lstrip("-") for field in sort_fields} - SORT_FIELDS.keys()
        if unknown_sort_fields:
            raise ValidationError({"sort": "Use supported execution fields: " + ", ".join(sorted(SORT_FIELDS)) + "."})
        ordering = [
            ("-" if field.startswith("-") else "") + SORT_FIELDS[field.lstrip("-")]
            for field in sort_fields
        ]
        queryset = queryset.order_by(*ordering, "exec_id")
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
            "data": [_serialize(item) for item in items],
            "meta": {"page": {"number": number, "size": size, "total": total, "pages": pages}},
        })


class ActiveExecutionConflict(APIException):
    status_code = 409
    default_detail = "An active execution cannot be deleted."


class ExecutionView(JSONAPIErrorMixin, APIView):
    permission_classes = [IsAuthenticated]
    renderer_classes = [JSONAPIRenderer]

    def _get(self, request, pk, *, lock=False):
        queryset = ExecutionRequest.objects.select_for_update() if lock else ExecutionRequest.objects.all()
        if not request.user.is_superuser:
            queryset = queryset.filter(user=request.user)
        try:
            return queryset.get(exec_id=pk)
        except ExecutionRequest.DoesNotExist as error:
            raise Http404 from error

    def get(self, request, pk):
        validate_query_parameters(request.query_params)
        instance = self._get(request, pk)
        return Response({"jsonapi": {"version": "1.1"}, "data": _serialize(instance)})

    @transaction.atomic
    def delete(self, request, pk):
        instance = self._get(request, pk, lock=True)
        if instance.status in {ExecutionRequest.STATUS_READY, ExecutionRequest.STATUS_RUNNING}:
            raise ActiveExecutionConflict()
        instance.delete()
        return Response(status=204)


class ExecutionStatusView(ExecutionView):
    """Read-only status alias; status URLs can never delete records."""

    http_method_names = ["get", "head", "options"]
