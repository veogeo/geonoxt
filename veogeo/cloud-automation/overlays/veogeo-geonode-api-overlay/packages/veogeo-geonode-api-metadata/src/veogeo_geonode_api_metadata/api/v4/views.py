import logging
import re
from urllib.parse import urlencode

from django.conf import settings
from django.db.models import Q
from django.http import Http404
from django.urls import reverse
from django.utils.translation import get_language, get_language_from_request
from django.utils.translation import gettext as _
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, extend_schema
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
from veogeo_geonode_api.parameters import DEFAULT_PAGE_SIZE, MAX_PAGE_SIZE, pagination_parameters, parse_page, validate_query_parameters
from veogeo_geonode_api.query import positive_id

logger = logging.getLogger(__name__)


_LEGACY_AUTOCOMPLETE = re.compile(
    r"/metadata/autocomplete/(?P<kind>users|resources|regions|hkeywords|groups|categories|licenses)(?:/|$)"
)
_LEGACY_THESAURUS_AUTOCOMPLETE = re.compile(r"/metadata/autocomplete/thesaurus/(?P<id>[0-9]+)/keywords(?:/|$)")


def _rewrite_autocomplete_urls(value):
    """Point generated metadata schemas at the equivalent v4 options route."""
    if isinstance(value, list):
        return [_rewrite_autocomplete_urls(item) for item in value]
    if not isinstance(value, dict):
        return value
    result = {key: _rewrite_autocomplete_urls(item) for key, item in value.items()}
    options = result.get("ui:options")
    if not isinstance(options, dict):
        return result
    autocomplete = options.get("geonode-ui:autocomplete")
    if isinstance(autocomplete, str):
        url = autocomplete
        entry = None
    elif isinstance(autocomplete, dict):
        url = autocomplete.get("url")
        entry = dict(autocomplete)
    else:
        return result
    if not isinstance(url, str):
        return result
    match = _LEGACY_AUTOCOMPLETE.search(url)
    thesaurus_match = _LEGACY_THESAURUS_AUTOCOMPLETE.search(url)
    if match:
        kind = "keywords" if match.group("kind") == "hkeywords" else match.group("kind")
        target = reverse("veogeo_metadata_v4:metadata-options", kwargs={"kind": kind})
    elif thesaurus_match:
        target = reverse("veogeo_metadata_v4:metadata-options", kwargs={"kind": "thesaurus-keywords"})
        target = f"{target}?{urlencode({'thesaurus': thesaurus_match.group('id')})}"
    else:
        return result
    options = dict(options)
    options["geonode-ui:autocomplete"] = target if entry is None else {**entry, "url": target}
    result["ui:options"] = options
    return result


def _metadata_resource(request, pk):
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
            "schema": request.build_absolute_uri(reverse("veogeo_metadata_v4:metadata-form-schema")),
            "instance": request.build_absolute_uri(instance_template),
            "resource-schema": request.build_absolute_uri(contextual_template),
        })


class JSONSchemaRenderer(JSONRenderer):
    media_type = "application/schema+json"
    format = "schema"


