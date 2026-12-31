from urllib.parse import urlencode

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import IntegrityError, transaction
from django.http import Http404
from django.urls import reverse
from drf_spectacular.utils import extend_schema
from geonode.harvesting import models, tasks
from rest_framework.exceptions import APIException, PermissionDenied, ValidationError
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView
from veogeo_geonode_api.http import JSONAPIErrorMixin, JSONAPIRenderer
from veogeo_geonode_api.parameters import DEFAULT_PAGE_SIZE, filter_parameters, pagination_parameters, parse_page, sort_parameter, validate_query_parameters
from veogeo_geonode_api.query import parse_sort_fields, positive_id

PAGE_SIZE = DEFAULT_PAGE_SIZE
HARVESTER_FILTERS = frozenset({"name", "status"})
HARVESTER_STATUS_VALUES = tuple(value for value, _label in models.Harvester.STATUS_CHOICES)
SESSION_FILTERS = frozenset({"harvester"})
HARVESTER_FIELDS = {
    "name": "name",
    "remote-url": "remote_url",
    "scheduling-enabled": "scheduling_enabled",
    "harvesting-session-update-frequency": "harvesting_session_update_frequency",
    "refresh-harvestable-resources-update-frequency": "refresh_harvestable_resources_update_frequency",
    "check-availability-frequency": "check_availability_frequency",
    "harvest-new-resources-by-default": "harvest_new_resources_by_default",
    "delete-orphan-resources-automatically": "delete_orphan_resources_automatically",
    "harvester-type": "harvester_type",
    "harvester-type-specific-configuration": "harvester_type_specific_configuration",
}
BOOLEAN_FIELDS = {"scheduling-enabled", "harvest-new-resources-by-default", "delete-orphan-resources-automatically"}
INTEGER_FIELDS = {
    "harvesting-session-update-frequency", "refresh-harvestable-resources-update-frequency", "check-availability-frequency"
}
ACTION_STATUSES = {
    models.Harvester.STATUS_UPDATING_HARVESTABLE_RESOURCES,
    models.Harvester.STATUS_PERFORMING_HARVESTING,
    models.Harvester.STATUS_CHECKING_AVAILABILITY,
}


class HarvesterConflict(APIException):
    status_code = 409
    default_detail = "A harvester with this name already exists."
    default_code = "conflict"


