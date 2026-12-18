import logging
from urllib.parse import urlencode

from django.conf import settings
from django.db.models import Q
from django.http import Http404
from django.urls import reverse
from django.utils.translation import get_language, get_language_from_request
from django.utils.translation import gettext as _
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema
from geonode.base.i18n import get_localized_label
from geonode.base.models import (
    HierarchicalKeyword,
    License,
    Region,
    ResourceBase,
    ThesaurusKeyword,
    ThesaurusKeywordLabel,
    TopicCategory,
)
from geonode.base.utils import remove_country_from_languagecode
from geonode.catalogue.models import update_csw_metadata
from geonode.groups.models import GroupProfile
from geonode.metadata.handlers.abstract import MetadataHandler
from geonode.metadata.manager import metadata_manager
from geonode.metadata.models import SparseField
from geonode.metadata.tracking.operation import metadata_tracker
from geonode.people.utils import get_available_users
from geonode.security.registry import permissions_registry
from geonode.security.utils import get_visible_resources
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.permissions import AllowAny
from rest_framework.renderers import JSONRenderer
from rest_framework.response import Response
from rest_framework.views import APIView
from veogeo_geonode_api.http import JSONAPIErrorMixin, JSONAPIRenderer, V4ExceptionMixin

logger = logging.getLogger(__name__)


def _metadata_resource(request, pk):
    if getattr(settings, "API_LOCKDOWN", False) and not request.user.is_authenticated:
        raise Http404
    visible = get_visible_resources(
        ResourceBase.objects.all(), request.user, request=request, metadata_only=None,
        admin_approval_required=settings.ADMIN_MODERATE_UPLOADS,
        unpublished_not_visible=settings.RESOURCE_PUBLISHING,
        private_groups_not_visibile=settings.GROUP_PRIVATE_RESOURCES,
        include_dirty=False,
    )
    try:
        resource = visible.get(pk=pk)
    except (ResourceBase.DoesNotExist, ValueError) as error:
        raise Http404 from error
    if not permissions_registry.user_has_perm(request.user, resource, "view_resourcebase"):
        raise Http404
    return resource


class MetadataView(V4ExceptionMixin, APIView):
    """Metadata schema and permission-checked resource schema instances."""

    @extend_schema(responses={200: OpenApiTypes.OBJECT})
    def get(self, request):
        instance_template = reverse("veogeo_metadata_v4:metadata-instance", kwargs={"pk": 0})
        instance_template = instance_template.removesuffix("0/") + "{id}/"
        contextual_template = reverse("veogeo_metadata_v4:metadata-resource-schema", kwargs={"pk": 0})
        contextual_template = contextual_template.replace("/0/schema/", "/{id}/schema/")
        return Response({
            "schema": request.build_absolute_uri(reverse("veogeo_metadata_v4:metadata-schema")),
            "instance": request.build_absolute_uri(instance_template),
            "resource-schema": request.build_absolute_uri(contextual_template),
        })


class JSONSchemaRenderer(JSONRenderer):
    media_type = "application/schema+json"
    format = "schema"


class MetadataSchemaView(V4ExceptionMixin, APIView):
    renderer_classes = [JSONSchemaRenderer, JSONRenderer]

    @extend_schema(responses={200: OpenApiTypes.OBJECT})
    def get_schema(self, request, pk=None):
        resource = _metadata_resource(request, pk) if pk is not None else None
        language = request.query_params.get("lang", get_language_from_request(request)[:2])
        schema = metadata_manager.get_schema(language)
        if schema is None:
            return Response({"detail": "Metadata schema not found."}, status=404)
        if resource is not None:
            instance_url = reverse("veogeo_metadata_v4:metadata-instance", kwargs={"pk": resource.pk})
            schema = {**schema, "geonode:resource": {
                "id": str(resource.pk),
                "resource-type": resource.polymorphic_ctype.model,
                "metadata-only": resource.metadata_only,
                "instance": request.build_absolute_uri(f"{instance_url}?{urlencode({'lang': language})}"),
                "can-edit": request.user.is_authenticated and permissions_registry.user_has_perm(
                    request.user, resource, "change_resourcebase_metadata"
                ),
            }}
        headers = {"Cache-Control": "private, no-store"} if resource is not None else {}
        return Response(schema, content_type="application/schema+json", headers=headers)

    get = get_schema


