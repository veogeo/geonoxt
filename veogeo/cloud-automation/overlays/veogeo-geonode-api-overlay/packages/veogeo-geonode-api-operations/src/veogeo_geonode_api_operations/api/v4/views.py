"""Opt-in management jobs with server-defined commands and arguments."""

from urllib.parse import urlencode

from django.conf import settings
from django.core.management import get_commands
from django.db import transaction
from django.http import Http404
from django.shortcuts import get_object_or_404
from django.urls import reverse
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, extend_schema
from geonode.management_commands_http.models import ManagementCommandJob
from geonode.management_commands_http.utils.jobs import get_task_meta, start_task, stop_task
from rest_framework.exceptions import APIException, ValidationError
from rest_framework.permissions import BasePermission
from rest_framework.response import Response
from rest_framework.views import APIView
from veogeo_geonode_api.http import JSONAPIErrorMixin, JSONAPIRenderer
from veogeo_geonode_api.parameters import DEFAULT_PAGE_SIZE, pagination_parameters, parse_page, validate_query_parameters

def command_specs():
    available = get_commands()
    return {
        key: {**spec, "app": available[spec["command"]]}
        for key, spec in getattr(settings, "VEOGEO_API_V4_OPERATIONS", {}).items()
        if isinstance(spec, dict) and spec.get("command") in available
    }


class IsOperator(BasePermission):
    def has_permission(self, request, view):
        return bool(request.user.is_authenticated and request.user.is_active and request.user.is_superuser)


class OperationsView(JSONAPIErrorMixin, APIView):
    permission_classes = [IsOperator]
    renderer_classes = [JSONAPIRenderer]

    @staticmethod
    def document(data, **kwargs):
        return {"jsonapi": {"version": "1.1"}, "data": data, **kwargs}


def _serialize(job):
    return {
        "type": "management-jobs", "id": str(job.pk), "attributes": {
            "command": job.command, "status": job.status, "created-at": job.created_at,
            "start-time": job.start_time, "end-time": job.end_time,
        },
        "relationships": {"user": {"data": {"type": "users", "id": str(job.user_id)}}},
    }


def _command(key, spec):
    return {
        "type": "management-commands", "id": key,
        "attributes": {"label": spec.get("label", key)},
    }


def _queue(job):
    start_task(job)


class CommandView(OperationsView):
    def get(self, request, command=None):
        validate_query_parameters(request.query_params)
        specs = command_specs()
        if command is None:
            return Response(self.document([_command(key, specs[key]) for key in sorted(specs)]))
        if command not in specs:
            raise Http404
        return Response(self.document(_command(command, specs[command])))


class JobsView(OperationsView):
    @extend_schema(parameters=[
        OpenApiParameter("filter[command]", OpenApiTypes.STR, description="Configured operation key."),
        *pagination_parameters(),
    ])
    def get(self, request):
        validate_query_parameters(
            request.query_params, allowed={"page[number]", "page[size]"}, filter_names={"command"},
        )
        page, size = parse_page(request.query_params, default_size=DEFAULT_PAGE_SIZE)
        queryset = ManagementCommandJob.objects.order_by("-created_at", "-pk")
        key = request.query_params.get("filter[command]")
        if key is not None:
            spec = command_specs().get(key)
            if spec is None:
                raise ValidationError({"filter[command]": "Select a configured operation."})
            queryset = queryset.filter(
                command=spec["command"], app_name=spec["app"],
                args=spec.get("args", []), kwargs=spec.get("kwargs", {}),
            )
        total = queryset.count()
        pages = max(1, (total + size - 1) // size)
        params = {key: value for key, value in request.query_params.items() if key not in {"page[number]", "page[size]"}}

        def page_link(number):
            query = urlencode({**params, "page[number]": number, "page[size]": size})
            return request.build_absolute_uri(f"{request.path}?{query}")

        return Response({
            "jsonapi": {"version": "1.1"},
            "links": {
                "self": request.build_absolute_uri(),
                "first": page_link(1),
                "last": page_link(pages),
                "prev": page_link(page - 1) if page > 1 else None,
                "next": page_link(page + 1) if page < pages else None,
            },
            "data": [_serialize(job) for job in queryset[(page - 1) * size:page * size]],
            "meta": {"page": {"number": page, "size": size, "total": total, "pages": pages}},
        })

    @transaction.atomic
    def post(self, request):
        data = request.data.get("data") if isinstance(request.data, dict) else None
        attrs = data.get("attributes") if isinstance(data, dict) else None
        if not isinstance(attrs, dict) or data.get("type") != "management-jobs" or set(attrs) - {"command", "autostart"}:
            raise ValidationError({"data": "Provide a management-jobs document with command and optional autostart."})
        key, autostart = attrs.get("command"), attrs.get("autostart", True)
        specs = command_specs()
        if not isinstance(key, str) or key not in specs:
            raise ValidationError({"command": "Select a configured operation."})
        if type(autostart) is not bool:
            raise ValidationError({"autostart": "Use a boolean."})
        spec = specs[key]
        job = ManagementCommandJob.objects.create(
            command=spec["command"], app_name=spec["app"], user=request.user,
            args=spec.get("args", []), kwargs=spec.get("kwargs", {}),
        )
        if autostart:
            _queue(job)
        url = reverse("veogeo_operations_v4:job-detail", kwargs={"pk": job.pk})
        return Response(self.document(_serialize(job)), status=201, headers={"Location": url})


class JobDetailView(OperationsView):
    include_worker_status = False

    def get(self, request, pk):
        job = get_object_or_404(ManagementCommandJob, pk=pk)
        data = _serialize(job)
        if self.include_worker_status:
            state = get_task_meta(job)
            data["attributes"]["worker-status"] = state.get("status")
        return Response(self.document(data))


class JobConflict(APIException):
    status_code = 409


class JobActionView(OperationsView):
    operation = None

    @transaction.atomic
    def post(self, request, pk):
        job = get_object_or_404(ManagementCommandJob.objects.select_for_update(), pk=pk)
        if job.user_id != request.user.pk or not any(
            job.command == spec["command"] and job.app_name == spec["app"]
            and job.args == spec.get("args", []) and job.kwargs == spec.get("kwargs", {})
            for spec in command_specs().values()
        ):
            raise JobConflict("The job does not match one of the caller's configured operations.")
        if self.operation == "start":
            if job.status != ManagementCommandJob.CREATED:
                raise JobConflict("Only created jobs can be started.")
            _queue(job)
        else:
            if job.status not in {ManagementCommandJob.QUEUED, ManagementCommandJob.STARTED} or not (
                job.taskferry_execution_id or job.celery_result_id
            ):
                raise JobConflict("Only queued or running Taskferry jobs can receive a stop request.")
            transaction.on_commit(lambda: stop_task(job))
        return Response(self.document(_serialize(job)), status=202)