class HarvestingBaseView(JSONAPIErrorMixin, APIView):
    permission_classes = [IsAuthenticated]
    renderer_classes = [JSONAPIRenderer]

    @staticmethod
    def _admin(request):
        if not request.user.is_superuser:
            raise PermissionDenied("Harvester management requires a superuser account.")

    @staticmethod
    def _page(request, queryset):
        number, size = parse_page(request.query_params, default_size=PAGE_SIZE)
        total = queryset.count()
        rows = list(queryset[(number - 1) * size:number * size])
        pages = max(1, (total + size - 1) // size)
        base = {key: value for key, value in request.query_params.items() if key not in {"page[number]", "page[size]"}}

        def link(page):
            query = urlencode({**base, "page[number]": page, "page[size]": size})
            return request.build_absolute_uri(request.path + "?" + query)

        links = {
            "self": request.build_absolute_uri(), "first": link(1), "last": link(pages),
            "prev": link(number - 1) if number > 1 else None,
            "next": link(number + 1) if number < pages else None,
        }
        return rows, links, {"number": number, "size": size, "total": total, "pages": pages}


class HarvesterView(HarvestingBaseView):
    """CRUD and state-transition adapter around GeoNode's Harvester model."""

    @staticmethod
    def _serialize(request, instance, *, brief=False):
        attrs = {
            "name": instance.name, "status": instance.status, "remote-url": instance.remote_url,
            "remote-available": instance.remote_available, "scheduling-enabled": instance.scheduling_enabled,
            "harvesting-session-update-frequency": instance.harvesting_session_update_frequency,
            "refresh-harvestable-resources-update-frequency": instance.refresh_harvestable_resources_update_frequency,
            "check-availability-frequency": instance.check_availability_frequency,
            "default-owner": str(instance.default_owner_id),
            "harvestable-resource-count": instance.num_harvestable_resources,
        }
        if not brief:
            attrs.update({
                "harvester-type": instance.harvester_type,
                "harvester-type-specific-configuration": instance.harvester_type_specific_configuration,
                "last-checked-availability": instance.last_checked_availability,
                "last-checked-harvestable-resources": instance.last_checked_harvestable_resources,
                "last-check-harvestable-resources-message": instance.last_check_harvestable_resources_message,
                "harvest-new-resources-by-default": instance.harvest_new_resources_by_default,
                "delete-orphan-resources-automatically": instance.delete_orphan_resources_automatically,
                "last-updated": instance.last_updated,
            })
        return {
            "type": "harvesters", "id": str(instance.pk), "attributes": attrs,
            "relationships": {"default-owner": {"data": {"type": "users", "id": str(instance.default_owner_id)}}},
            "links": {
                "self": request.build_absolute_uri(reverse("veogeo_harvesting_v4:harvester-detail", kwargs={"pk": instance.pk})),
                "harvestable-resources": request.build_absolute_uri(reverse(
                    "veogeo_harvesting_v4:harvestable-resources", kwargs={"pk": instance.pk}
                )),
            },
        }

    @staticmethod
    def _parse(request, *, creating):
        body = request.data
        data = body.get("data") if isinstance(body, dict) else None
        if not isinstance(data, dict) or data.get("type") != "harvesters":
            raise ValidationError({"data": "Send a JSON:API resource of type 'harvesters'."})
        attrs = data.get("attributes", {})
        relationships = data.get("relationships", {})
        if not isinstance(attrs, dict) or not isinstance(relationships, dict):
            raise ValidationError({"data": "attributes and relationships must be objects."})
        unknown_attrs = set(attrs) - set(HARVESTER_FIELDS) - {"status"}
        unknown_rels = set(relationships) - {"default-owner"}
        if unknown_attrs or unknown_rels:
            raise ValidationError({"data": f"Unsupported fields: {sorted(unknown_attrs | unknown_rels)}"})
        if "status" in attrs and not isinstance(attrs["status"], str):
            raise ValidationError({"attributes.status": "Must be a string."})
        for field in BOOLEAN_FIELDS:
            if field in attrs and not isinstance(attrs[field], bool):
                raise ValidationError({f"attributes.{field}": "Must be a boolean."})
        for field in INTEGER_FIELDS:
            if field in attrs and (not isinstance(attrs[field], int) or isinstance(attrs[field], bool) or attrs[field] < 1):
                raise ValidationError({f"attributes.{field}": "Must be a positive integer."})
        for field in ("name", "remote-url", "harvester-type"):
            if field in attrs and not isinstance(attrs[field], str):
                raise ValidationError({f"attributes.{field}": "Must be a string."})
        if "harvester-type-specific-configuration" in attrs and not isinstance(
            attrs["harvester-type-specific-configuration"], dict
        ):
            raise ValidationError({"attributes.harvester-type-specific-configuration": "Must be an object."})
        if creating and not attrs.get("name"):
            raise ValidationError({"attributes.name": "This field is required."})
        owner_relationship = relationships.get("default-owner")
        if owner_relationship is not None and not isinstance(owner_relationship, dict):
            raise ValidationError({"relationships.default-owner": "Must be a relationship object."})
        owner_linkage = owner_relationship.get("data") if owner_relationship else None
        if owner_linkage is not None and (
            not isinstance(owner_linkage, dict) or owner_linkage.get("type") != "users" or "id" not in owner_linkage
        ):
            raise ValidationError({"relationships.default-owner": "Expected a users resource identifier."})
        return attrs, owner_linkage

    @extend_schema(parameters=[
        *filter_parameters(HARVESTER_FILTERS, {
            "name": "Case-insensitive substring of the harvester name.",
            "status": "Exact harvester status value: " + ", ".join(HARVESTER_STATUS_VALUES) + ".",
        }),
        *pagination_parameters(),
    ])
    def get(self, request, pk=None):
        self._admin(request)
        validate_query_parameters(
            request.query_params,
            allowed=() if pk is not None else {"page[number]", "page[size]"},
            filter_names=() if pk is not None else HARVESTER_FILTERS,
        )
        queryset = models.Harvester.objects.select_related("default_owner").all().order_by("name", "pk")
        if pk is not None:
            try:
                instance = queryset.get(pk=pk)
            except models.Harvester.DoesNotExist as error:
                raise Http404 from error
            return Response({"jsonapi": {"version": "1.1"}, "data": self._serialize(request, instance)})
        if "filter[name]" in request.query_params:
            queryset = queryset.filter(name__icontains=request.query_params["filter[name]"])
        if "filter[status]" in request.query_params:
            status = request.query_params["filter[status]"]
            if status not in HARVESTER_STATUS_VALUES:
                raise ValidationError({
                    "filter[status]": "Use one of the harvester status values listed in the API schema."
                })
            queryset = queryset.filter(status=status)
        rows, links, page = self._page(request, queryset)
        return Response({"jsonapi": {"version": "1.1"}, "links": links,
                         "data": [self._serialize(request, item, brief=True) for item in rows],
                         "meta": {"page": page}})

    def post(self, request, pk=None):
        self._admin(request)
        if pk is not None:
            raise ValidationError({"detail": "POST is only supported on the collection."})
        attrs, owner_linkage = self._parse(request, creating=True)
        if attrs.get("status", models.Harvester.STATUS_READY) != models.Harvester.STATUS_READY:
            raise ValidationError({"attributes.status": "New harvesters must start in ready status."})
        User = get_user_model()
        try:
            owner = User._default_manager.get(pk=owner_linkage["id"]) if owner_linkage else request.user
        except (User.DoesNotExist, ValueError, TypeError) as error:
            raise ValidationError({"relationships.default-owner": "The user ID does not exist."}) from error
        instance = models.Harvester(default_owner=owner)
        for external, internal in HARVESTER_FIELDS.items():
            if external in attrs:
                setattr(instance, internal, attrs[external])
        try:
            instance.full_clean()
            with transaction.atomic():
                instance.save(force_insert=True)
        except IntegrityError as error:
            raise HarvesterConflict from error
        except DjangoValidationError as error:
            raise ValidationError(error.message_dict if hasattr(error, "message_dict") else error.messages) from error
        detail_url = reverse("veogeo_harvesting_v4:harvester-detail", kwargs={"pk": instance.pk})
        return Response({"jsonapi": {"version": "1.1"}, "data": self._serialize(request, instance)}, status=201,
                        headers={"Location": request.build_absolute_uri(detail_url)})

    def put(self, request, pk):
        return self._update(request, pk, partial=False)

    def patch(self, request, pk):
        return self._update(request, pk, partial=True)

    @transaction.atomic
    def _update(self, request, pk, *, partial):
        self._admin(request)
        try:
            instance = models.Harvester.objects.select_for_update().get(pk=pk)
        except models.Harvester.DoesNotExist as error:
            raise Http404 from error
        if instance.status != models.Harvester.STATUS_READY:
            raise ValidationError({"status": "Wait until the harvester returns to ready before updating it."})
        attrs, owner_linkage = self._parse(request, creating=False)
        if not partial:
            required = {"name", "remote-url"} - set(attrs)
            if required:
                raise ValidationError({field: "This field is required for PUT." for field in sorted(required)})
        desired_status = attrs.pop("status", None)
        if desired_status == models.Harvester.STATUS_READY:
            raise ValidationError({"attributes.status": "Ready status is set by the server."})
        if desired_status is not None and desired_status not in ACTION_STATUSES:
            raise ValidationError({"attributes.status": "Unsupported harvester state transition."})
        config_key = "harvester-type-specific-configuration"
        type_key = "harvester-type"
        desired_type = attrs.get(type_key, instance.harvester_type)
        desired_config = attrs.get(config_key, instance.harvester_type_specific_configuration)
        try:
            models.validate_worker_configuration(desired_type, desired_config)
        except Exception as error:
            raise ValidationError({config_key: "Invalid worker configuration for this harvester type."}) from error
        if desired_status and ({config_key, type_key} & set(attrs)):
            raise ValidationError({"attributes": "Change worker configuration and request a state transition separately."})
        if owner_linkage:
            try:
                instance.default_owner = get_user_model()._default_manager.get(pk=owner_linkage["id"])
            except (get_user_model().DoesNotExist, ValueError, TypeError) as error:
                raise ValidationError({"relationships.default-owner": "The user ID does not exist."}) from error
        config_changed = desired_type != instance.harvester_type or desired_config != instance.harvester_type_specific_configuration
        if "name" in attrs and models.Harvester.objects.filter(name=attrs["name"]).exclude(pk=instance.pk).exists():
            raise HarvesterConflict
        for external, internal in HARVESTER_FIELDS.items():
            if external in attrs:
                setattr(instance, internal, attrs[external])
        try:
            with transaction.atomic():
                instance.full_clean()
                instance.save()
                if desired_status == models.Harvester.STATUS_UPDATING_HARVESTABLE_RESOURCES:
                    instance.status = desired_status
                    instance.save(update_fields=["status"])
                    session = models.AsynchronousHarvestingSession.objects.create(
                        harvester=instance,
                        session_type=models.AsynchronousHarvestingSession.TYPE_DISCOVER_HARVESTABLE_RESOURCES,
                    )
                    transaction.on_commit(session.initiate)
                elif desired_status == models.Harvester.STATUS_PERFORMING_HARVESTING:
                    instance.status = desired_status
                    instance.save(update_fields=["status"])
                    session = models.AsynchronousHarvestingSession.objects.create(
                        harvester=instance, session_type=models.AsynchronousHarvestingSession.TYPE_HARVESTING
                    )
                    transaction.on_commit(session.initiate)
                elif desired_status == models.Harvester.STATUS_CHECKING_AVAILABILITY:
                    instance.status = desired_status
                    instance.save(update_fields=["status"])
                    transaction.on_commit(lambda: tasks.check_harvester_available.apply_async(args=(instance.pk,), expires=30))
                elif config_changed:
                    models.HarvestableResource.objects.filter(harvester=instance).delete()
                    session = models.AsynchronousHarvestingSession.objects.create(
                        harvester=instance,
                        session_type=models.AsynchronousHarvestingSession.TYPE_DISCOVER_HARVESTABLE_RESOURCES,
                    )
                    transaction.on_commit(session.initiate)
        except DjangoValidationError as error:
            raise ValidationError(error.message_dict if hasattr(error, "message_dict") else error.messages) from error
        except IntegrityError as error:
            raise HarvesterConflict from error
        return Response({"jsonapi": {"version": "1.1"}, "data": self._serialize(request, instance)})

    def delete(self, request, pk):
        self._admin(request)
        try:
            instance = models.Harvester.objects.get(pk=pk)
        except models.Harvester.DoesNotExist as error:
            raise Http404 from error
        with transaction.atomic():
            instance.delete()
        return Response(status=204)


class HarvesterDetailView(HarvesterView):
    def get(self, request, pk):
        if request.query_params:
            raise ValidationError({"query": "Harvester detail does not accept query parameters."})
        return super().get(request, pk)


class HarvestableResourceView(HarvestingBaseView):
    """Paginated discovery results and atomic bulk selection updates."""

    def _harvester(self, pk):
        try:
            return models.Harvester.objects.get(pk=pk)
        except models.Harvester.DoesNotExist as error:
            raise Http404 from error

    @extend_schema(parameters=pagination_parameters())
    def get(self, request, pk):
        self._admin(request)
        validate_query_parameters(request.query_params, allowed={"page[number]", "page[size]"})
        harvester = self._harvester(pk)
        queryset = models.HarvestableResource.objects.filter(harvester=harvester).order_by("unique_identifier", "pk")
        rows, links, page = self._page(request, queryset)
        data = [{
            "type": "harvestable-resources", "id": item.unique_identifier,
            "attributes": {
                "unique-identifier": item.unique_identifier, "title": item.title,
                "should-be-harvested": item.should_be_harvested, "last-updated": item.last_updated,
                "status": item.status, "remote-resource-type": item.remote_resource_type,
            },
        } for item in rows]
        return Response({"jsonapi": {"version": "1.1"}, "links": links, "data": data, "meta": {"page": page}})

    def patch(self, request, pk):
        self._admin(request)
        harvester = self._harvester(pk)
        data = request.data.get("data") if isinstance(request.data, dict) else None
        if not isinstance(data, list) or not data:
            raise ValidationError({"data": "Send a non-empty array of harvestable-resources."})
        updates = {}
        for index, item in enumerate(data):
            if not isinstance(item, dict) or item.get("type") != "harvestable-resources":
                raise ValidationError({f"data[{index}]": "Expected a harvestable-resources resource object."})
            identifier = item.get("id")
            attrs = item.get("attributes", {})
            if not isinstance(identifier, str) or not identifier or not isinstance(attrs, dict):
                raise ValidationError({f"data[{index}]": "Each item requires a string id and attributes object."})
            if set(attrs) - {"should-be-harvested"}:
                raise ValidationError({f"data[{index}].attributes": "Only should-be-harvested can be updated."})
            if not isinstance(attrs.get("should-be-harvested"), bool):
                raise ValidationError({f"data[{index}].attributes.should-be-harvested": "Must be a boolean."})
            if identifier in updates:
                raise ValidationError({f"data[{index}].id": "Duplicate unique identifier in the batch."})
            updates[identifier] = attrs["should-be-harvested"]
        with transaction.atomic():
            resources = models.HarvestableResource.objects.select_for_update().filter(
                harvester=harvester, unique_identifier__in=updates
            )
            found = {item.unique_identifier: item for item in resources}
            unknown = set(updates) - set(found)
            if unknown:
                raise ValidationError({"data": f"Unknown identifiers for this harvester: {sorted(unknown)}"})
            for identifier, item in found.items():
                item.should_be_harvested = updates[identifier]
            for item in found.values():
                item.save(update_fields=["should_be_harvested", "last_updated"])
        return Response({"jsonapi": {"version": "1.1"}, "meta": {"updated": len(updates)}})


class HarvestingSessionView(HarvestingBaseView):
    """Read-only asynchronous harvesting session status."""
    permission_classes = [AllowAny]
    sort_fields = {
        "id": "pk",
        "started": "started",
        "updated": "updated",
        "ended": "ended",
        "total-records-to-process": "total_records_to_process",
        "records-done": "records_done",
    }

    @classmethod
    def _order_queryset(cls, request, queryset):
        requested = request.query_params.get("sort")
        if requested is None:
            return queryset.order_by("-started", "-pk")
        names = parse_sort_fields(requested)
        ordering = []
        for name in names:
            descending = name.startswith("-")
            field = cls.sort_fields.get(name[1:] if descending else name)
            if field is None:
                raise ValidationError({"sort": f"Unsupported session sort field: {name}."})
            ordering.append(("-" if descending else "") + field)
        if not any(field.lstrip("-") == "pk" for field in ordering):
            ordering.append("-pk" if ordering[0].startswith("-") else "pk")
        return queryset.order_by(*ordering)

    @staticmethod
    def _serialize(instance, *, include_admin_details=False):
        data = {
            "type": "harvesting-sessions", "id": str(instance.pk),
            "attributes": {
                "started": instance.started, "updated": instance.updated, "ended": instance.ended,
                "total-records-to-process": instance.total_records_to_process,
                "records-done": instance.records_done,
            },
        }
        if include_admin_details:
            data["attributes"].update({"status": instance.status, "session-type": instance.session_type})
            data["relationships"] = {"harvester": {"data": {"type": "harvesters", "id": str(instance.harvester_id)}}}
        return data

    def get(self, request, pk=None):
        validate_query_parameters(
            request.query_params,
            allowed=() if pk is not None else {"sort", "page[number]", "page[size]"},
            filter_names=() if pk is not None else SESSION_FILTERS,
        )
        include_admin_details = request.user.is_authenticated and request.user.is_superuser
        queryset = models.AsynchronousHarvestingSession.objects.select_related("harvester")
        if "filter[harvester]" in request.query_params:
            try:
                harvester_id = positive_id(request.query_params["filter[harvester]"])
            except ValueError as error:
                raise ValidationError({"filter[harvester]": "Use a positive integer harvester ID."}) from error
            queryset = queryset.filter(harvester_id=harvester_id)
        if pk is not None:
            try:
                instance = queryset.get(pk=pk)
            except models.AsynchronousHarvestingSession.DoesNotExist as error:
                raise Http404 from error
            return Response({"jsonapi": {"version": "1.1"}, "data": self._serialize(instance, include_admin_details=include_admin_details)})
        queryset = self._order_queryset(request, queryset)
        rows, links, page = self._page(request, queryset)
        return Response({"jsonapi": {"version": "1.1"}, "links": links,
                         "data": [self._serialize(item, include_admin_details=include_admin_details) for item in rows], "meta": {"page": page}})


class HarvestingSessionListView(HarvestingSessionView):
    @extend_schema(parameters=[
        *filter_parameters(SESSION_FILTERS, {"harvester": "Positive harvester ID."}),
        sort_parameter(HarvestingSessionView.sort_fields, default="-started"),
        *pagination_parameters(),
    ])
    def get(self, request):
        return super().get(request)


class HarvestingSessionDetailView(HarvestingSessionView):
    def get(self, request, pk):
        if request.query_params:
            raise ValidationError({"query": "Harvesting session detail does not accept query parameters."})
        return super().get(request, pk)
