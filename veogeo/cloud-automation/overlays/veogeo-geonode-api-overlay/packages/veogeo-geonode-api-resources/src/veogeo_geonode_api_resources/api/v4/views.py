import base64
import binascii
import io
import json
import logging
import math
from urllib.parse import urlencode, urlparse
from uuid import UUID, uuid4

from avatar.templatetags.avatar_tags import avatar_url
from django.conf import settings
from django.contrib.gis.geos import Polygon
from django.core.exceptions import ObjectDoesNotExist, ValidationError as DjangoValidationError
from django.core.validators import URLValidator
from django.db import transaction
from django.db.models import Q
from django.http import FileResponse, Http404, HttpResponseRedirect
from django.urls import NoReverseMatch, reverse
from django.utils import timezone
from django.utils.cache import patch_vary_headers
from django.utils.dateparse import parse_datetime
from drf_spectacular.utils import OpenApiParameter, extend_schema
from PIL import Image, UnidentifiedImageError
from rest_framework.exceptions import APIException, PermissionDenied, ValidationError
from rest_framework.parsers import FormParser, JSONParser, MultiPartParser
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView
from veogeo_geonode_api.http import JSONAPIErrorMixin, JSONAPIParser, JSONAPIRenderer
from veogeo_geonode_api.parameters import DEFAULT_PAGE_SIZE as PAGE_SIZE
from veogeo_geonode_api.parameters import (
    filter_parameters,
    pagination_parameters,
    parse_boolean,
    parse_page,
    sort_parameter,
    validate_query_parameters,
)
from veogeo_geonode_api.query import (
    RESOURCE_KIND_ALIASES,
    RESOURCE_KIND_ERROR,
    csv_values,
    filter_ids,
    normalize_resource_kind,
    parse_sort_fields,
    positive_id,
    resource_kind_model_names,
)

from geonode.assets.handlers import asset_handler_registry
from geonode.assets.models import Asset
from geonode.assets.utils import create_asset_and_link, get_default_asset, is_asset_deletable, unlink_asset
from geonode.base.models import Configuration, Link, LinkedResource, ResourceBase
from geonode.layers.utils import get_default_dataset_download_handler, get_download_handlers
from geonode.metadata.tracking.operation import metadata_tracker
from geonode.resource.models import ExecutionRequest
from geonode.resource.registry import resource_manager_registry
from geonode.security.registry import permissions_registry
from geonode.security.utils import get_visible_resources
from geonode.upload.models import UploadSizeLimit
from geonode.utils import UnsafeXMLError, assert_safe_xml, get_supported_datasets_file_types
from veogeo_geonode_storages import InvalidStorageRef, StorageObjectNotFound, StorageRef, storage_access

logger = logging.getLogger(__name__)
MODEL_KIND = RESOURCE_KIND_ALIASES
RESOURCE_FILTER_DESCRIPTIONS = {
    "id": "Exact positive numeric resource ID.",
    "ids": "Comma-separated positive numeric resource IDs; values combine with the other filters using AND.",
    "exclude-ids": "Comma-separated positive numeric resource IDs to omit.",
    "owner-ids": "Comma-separated positive user IDs; select resources owned by any listed user.",
    "categories": "Comma-separated exact category identifiers; a resource may match any listed category.",
    "keywords": "Comma-separated exact keyword slugs or case-insensitive names; a resource may match any listed keyword.",
    "regions": "Comma-separated exact region codes; a resource may match any listed region.",
    "uuid": "Exact resource UUID.",
    "alternate": "Exact, case-sensitive dataset alternate, including its workspace when present.",
    "alternates": "Comma-separated exact, case-sensitive dataset alternates; a resource may match any listed value.",
    "title": "Case-insensitive substring of the resource title.",
    "owner": "Exact owner username.",
    "category": "Exact category identifier.",
    "group": "Exact GroupProfile slug.",
    "resource-type": "Exact polymorphic resource kind: dataset, map, document, geoapp, or service; layer aliases dataset.",
    "resource-types": "Comma-separated polymorphic resource kinds from resource-type; layer aliases dataset.",
    "application-type": "Exact GeoNode application type stored on the resource; exposed as attributes.application-type.",
    "application-types": "Comma-separated GeoNode application types stored on the resource.",
    "subtype": "Exact resource subtype, compared without case sensitivity.",
    "subtypes": "Comma-separated resource subtypes, compared without case sensitivity; a resource may match any listed value.",
    "keyword": "Exact hierarchical keyword slug or case-insensitive name.",
    "keyword-all": "Comma-separated hierarchical keyword slugs or names; a resource must match every listed term (1–20 terms).",
    "thesaurus-keyword": "Exact ThesaurusKeyword.about URI.",
    "region": "Exact region code.",
    "published": "Strict boolean for ResourceBase.is_published.",
    "approved": "Strict boolean for ResourceBase.is_approved.",
    "featured": "Strict boolean for ResourceBase.featured.",
    "advertised": "Strict boolean for ResourceBase.advertised.",
    "favorite": "Strict boolean for the caller's favorite state; anonymous true returns no rows.",
    "search": "Case-insensitive substring in title, abstract, or purpose.",
    "bbox": "WGS84 extent intersection in west,south,east,north degrees; west greater than east crosses the antimeridian.",
    "metadata-only": "true selects metadata-only resources, false selects regular resources, and any opts into the detail visibility rules.",
}
FILTERS = frozenset({
    "id", "ids", "exclude-ids", "owner-ids", "categories", "keywords", "regions",
    "uuid", "alternate", "alternates", "title", "owner", "category", "group",
    "resource-type", "resource-types", "application-type", "application-types", "subtype", "subtypes",
    "keyword", "keyword-all", "thesaurus-keyword", "region", "published", "approved", "featured", "advertised",
    "favorite", "search", "bbox", "metadata-only",
})
RESOURCE_FILTER_EXCLUSIONS = {
    # The route already fixes the polymorphic model kind. Dataset and document
    # subtypes and GeoApp application types remain useful within those routes.
    "dataset": frozenset({"resource-type", "resource-types", "application-type", "application-types"}),
    "map": frozenset({
        "alternate", "alternates", "resource-type", "resource-types", "application-type", "application-types",
        "subtype", "subtypes",
    }),
    "document": frozenset({"alternate", "alternates", "resource-type", "resource-types", "application-type", "application-types"}),
    "geoapp": frozenset({
        "alternate", "alternates", "resource-type", "resource-types", "subtype", "subtypes",
    }),
}


def _resource_manager_for_projection(instance):
    """Resolve the resource manager used by the generic JSON:API projection.

    GeoNode registers managers for datasets, documents, maps, and GeoApps.
    Other ResourceBase subclasses (such as harvested Services) still have a
    valid generic projection; use the base manager for their copyability flag.
    Preserve errors other than the registry's explicit missing-manager case.
    """
    try:
        return resource_manager_registry.get_for_instance(instance)
    except ValueError as error:
        if str(error) != "No resource manager registered for instance":
            raise
        return resource_manager_registry.get_for_model(ResourceBase)


def resource_filter_fields(resource_kind=None):
    """Return the resource filters that can narrow the selected collection."""
    if resource_kind is None:
        return FILTERS
    try:
        excluded = RESOURCE_FILTER_EXCLUSIONS[resource_kind]
    except KeyError as error:
        raise ValueError(f"Unknown resource collection kind: {resource_kind}") from error
    return FILTERS - excluded


def _resource_identifier_query(value):
    try:
        numeric_id = int(value)
    except (TypeError, ValueError):
        try:
            return Q(uuid=str(UUID(str(value))))
        except (TypeError, ValueError, AttributeError) as error:
            raise ValueError("Resource identifier must be a numeric ID or UUID.") from error
    return Q(pk=numeric_id)


class AssetUploadError(APIException):
    status_code = 500
    default_detail = "GeoNode could not create and link this asset."
    default_code = "asset_upload_failed"


class ResourceConflict(APIException):
    status_code = 409
    default_detail = "The resource is currently being modified by another operation."
    default_code = "resource_conflict"