class MetadataSchemaView(V4ExceptionMixin, APIView):
    renderer_classes = [JSONSchemaRenderer, JSONRenderer]

    @extend_schema(
        parameters=[OpenApiParameter("lang", OpenApiTypes.STR, description="Metadata schema language code.")],
        responses={200: OpenApiTypes.OBJECT},
    )
    def get_schema(self, request, pk=None):
        resource = _metadata_resource(request, pk) if pk is not None else None
        language = request.query_params.get("lang", get_language_from_request(request)[:2])
        schema = metadata_manager.get_schema(language)
        if schema is None:
            return Response({"detail": "Metadata schema not found."}, status=404)
        schema = _rewrite_autocomplete_urls(schema)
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
    @extend_schema(
        parameters=[OpenApiParameter("lang", OpenApiTypes.STR, description="Metadata values language code.")],
        responses={200: OpenApiTypes.OBJECT},
    )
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
        parameters=[OpenApiParameter("lang", OpenApiTypes.STR, description="Metadata values language code.")],
        request=OpenApiTypes.OBJECT,
        responses={200: OpenApiTypes.OBJECT, 422: OpenApiTypes.OBJECT},
    )
    def put(self, request, pk):
        return self._update(request, pk, partial=False)

    @extend_schema(
        parameters=[OpenApiParameter("lang", OpenApiTypes.STR, description="Metadata values language code.")],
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
    page_size = DEFAULT_PAGE_SIZE
    max_page_size = MAX_PAGE_SIZE

    @staticmethod
    def _page(queryset, label, offset, limit):
        total = queryset.count()
        return total, [(item.pk, label(item)) for item in queryset[offset:offset + limit]]

    def _options(self, request, kind, query, offset, limit):
        if kind == "users":
            users = get_available_users(request.user).order_by("username")
            if query:
                users = users.filter(
                    Q(username__icontains=query) | Q(email__icontains=query)
                    | Q(first_name__icontains=query) | Q(last_name__icontains=query)
                )
            return self._page(users, lambda user: f"{user.username}" + (
                    f" ({' '.join(n for n in (user.first_name, user.last_name) if n)})"
                    if user.first_name or user.last_name else ""
                ), offset, limit)

        if kind == "resources":
            resources = ResourceBase.objects.select_related("polymorphic_ctype").order_by("title", "pk")
            if query:
                resources = resources.filter(title__icontains=query)
            if exclude := request.query_params.get("exclude"):
                try:
                    resources = resources.exclude(pk=positive_id(exclude))
                except ValueError as error:
                    raise ValidationError({"exclude": "Must be a positive numeric resource ID."}) from error
            resources = get_visible_resources(
                resources, request.user,
                admin_approval_required=settings.ADMIN_MODERATE_UPLOADS,
                unpublished_not_visible=settings.RESOURCE_PUBLISHING,
                private_groups_not_visibile=settings.GROUP_PRIVATE_RESOURCES,
            )
            return self._page(resources, lambda item: f"{item.title} [{item.polymorphic_ctype.model}]", offset, limit)

        if kind == "regions":
            items = Region.objects.order_by("name", "pk")
            if query:
                items = items.filter(name__icontains=query)
            return self._page(items, lambda item: item.name, offset, limit)

        if kind == "keywords":
            items = HierarchicalKeyword.objects.order_by("pk")
            if query:
                items = items.filter(slug__icontains=query)
            return self._page(items, lambda item: item.name, offset, limit)

        if kind == "groups":
            user = request.user
            items = GroupProfile.objects.none()
            if user.is_superuser:
                items = GroupProfile.objects.all()
            elif user.is_authenticated:
                items = GroupProfile.objects.filter(groupmember__user=user)
            if query:
                items = items.filter(title__icontains=query)
            return self._page(items.order_by("title", "pk").distinct(), lambda item: item.title, offset, limit)

        if kind == "categories":
            items = TopicCategory.objects.order_by("gn_description", "pk")
            if query:
                items = items.filter(gn_description__icontains=query)
            total = items.count()
            selected = items[offset:offset + limit]
            return total, [(item.identifier, _(item.gn_description)) for item in selected]

        if kind == "licenses":
            items = License.objects.order_by("name", "pk")
            if query:
                items = items.filter(name__icontains=query)
            return self._page(items, lambda item: item.name, offset, limit)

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
        translated_total = labels.count()
        translated_ids = ThesaurusKeywordLabel.objects.filter(
            keyword__in=keywords, lang=language
        ).values("keyword_id")
        untranslated = keywords.exclude(pk__in=translated_ids).order_by("alt_label", "pk")
        if query:
            untranslated = untranslated.filter(alt_label__icontains=query)
        untranslated_total = untranslated.count()
        results = []
        if offset < translated_total:
            page_labels = labels[offset:offset + limit]
            results.extend((item.keyword.about, item.label) for item in page_labels)
        remaining = limit - len(results)
        untranslated_offset = max(0, offset - translated_total)
        if remaining:
            results.extend(
                (item.about, f"! {item.alt_label}")
                for item in untranslated[untranslated_offset:untranslated_offset + remaining]
            )
        return translated_total + untranslated_total, results

    @extend_schema(parameters=[
        OpenApiParameter("filter[search]", OpenApiTypes.STR, description="Canonical case-insensitive option label search."),
        OpenApiParameter("q", OpenApiTypes.STR, description="Case-insensitive option label search."),
        *pagination_parameters(),
        OpenApiParameter(
            "thesaurus", OpenApiTypes.STR,
            description="Required and accepted only when kind=thesaurus-keywords; use the thesaurus identifier or ID.",
        ),
        OpenApiParameter(
            "sysid", OpenApiTypes.STR,
            description="Legacy alias for thesaurus; accepted only when kind=thesaurus-keywords.",
        ),
        OpenApiParameter(
            "exclude", OpenApiTypes.INT,
            description="Positive resource ID to exclude; accepted only when kind=resources.",
        ),
    ])
    def get(self, request, kind):
        if kind not in self.supported:
            raise Http404
        allowed_params = {"q", "filter[search]", "page[number]", "page[size]"}
        if kind == "resources":
            allowed_params.add("exclude")
        if kind == "thesaurus-keywords":
            allowed_params.update({"thesaurus", "sysid"})
        validate_query_parameters(request.query_params, allowed=allowed_params)
        if "q" in request.query_params and "filter[search]" in request.query_params:
            if request.query_params["q"] != request.query_params["filter[search]"]:
                raise ValidationError({"filter[search]": "Do not send different values for q and filter[search]."})
        number, size = parse_page(
            request.query_params, default_size=self.page_size, max_size=self.max_page_size
        )
        start = (number - 1) * size
        search = request.query_params.get("filter[search]", request.query_params.get("q", ""))
        total, results = self._options(request, kind, search, start, size)
        last_page = max(1, (total + size - 1) // size)
        query = {key: value for key, value in request.query_params.items() if key not in {"page[number]", "page[size]"}}

        def page_link(page):
            params = urlencode({**query, "page[number]": page, "page[size]": size})
            return request.build_absolute_uri(request.path + "?" + params)

        return Response({
            "jsonapi": {"version": "1.1"},
            "links": {"self": request.build_absolute_uri(), "first": page_link(1), "last": page_link(last_page),
                      "prev": page_link(number - 1) if number > 1 else None,
                      "next": page_link(number + 1) if number < last_page else None},
            "data": [{"type": "metadata-options", "id": str(pk), "attributes": {"label": str(label)}}
                     for pk, label in results],
            "meta": {"kind": kind, "page": {"number": number, "size": size, "total": total, "pages": last_page}},
        })
