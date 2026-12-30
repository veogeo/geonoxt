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
from veogeo_geonode_api.parameters import DEFAULT_PAGE_SIZE as PAGE_SIZE, filter_parameters, pagination_parameters, parse_page, validate_query_parameters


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
        *filter_parameters({"resource", "action"}, {
            "resource": "Positive numeric GeoNode resource ID.",
            "action": "Exact GeoNode execution action, such as upload or document_upload.",
        }),
        *pagination_parameters(),
    ])
    def get(self, request):
        validate_query_parameters(
            request.query_params,
            allowed={"page[number]", "page[size]"},
            filter_names={"resource", "action"},
        )
        queryset = ExecutionRequest.objects.filter(user=request.user).order_by("created", "exec_id")
        resource_id = request.query_params.get("filter[resource]")
        if resource_id is not None:
            if not resource_id.isascii() or not resource_id.isdecimal() or not 1 <= len(resource_id) <= 18:
                raise ValidationError({"filter[resource]": "Use a numeric resource ID."})
            queryset = queryset.filter(geonode_resource_id=int(resource_id))
        action = request.query_params.get("filter[action]")
        if action is not None:
            if not action or len(action) > 128 or "\x00" in action:
                raise ValidationError({"filter[action]": "Use a nonempty execution action of at most 128 characters."})
            queryset = queryset.filter(action=action)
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
