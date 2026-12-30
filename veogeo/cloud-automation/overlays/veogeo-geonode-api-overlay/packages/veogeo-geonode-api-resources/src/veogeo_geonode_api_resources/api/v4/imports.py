"""Connect API v4 to the configured GeoNode import handlers and worker."""

import json
import logging
import uuid
from urllib.parse import urlsplit

from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import transaction
from django.urls import reverse
from geonode.base.models import Configuration
from geonode.proxy.utils import proxy_urls_registry
from geonode.resource.models import ExecutionRequest
from geonode.security.utils import check_add_remote_resource_perm
from geonode.upload.celery_tasks import import_orchestrator
from geonode.upload.orchestrator import orchestrator
from geonode.upload.utils import UploadLimitValidator, get_max_upload_size
from geonode.utils import is_safe_url
from rest_framework.exceptions import APIException, PermissionDenied, ValidationError
from rest_framework.parsers import JSONParser, MultiPartParser
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView
from veogeo_geonode_storage_overlay.request_files import RequestFileStage
from veogeo_geonode_storage_overlay.task_files import persist_local_input_files
from veogeo_geonode_storages import StorageRef, storage_access
from veogeo_geonode_api.http import JSONAPIErrorMixin, JSONAPIParser, JSONAPIRenderer

from .views import ResourceView

logger = logging.getLogger(__name__)
IMPORT_ACTIONS = {
    "upload", "create", "document_upload", "replace", "upsert", "document_replace",
    "resource_metadata_upload", "resource_style_upload",
}
TARGET_ACTIONS = {
    "replace": ("dataset", "change_dataset_data"),
    "upsert": ("dataset", "change_dataset_data"),
    "document_replace": ("document", "change_resourcebase"),
    "resource_metadata_upload": (None, "change_resourcebase_metadata"),
    "resource_style_upload": ("dataset", "change_dataset_style"),
}


def execution_accepted(request, execution_id):
    url = reverse("veogeo_executions_v4:execution-status", kwargs={"pk": execution_id})
    return Response({
        "jsonapi": {"version": "1.1"},
        "data": {
            "type": "executions", "id": str(execution_id),
            "attributes": {
                "status": ExecutionRequest.STATUS_READY,
                "status-url": request.build_absolute_uri(url),
            },
        },
    }, status=202, headers={"Location": url})


def _cleanup(refs):
    for ref in refs:
        try:
            storage_access.delete(StorageRef.from_value(ref))
        except Exception:
            logger.exception("Could not clean up durable import input %s", ref)


def _dispatch(task_args, task_kwargs, execution_id, durable_refs=()):
    try:
        signature = getattr(import_orchestrator, "s", None)
        if signature is not None:
            signature(*task_args, **task_kwargs).apply_async()
        else:
            from geonode.upload.taskferry import enqueue_upload_task

            enqueue_upload_task("geonode.upload.import_orchestrator", task_args, task_kwargs)
    except Exception:
        logger.exception("Could not dispatch import %s", execution_id)
        _cleanup(durable_refs)
        orchestrator.set_as_failed(execution_id, reason="Could not enqueue the import.", delete_file=False)


def queue_handler_copy(request, resource, info, title):
    action = "copy"
    handler = orchestrator.load_handler(info.handler_module_path)
    if not handler.can_do(action):
        raise ValidationError({"copy": "The registered handler cannot copy this resource."})
    step = next(iter(handler.get_task_list(action=action)))
    params, _ = handler.extract_params_from_data({"defaults": {"title": title}}, action=action)
    params.update(resource_pk=resource.pk, action=action, handler_module_path=info.handler_module_path)
    with transaction.atomic():
        execution_id = orchestrator.create_execution_request(
            user=request.user, func_name=step, step=step, action=action,
            resource=resource.pk, input_params=params,
        )
        task_args = ({}, str(execution_id))
        task_kwargs = {"step": step, "handler": info.handler_module_path,
                       "action": action, "layer_name": resource.title, "alternate": resource.alternate}
        transaction.on_commit(lambda: _dispatch(task_args, task_kwargs, execution_id))
    return execution_accepted(request, execution_id)


