from urllib.parse import urlencode

from django.conf import settings
from django.db.models import Count, Q, Subquery
from django.http import Http404
from django.utils.translation import get_language
from geonode.base.models import (
    HierarchicalKeyword,
    License,
    Region,
    ResourceBase,
    RestrictionCodeType,
    SpatialRepresentationType,
    ThesaurusKeyword,
    TopicCategory,
)
from geonode.groups.models import GroupCategory, GroupProfile
from geonode.security.utils import get_resources_with_perms, get_visible_resources
from rest_framework.exceptions import ValidationError
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView
from veogeo_geonode_api.http import JSONAPIErrorMixin, JSONAPIRenderer
from veogeo_geonode_api.parameters import DEFAULT_PAGE_SIZE, parse_boolean, parse_page, validate_query_parameters
from veogeo_geonode_api.query import (
    IDS_FILTER,
    filter_ids,
    normalize_resource_kind,
    parse_sort_fields,
    positive_id,
    resource_kind_model_names,
)

RESOURCE_ASSOCIATION_FILTER_DESCRIPTIONS = {
    "resource-type": "Exact related resource kind: dataset, map, document, geoapp, or service; layer aliases dataset. This scopes counts and, with with-resources=true, the listed catalog rows.",
    "resource-title": "Case-insensitive substring of related resource titles; this scopes counts and, with with-resources=true, the listed catalog rows.",
    "with-resources": "Strict boolean; include or exclude catalog rows with visible related resources after the resource-type and resource-title filters.",
}


def _resource_type_filter(request):
    value = request.query_params.get("filter[resource-type]")
    if value is None:
        return None
    try:
        return normalize_resource_kind(value)
    except ValueError as error:
        raise ValidationError({"filter[resource-type]": str(error)}) from error