class ResourceView(JSONAPIErrorMixin, APIView):
    """Permission-filtered canonical projection and metadata mutation service."""

    permission_classes = [AllowAny]
    renderer_classes = [JSONAPIRenderer]
    resource_kind = None
    collection = True
    metadata_fields = {
        "title": "title", "abstract": "abstract", "attribution": "attribution", "doi": "doi",
        "date": "date", "date-type": "date_type", "temporal-extent-start": "temporal_extent_start",
        "temporal-extent-end": "temporal_extent_end", "edition": "edition", "purpose": "purpose",
        "maintenance-frequency": "maintenance_frequency", "constraints-other": "constraints_other",
        "language": "language", "supplemental-information": "supplemental_information",
        "data-quality-statement": "data_quality_statement", "metadata-only": "metadata_only",
        "metadata-uploaded-preserve": "metadata_uploaded_preserve", "is-published": "is_published",
        "is-approved": "is_approved", "featured": "featured", "advertised": "advertised",
    }
    boolean_fields = {
        "metadata-only", "metadata-uploaded-preserve", "is-published", "is-approved", "featured", "advertised",
    }
    ordering_fields = {"created", "last-updated", "title", "popular-count", "share-count", "date"}
    openapi_filter_fields = FILTERS
    openapi_filter_descriptions = RESOURCE_FILTER_DESCRIPTIONS
    openapi_sort_fields = ordering_fields
    openapi_sort_default = "-created"

    def supported_filter_fields(self):
        """Return filters that apply to this concrete resource collection."""
        return resource_filter_fields(self.resource_kind)

    def get_openapi_filter_fields(self):
        return self.supported_filter_fields() if self.collection else ()

    def get_queryset(self, request, *, metadata_only=None, detail=False):
        if metadata_only is None and not detail:
            # The legacy ResourceBase list runs ResourceBasePermissionsFilter
            # with metadata_only=None when no filter is supplied. The default
            # False here would hide metadata-only Service rows from the list.
            visible = get_visible_resources(
                ResourceBase.objects.all(), request.user, metadata_only=None,
                admin_approval_required=settings.ADMIN_MODERATE_UPLOADS,
                unpublished_not_visible=settings.RESOURCE_PUBLISHING,
                private_groups_not_visibile=settings.GROUP_PRIVATE_RESOURCES,
            )
        else:
            visible = get_visible_resources(
                ResourceBase.objects.all(), request.user, request=request, metadata_only=metadata_only,
                admin_approval_required=settings.ADMIN_MODERATE_UPLOADS,
                unpublished_not_visible=settings.RESOURCE_PUBLISHING,
                private_groups_not_visibile=settings.GROUP_PRIVATE_RESOURCES,
                include_dirty=False,
            )
        queryset = visible.select_related(
            "owner", "category", "group__groupprofile", "license", "restriction_code_type",
            "spatial_representation_type", "polymorphic_ctype"
        ).prefetch_related("keywords", "tkeywords", "regions")
        if self.resource_kind:
            queryset = queryset.filter(
                polymorphic_ctype__model__in=resource_kind_model_names(self.resource_kind)
            )
        return queryset

    @staticmethod
    def _kind(instance):
        content_type = instance.polymorphic_ctype
        name = content_type.model
        kind = MODEL_KIND.get(name)
        if kind:
            return kind
        model_class = getattr(content_type, "model_class", lambda: None)()
        if model_class is not None:
            from geonode.geoapps.models import GeoApp

            try:
                if issubclass(model_class, GeoApp):
                    return "geoapp"
            except TypeError:
                pass
        return name

    @staticmethod
    def _online(instance):
        """Retain the legacy list's remote-service availability flag."""
        if getattr(instance, "subtype", None) not in {"tileStore", "remote"}:
            return True
        try:
            remote_service = instance.remote_service
        except (AttributeError, ObjectDoesNotExist):
            return True
        return bool(remote_service and remote_service.probe == 200)

    @staticmethod
    def _group_profile(instance):
        """Return the public profile for an auth group when one exists."""
        if not getattr(instance, "group_id", None):
            return None
        try:
            return getattr(instance.group, "groupprofile", None)
        except ObjectDoesNotExist:
            # ResourceBase.group references auth.Group, and system groups do
            # not necessarily have a corresponding GroupProfile.
            return None

    def filter_queryset(self, request, *, ignore_filters=(), detail=False):
        params = request.query_params
        supported = {"include", "fields[resources]", "preset"}
        filter_fields = frozenset() if detail else self.supported_filter_fields()
        if not detail:
            supported.update({"sort", "page[number]", "page[size]"})
        validate_query_parameters(
            params,
            allowed=supported,
            filter_names=filter_fields | set(ignore_filters),
        )
        metadata_filter = params.get("filter[metadata-only]")
        if metadata_filter is None:
            queryset = self.get_queryset(request, detail=detail)
        elif metadata_filter.lower() == "any":
            queryset = self.get_queryset(request, detail=True)
        else:
            queryset = self.get_queryset(request, metadata_only=self._boolean("filter[metadata-only]", metadata_filter))
        for key, value in params.items():
            if not key.startswith("filter"):
                continue
            if not (key.startswith("filter[") and key.endswith("]")):
                raise ValidationError({key: "Use filter[field]=value."})
            name = key[7:-1]
            if name in ignore_filters:
                continue
            if name not in filter_fields:
                raise ValidationError({key: "Unsupported resource filter."})
            if name == "id":
                try:
                    queryset = queryset.filter(pk=positive_id(value))
                except ValueError as error:
                    raise ValidationError({key: str(error)}) from error
            elif name == "ids":
                queryset = filter_ids(queryset, params)
            elif name in {"exclude-ids", "owner-ids"}:
                try:
                    identifiers = [positive_id(item) for item in csv_values(params, key, max_length=19)]
                except ValueError as error:
                    raise ValidationError({key: str(error)}) from error
                if name == "exclude-ids":
                    queryset = queryset.exclude(pk__in=identifiers)
                else:
                    queryset = queryset.filter(owner_id__in=identifiers)
            elif name == "uuid":
                queryset = queryset.filter(uuid=value)
            elif name in {"alternate", "alternates"}:
                if name == "alternate":
                    if len(params.getlist(key)) != 1 or not value or len(value) > 255 or "\x00" in value:
                        raise ValidationError({key: "Use one nonempty alternate of up to 255 characters."})
                    queryset = queryset.filter(alternate=value)
                else:
                    queryset = queryset.filter(alternate__in=csv_values(params, key))
                queryset = queryset.filter(polymorphic_ctype__model="dataset")
            elif name == "title":
                queryset = queryset.filter(title__icontains=value)
            elif name == "owner":
                queryset = queryset.filter(owner__username=value)
            elif name == "category":
                queryset = queryset.filter(category__identifier=value)
            elif name == "categories":
                queryset = queryset.filter(category__identifier__in=csv_values(params, key))
            elif name == "group":
                queryset = queryset.filter(group__groupprofile__slug=value)
            elif name == "resource-type":
                try:
                    kind = normalize_resource_kind(value)
                except ValueError as error:
                    raise ValidationError({key: str(error)}) from error
                queryset = queryset.filter(polymorphic_ctype__model__in=resource_kind_model_names(kind))
            elif name == "resource-types":
                try:
                    kinds = {
                        model_name
                        for token in csv_values(params, key)
                        for model_name in resource_kind_model_names(normalize_resource_kind(token))
                    }
                except ValueError as error:
                    raise ValidationError({key: str(error)}) from error
                queryset = queryset.filter(polymorphic_ctype__model__in=sorted(kinds))
            elif name == "application-type":
                if not value or len(value) > 1024 or "\x00" in value:
                    raise ValidationError({key: "Use one nonempty application type of at most 1024 characters."})
                queryset = queryset.filter(resource_type=value)
            elif name == "application-types":
                application_types = csv_values(params, key, max_length=1024)
                queryset = queryset.filter(resource_type__in=application_types)
            elif name == "subtype":
                queryset = queryset.filter(subtype__iexact=value)
            elif name == "subtypes":
                condition = Q()
                for subtype in csv_values(params, key):
                    condition |= Q(subtype__iexact=subtype)
                queryset = queryset.filter(condition)
            elif name == "keyword":
                queryset = queryset.filter(Q(keywords__slug=value) | Q(keywords__name__iexact=value))
            elif name == "keywords":
                clause = Q()
                for keyword in csv_values(params, key):
                    clause |= Q(keywords__slug=keyword) | Q(keywords__name__iexact=keyword)
                queryset = queryset.filter(clause)
            elif name == "keyword-all":
                terms = {part.strip() for part in value.split(",")}
                if not terms or "" in terms or len(terms) > 20:
                    raise ValidationError({key: "Use one to twenty comma-separated keyword slugs or names."})
                for term in terms:
                    queryset = queryset.filter(Q(keywords__slug=term) | Q(keywords__name__iexact=term))
            elif name == "thesaurus-keyword":
                queryset = queryset.filter(tkeywords__about=value)
            elif name == "bbox":
                queryset = queryset.filter(self._bbox_query(value))
            elif name == "region":
                queryset = queryset.filter(regions__code=value)
            elif name == "regions":
                queryset = queryset.filter(regions__code__in=csv_values(params, key))
            elif name in {"published", "approved", "featured", "advertised"}:
                parsed = self._boolean(key, value)
                field = {"published": "is_published", "approved": "is_approved"}.get(name, name)
                queryset = queryset.filter(**{field: parsed})
            elif name == "favorite":
                if not request.user.is_authenticated:
                    queryset = queryset.none() if self._boolean(key, value) else queryset
                else:
                    from geonode.favorite.models import Favorite
                    content_type_models = set(
                        queryset.values_list("polymorphic_ctype__model", flat=True).distinct()
                    )
                    content_type_models.update(
                        queryset.exclude(resource_type__isnull=True)
                        .exclude(resource_type="")
                        .values_list("resource_type", flat=True).distinct()
                    )
                    favorite_ids = Favorite.objects.filter(
                        user=request.user, content_type__model__in=content_type_models,
                    ).values("object_id")
                    queryset = queryset.filter(pk__in=favorite_ids) if self._boolean(key, value) else queryset.exclude(pk__in=favorite_ids)
            elif name == "search":
                queryset = queryset.filter(
                    Q(title__icontains=value) | Q(abstract__icontains=value) | Q(purpose__icontains=value)
                )

        sort_fields = parse_sort_fields(params.get("sort"), default="-created")
        validated = []
        field_map = {"last-updated": "last_updated", "popular-count": "popular_count", "share-count": "share_count"}
        for requested in sort_fields:
            desc = requested.startswith("-")
            name = requested[1:] if desc else requested
            if name not in self.ordering_fields:
                raise ValidationError({"sort": f"Unsupported sort field: {name}."})
            validated.append(("-" if desc else "") + field_map.get(name, name))
        return queryset.order_by(*validated, "pk").distinct()

    @staticmethod
    def _bbox_query(value):
        try:
            west, south, east, north = map(float, value.split(","))
        except (TypeError, ValueError) as error:
            raise ValidationError({"filter[bbox]": "Use west,south,east,north in degrees."}) from error
        if not (-180 <= west <= 180 and -180 <= east <= 180 and -90 <= south < north <= 90) or west == east:
            raise ValidationError({"filter[bbox]": "Use a non-empty geographic bbox in degrees."})
        extents = [(west, south, east, north)] if west < east else [
            (west, south, 180, north), (-180, south, east, north)
        ]
        query = Q()
        for xmin, ymin, xmax, ymax in extents:
            if xmin < xmax:
                polygon = Polygon.from_bbox((xmin, ymin, xmax, ymax))
                polygon.srid = 4326
                query |= Q(ll_bbox_polygon__intersects=polygon)
        if not query:
            raise ValidationError({"filter[bbox]": "The bbox has zero width."})
        return query

    def serialize(self, request, instance):
        real = instance.get_real_instance()
        geometry = getattr(instance, "ll_bbox_polygon", None)
        if geometry is not None and hasattr(geometry, "geojson"):
            geometry = json.loads(geometry.geojson)
        group_profile = self._group_profile(instance)

        def identifier(resource_type, value):
            return {"type": resource_type, "id": str(value.pk)} if value is not None else None

        thumbnail_url = None
        if instance.thumbnail_url or instance.thumbnail_path:
            thumbnail_url = request.build_absolute_uri(
                reverse("veogeo_resources_v4:resource-thumbnail", kwargs={"pk": instance.pk})
            )

        attrs = {
            "uuid": str(instance.uuid), "resource-type": self._kind(instance), "subtype": getattr(real, "subtype", None),
            "application-type": instance.resource_type, "title": instance.title, "abstract": instance.abstract,
            "date": instance.date, "date-type": instance.date_type, "created": instance.created,
            "last-updated": instance.last_updated, "is-published": instance.is_published,
            "is-approved": instance.is_approved, "featured": instance.featured, "advertised": instance.advertised,
            "metadata-only": instance.metadata_only, "dirty-state": instance.dirty_state,
            "online": self._online(real), "thumbnail-url": thumbnail_url,
            "detail-url": instance.detail_url, "embed-url": getattr(real, "embed_url", None), "bbox": geometry,
            "language": instance.language,
            "srid": instance.srid, "temporal-extent-start": instance.temporal_extent_start,
            "temporal-extent-end": instance.temporal_extent_end,
            "attribution": instance.attribution, "alternate": getattr(real, "alternate", None),
            "raw-abstract": instance.raw_abstract,
            "doi": instance.doi, "edition": instance.edition, "purpose": instance.purpose,
            "maintenance-frequency": instance.maintenance_frequency,
            "constraints-other": instance.constraints_other,
            "supplemental-information": instance.supplemental_information,
            "data-quality-statement": instance.data_quality_statement,
            "popular-count": instance.popular_count, "share-count": instance.share_count,
            "rating": instance.rating, "processed": instance.processed, "state": instance.state,
            "source-type": instance.sourcetype, "metadata-uploaded-preserve": instance.metadata_uploaded_preserve,
            "extent": geometry,
        }
        subtype_fields = {
            "dataset": {"name": "name", "alternate": "alternate", "has-time": "has_time"},
            "document": {"name": "name", "mime-type": "mime_type", "extension": "extension"},
            "geoapp": {"name": "name"},
            "map": {"url-suffix": "urlsuffix", "featured-url": "featuredurl"},
        }
        for external, field in subtype_fields.get(attrs["resource-type"], {}).items():
            attrs[external] = getattr(real, field, None)
        # GeoNode's old resource projection exposed these metadata contact roles
        # directly. Keep them available in the canonical projection because the
        # MapStore detail and metadata editor render them without a second call.
        for role in (
            "poc", "metadata_author", "processor", "publisher", "custodian", "distributor",
            "resource_user", "resource_provider", "originator", "principal_investigator",
        ):
            attrs[role.replace("_", "-")] = [
                {
                    "pk": person.pk, "username": person.username, "first_name": person.first_name,
                    "last_name": person.last_name, "email": person.email,
                    "avatar": request.build_absolute_uri(avatar_url(person, 240)),
                }
                for person in (getattr(instance, role, None) or [])
            ]
        relationships = {
            "owner": {"data": identifier("users", instance.owner)},
            "category": {"data": identifier("categories", instance.category)},
            "group": {"data": identifier("groups", group_profile)},
            "keywords": {"data": [identifier("keywords", item) for item in instance.keywords.all()]},
            "thesaurus-keywords": {"data": [identifier("thesaurus-keywords", item) for item in instance.tkeywords.all()]},
            "regions": {"data": [identifier("regions", item) for item in instance.regions.all()]},
            "license": {"data": identifier("licenses", instance.license)},
            "restriction-code-type": {"data": identifier("restriction-code-types", instance.restriction_code_type)},
            "spatial-representation-type": {
                "data": identifier("spatial-representation-types", instance.spatial_representation_type)
            },
        }
        if "executions" in {name.strip() for name in request.query_params.get("include", "").split(",")}:
            executions = self._resource_executions(request, instance)
            relationships["executions"] = {
                "data": [{"type": "executions", "id": str(execution.exec_id)} for execution in executions]
            }
        # The catalogue needs the effective caller permissions to decide which
        # resource actions to show. This includes anonymous callers: visible
        # public resources can be viewed/downloaded without authentication.
        # Resource visibility is already enforced by get_queryset(), so these
        # are only the permissions for this returned resource and caller.
        attrs["permissions"] = permissions_registry.get_perms(
            instance=instance, user=request.user, use_cache=True,
        )
        attrs["perms"] = attrs["permissions"]
        attrs["favorite"] = self._is_favorite(request, instance) if request.user.is_authenticated else False
        # Keep the old download semantics while moving every GeoNode-owned
        # download link to the v4 asset route. Direct external source links stay
        # external and are still protected by the existing handler permission.
        attrs["download-urls"] = self._download_urls(request, instance, real)
        default_download_url = next(
            (item["url"] for item in attrs["download-urls"] if item.get("default")),
            getattr(real, "download_url", None),
        )
        if attrs["resource-type"] == "document":
            # The catalogue's media viewer consumes this field as an inline
            # preview source. Asset downloads are attachment ZIPs, so expose
            # the linked asset's inline v4 route here and keep the archive URL
            # in download-urls for explicit download actions.
            attrs["download-url"] = self._document_preview_url(request, real) or default_download_url
        else:
            attrs["download-url"] = default_download_url
        attrs["is-copyable"] = _resource_manager_for_projection(instance).user_can_copy(
            instance, user=request.user,
        )
        attrs["links"] = self._links(request, instance)
        attrs["link"] = request.build_absolute_uri(
            reverse("veogeo_resources_v4:resource-detail", kwargs={"pk": instance.pk})
        )
        selected = request.query_params.get("fields[resources]")
        preset = request.query_params.get("preset")
        if preset is not None:
            presets = {"bare": "title", "basic": "title,abstract,resource-type"}
            presets.update(getattr(settings, "VEOGEO_API_V4_RESOURCE_PRESETS", {}))
            if preset not in presets:
                raise ValidationError({"preset": "Unknown resource preset."})
            if selected is None:
                selected = presets[preset]
        if selected is not None:
            wanted = set(selected.split(",")) - {""}
            unknown = wanted - attrs.keys() - relationships.keys()
            # Subtype fields and authenticated-only attributes are valid on mixed collections.
            optional = {"permissions", "perms", "favorite", *(field for fields in subtype_fields.values() for field in fields)}
            if unknown - optional:
                raise ValidationError({"fields[resources]": "Unknown resource field."})
            attrs = {key: value for key, value in attrs.items() if key in wanted}
            relationships = {key: value for key, value in relationships.items() if key in wanted}
        detail_path = reverse("veogeo_resources_v4:resource-detail", kwargs={"pk": instance.pk})
        return {
            "type": "resources", "id": str(instance.pk), "attributes": attrs,
            "relationships": relationships,
            "links": {"self": request.build_absolute_uri(detail_path)},
        }

    @staticmethod
    def included(request, instances):
        requested = request.query_params.get("include", "")
        if not requested:
            return []
        names = [name.strip() for name in requested.split(",")]
        allowed = {
            "owner", "category", "group", "keywords", "thesaurus-keywords", "regions", "license",
            "restriction-code-type", "spatial-representation-type", "executions",
        }
        if any(not name or name not in allowed for name in names):
            raise ValidationError({"include": "Use a comma-separated list of direct resource relationships."})

        def group_logo_url(group):
            if not group.logo:
                return None
            try:
                return request.build_absolute_uri(group.logo.url)
            except Exception:
                # A broken optional logo must not make the resource unreadable.
                return None

        def related(kind, obj):
            if obj is None:
                return None
            attrs = {
                "users": lambda value: {
                    "username": value.username, "first-name": value.first_name, "last-name": value.last_name,
                    "full-name": value.get_full_name() or value.username,
                    "avatar-url": request.build_absolute_uri(avatar_url(value, 240)),
                    "profile-url": value.get_absolute_url(),
                },
                "categories": lambda value: {
                    "identifier": value.identifier, "name": value.gn_description or value.identifier,
                    "description": value.description,
                    "gn-description": value.gn_description, "is-choice": value.is_choice,
                },
                "groups": lambda value: {
                    "title": value.title, "slug": value.slug, "description": value.description,
                    "email": value.email, "access": value.access,
                    "logo-url": group_logo_url(value),
                },
                "keywords": lambda value: {
                    "name": value.name, "slug": value.slug, "description": getattr(value, "description", ""),
                },
                "thesaurus-keywords": lambda value: {
                    "name": value.alt_label, "slug": value.about, "uri": value.about,
                },
                "regions": lambda value: {"code": value.code, "name": value.name},
                "licenses": lambda value: {"identifier": value.identifier, "name": value.name, "url": value.url},
                "restriction-code-types": lambda value: {"identifier": value.identifier, "label": str(value)},
                "spatial-representation-types": lambda value: {"identifier": value.identifier, "label": str(value)},
                "executions": lambda value: {
                    "user": value.user.username if value.user_id else None,
                    "status": value.status,
                    "function-name": value.func_name,
                    "created": value.created,
                    "finished": value.finished,
                    "last-updated": value.last_updated,
                    "input-parameters": value.input_params,
                    "output-parameters": value.output_params,
                    "resource-id": value.geonode_resource_id,
                    "step": value.step,
                    "log": value.log,
                    "name": value.name,
                    "action": value.action,
                    "tasks": value.tasks,
                    "status-url": request.build_absolute_uri(
                        reverse("veogeo_executions_v4:execution-status", kwargs={"pk": value.exec_id})
                    ),
                },
            }
            identifier = obj.exec_id if kind == "executions" else obj.pk
            return {"type": kind, "id": str(identifier), "attributes": attrs[kind](obj)}

        def resource_identifier(kind, obj):
            return obj.exec_id if kind == "executions" else obj.pk

        values = []
        seen = set()
        for instance in instances:
            group = ResourceView._group_profile(instance)
            candidates = {
                "owner": ("users", [instance.owner] if instance.owner_id else []),
                "category": ("categories", [instance.category] if instance.category_id else []),
                "group": ("groups", [group] if group else []),
                "keywords": ("keywords", list(instance.keywords.all())),
                "thesaurus-keywords": ("thesaurus-keywords", list(instance.tkeywords.all())),
                "regions": ("regions", list(instance.regions.all())),
                "license": ("licenses", [instance.license] if instance.license_id else []),
                "restriction-code-type": (
                    "restriction-code-types",
                    [instance.restriction_code_type] if instance.restriction_code_type_id else [],
                ),
                "spatial-representation-type": (
                    "spatial-representation-types", [instance.spatial_representation_type]
                    if instance.spatial_representation_type_id else []
                ),
                "executions": (
                    "executions", ResourceView._resource_executions(request, instance) if "executions" in names else []
                ),
            }
            for name in names:
                kind, objects = candidates[name]
                for obj in objects:
                    key = (kind, str(resource_identifier(kind, obj)))
                    if key not in seen:
                        values.append(related(kind, obj))
                        seen.add(key)
        return values

    @staticmethod
    def _resource_executions(request, instance):
        if not getattr(request.user, "is_authenticated", False):
            return []
        return list(
            ExecutionRequest.objects.filter(user=request.user)
            .exclude(status=ExecutionRequest.STATUS_FINISHED)
            .filter(
                Q(geonode_resource=instance)
                | Q(input_params__uuid=str(instance.uuid))
                | Q(output_params__output__uuid=str(instance.uuid))
            )
            .select_related("user")
            .order_by("-created")
        )

    @staticmethod
    def _links(request, instance):
        result = []
        for link in Link.objects.filter(resource=instance).select_related("asset", "asset__polymorphic_ctype").order_by("pk"):
            url = link.url
            if link.asset_id:
                try:
                    url = request.build_absolute_uri(
                        reverse("veogeo_assets_v4:asset-link", kwargs={"pk": link.asset_id})
                    )
                except NoReverseMatch:
                    pass
            elif link.name == "Thumbnail" and (instance.thumbnail_url or instance.thumbnail_path):
                # GeoNode's saved Link row still points to the legacy v2
                # thumbnail URL. Publish the canonical v4 route instead.
                try:
                    url = request.build_absolute_uri(
                        reverse("veogeo_resources_v4:resource-thumbnail", kwargs={"pk": instance.pk})
                    )
                except NoReverseMatch:
                    pass
            result.append({
                "name": link.name, "link_type": link.link_type, "extension": link.extension,
                "mime": link.mime, "url": url,
            })
        return result

    @staticmethod
    def _download_urls(request, instance, real):
        result = []
        try:
            default_handler = get_default_dataset_download_handler()
            if default_handler and getattr(real, "resource_type", None) == "dataset":
                handler = default_handler(request, real.alternate)
                if handler.download_url:
                    result.append({"url": handler.download_url, "ajax_safe": handler.is_ajax_safe, "default": True})
            for handler_class in get_download_handlers():
                if getattr(real, "resource_type", None) != "dataset":
                    break
                handler = handler_class(request, real.alternate)
                if handler.download_url:
                    result.append({"url": handler.download_url, "ajax_safe": handler.is_ajax_safe, "default": False})
        except Exception:
            logger.exception("Could not build dataset download links for resource %s", instance.pk)
        asset = get_default_asset(real)
        if asset is not None:
            handler = asset_handler_registry.get_handler(asset)
            if handler:
                try:
                    url = request.build_absolute_uri(reverse("veogeo_assets_v4:asset-download", kwargs={"pk": asset.pk}))
                except NoReverseMatch:
                    url = handler.create_download_url(asset)
                result.append({"url": url, "ajax_safe": False, "default": not result})
        return result

    @staticmethod
    def _document_preview_url(request, real):
        asset = get_default_asset(real)
        if asset is not None:
            try:
                return request.build_absolute_uri(
                    reverse("veogeo_assets_v4:asset-link", kwargs={"pk": asset.pk})
                )
            except NoReverseMatch:
                logger.warning("The v4 inline asset route is unavailable for document asset %s", asset.pk)
        return getattr(real, "href", None)

    @staticmethod
    def _is_favorite(request, instance):
        from geonode.favorite.models import Favorite
        return Favorite.objects.filter(
            user=request.user, object_id=instance.pk,
            content_type__model__in=ResourceFavoriteView._content_type_models(instance),
        ).exists()

    @staticmethod
    def _boolean(key, value):
        return parse_boolean(value, key=key)

    @extend_schema(parameters=[
        OpenApiParameter(
            "fields[resources]",
            str,
            description="Comma-separated resource attributes and relationships to include.",
        ),
        OpenApiParameter(
            "preset",
            str,
            description="Named resource field preset; the deployment may configure additional presets.",
        ),
        OpenApiParameter(
            "include",
            str,
            description=(
                "Comma-separated direct resource relationships to return in the JSON:API included array. "
                "The executions relationship contains only the authenticated caller's unfinished requests."
            ),
        ),
    ])
    def get(self, request, pk=None):
        queryset = self.filter_queryset(request, detail=pk is not None)
        if pk is not None:
            try:
                instance = queryset.get(_resource_identifier_query(pk))
            except (ResourceBase.DoesNotExist, ValueError) as error:
                raise Http404 from error
            data = {"jsonapi": {"version": "1.1"}, "data": self.serialize(request, instance)}
            included = self.included(request, [instance])
            if included:
                data["included"] = included
            return Response(data)
        page, size = parse_page(request.query_params, default_size=PAGE_SIZE)
        total = queryset.count()
        items = list(queryset[(page - 1) * size:page * size])
        pages = max(1, (total + size - 1) // size)
        base = {key: value for key, value in request.query_params.items() if key not in {"page[number]", "page[size]"}}
        def link(number):
            query = urlencode({**base, "page[number]": number, "page[size]": size})
            return request.build_absolute_uri(request.path + "?" + query)
        links = {"self": request.build_absolute_uri(), "first": link(1), "last": link(pages),
                 "prev": link(page - 1) if page > 1 else None, "next": link(page + 1) if page < pages else None}
        body = {"jsonapi": {"version": "1.1"}, "links": links,
                "data": [self.serialize(request, item) for item in items],
                "meta": {"page": {"number": page, "size": size, "total": total, "pages": pages}}}
        included = self.included(request, items)
        if included:
            body["included"] = included
        return Response(body)

    def _writable_resource(self, request, pk, permission, *, check_site=True):
        try:
            resource = self.get_queryset(request, detail=True).get(_resource_identifier_query(pk))
        except (ResourceBase.DoesNotExist, ValueError) as error:
            raise Http404 from error
        if not permissions_registry.user_has_perm(
            request.user, resource.get_self_resource(), permission, include_virtual=True
        ):
            raise PermissionDenied(f"Missing permission: {permission}.")

        if check_site:
            self._check_write_site()
        return resource

    @staticmethod
    def _check_write_site():
        config = Configuration.load()
        if config.read_only or config.maintenance:
            raise PermissionDenied("GeoNode is in read-only or maintenance mode.")

    @staticmethod
    def _metadata_payload(body, resource, *, partial, user):
        data = body.get("data") if isinstance(body, dict) else None
        if not isinstance(data, dict) or data.get("type") != "resources" or str(data.get("id")) != str(resource.pk):
            raise ValidationError({"data": "Send the matching JSON:API resource object."})
        attrs = data.get("attributes", {})
        if not isinstance(attrs, dict):
            raise ValidationError({"data.attributes": "Must be an object."})
        relationships = data.get("relationships", {})
        if not isinstance(relationships, dict) or set(relationships) - {"group"}:
            raise ValidationError({"data.relationships": "Only the group relationship is writable here."})
        writable = ResourceView.metadata_fields
        unknown = set(attrs) - set(writable) - {"extent"}
        if unknown:
            raise ValidationError(
                {f"attributes.{field}": "This field is read-only or requires a dedicated action." for field in sorted(unknown)}
            )
        if not partial and not {"title", "abstract"}.issubset(attrs):
            raise ValidationError({"attributes": "PUT requires title and abstract."})
        converted = {}
        datetime_fields = {"date", "temporal-extent-start", "temporal-extent-end"}
        for external, value in attrs.items():
            if external == "extent":
                if value is not None and (
                    not isinstance(value, dict) or set(value) != {"srid", "coords"}
                    or not isinstance(value["srid"], str) or not value["srid"]
                    or not isinstance(value["coords"], (list, tuple)) or len(value["coords"]) != 4
                    or any(type(coordinate) not in {int, float} or not math.isfinite(coordinate) for coordinate in value["coords"])
                    or value["coords"][0] >= value["coords"][2] or value["coords"][1] >= value["coords"][3]
                ):
                    raise ValidationError({
                        "attributes.extent": (
                            "Use null or {srid, coords:[xmin,ymin,xmax,ymax]} "
                            "with finite coordinates and positive area."
                        ),
                    })
                converted["__extent__"] = value
                continue
            if external in ResourceView.boolean_fields and type(value) is not bool:
                raise ValidationError({f"attributes.{external}": "Must be a boolean."})
            if external in datetime_fields and value is not None:
                if not isinstance(value, str) or parse_datetime(value) is None:
                    raise ValidationError({f"attributes.{external}": "Use an ISO 8601 date-time or null."})
                value = parse_datetime(value)
            elif external not in ResourceView.boolean_fields and value is not None and not isinstance(value, str):
                raise ValidationError({f"attributes.{external}": "Must be a string or null."})
            converted[writable[external]] = value
        if "group" in relationships:
            relation = relationships["group"]
            if not isinstance(relation, dict) or set(relation) != {"data"}:
                raise ValidationError({"data.relationships.group": "Use one JSON:API data relationship."})
            group_data = relation.get("data") if isinstance(relation, dict) else None
            if group_data is None:
                converted["group_id"] = None
            elif (
                not isinstance(group_data, dict) or group_data.get("type") != "groups"
                or not str(group_data.get("id", "")).isascii() or not str(group_data.get("id", "")).isdecimal()
                or len(str(group_data.get("id", ""))) > 18
            ):
                raise ValidationError({"data.relationships.group": "Use null or a group resource identifier."})
            else:
                from geonode.groups.models import GroupProfile

                try:
                    profiles = GroupProfile.objects.all()
                    if not user.is_superuser:
                        profiles = profiles.filter(Q(groupmember__user=user) | ~Q(access="private")).distinct()
                    converted["group_id"] = profiles.get(pk=int(group_data["id"])).group_id
                except GroupProfile.DoesNotExist as error:
                    raise ValidationError({"data.relationships.group": "Unknown or inaccessible group identifier."}) from error
        if not converted:
            raise ValidationError({"attributes": "Provide at least one writable attribute."})
        return converted

    def patch(self, request, pk):
        return self._update(request, pk, partial=True)

    def put(self, request, pk):
        return self._update(request, pk, partial=False)

    def _update(self, request, pk, *, partial):
        resource = self._writable_resource(request, pk, "view_resourcebase")
        changes = self._metadata_payload(request.data, resource, partial=partial, user=request.user)
        self._check_metadata_permissions(request, resource, changes)
        self._check_write_site()
        updated = self._apply_metadata(request, resource, changes)
        return Response({"jsonapi": {"version": "1.1"}, "data": self.serialize(request, updated)})

    @staticmethod
    def _check_metadata_permissions(request, resource, changes):
        field_permissions = {
            "is_published": "publish_resourcebase", "is_approved": "approve_resourcebase",
            "featured": "feature_resourcebase", "advertised": "change_resourcebase",
            "metadata_uploaded_preserve": "change_resourcebase", "group_id": "change_resourcebase",
            "__extent__": "change_resourcebase",
        }
        metadata_fields = set(changes) - set(field_permissions)
        required_permissions = {field_permissions[field] for field in changes if field in field_permissions}
        if metadata_fields:
            required_permissions.add("change_resourcebase_metadata")
        for permission in required_permissions:
            if not permissions_registry.user_has_perm(
                request.user, resource.get_self_resource(), permission, include_virtual=True
            ):
                raise PermissionDenied(f"Missing permission: {permission}.")

    @staticmethod
    def _validate_metadata(resource, changes):
        for field, value in changes.items():
            setattr(resource, field, value)
        # GeoNode installations can contain legacy choice values produced by
        # older import paths. A PATCH must validate fields being changed
        # without rejecting it because an unrelated, untouched field has an
        # old value that is no longer in the current choices.
        exclude = [field.name for field in resource._meta.concrete_fields if field.name not in changes]
        try:
            resource.full_clean(exclude=exclude)
        except DjangoValidationError as error:
            raise ValidationError(error.message_dict if hasattr(error, "message_dict") else error.messages) from error

    def _apply_metadata(self, request, resource, changes):
        with transaction.atomic(), metadata_tracker(request.user, resource=resource):
            changes = dict(changes)
            extent = changes.pop("__extent__", ...)
            self._validate_metadata(resource, changes) if changes else None
            if extent is not ...:
                if extent is None:
                    resource.bbox_polygon = None
                    resource.ll_bbox_polygon = None
                    resource.save(update_fields=["bbox_polygon", "ll_bbox_polygon"])
                else:
                    resource.set_bbox_polygon(extent["coords"], extent["srid"])
            if changes:
                resource.save()
            return resource_manager_registry.get_for_instance(resource).update(
                resource.uuid, instance=resource, notify=True, user=request.user
            )

    def delete(self, request, pk):
        resource = self._writable_resource(request, pk, "delete_resourcebase")
        self._delete_resource(resource)
        return Response(status=204)

    @staticmethod
    def _delete_resource(resource):
        deleted = resource_manager_registry.get_for_instance(resource).delete(resource.uuid, instance=resource)
        if not deleted:
            raise ValidationError({"detail": "GeoNode could not delete this resource."})

    def _create_permission(self, request):
        if not request.user.is_authenticated or not request.user.has_perm("base.add_resourcebase"):
            raise PermissionDenied("Missing permission: base.add_resourcebase.")
        self._check_write_site()

    def post(self, request, pk=None):
        if pk is not None:
            raise Http404
        self._create_permission(request)

        body = request.data
        data = body.get("data") if isinstance(body, dict) else None
        if not isinstance(data, dict) or data.get("type") != "resources" or "id" in data:
            raise ValidationError({"data": "Send a new JSON:API resources object without an ID."})
        attributes = data.get("attributes", {})
        if not isinstance(attributes, dict):
            raise ValidationError({"data.attributes": "Must be an object."})
        if set(data) - {"type", "attributes"}:
            raise ValidationError({"data": "Use only type and attributes on resource creation."})
        if self.resource_kind == "geoapp":
            from .subtype import create_geoapp

            return create_geoapp(request, attributes)

        defaults = self._map_defaults(request, attributes)
        with transaction.atomic():
            data = self._enqueue_map(request, defaults)
        return Response({"jsonapi": {"version": "1.1"}, "data": data}, status=202)

    def _map_defaults(self, request, attributes):
        if not isinstance(attributes, dict):
            raise ValidationError({"data.attributes": "Must be an object."})
        allowed = {"resource-type", "title", "abstract"}
        if set(attributes) - allowed:
            raise ValidationError({"data.attributes": "Map creation accepts resource-type, title, and abstract only."})
        requested_type = attributes.get("resource-type", self.resource_kind)
        if self.resource_kind and requested_type != self.resource_kind:
            raise ValidationError({"data.attributes.resource-type": "Resource type does not match the collection."})
        if requested_type != "map":
            raise ValidationError({"data.attributes.resource-type": "This creation action currently supports maps only."})
        title = attributes.get("title")
        max_length = ResourceBase._meta.get_field("title").max_length
        if not isinstance(title, str) or not title.strip() or len(title.strip()) > max_length:
            raise ValidationError({"data.attributes.title": f"Use a non-empty title of at most {max_length} characters."})
        abstract = attributes.get("abstract", "")
        if not isinstance(abstract, str):
            raise ValidationError({"data.attributes.abstract": "Must be a string."})

        return {"owner": request.user.username, "title": title.strip(), "abstract": abstract}

    @staticmethod
    def _enqueue_map(request, defaults):
        from geonode.resource.api.tasks import resouce_service_dispatcher
        from geonode.resource.models import ExecutionRequest

        execution = ExecutionRequest.objects.create(
            user=request.user, func_name="create", action="create",
            input_params={"uuid": str(uuid4()), "resource_type": "map", "defaults": repr(defaults)},
        )
        execution_id = str(execution.exec_id)

        def dispatch():
            try:
                resouce_service_dispatcher.apply_async(args=(execution_id,), expires=600)
            except Exception:
                logger.exception("Could not dispatch map creation %s", execution_id)
                ExecutionRequest.objects.filter(exec_id=execution_id, status=ExecutionRequest.STATUS_READY).update(
                    status=ExecutionRequest.STATUS_FAILED, finished=timezone.now(), log="Could not enqueue map creation."
                )

        transaction.on_commit(dispatch, robust=True)
        status_url = reverse("veogeo_executions_v4:execution-status", kwargs={"pk": execution_id})
        return {
            "type": "executions", "id": execution_id,
            "attributes": {"status": execution.status, "status-url": request.build_absolute_uri(status_url)},
        }


class ResourceCopyView(JSONAPIErrorMixin, APIView):
    permission_classes = [IsAuthenticated]
    renderer_classes = [JSONAPIRenderer]

    def post(self, request, pk):
        from geonode.resource.api.tasks import resouce_service_dispatcher
        from geonode.resource.models import ExecutionRequest

        resource = ResourceView()._writable_resource(request, pk, "view_resourcebase")
        manager = resource_manager_registry.get_for_instance(resource)
        if not manager.user_can_copy(resource, user=request.user):
            raise PermissionDenied("This resource cannot be copied by the caller.")
        if ResourceView._kind(resource) in {"dataset", "document"} and not permissions_registry.user_has_perm(
            request.user, resource.get_self_resource(), "download_resourcebase", include_virtual=True
        ):
            raise PermissionDenied("Copying this resource requires download permission.")
        body = request.data
        if not isinstance(body, dict) or set(body) - {"title"}:
            raise ValidationError({"title": "Only an optional title is accepted."})
        defaults = {}
        if "title" in body:
            title = body["title"]
            limit = ResourceBase._meta.get_field("title").max_length
            if not isinstance(title, str) or not title.strip() or len(title.strip()) > limit:
                raise ValidationError({"title": f"Use a non-empty title of at most {limit} characters."})
            defaults["title"] = title.strip()
        handler_info = resource.resourcehandlerinfo_set.order_by("pk").first()
        if handler_info is not None:
            from .imports import queue_handler_copy

            title = defaults.get("title", f"Copy of {resource.title}"[:ResourceBase._meta.get_field("title").max_length])
            return queue_handler_copy(request, resource, handler_info, title)

        with transaction.atomic():
            execution = ExecutionRequest.objects.create(
                user=request.user, func_name="copy", geonode_resource=resource, action="copy",
                input_params={"instance": resource.pk, "owner": request.user.username, "defaults": repr(defaults)},
            )
            execution_id = str(execution.exec_id)
            transaction.on_commit(lambda: resouce_service_dispatcher.apply_async(args=(execution_id,), expiration=30))
        return Response({
            "jsonapi": {"version": "1.1"},
            "data": {"type": "executions", "id": execution_id, "attributes": {"status": execution.status}},
        }, status=202)


class ResourceThumbnailView(JSONAPIErrorMixin, APIView):
    """Replace a resource thumbnail from an uploaded image, data URI, or URL."""

    # GET is guarded by the same public resource visibility check used by the
    # catalogue projection. PUT/DELETE enforce their own write permissions.
    permission_classes = [AllowAny]
    parser_classes = [JSONAPIParser, JSONParser, MultiPartParser, FormParser]
    renderer_classes = [JSONAPIRenderer]
    http_method_names = ["get", "head", "put", "delete", "options"]
    max_thumbnail_bytes = 1_000_000

    @classmethod
    def _validate_image(cls, content):
        if not content or len(content) > cls.max_thumbnail_bytes:
            raise ValidationError({"file": "Thumbnail must contain an image no larger than 1 MB."})
        try:
            with Image.open(io.BytesIO(content)) as image:
                if image.format not in {"PNG", "JPEG"}:
                    raise ValidationError({"file": "Thumbnail must be a PNG or JPEG image."})
                image.verify()
        except (UnidentifiedImageError, Image.DecompressionBombError, OSError, ValueError) as error:
            raise ValidationError({"file": "The uploaded thumbnail is not a valid PNG or JPEG image."}) from error
        return content

    def get(self, request, pk):
        validate_query_parameters(request.query_params)
        resource = ResourceView()._writable_resource(request, pk, "view_resourcebase", check_site=False)
        if not resource.thumbnail_url and not resource.thumbnail_path:
            raise Http404("This resource has no thumbnail.")
        if not resource.thumbnail_path:
            thumbnail_url = resource.thumbnail_url
            parsed = urlparse(thumbnail_url)
            if not parsed.scheme and not parsed.netloc and thumbnail_url.startswith("/") and not thumbnail_url.startswith("//"):
                thumbnail_url = request.build_absolute_uri(thumbnail_url)
                parsed = urlparse(thumbnail_url)
            try:
                URLValidator(schemes=["http", "https"])(thumbnail_url)
            except DjangoValidationError as error:
                raise Http404("The resource thumbnail URL is invalid.") from error
            if parsed.username is not None or parsed.password is not None:
                raise Http404("The resource thumbnail URL is invalid.")
            response = HttpResponseRedirect(thumbnail_url)
            response["X-Content-Type-Options"] = "nosniff"
            response["Cache-Control"] = "private, no-cache"
            patch_vary_headers(response, ("Cookie", "Authorization"))
            return response
        try:
            # thumbnail_path is a key in GeoNode's configured media storage.
            # The legacy StorageManager only reads the local filesystem in
            # some deployments; storage_access resolves the same media alias
            # used when GeoNode writes thumbnails (including Cloud Storage).
            ref = StorageRef("media", resource.thumbnail_path)
            image = storage_access.open(ref, "rb")
            with Image.open(image) as opened:
                if opened.format not in {"PNG", "JPEG"}:
                    raise Http404("The resource thumbnail format is unsupported.")
                content_type = "image/jpeg" if opened.format == "JPEG" else "image/png"
            image.seek(0)
        except Exception as error:
            if isinstance(error, Http404):
                raise
            if isinstance(error, (InvalidStorageRef, StorageObjectNotFound, ValueError)):
                raise Http404("The resource thumbnail is unavailable.") from error
            raise Http404("The resource thumbnail is unavailable.") from error
        response = FileResponse(image, content_type=content_type)
        response["X-Content-Type-Options"] = "nosniff"
        response["Cache-Control"] = "private, no-cache"
        patch_vary_headers(response, ("Cookie", "Authorization"))
        return response

    def put(self, request, pk):
        resource = ResourceView()._writable_resource(request, pk, "change_resourcebase")
        file_data = request.data.get("file") if hasattr(request.data, "get") else None
        if not file_data:
            raise ValidationError({"file": "This field is required."})

        if isinstance(file_data, str):
            if file_data.startswith("data:image/"):
                header, separator, encoded = file_data.partition(",")
                declared_format = header.partition("image/")[2].partition(";")[0].lower()
                if not separator or not header.endswith(";base64") or declared_format not in {"png", "jpeg", "jpg"}:
                    raise ValidationError({"file": "Use a PNG or JPEG base64 data URI."})
                try:
                    if len(encoded) > 4 * ((self.max_thumbnail_bytes + 2) // 3):
                        raise ValidationError({"file": "Thumbnail must not exceed 1 MB."})
                    content = base64.b64decode(encoded + "=" * (-len(encoded) % 4), validate=True)
                except (binascii.Error, ValueError) as error:
                    raise ValidationError({"file": "The thumbnail data is not valid base64."}) from error
                self._validate_image(content)
                with Image.open(io.BytesIO(content)) as image:
                    if declared_format == "jpg":
                        declared_format = "jpeg"
                    if image.format.lower() != declared_format:
                        raise ValidationError({"file": "The data URI format does not match the image."})
            else:
                try:
                    URLValidator(schemes=["http", "https"])(file_data)
                except DjangoValidationError as error:
                    raise ValidationError({"file": "Provide an uploaded image, PNG/JPEG data URI, or HTTP(S) image URL."}) from error
                extension = urlparse(file_data).path.rsplit(".", 1)[-1].lower()
                if extension not in {"png", "jpeg", "jpg"}:
                    raise ValidationError({"file": "The URL must point to a PNG or JPEG image."})
                resource.thumbnail_url = file_data
                resource.save(update_fields=["thumbnail_url"])
                return Response({"jsonapi": {"version": "1.1"}, "data": ResourceView().serialize(request, resource)})
        else:
            if not hasattr(file_data, "read"):
                raise ValidationError({"file": "Provide an uploaded file or a string."})
            if file_data.size > self.max_thumbnail_bytes:
                raise ValidationError({"file": "Thumbnail must not exceed 1 MB."})
            content = self._validate_image(file_data.read())

        if not resource_manager_registry.get_for_instance(resource).set_thumbnail(
            resource.uuid, instance=resource, thumbnail=content
        ):
            raise APIException("GeoNode could not store the thumbnail.")
        resource.refresh_from_db(fields=["thumbnail_url"])
        return Response({"jsonapi": {"version": "1.1"}, "data": ResourceView().serialize(request, resource)})

    def delete(self, request, pk):
        resource = ResourceView()._writable_resource(request, pk, "change_resourcebase")
        thumbnail_path = resource.thumbnail_path
        with transaction.atomic():
            resource.thumbnail_url = None
            resource.thumbnail_path = None
            resource.save(update_fields=["thumbnail_url", "thumbnail_path"])
            Link.objects.filter(resource=resource, name="Thumbnail").delete()
            if thumbnail_path:
                transaction.on_commit(
                    lambda: storage_access.delete(StorageRef("media", thumbnail_path))
                )
        return Response(status=204)


class LinkedResourcesView(JSONAPIErrorMixin, APIView):
    """Read and mutate outgoing resource links using canonical resource IDs."""

    permission_classes = [AllowAny]
    renderer_classes = [JSONAPIRenderer]

    def _source(self, request, pk, permission):
        try:
            source = ResourceView().get_queryset(request, detail=True).get(_resource_identifier_query(pk))
        except (ResourceBase.DoesNotExist, ValueError) as error:
            raise Http404 from error
        if not permissions_registry.user_has_perm(
            request.user, source.get_self_resource(), permission, include_virtual=True
        ):
            raise PermissionDenied(f"Missing permission: {permission}.")
        if permission != "view_resourcebase":

            config = Configuration.load()
            if config.read_only or config.maintenance:
                raise PermissionDenied("GeoNode is in read-only or maintenance mode.")
        return source

    @extend_schema(parameters=[
        *filter_parameters(FILTERS | {"direction"}, {
            **RESOURCE_FILTER_DESCRIPTIONS,
            "direction": "Relationship direction: outgoing (default) or incoming.",
        }),
        sort_parameter(ResourceView.ordering_fields, default="-created"),
        *pagination_parameters(),
        OpenApiParameter("fields[resources]", str, description="Comma-separated resource attributes and relationships to include."),
        OpenApiParameter("preset", str, description="Named resource field preset."),
    ])
    def get(self, request, pk):
        source = self._source(request, pk, "view_resourcebase")
        direction = request.query_params.get("filter[direction]", "outgoing")
        if direction not in {"outgoing", "incoming"}:
            raise ValidationError({"filter[direction]": "Use outgoing or incoming."})
        incoming = direction == "incoming"
        links = source.get_real_instance().get_linked_resources(as_target=incoming)
        field = "source_id" if incoming else "target_id"
        linked_ids = links.values(field) if hasattr(links, "values") else [getattr(link, field) for link in links]
        view = ResourceView()
        visible = view.filter_queryset(request, ignore_filters={"direction"}).filter(pk__in=linked_ids)
        number, size = parse_page(request.query_params, default_size=PAGE_SIZE)
        total = visible.count()
        items = list(visible[(number - 1) * size:number * size])
        pages = max(1, (total + size - 1) // size)
        base = {
            key: value for key, value in request.query_params.items()
            if key not in {"page[number]", "page[size]"}
        }

        def page_link(page):
            return request.build_absolute_uri(request.path + "?" + urlencode({
                **base, "page[number]": page, "page[size]": size,
            }))

        return Response({
            "jsonapi": {"version": "1.1"},
            "links": {
                "self": request.build_absolute_uri(), "first": page_link(1), "last": page_link(pages),
                "prev": page_link(number - 1) if number > 1 else None,
                "next": page_link(number + 1) if number < pages else None,
            },
            "data": [view.serialize(request, item) for item in items],
            "meta": {"page": {"number": number, "size": size, "total": total, "pages": pages}},
        })

    def _change(self, request, pk, *, remove):
        source = self._source(request, pk, "change_resourcebase")
        body = request.data
        target_ids = body.get("data") if isinstance(body, dict) else None
        if not isinstance(target_ids, list) or any(
            isinstance(item, bool) or not isinstance(item, (str, int)) for item in target_ids
        ):
            raise ValidationError({"data": "Provide an array of resource IDs."})
        normalized = [str(item) for item in target_ids]
        if len(normalized) != len(set(normalized)):
            raise ValidationError({"data": "Resource IDs must be unique."})
        if str(source.pk) in normalized or str(source.uuid) in normalized:
            raise ValidationError({"data": "A resource cannot be linked to itself."})

        query = Q()
        for target_id in normalized:
            try:
                query |= _resource_identifier_query(target_id)
            except ValueError as error:
                raise ValidationError({"data": f"Invalid resource ID: {target_id}."}) from error
        targets = list(ResourceView().get_queryset(request).filter(query)) if normalized else []
        found = {str(item.pk) for item in targets} | {str(item.uuid) for item in targets}
        missing = [item for item in normalized if item not in found]
        if missing:
            raise ValidationError({"data": "Every target must exist and be visible to the caller."})

        with transaction.atomic():
            # The upstream model has no unique constraint; serialize v4 link writes per source.
            ResourceBase.objects.non_polymorphic().select_for_update().get(pk=source.pk)
            for target in targets:
                link = LinkedResource.objects.filter(source=source, target=target, internal=False)
                if remove:
                    link.delete()
                else:
                    LinkedResource.objects.get_or_create(source=source, target=target, internal=False)
        return Response({
            "jsonapi": {"version": "1.1"},
            "meta": {"linked-resource-ids": [str(item.pk) for item in targets]},
        })

    def post(self, request, pk):
        return self._change(request, pk, remove=False)

    def delete(self, request, pk):
        return self._change(request, pk, remove=True)


class DatasetBboxRecalculationView(JSONAPIErrorMixin, APIView):
    """Recalculate a dataset's stored extent using its registered GeoNode manager."""

    permission_classes = [IsAuthenticated]
    renderer_classes = [JSONAPIRenderer]
    http_method_names = ["put", "options"]

    def put(self, request, pk):
        dataset = ResourceView()._writable_resource(request, pk, "change_resourcebase").get_real_instance()
        from geonode.layers.models import Dataset

        if not isinstance(dataset, Dataset):
            raise Http404
        body = request.data
        if not isinstance(body, dict) or set(body) - {"bbox"}:
            raise ValidationError({"bbox": "Only an optional bbox override is accepted."})
        force_bbox = body.get("bbox")
        if force_bbox is not None:
            if (
                not isinstance(force_bbox, (list, tuple))
                or len(force_bbox) != 4
                or any(
                    type(value) not in {int, float} or abs(value) > 1e15 or not math.isfinite(value)
                    for value in force_bbox
                )
                or force_bbox[0] >= force_bbox[2]
                or force_bbox[1] >= force_bbox[3]
            ):
                raise ValidationError({"bbox": "Provide four finite coordinates [xmin, ymin, xmax, ymax] with positive area."})
            force_bbox = list(force_bbox)
        success = dataset.recalc_bbox_on_geoserver(force_bbox=force_bbox)
        if not success:
            return Response({"jsonapi": {"version": "1.1"}, "errors": [{
                "status": "502", "title": "Bounding box recalculation failed",
                "detail": "GeoServer did not return a valid dataset extent.",
            }]}, status=502)
        dataset.refresh_from_db()
        return Response({
            "jsonapi": {"version": "1.1"},
            "data": ResourceView().serialize(request, dataset),
        })


class ResourceAssetsView(JSONAPIErrorMixin, APIView):
    """List, upload, and unlink assets attached to a GeoNode resource."""

    permission_classes = [AllowAny]
    parser_classes = [MultiPartParser, FormParser]
    renderer_classes = [JSONAPIRenderer]

    @staticmethod
    def _resource(request, pk, permission=None):
        try:
            resource = ResourceView().get_queryset(request, detail=True).get(_resource_identifier_query(pk))
        except (ResourceBase.DoesNotExist, ValueError) as error:
            raise Http404 from error
        if permission and not permissions_registry.user_has_perm(
            request.user, resource.get_self_resource(), permission, include_virtual=True
        ):
            raise PermissionDenied(f"Missing permission: {permission}.")
        return resource

    @staticmethod
    def _serialize(request, resource, link):
        asset = link.asset.get_real_instance()
        handler = asset_handler_registry.get_handler(asset)
        can_download = permissions_registry.user_has_perm(
            request.user, resource.get_self_resource(), "download_resourcebase", include_virtual=True
        )
        download_url = None
        if handler and can_download:
            try:
                path = reverse("veogeo_assets_v4:asset-download", kwargs={"pk": asset.pk})
            except NoReverseMatch:
                # The standalone assets plugin is optional.
                pass
            else:
                download_url = request.build_absolute_uri(path)
        return {
            "type": "assets",
            "id": str(asset.pk),
            "attributes": {
                "title": asset.title,
                "description": asset.description,
                "type": asset.type,
                "created": asset.created,
                "deletable": is_asset_deletable(asset),
                "download-url": download_url,
                "link": link.url,
            },
            "relationships": {"resource": {"data": {"type": "resources", "id": str(resource.pk)}}},
        }

    def get(self, request, pk):
        validate_query_parameters(request.query_params)
        resource = self._resource(request, pk, "view_resourcebase")
        links = Link.objects.filter(resource=resource, asset__isnull=False).select_related(
            "asset", "asset__polymorphic_ctype"
        ).order_by("pk")
        return Response({
            "jsonapi": {"version": "1.1"},
            "data": [self._serialize(request, resource, link) for link in links],
        })

    def post(self, request, pk):
        resource = ResourceView()._writable_resource(request, pk, "change_resourcebase")
        files = request.FILES.getlist("files")
        if not files:
            raise ValidationError({"files": "Provide one or more files."})
        size_limit = UploadSizeLimit.objects.filter(slug="asset_upload_size").values_list("max_size", flat=True).first()
        if size_limit is None:
            size_limit = settings.DEFAULT_MAX_UPLOAD_SIZE
        if sum(file.size for file in files) > size_limit:
            raise ValidationError({"files": "Total upload size exceeds the configured asset upload limit."})


        title = request.data.get("title")
        description = request.data.get("description")
        if title in {"Original", "Files"}:
            raise ValidationError({"title": "This title is reserved by GeoNode."})

        allowed_extensions = set(settings.ALLOWED_DOCUMENT_TYPES)
        for file_type in get_supported_datasets_file_types():
            for format_spec in file_type.get("formats", []):
                allowed_extensions.update(format_spec.get("required_ext", []))
        for uploaded in files:
            extension = uploaded.name.rsplit(".", 1)[-1].lower() if "." in uploaded.name else ""
            if extension not in allowed_extensions:
                raise ValidationError({"files": f"The uploaded file type {extension} is not allowed."})
            if extension in {"xml", "sld"}:
                try:
                    assert_safe_xml(uploaded.read())
                except UnsafeXMLError as error:
                    raise ValidationError({"files": f"The uploaded {extension} file is invalid or unsafe."}) from error
                finally:
                    uploaded.seek(0)


        try:
            with transaction.atomic():
                _asset, link = create_asset_and_link(
                    resource,
                    request.user,
                    files,
                    handler=asset_handler_registry.get_default_handler(),
                    title=title,
                    description=description,
                )
        except Exception as error:
            raise AssetUploadError from error
        return Response({
            "jsonapi": {"version": "1.1"},
            "data": self._serialize(request, resource, link),
        }, status=201)


class ResourceAssetDeleteView(ResourceAssetsView):
    http_method_names = ["delete", "options"]

    def delete(self, request, pk, asset_id):
        resource = ResourceView()._writable_resource(request, pk, "change_resourcebase")
        try:
            asset = Asset.objects.get(pk=asset_id)
        except Asset.DoesNotExist as error:
            raise Http404 from error
        removed, message = unlink_asset(resource, asset)
        if not removed:
            raise PermissionDenied(message)
        return Response(status=204)


class ResourceFavoriteView(JSONAPIErrorMixin, APIView):
    """Authenticated favorite toggle preserving GeoNode's Favorite model."""

    permission_classes = [IsAuthenticated]
    renderer_classes = [JSONAPIRenderer]

    def _get_resource(self, request, pk):
        try:
            return ResourceView().get_queryset(request, detail=True).get(_resource_identifier_query(pk))
        except (ResourceBase.DoesNotExist, ValueError) as error:
            raise Http404 from error

    def post(self, request, pk):
        from django.db import transaction

        from geonode.favorite.models import Favorite

        resource = self._get_resource(request, pk)
        with transaction.atomic():
            existing = Favorite.objects.filter(
                user=request.user, object_id=resource.pk,
                content_type__model__in=self._content_type_models(resource),
            ).first()
            if existing:
                return Response({"jsonapi": {"version": "1.1"}, "meta": {"favorite": True}}, status=200)
            Favorite.objects.create_favorite(resource, request.user)
        return Response({"jsonapi": {"version": "1.1"}, "meta": {"favorite": True}}, status=201)

    def delete(self, request, pk):
        from django.db import transaction

        from geonode.favorite.models import Favorite

        resource = self._get_resource(request, pk)
        with transaction.atomic():
            deleted, _ = Favorite.objects.filter(
                user=request.user, object_id=resource.pk,
                content_type__model__in=self._content_type_models(resource),
            ).delete()
        if not deleted:
            raise Http404("Favorite does not exist.")
        return Response(status=204)

    @staticmethod
    def _content_type_models(resource):
        models = {resource.polymorphic_ctype.model}
        resource_type = getattr(resource, "resource_type", None)
        if resource_type:
            models.add(resource_type.lower())
        return models


class FavoriteListView(JSONAPIErrorMixin, APIView):
    """Current user's favorites, restricted to resources they can currently see."""

    permission_classes = [IsAuthenticated]
    renderer_classes = [JSONAPIRenderer]

    @extend_schema(parameters=[
        *filter_parameters(FILTERS - {"favorite"}, {
            **RESOURCE_FILTER_DESCRIPTIONS,
            "ids": "Comma-separated positive resource IDs.",
        }),
        sort_parameter(ResourceView.ordering_fields, default="-created"),
        *pagination_parameters(),
        OpenApiParameter("fields[resources]", str, description="Comma-separated resource attributes and relationships to include."),
        OpenApiParameter("preset", str, description="Named resource field preset."),
    ])
    def get(self, request):
        from geonode.favorite.models import Favorite

        if "filter[favorite]" in request.query_params:
            raise ValidationError({"filter[favorite]": "The favorites collection already contains only favorites."})
        resource_view = ResourceView()
        queryset = resource_view.filter_queryset(request)
        content_type_models = set(
            queryset.values_list("polymorphic_ctype__model", flat=True).distinct()
        )
        content_type_models.update(
            queryset.exclude(resource_type__isnull=True).exclude(resource_type="")
            .values_list("resource_type", flat=True).distinct()
        )
        favorite_ids = Favorite.objects.filter(
            user=request.user, content_type__model__in=content_type_models
        ).values("object_id")
        queryset = queryset.filter(pk__in=favorite_ids)

        number, size = parse_page(request.query_params, default_size=PAGE_SIZE)
        total = queryset.count()
        items = list(queryset[(number - 1) * size:number * size])
        pages = max(1, (total + size - 1) // size)
        base = {key: value for key, value in request.query_params.items() if key not in {"page[number]", "page[size]"}}
        def page_link(page):
            return request.build_absolute_uri(request.path + "?" + urlencode({
                **base, "page[number]": page, "page[size]": size,
            }))
        links = {
            "self": request.build_absolute_uri(), "first": page_link(1), "last": page_link(pages),
            "prev": page_link(number - 1) if number > 1 else None,
            "next": page_link(number + 1) if number < pages else None,
        }
        return Response({
            "jsonapi": {"version": "1.1"}, "links": links,
            "data": [resource_view.serialize(request, item) for item in items],
            "meta": {"page": {"number": number, "size": size, "total": total, "pages": pages}},
        })


class ResourceRelationshipView(JSONAPIErrorMixin, APIView):
    """Read map/dataset associations through GeoNode's canonical visibility policy."""

    permission_classes = [AllowAny]
    renderer_classes = [JSONAPIRenderer]
    allowed_relations = {"maps", "maplayers", "datasets"}

    @staticmethod
    def _visible(queryset, request):
        return get_visible_resources(
            queryset, request.user, request=request,
            admin_approval_required=settings.ADMIN_MODERATE_UPLOADS,
            unpublished_not_visible=settings.RESOURCE_PUBLISHING,
            private_groups_not_visibile=settings.GROUP_PRIVATE_RESOURCES,
        )

    def get(self, request, pk, relation):
        validate_query_parameters(request.query_params)
        if relation not in self.allowed_relations:
            raise Http404
        try:
            resource = ResourceView().get_queryset(request, detail=True).get(_resource_identifier_query(pk)).get_real_instance()
        except (ResourceBase.DoesNotExist, ValueError) as error:
            raise Http404 from error

        from geonode.layers.models import Dataset
        from geonode.maps.models import Map

        resource_view = ResourceView()
        if isinstance(resource, Dataset) and relation in {"maps", "maplayers"}:
            if relation == "maps":
                linked = self._visible(resource.maps, request).order_by("title", "pk")
                data = [resource_view.serialize(request, item) for item in linked]
            else:
                visible_map_ids = self._visible(resource.maps, request).values("pk")
                linked = resource.maplayers.select_related("map").filter(map_id__in=visible_map_ids).order_by("order", "pk")
                data = [self._serialize_maplayer(item) for item in linked]
        elif isinstance(resource, Map) and relation in {"datasets", "maplayers"}:
            if relation == "datasets":
                linked = self._visible(resource.datasets, request).order_by("title", "pk")
                data = [resource_view.serialize(request, item) for item in linked]
            else:
                linked = resource.maplayers.select_related("dataset").order_by("order", "pk")
                visible_ids = set(self._visible(
                    ResourceBase.objects.filter(pk__in=linked.exclude(dataset__isnull=True).values("dataset_id")),
                    request,
                ).values_list("pk", flat=True))
                layers = [item for item in linked if item.dataset_id is None or item.dataset_id in visible_ids]
                data = [self._serialize_maplayer(item) for item in layers]
        else:
            raise Http404
        return Response({"jsonapi": {"version": "1.1"}, "data": data})

    def patch(self, request, pk, relation):
        return self._write_maplayers(request, pk, relation, replace=False)

    def put(self, request, pk, relation):
        return self._write_maplayers(request, pk, relation, replace=True)

    @transaction.atomic
    def _write_maplayers(self, request, pk, relation, *, replace):
        if relation != "maplayers":
            raise Http404
        map_resource = ResourceView()._writable_resource(request, pk, "change_resourcebase").get_real_instance()
        from geonode.maps.models import Map, MapLayer

        if not isinstance(map_resource, Map):
            raise Http404
        body = request.data
        items = body.get("data") if isinstance(body, dict) else None
        if not isinstance(items, list):
            raise ValidationError({"data": "Send a JSON:API array of map-layers."})

        current = {str(layer.pk): layer for layer in map_resource.maplayers.select_for_update().all()}
        retained = set()
        submitted_ids = set()
        for item in items:
            if not isinstance(item, dict) or item.get("type") != "map-layers":
                raise ValidationError({"data": "Every item must have type 'map-layers'."})
            layer_id = item.get("id")
            if layer_id is not None and str(layer_id) in submitted_ids:
                raise ValidationError({"data.id": "A map-layer ID may appear only once."})
            if layer_id is not None:
                submitted_ids.add(str(layer_id))
            layer = current.get(str(layer_id)) if layer_id is not None else None
            if layer_id is not None and layer is None:
                raise ValidationError({"data.id": "The map-layer does not belong to this map."})
            if layer is None:
                layer = MapLayer(map=map_resource)
            attributes = item.get("attributes", {})
            if not isinstance(attributes, dict):
                raise ValidationError({"data.attributes": "Must be an object."})
            writable = {"name", "extra-params", "current-style", "order", "visibility", "opacity"}
            unknown = set(attributes) - writable
            if unknown:
                raise ValidationError({f"data.attributes.{key}": "Unsupported or read-only field." for key in sorted(unknown)})
            if "name" in attributes and attributes["name"] is not None and not isinstance(attributes["name"], str):
                raise ValidationError({"data.attributes.name": "Must be a string or null."})
            if (
                "current-style" in attributes
                and attributes["current-style"] is not None
                and not isinstance(attributes["current-style"], str)
            ):
                raise ValidationError({"data.attributes.current-style": "Must be a string or null."})
            if "extra-params" in attributes and not isinstance(attributes["extra-params"], dict):
                raise ValidationError({"data.attributes.extra-params": "Must be an object."})
            if "order" in attributes and (isinstance(attributes["order"], bool) or not isinstance(attributes["order"], int)):
                raise ValidationError({"data.attributes.order": "Must be an integer."})
            if "visibility" in attributes and not isinstance(attributes["visibility"], bool):
                raise ValidationError({"data.attributes.visibility": "Must be a boolean."})
            if "opacity" in attributes and (
                isinstance(attributes["opacity"], bool)
                or not isinstance(attributes["opacity"], (int, float))
                or not math.isfinite(attributes["opacity"])
            ):
                raise ValidationError({"data.attributes.opacity": "Must be a finite number."})
            fields = {
                "name": "name", "extra-params": "extra_params", "current-style": "current_style",
                "order": "order", "visibility": "visibility", "opacity": "opacity",
            }
            for external, value in attributes.items():
                setattr(layer, fields[external], value)

            relationships = item.get("relationships", {})
            if not isinstance(relationships, dict) or set(relationships) - {"dataset", "map"}:
                raise ValidationError({"data.relationships": "Only dataset and map relationships are supported."})
            if "map" in relationships:
                map_data = relationships["map"].get("data") if isinstance(relationships["map"], dict) else None
                if not isinstance(map_data, dict) or map_data.get("type") != "resources" or str(map_data.get("id")) != str(map_resource.pk):
                    raise ValidationError({"data.relationships.map": "Map relationship must reference this map."})
            if "dataset" in relationships:
                relation_data = relationships["dataset"].get("data") if isinstance(relationships["dataset"], dict) else None
                if relation_data is None:
                    layer.dataset = None
                elif not isinstance(relation_data, dict) or relation_data.get("type") != "resources" or not relation_data.get("id"):
                    raise ValidationError({"data.relationships.dataset": "Use a resource identifier or null."})
                else:
                    from geonode.layers.models import Dataset

                    try:
                        dataset = ResourceView().get_queryset(request).get(
                            _resource_identifier_query(relation_data["id"]), polymorphic_ctype__model="dataset"
                        ).get_real_instance()
                    except (ResourceBase.DoesNotExist, ValueError) as error:
                        raise ValidationError({"data.relationships.dataset": "Dataset is not visible or does not exist."}) from error
                    if not isinstance(dataset, Dataset):
                        raise ValidationError({"data.relationships.dataset": "Relationship target must be a dataset."})
                    layer.dataset = dataset
            layer.map = map_resource
            layer.save()
            retained.add(str(layer.pk))

        if replace:
            map_resource.maplayers.exclude(pk__in=retained).delete()
        return self.get(request, pk, relation)

    @staticmethod
    def _serialize_maplayer(maplayer):
        dataset = maplayer.dataset
        return {
            "type": "map-layers", "id": str(maplayer.pk),
            "attributes": {
                "name": maplayer.name, "extra-params": maplayer.extra_params,
                "current-style": maplayer.current_style, "order": maplayer.order,
                "visibility": maplayer.visibility, "opacity": maplayer.opacity,
            },
            "relationships": {
                "dataset": {"data": {"type": "resources", "id": str(dataset.pk)} if dataset else None},
                "map": {"data": {"type": "resources", "id": str(maplayer.map_id)} if maplayer.map_id else None},
            },
        }