class MetadataInstanceView(V4ExceptionMixin, APIView):
    @extend_schema(responses={200: OpenApiTypes.OBJECT})
    def get(self, request, pk):
        resource = _metadata_resource(request, pk)
        language = request.query_params.get("lang", get_language_from_request(request)[:2])
        instance = metadata_manager.build_schema_instance(resource, language)
        return Response(instance, content_type="application/schema-instance+json")

    def _update(self, request, pk, partial):
        try:
            resource = ResourceBase.objects.get(pk=pk)
        except (ResourceBase.DoesNotExist, ValueError) as error:
            raise Http404 from error
        if not permissions_registry.user_has_perm(request.user, resource, "change_resourcebase_metadata"):
            raise PermissionDenied("You do not have permission to edit this resource's metadata.")
        language = request.query_params.get("lang", get_language_from_request(request)[:2])
        errors = {}
        with metadata_tracker(request.user):
            try:
                errors = (
                    metadata_manager.update_schema_instance_partial(resource, request.data, request.user, language)
                    if partial
                    else metadata_manager.update_schema_instance(resource, request, language)
                )
                resource.refresh_from_db()
                resource.save()
                update_csw_metadata(resource)
            except Exception as error:
                logger.warning("Error while updating metadata schema instance", exc_info=error)
                MetadataHandler._set_error(
                    errors, [], MetadataHandler.localize_message({}, "metadata_error_save", {"exc": error})
                )
        message_key, fallback = (
            ("m_metadata_update_error", "Some errors were found while updating the resource")
            if errors else ("m_metadata_update_ok", "The resource was updated successfully")
        )
        return Response(
            {"message": get_localized_label(language, message_key) or fallback, "extraErrors": errors},
            status=422 if errors else 200,
        )

    @extend_schema(
        request=OpenApiTypes.OBJECT,
        responses={200: OpenApiTypes.OBJECT, 422: OpenApiTypes.OBJECT},
    )
    def put(self, request, pk):
        return self._update(request, pk, partial=False)

    @extend_schema(
        request=OpenApiTypes.OBJECT,
        responses={200: OpenApiTypes.OBJECT, 422: OpenApiTypes.OBJECT},
    )
    def patch(self, request, pk):
        return self._update(request, pk, partial=True)


class SparseMetadataView(V4ExceptionMixin, APIView):
    """Sparse metadata values with the existing model bounds and permissions."""

    def _resource(self, request, pk):
        try:
            resource = ResourceBase.objects.get(pk=pk)
        except (ResourceBase.DoesNotExist, ValueError) as error:
            raise Http404 from error
        if not permissions_registry.user_has_perm(request.user, resource, "view_resourcebase"):
            raise Http404
        return resource

    @staticmethod
    def _validate_key(key):
        if len(key) > 64:
            raise ValidationError({"sparse-key": "The sparse key must not exceed 64 characters."})

    @extend_schema(responses={200: OpenApiTypes.OBJECT})
    def get(self, request, pk, sparse_key):
        resource = self._resource(request, pk)
        self._validate_key(sparse_key)
        try:
            field = SparseField.objects.get(resource=resource, name=sparse_key)
        except SparseField.DoesNotExist as error:
            raise Http404 from error
        return Response({"value": field.value})

    @extend_schema(
        request=OpenApiTypes.OBJECT,
        responses={200: OpenApiTypes.OBJECT},
    )
    def put(self, request, pk, sparse_key):
        resource = self._resource(request, pk)
        self._validate_key(sparse_key)
        if not permissions_registry.user_has_perm(request.user, resource, "change_resourcebase_metadata"):
            raise PermissionDenied("You do not have permission to edit this resource.")
        if sparse_key in metadata_manager.get_schema().get("properties", {}):
            return Response({"detail": "Sparse key conflicts with a declared metadata schema field."}, status=409)
        value = request.data.get("value")
        if value is not None and not isinstance(value, str):
            raise ValidationError({"value": "Must be a string or null."})
        if isinstance(value, str) and len(value) > 1024:
            raise ValidationError({"value": "Must not exceed 1024 characters."})
        SparseField.objects.update_or_create(resource=resource, name=sparse_key, defaults={"value": value})
        return Response({"message": f"Sparse field '{sparse_key}' updated successfully"})

    @extend_schema(responses={200: OpenApiTypes.OBJECT})
    def delete(self, request, pk, sparse_key):
        resource = self._resource(request, pk)
        self._validate_key(sparse_key)
        if not permissions_registry.user_has_perm(request.user, resource, "change_resourcebase_metadata"):
            raise PermissionDenied("You do not have permission to edit this resource.")
        if sparse_key in metadata_manager.get_schema().get("properties", {}):
            return Response({"detail": "Sparse key conflicts with a declared metadata schema field."}, status=409)
        deleted, _ = SparseField.objects.filter(resource=resource, name=sparse_key).delete()
        if not deleted:
            raise Http404
        return Response({"message": f"Sparse field '{sparse_key}' deleted successfully"})