class CatalogReadView(JSONAPIErrorMixin, APIView):
    permission_classes = [AllowAny]
    renderer_classes = [JSONAPIRenderer]
    model = None
    resource_type = None
    count_relation = None
    collection = True
    filter_fields = {}
    filter_descriptions = {}
    search_fields = ()
    ordering_fields = ()
    default_ordering = ()

    def get_queryset(self):
        return self.model.objects.all()

    def get_openapi_query_parameters(self):
        if not self.collection:
            return []
        from veogeo_geonode_api.parameters import filter_parameters, sort_parameter

        filters = {"ids", *self.filter_fields}
        if self.search_fields:
            filters.add("search")
        if self.count_relation:
            filters.update({"resource-type", "resource-title", "with-resources"})
        descriptions = {**RESOURCE_ASSOCIATION_FILTER_DESCRIPTIONS, **self.filter_descriptions}
        parameters = filter_parameters(filters, descriptions)
        if self.ordering_fields:
            parameters.append(sort_parameter(self.ordering_fields, default=",".join(self.default_ordering)))
        return parameters

    def resource_counts(self, request, object_ids):
        if not self.count_relation or not object_ids:
            return {}
        filter_options = {
            "title_filter": request.query_params.get("filter[resource-title]"),
        }
        resources = get_resources_with_perms(request.user, filter_options)
        resource_type = _resource_type_filter(request)
        if resource_type is not None:
            resources = resources.filter(polymorphic_ctype__model__in=resource_kind_model_names(resource_type))
        counts = (
            resources.filter(**{f"{self.count_relation}__in": object_ids})
            .values(self.count_relation)
            .annotate(total=Count("pk", distinct=True))
        )
        return {row[self.count_relation]: row["total"] for row in counts}

    def filtered_queryset(self, request, *, detail=False):
        filter_names = {"ids", *self.filter_fields}
        if self.search_fields:
            filter_names.add("search")
        if self.count_relation:
            filter_names.update({"resource-type", "resource-title", "with-resources"})
        validate_query_parameters(
            request.query_params,
            allowed=() if detail else {"sort", "page[number]", "page[size]"},
            filter_names=() if detail else filter_names,
        )
        queryset = self.get_queryset()
        filters = {}
        resource_filters = {"filter[resource-type]", "filter[resource-title]"}
        for key, value in request.query_params.items():
            if not (key.startswith("filter[") and key.endswith("]")):
                if key.startswith("filter"):
                    raise ValidationError({key: "Use filter[field]=value."})
                continue
            if key in resource_filters:
                if not self.count_relation:
                    raise ValidationError({key: "Resource association filters are not supported for this collection."})
                continue
            if key == IDS_FILTER:
                continue
            name = key[7:-1]
            if name == "search":
                if self.search_fields:
                    condition = Q()
                    for field in self.search_fields:
                        condition |= Q(**{f"{field}__icontains": value})
                    queryset = queryset.filter(condition)
                elif value:
                    raise ValidationError({key: "Search is not supported for this resource."})
            elif name == "with-resources":
                continue
            elif name == "is-choice":
                filters["is_choice"] = parse_boolean(value, key=key)
            elif name in {"id", "parent"}:
                field, lookup = self.filter_fields[name]
                try:
                    parsed = positive_id(value)
                except ValueError as error:
                    raise ValidationError({key: str(error)}) from error
                filters[f"{field}__{lookup}" if lookup else field] = parsed
            elif name in self.filter_fields:
                field, lookup = self.filter_fields[name]
                filters[f"{field}__{lookup}" if lookup else field] = value
            else:
                raise ValidationError({key: "Unsupported filter for this resource."})

        queryset = filter_ids(queryset, request.query_params)
        if filters:
            queryset = queryset.filter(**filters)

        resource_type = _resource_type_filter(request)

        with_resources = request.query_params.get("filter[with-resources]")
        if with_resources is not None:
            with_resources = parse_boolean(with_resources, key="filter[with-resources]")
            if not self.count_relation:
                raise ValidationError({"filter[with-resources]": "This resource does not have resource counts."})
            resource_filter_options = {
                "title_filter": request.query_params.get("filter[resource-title]"),
            }
            resources = get_resources_with_perms(request.user, resource_filter_options)
            if resource_type is not None:
                resources = resources.filter(
                    polymorphic_ctype__model__in=resource_kind_model_names(resource_type)
                )
            related_ids = Subquery(
                resources.filter(**{f"{self.count_relation}__isnull": False})
                .values(self.count_relation)
                .distinct()
            )
            queryset = queryset.filter(pk__in=related_ids) if with_resources else queryset.exclude(pk__in=related_ids)

        ordering = request.query_params.get("sort")
        fields = parse_sort_fields(ordering, default=",".join(self.default_ordering))
        if not fields:
            fields = ["pk"]
        validated = []
        for field in fields:
            descending = field.startswith("-")
            name = field[1:] if descending else field
            if name not in self.ordering_fields:
                raise ValidationError({"sort": f"Unsupported sort field: {name}."})
            validated.append(("-" if descending else "") + name)
        return queryset.order_by(*validated, "pk").distinct()

    def serialize_resource(self, instance, count):
        raise NotImplementedError

    def get(self, request, pk=None):
        queryset = self.filtered_queryset(request, detail=pk is not None)
        if pk is not None:
            try:
                instance = queryset.get(pk=pk)
            except self.model.DoesNotExist as error:
                raise Http404 from error
            counts = self.resource_counts(request, [instance.pk])
            return Response({"jsonapi": {"version": "1.1"}, "data": self.serialize_resource(instance, counts.get(instance.pk, 0))})

        page, page_size = parse_page(request.query_params, default_size=DEFAULT_PAGE_SIZE)

        total = queryset.count()
        start = (page - 1) * page_size
        instances = list(queryset[start : start + page_size])
        count_map = self.resource_counts(request, [item.pk for item in instances])
        base_query = {key: value for key, value in request.query_params.items() if key not in {"page[number]", "page[size]"}}

        def page_link(number):
            query = {**base_query, "page[number]": number, "page[size]": page_size}
            return request.build_absolute_uri(request.path + "?" + urlencode(query))

        last_page = max(1, (total + page_size - 1) // page_size)
        links = {
            "self": request.build_absolute_uri(),
            "first": page_link(1),
            "last": page_link(last_page),
            "prev": page_link(page - 1) if page > 1 else None,
            "next": page_link(page + 1) if page < last_page else None,
        }
        return Response({
            "jsonapi": {"version": "1.1"},
            "links": links,
            "data": [self.serialize_resource(item, count_map.get(item.pk, 0)) for item in instances],
            "meta": {"page": {"number": page, "size": page_size, "total": total, "pages": last_page}},
        })


class CategoryView(CatalogReadView):
    model = TopicCategory
    resource_type = "categories"
    count_relation = "category"
    filter_fields = {"identifier": ("identifier", ""), "is-choice": ("is_choice", "")}
    filter_descriptions = {
        "identifier": "Exact TopicCategory identifier.",
        "is-choice": "Strict boolean for the model's is_choice flag.",
        "search": "Case-insensitive substring in identifier, gn_description, or description.",
    }
    search_fields = ("identifier", "gn_description", "description")
    ordering_fields = ("identifier", "gn_description")
    default_ordering = ("identifier",)

    def serialize_resource(self, instance, count):
        return {
            "type": self.resource_type,
            "id": str(instance.pk),
            "attributes": {
                "identifier": instance.identifier,
                "description": instance.description,
                "gn-description": instance.gn_description,
                "is-choice": instance.is_choice,
                "fa-class": instance.fa_class,
                "count": count,
            },
        }


class RegionView(CatalogReadView):
    model = Region
    resource_type = "regions"
    count_relation = "regions"
    filter_fields = {"code": ("code", ""), "name": ("name", "icontains"), "parent": ("parent_id", "")}
    filter_descriptions = {
        "code": "Exact region code.",
        "name": "Case-insensitive substring of the region name.",
        "parent": "Exact positive numeric parent Region ID.",
        "search": "Case-insensitive substring in region name or code.",
    }
    search_fields = ("name", "code")
    ordering_fields = ("name", "code")
    default_ordering = ("name",)

    def serialize_resource(self, instance, count):
        return {
            "type": self.resource_type,
            "id": str(instance.pk),
            "attributes": {
                "code": instance.code,
                "name": instance.name,
                "parent-id": instance.parent_id,
                "bbox-x0": instance.bbox_x0,
                "bbox-x1": instance.bbox_x1,
                "bbox-y0": instance.bbox_y0,
                "bbox-y1": instance.bbox_y1,
                "srid": instance.srid,
                "count": count,
            },
        }


class HierarchicalKeywordView(CatalogReadView):
    model = HierarchicalKeyword
    resource_type = "keywords"
    count_relation = "keywords"
    filter_fields = {"slug": ("slug", ""), "name": ("name", "icontains")}
    filter_descriptions = {
        "slug": "Exact hierarchical keyword slug.",
        "name": "Case-insensitive substring of the keyword name.",
        "search": "Case-insensitive substring in keyword name or slug.",
    }
    search_fields = ("name", "slug")
    ordering_fields = ("name", "slug", "path")
    default_ordering = ("path",)

    def get_queryset(self):
        # GeoNode's v2 keyword collection contains only nodes with tags on
        # resources visible to this requester. Preserve that audience here;
        # a bare HierarchicalKeyword.objects.all() also exposes unused system
        # keywords that the legacy collection intentionally omits.
        tree = HierarchicalKeyword.resource_keywords_tree(self.request.user)
        slugs = set()

        def collect(nodes):
            for node in nodes:
                if node.get("tags"):
                    slugs.add(node.get("href"))
                collect(node.get("nodes", []))

        collect(tree)
        return self.model.objects.filter(slug__in=slugs)

    def serialize_resource(self, instance, count):
        return {
            "type": self.resource_type,
            "id": str(instance.pk),
            "attributes": {
                "name": instance.name,
                "slug": instance.slug,
                "path": instance.path,
                "depth": instance.depth,
                "numchild": instance.numchild,
                "count": count,
            },
        }


class ThesaurusKeywordView(CatalogReadView):
    model = ThesaurusKeyword
    resource_type = "thesaurus-keywords"
    count_relation = "tkeywords"
    filter_fields = {
        "id": ("pk", ""),
        "alt-label": ("alt_label", "icontains"),
        "thesaurus": ("thesaurus__identifier", ""),
    }
    filter_descriptions = {
        "id": "Exact positive numeric ThesaurusKeyword ID.",
        "alt-label": "Case-insensitive substring of the keyword's alternate label.",
        "thesaurus": "Exact thesaurus identifier.",
        "search": "Case-insensitive substring in alternate label, thesaurus title, or thesaurus identifier.",
    }
    search_fields = ("alt_label", "thesaurus__title", "thesaurus__identifier")
    ordering_fields = ("alt_label", "id")
    default_ordering = ("alt_label",)

    def get_queryset(self):
        return self.model.objects.select_related("thesaurus").prefetch_related("keyword")

    def serialize_resource(self, instance, count):
        labels = {label.lang: label for label in instance.keyword.all()}
        current_label = labels.get(get_language())
        display_label = current_label.label if current_label else instance.alt_label
        return {
            "type": self.resource_type,
            "id": str(instance.pk),
            "attributes": {
                "about": instance.about,
                "alt-label": instance.alt_label,
                "label": display_label,
                "label-id": current_label.pk if current_label else instance.pk,
                "image": instance.image,
                "thesaurus-identifier": instance.thesaurus.identifier,
                "thesaurus-title": instance.thesaurus.title,
                "thesaurus-uri": instance.thesaurus.about,
                "i18n": {language: label.label for language, label in labels.items()},
                "count": count,
            },
        }


class GroupCategoryView(CatalogReadView):
    model = GroupCategory
    resource_type = "group-categories"
    count_relation = "group__groupprofile__categories"
    filter_fields = {"slug": ("slug", ""), "name": ("name", "icontains")}
    filter_descriptions = {
        "slug": "Exact group-category slug.",
        "name": "Case-insensitive substring of the group-category name.",
        "search": "Case-insensitive substring in group-category name, slug, or description.",
    }
    search_fields = ("name", "slug", "description")
    ordering_fields = ("name", "slug")
    default_ordering = ("name",)

    def resource_counts(self, request, object_ids):
        if not object_ids:
            return {}
        visible_groups = GroupProfile.objects.exclude(group__name="anonymous")
        if not request.user.is_authenticated:
            visible_groups = visible_groups.exclude(access="private")
        elif not request.user.is_superuser:
            visible_groups = visible_groups.filter(Q(groupmember__user=request.user) | ~Q(access="private")).distinct()

        group_counts = dict(
            visible_groups.filter(categories__pk__in=object_ids)
            .values_list("categories__pk")
            .annotate(count=Count("pk", distinct=True))
        )

        options = {
            "type_filter": _resource_type_filter(request),
            "title_filter": request.query_params.get("filter[resource-title]"),
        }
        geoapp_models = resource_kind_model_names("geoapp")
        geoapp_subtypes = geoapp_models - {"geoapp"}
        related = ResourceBase.objects.filter(group__groupprofile__categories__pk__in=object_ids)
        resources = get_visible_resources(
            related,
            request.user,
            request=request,
            admin_approval_required=settings.ADMIN_MODERATE_UPLOADS,
            unpublished_not_visible=settings.RESOURCE_PUBLISHING,
            private_groups_not_visibile=settings.GROUP_PRIVATE_RESOURCES,
        )
        if options["type_filter"]:
            resources = resources.filter(
                polymorphic_ctype__model__in=resource_kind_model_names(options["type_filter"])
            )
        if options["title_filter"]:
            resources = resources.filter(title__icontains=options["title_filter"])
        rows = resources.values(
            "group__groupprofile__categories__pk", "polymorphic_ctype__model", "is_approved", "is_published"
        ).annotate(count=Count("pk", distinct=True))
        counts = {pk: {} for pk in object_ids}
        for pk in object_ids:
            counts[pk] = {
                name: {"total": 0, "visible": 0, "approved": 0, "published": 0}
                for name in sorted({"all", "dataset", "document", "map", "geoapp", "service"} | geoapp_subtypes)
            }
        for row in rows:
            pk = row["group__groupprofile__categories__pk"]
            kind = row["polymorphic_ctype__model"]
            if kind in geoapp_subtypes:
                kind = "geoapp"
            count = row["count"]
            approved, published = row["is_approved"], row["is_published"]
            target = counts[pk]
            for label in ("all", kind):
                if label not in target:
                    target[label] = {"total": 0, "visible": 0, "approved": 0, "published": 0}
                target[label]["total"] += count
                target[label]["approved"] += count if approved else 0
                target[label]["published"] += count if published else 0
                target[label]["visible"] += count if approved and published else 0
        return {
            pk: {"group-count": group_counts.get(pk, 0), "resource-counts": resource_counts}
            for pk, resource_counts in counts.items()
        }

    def serialize_resource(self, instance, count):
        return {
            "type": self.resource_type,
            "id": str(instance.pk),
            "attributes": {
                "name": instance.name,
                "slug": instance.slug,
                "description": instance.description,
                "group-count": count["group-count"],
                "resource-counts": count["resource-counts"],
                "detail-url": instance.get_absolute_url(),
            },
        }


class LicenseView(CatalogReadView):
    model = License
    resource_type = "licenses"
    filter_fields = {"identifier": ("identifier", ""), "name": ("name", "icontains")}
    filter_descriptions = {
        "identifier": "Exact license identifier.",
        "name": "Case-insensitive substring of the license name.",
        "search": "Case-insensitive substring in identifier, name, abbreviation, or description.",
    }
    search_fields = ("identifier", "name", "abbreviation", "description")
    ordering_fields = ("identifier", "name", "abbreviation")
    default_ordering = ("name",)

    def serialize_resource(self, instance, count):
        return {
            "type": self.resource_type,
            "id": str(instance.pk),
            "attributes": {
                "identifier": instance.identifier,
                "name": instance.name,
                "name-long": instance.name_long,
                "abbreviation": instance.abbreviation,
                "description": instance.description,
                "url": instance.url,
            },
        }


class RestrictionCodeTypeView(CatalogReadView):
    model = RestrictionCodeType
    resource_type = "restriction-code-types"
    filter_fields = {"identifier": ("identifier", ""), "is-choice": ("is_choice", "")}
    filter_descriptions = {
        "identifier": "Exact restriction-code identifier.",
        "is-choice": "Strict boolean for the model's is_choice flag.",
        "search": "Case-insensitive substring in identifier, gn_description, or description.",
    }
    search_fields = ("identifier", "gn_description", "description")
    ordering_fields = ("identifier", "gn_description")
    default_ordering = ("identifier",)

    def serialize_resource(self, instance, count):
        return {"type": self.resource_type, "id": str(instance.pk), "attributes": {
            "identifier": instance.identifier, "description": instance.description,
            "gn-description": instance.gn_description, "is-choice": instance.is_choice,
        }}


class SpatialRepresentationTypeView(CatalogReadView):
    model = SpatialRepresentationType
    resource_type = "spatial-representation-types"
    filter_fields = {"identifier": ("identifier", ""), "is-choice": ("is_choice", "")}
    filter_descriptions = {
        "identifier": "Exact spatial-representation identifier.",
        "is-choice": "Strict boolean for the model's is_choice flag.",
        "search": "Case-insensitive substring in identifier, gn_description, or description.",
    }
    search_fields = ("identifier", "gn_description", "description")
    ordering_fields = ("identifier", "gn_description")
    default_ordering = ("identifier",)

    def serialize_resource(self, instance, count):
        return {"type": self.resource_type, "id": str(instance.pk), "attributes": {
            "identifier": instance.identifier, "description": instance.description,
            "gn-description": instance.gn_description, "is-choice": instance.is_choice,
        }}
