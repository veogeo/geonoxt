from urllib.parse import urlencode

from django.db import transaction
from django.http import Http404
from geonode.resource.models import ExecutionRequest
from rest_framework.exceptions import APIException, ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView
from veogeo_geonode_api.http import JSONAPIErrorMixin, JSONAPIRenderer

PAGE_SIZE = 25
MAX_PAGE_SIZE = 100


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

    def get(self, request):
        queryset = ExecutionRequest.objects.filter(user=request.user).order_by("created", "exec_id")
        resource_id = request.query_params.get("filter[resource]")
        if resource_id is not None:
            if not resource_id.isascii() or not resource_id.isdecimal() or not 1 <= len(resource_id) <= 18:
                raise ValidationError({"filter[resource]": "Use a numeric resource ID."})
            queryset = queryset.filter(geonode_resource_id=int(resource_id))
        try:
            number = int(request.query_params.get("page[number]", "1"))
            size = int(request.query_params.get("page[size]", str(PAGE_SIZE)))
        except ValueError as error:
            raise ValidationError({"page": "page[number] and page[size] must be integers."}) from error
        if number < 1 or size < 1 or size > MAX_PAGE_SIZE:
            raise ValidationError({"page": f"page[number] must be positive and page[size] must be between 1 and {MAX_PAGE_SIZE}."})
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