class MetadataOptionsView(JSONAPIErrorMixin, APIView):
    """Unified, permission-aware replacement for metadata Select2 endpoints."""

    permission_classes = [AllowAny]
    renderer_classes = [JSONAPIRenderer]
    supported = {"users", "resources", "regions", "keywords", "groups", "categories", "licenses", "thesaurus-keywords"}
    page_size = 25
    max_page_size = 100

    def _options(self, request, kind, query):
        if kind == "users":
            users = get_available_users(request.user).order_by("username")
            if query:
                users = users.filter(
                    Q(username__icontains=query) | Q(email__icontains=query)
                    | Q(first_name__icontains=query) | Q(last_name__icontains=query)
                )
            users = users[: self.max_page_size]
            return [
                (user.pk, f"{user.username}" + (
                    f" ({' '.join(n for n in (user.first_name, user.last_name) if n)})"
                    if user.first_name or user.last_name else ""
                ))
                for user in users
            ]

        if kind == "resources":
            resources = ResourceBase.objects.select_related("polymorphic_ctype").order_by("title", "pk")
            if query:
                resources = resources.filter(title__icontains=query)
            if exclude := request.query_params.get("exclude"):
                try:
                    resources = resources.exclude(pk=int(exclude))
                except ValueError as error:
                    raise ValidationError({"exclude": "Must be a numeric resource ID."}) from error
            resources = get_visible_resources(
                resources, request.user,
                admin_approval_required=settings.ADMIN_MODERATE_UPLOADS,
                unpublished_not_visible=settings.RESOURCE_PUBLISHING,
                private_groups_not_visibile=settings.GROUP_PRIVATE_RESOURCES,
            )[: self.max_page_size]
            return [(item.pk, f"{item.title} [{item.polymorphic_ctype.model}]") for item in resources]

        if kind == "regions":
            items = Region.objects.order_by("name", "pk")
            if query:
                items = items.filter(name__icontains=query)
            return list(items.values_list("pk", "name")[: self.max_page_size])

        if kind == "keywords":
            items = HierarchicalKeyword.objects.order_by("pk")
            if query:
                items = items.filter(slug__icontains=query)
            return list(items.values_list("pk", "name")[: self.max_page_size])

        if kind == "groups":
            user = request.user
            items = GroupProfile.objects.all()
            if user.is_superuser:
                pass
            elif user.is_authenticated:
                items = items.filter(Q(groupmember__user=user) | ~Q(access="private"))
            else:
                items = items.exclude(access="private")
            if query:
                items = items.filter(title__icontains=query)
            return list(items.order_by("title", "pk").values_list("pk", "title")[: self.max_page_size])

        if kind == "categories":
            items = TopicCategory.objects.order_by("gn_description", "pk")
            if query:
                items = items.filter(gn_description__icontains=query)
            return [(item.identifier, _(item.gn_description)) for item in items[: self.max_page_size]]

        if kind == "licenses":
            items = License.objects.order_by("name", "pk")
            if query:
                items = items.filter(name__icontains=query)
            return list(items.values_list("pk", "name")[: self.max_page_size])

        thesaurus = request.query_params.get("thesaurus", request.query_params.get("sysid"))
        if not thesaurus:
            raise ValidationError({"thesaurus": "This option kind requires a thesaurus identifier."})
        keywords = ThesaurusKeyword.objects.filter(thesaurus__identifier=thesaurus)
        if not keywords.exists() and thesaurus.isdigit():
            keywords = ThesaurusKeyword.objects.filter(thesaurus_id=int(thesaurus))
        language = remove_country_from_languagecode(get_language())
        labels = ThesaurusKeywordLabel.objects.filter(keyword__in=keywords, lang=language).order_by("label", "pk")
        if query:
            labels = labels.filter(label__icontains=query)
        results = [(label.keyword.about, label.label) for label in labels[: self.max_page_size]]
        if len(results) < self.max_page_size:
            translated_ids = ThesaurusKeywordLabel.objects.filter(
                keyword__in=keywords, lang=language
            ).values("keyword_id")
            untranslated = keywords.exclude(pk__in=translated_ids).order_by("alt_label", "pk")
            if query:
                untranslated = untranslated.filter(alt_label__icontains=query)
            results.extend(
                (item.about, f"! {item.alt_label}")
                for item in untranslated[: self.max_page_size - len(results)]
            )
        return results

    def get(self, request, kind):
        if kind not in self.supported:
            raise Http404
        allowed_params = {"q", "page[number]", "page[size]", "thesaurus", "sysid", "exclude"}
        unknown = set(request.query_params) - allowed_params
        if unknown:
            raise ValidationError({key: "Unsupported metadata option parameter." for key in sorted(unknown)})
        try:
            number = int(request.query_params.get("page[number]", "1"))
            size = int(request.query_params.get("page[size]", str(self.page_size)))
        except ValueError as error:
            raise ValidationError({"page": "Page number and size must be integers."}) from error
        if number < 1 or size < 1 or size > self.max_page_size:
            raise ValidationError({"page": f"Page number must be positive and size must be 1-{self.max_page_size}."})
        results = self._options(request, kind, request.query_params.get("q", ""))
        total = len(results)
        last_page = max(1, (total + size - 1) // size)
        start = (number - 1) * size
        query = {key: value for key, value in request.query_params.items() if key not in {"page[number]", "page[size]"}}

        def page_link(page):
            params = urlencode({**query, "page[number]": page, "page[size]": size})
            return request.build_absolute_uri(request.path + "?" + params)

        data = [{"type": "metadata-options", "id": str(pk), "attributes": {"label": str(label)}}
                for pk, label in results[start:start + size]]
        return Response({
            "jsonapi": {"version": "1.1"},
            "links": {"self": request.build_absolute_uri(), "first": page_link(1), "last": page_link(last_page),
                      "prev": page_link(number - 1) if number > 1 else None,
                      "next": page_link(number + 1) if number < last_page else None},
            "data": data,
            "meta": {"kind": kind, "page": {"number": number, "size": size, "total": total, "pages": last_page}},
        })