class ImportView(JSONAPIErrorMixin, APIView):
    permission_classes = [IsAuthenticated]
    renderer_classes = [JSONAPIRenderer]
    parser_classes = [JSONAPIParser, JSONParser, MultiPartParser]

    def post(self, request):
        config = Configuration.load()
        if config.read_only or config.maintenance or not request.user.has_perm("base.add_resourcebase"):
            raise PermissionDenied("The caller cannot import resources at this time.")
        data = request.data
        upload_error = getattr(request, "upload_validation_error", None)
        if upload_error:
            raise ValidationError({"files": upload_error})
        if not hasattr(data, "get"):
            raise ValidationError({"data": "Provide an import object or multipart form."})
        action = data.get("action", "upload")
        if not isinstance(action, str) or action not in IMPORT_ACTIONS:
            raise ValidationError({"action": "Unsupported import action. Use the resource copy endpoint to copy."})
        serializer_class = orchestrator.get_serializer(data)
        serializer = serializer_class(data=data)
        serializer.is_valid(raise_exception=True)
        payload = dict(serializer.validated_data)
        payload["action"] = action
        if action == "create":
            # EmptyDatasetSerializer marks this handler selector read-only, so
            # DRF does not echo its default into validated_data. V4 needs the
            # same explicit discriminator the legacy importer saw.
            payload["is_empty"] = True

        # The upload handler indexes MIME validation by the legacy URL's local name.
        # Only forward files declared and validated by the selected serializer.
        if set(request.FILES) - set(payload) or any(len(files) != 1 for _, files in request.FILES.lists()):
            raise ValidationError({"files": "Use only file fields accepted by the selected import format."})
        if action in TARGET_ACTIONS:
            kind, permission = TARGET_ACTIONS[action]
            identifier = payload.get("resource_pk")
            if identifier is None:
                raise ValidationError({"resource_pk": "A target resource ID is required."})
            target = ResourceView(resource_kind=kind)._writable_resource(request, identifier, permission)
        else:
            target = None
            if data.get("resource_pk") is not None:
                raise ValidationError({"resource_pk": "This action does not modify an existing resource."})

        file = payload.get("base_file")
        url = payload.get("url")
        authentication = payload.get("authentication")
        if authentication is not None:
            if (
                not isinstance(authentication, dict)
                or set(authentication) != {"type", "payload"}
                or not isinstance(authentication.get("type"), str)
                or not authentication["type"].strip()
                or len(authentication["type"]) > 128
                or not isinstance(authentication.get("payload"), dict)
            ):
                raise ValidationError({"authentication": "Use an authentication object with type and payload."})
            try:
                encoded_auth = json.dumps(authentication["payload"], separators=(",", ":"), ensure_ascii=False)
            except (TypeError, ValueError) as error:
                raise ValidationError({"authentication": "The authentication payload must contain JSON values."}) from error
            if len(encoded_auth.encode("utf-8")) > 1024:
                raise ValidationError({"authentication": "The authentication payload exceeds 1024 bytes."})
            if not url or urlsplit(url).scheme != "https":
                raise ValidationError({"authentication": "Remote credentials require an HTTPS URL."})
        validator = UploadLimitValidator(request.user)
        validator.validate_parallelism_limit_per_user()
        file_stage = None
        durable_refs = []
        try:
            if url:
                check_add_remote_resource_perm(request.user)
                parts = urlsplit(url)
                if parts.scheme not in {"http", "https"} or parts.username is not None or not is_safe_url(url):
                    raise ValidationError({"url": "Use an allowed HTTP(S) URL without embedded credentials."})
            elif not payload.get("is_empty", False):
                files = {name: uploaded for name, uploaded in payload.items() if name in request.FILES}
                if not files:
                    raise ValidationError({"files": "Upload the files required for this action."})
                if action.startswith("document_"):
                    if sum(uploaded.size for uploaded in files.values()) > get_max_upload_size("document_upload_size"):
                        raise ValidationError({"files": "The document exceeds the configured size limit."})
                else:
                    validator.validate_files_sum_of_sizes(files)
                file_stage = RequestFileStage(files)
                payload.update(file_stage.create())

            handler = orchestrator.get_handler(payload)
            if handler is None or not handler.can_do(action):
                raise ValidationError({"action": "No configured import handler accepts this input."})
            with transaction.atomic():
                if authentication is not None:
                    from geonode.upload.handlers.common.remote import BaseRemoteResourceHandler

                    if not isinstance(handler, BaseRemoteResourceHandler):
                        raise ValidationError({"authentication": "This import handler does not support remote authentication."})
                try:
                    params, files = handler.extract_params_from_data(payload)
                except (DjangoValidationError, ValueError, TypeError) as error:
                    if authentication is not None:
                        raise ValidationError({"authentication": "The configured remote authentication is invalid."}) from error
                    raise
                if authentication is not None and "authentication" in payload:
                    raise ValidationError({"authentication": "The import handler did not consume the credential payload."})
                if str(params.get("action")) != action:
                    raise ValidationError({"action": "The handler returned an inconsistent import action."})
                files, durable_refs = persist_local_input_files(files, f"upload-{uuid.uuid4().hex}")
                params["action"] = action
                params["resource_pk"] = target.pk if target else None
                first_step = next(iter(handler.get_task_list(action=action)))
                if params.get("url"):
                    proxy_urls_registry.register_host(urlsplit(params["url"]).hostname)
                execution_id = orchestrator.create_execution_request(
                    user=request.user, func_name=first_step, step=first_step, action=action,
                    resource=params["resource_pk"], name=file.name if file else params.get("title"),
                    input_params={**params, "files": files,
                                  "temporary_files": {"_veogeo_generated": durable_refs},
                                  "handler_module_path": str(handler)},
                )
                task_args = (files, str(execution_id))
                task_kwargs = {"handler": str(handler), "action": action, "step": first_step}
                transaction.on_commit(lambda: _dispatch(task_args, task_kwargs, execution_id, durable_refs))
        except APIException:
            _cleanup(durable_refs)
            raise
        except Exception as error:
            _cleanup(durable_refs)
            if authentication is None:
                logger.exception("Could not prepare GeoNode import")
            else:
                logger.error("Could not prepare GeoNode import with remote authentication")
            raise APIException("GeoNode could not prepare the import.") from error

        finally:
            if file_stage:
                file_stage.close()

        return execution_accepted(request, execution_id)
