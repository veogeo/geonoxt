from urllib.parse import urlencode, urljoin, urlsplit

from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.validators import validate_email
from django.db import IntegrityError, transaction
from django.db.models import Count, Q
from django.http import Http404
from django.templatetags.static import static
from django.urls import reverse
from django.utils.text import slugify
from drf_spectacular.utils import extend_schema
from geonode.groups.models import GroupCategory, GroupProfile
from geonode.people.utils import contains_disallowed_template_tokens
from geonode.security.utils import get_visible_resources
from geonode.utils import build_absolute_uri
from rest_framework.exceptions import APIException, PermissionDenied, ValidationError
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView
from veogeo_geonode_api.http import JSONAPIErrorMixin, JSONAPIRenderer
from veogeo_geonode_api.parameters import DEFAULT_PAGE_SIZE, pagination_parameters, parse_page, validate_query_parameters
from veogeo_geonode_api.query import IDS_FILTER, csv_values, filter_ids, parse_sort_fields, positive_id

ALLOWED_FILTERS = frozenset({"title", "slug", "access", "category", "category-ids", "category-slugs", "search", "exclude-ids"})
AUTH_GROUP_IDS = "filter[auth-group-ids]"
GROUP_FILTERS = ALLOWED_FILTERS | {"ids", "auth-group-ids"}
ALLOWED_SORTS = {"title", "created", "last_modified"}
GROUP_ACCESS_VALUES = tuple(value for value, _label in GroupProfile._meta.get_field("access").choices)
GROUP_FILTER_DESCRIPTIONS = {
    "ids": "Comma-separated positive numeric GroupProfile IDs.",
    "exclude-ids": "Comma-separated positive numeric GroupProfile IDs to omit.",
    "auth-group-ids": "Comma-separated positive IDs of the backing Django auth.Group rows; distinct from GroupProfile IDs.",
    "title": "Exact GroupProfile title.",
    "slug": "Exact GroupProfile slug.",
    "access": "Exact GroupProfile access value: " + ", ".join(GROUP_ACCESS_VALUES) + ".",
    "category": "Exact group-category slug.",
    "category-ids": "Comma-separated positive group-category IDs; a group may match any listed category.",
    "category-slugs": "Comma-separated exact group-category slugs; a group may match any listed category.",
    "search": "Case-insensitive substring in group title or slug.",
}


def _visible_groups(request):
    """Apply GeoNode's legacy GroupProfile visibility policy in SQL."""
    queryset = GroupProfile.objects.exclude(group__name="anonymous")
    user = request.user

    if getattr(settings, "API_LOCKDOWN", False) and not user.is_authenticated:
        return queryset.none()
    if not user.is_authenticated:
        return queryset.exclude(access="private")
    if user.is_superuser:
        return queryset
    return queryset.filter(Q(groupmember__user=user) | ~Q(access="private")).distinct()


def _filtered_groups(request):
    queryset = _visible_groups(request)
    filters = {}
    for key, value in request.query_params.items():
        if key in {IDS_FILTER, AUTH_GROUP_IDS}:
            continue
        if key.startswith("filter[") and key.endswith("]"):
            name = key[7:-1]
            if name not in ALLOWED_FILTERS:
                raise ValidationError({key: "Unsupported group filter."})
            filters[name] = value
        elif key.startswith("filter"):
            raise ValidationError({key: "Use filter[field]=value."})

    queryset = filter_ids(queryset, request.query_params)
    queryset = filter_ids(queryset, request.query_params, key=AUTH_GROUP_IDS, field="group_id")
    for name, value in filters.items():
        if name == "category":
            if not value or len(value) > 255 or "\x00" in value:
                raise ValidationError({f"filter[{name}]": "Use one nonempty category slug of at most 255 characters."})
            queryset = queryset.filter(categories__slug=value)
        elif name == "category-slugs":
            category_slugs = csv_values(request.query_params, f"filter[{name}]")
            if any(len(slug) > 255 for slug in category_slugs):
                raise ValidationError({f"filter[{name}]": "Each category slug must be at most 255 characters."})
            queryset = queryset.filter(categories__slug__in=category_slugs)
        elif name == "search":
            if len(value) > 255 or "\x00" in value:
                raise ValidationError({f"filter[{name}]": "Use search text of at most 255 characters."})
            if value:
                queryset = queryset.filter(Q(title__icontains=value) | Q(slug__icontains=value))
        elif name == "category-ids":
            try:
                category_ids = [positive_id(item) for item in csv_values(request.query_params, f"filter[{name}]", max_length=19)]
            except ValueError as error:
                raise ValidationError({f"filter[{name}]": str(error)}) from error
            queryset = queryset.filter(categories__pk__in=category_ids)
        elif name == "exclude-ids":
            try:
                excluded_ids = [positive_id(item) for item in csv_values(request.query_params, f"filter[{name}]", max_length=19)]
            except ValueError as error:
                raise ValidationError({f"filter[{name}]": str(error)}) from error
            queryset = queryset.exclude(pk__in=excluded_ids)
        elif name == "access":
            if value not in GROUP_ACCESS_VALUES:
                raise ValidationError({f"filter[{name}]": "Use one of the access values listed in the API schema."})
            queryset = queryset.filter(access=value)
        else:
            queryset = queryset.filter(**{name: value})

    sort_fields = parse_sort_fields(request.query_params.get("sort"), default="title")
    order_by = []
    for requested in sort_fields:
        descending = requested.startswith("-")
        sort_field = requested[1:] if descending else requested
        if sort_field not in ALLOWED_SORTS:
            raise ValidationError({
                "sort": "Supported values: title, created, last_modified (prefix fields with - for descending)."
            })
        order_by.append(("-" if descending else "") + sort_field)
    queryset = queryset.order_by(*order_by, "pk")
    return queryset


def _group_logo_url(group):
    """Keep a storage failure on the optional logo from breaking group reads."""
    if group.logo:
        try:
            return build_absolute_uri(group.logo.url)
        except Exception:
            # The group itself is still readable if its optional logo is unavailable.
            pass
    configured_logo_url = settings.GROUP_LOGO_URL
    logo_path = configured_logo_url
    if not logo_path.startswith(("http://", "https://", "//")):
        logo_path = logo_path.removeprefix(settings.STATIC_URL).lstrip("/")
    try:
        return build_absolute_uri(static(logo_path))
    except Exception:
        # ``static()`` may fail when the manifest storage has no entry for the
        # configured logo. A leading slash also makes Django's static storage
        # treat the path as root-relative, so normalize it before resolving.
        if urlsplit(configured_logo_url).scheme or configured_logo_url.startswith("//"):
            return build_absolute_uri(configured_logo_url)
        fallback_logo_url = urljoin(f"{settings.STATIC_URL.rstrip('/')}/", logo_path)
        return build_absolute_uri(fallback_logo_url)


def _group_resource(group):
    categories = [
        {"id": category.pk, "name": category.name, "slug": category.slug}
        for category in sorted(group.categories.all(), key=lambda item: item.pk)
    ]
    logo_url = _group_logo_url(group)
    return {
        "type": "groups",
        "id": str(group.pk),
        "attributes": {
            "title": group.title,
            "slug": group.slug,
            "description": group.description,
            "email": group.email,
            "access": group.access,
            "keywords": sorted((keyword.name for keyword in group.keywords.all()), key=str.casefold),
            "member-count": group.member_count,
            "manager-count": group.manager_count,
            "logo-url": logo_url,
            "detail-url": group.get_absolute_url() if group.slug else None,
            "created": group.created.isoformat() if group.created else None,
            "last-modified": group.last_modified.isoformat() if group.last_modified else None,
        },
        "relationships": {
            "categories": {"data": [
                {"type": "group-categories", "id": str(category["id"])} for category in categories
            ]},
        },
    }


def _absolute_url(request, query):
    path = request.path
    return request.build_absolute_uri(path + (f"?{urlencode(query)}" if query else ""))


def _write_payload(payload):
    if not isinstance(payload, dict) or not isinstance(payload.get("data"), dict):
        raise ValidationError({"data": "Send a JSON:API resource object in data."})
    data = payload["data"]
    if data.get("type") != "groups":
        raise ValidationError({"data.type": "Expected resource type 'groups'."})
    attributes = data.get("attributes", {})
    relationships = data.get("relationships", {})
    if not isinstance(attributes, dict) or not isinstance(relationships, dict):
        raise ValidationError({"data": "attributes and relationships must be objects."})
    unknown_attributes = set(attributes) - {"title", "description", "email", "access", "keywords"}
    unknown_relationships = set(relationships) - {"categories"}
    if unknown_attributes or unknown_relationships:
        raise ValidationError({
            **{f"attributes.{key}": "This field is not writable." for key in sorted(unknown_attributes)},
            **{f"relationships.{key}": "This relationship is not writable." for key in sorted(unknown_relationships)},
        })
    categories = None
    if "categories" in relationships:
        relation = relationships["categories"]
        if not isinstance(relation, dict) or not isinstance(relation.get("data"), list):
            raise ValidationError({"relationships.categories.data": "Must be an array of group-category identifiers."})
        categories = []
        for item in relation["data"]:
            if not isinstance(item, dict) or item.get("type") != "group-categories" or "id" not in item:
                raise ValidationError({"relationships.categories.data": "Each item must identify a group-category."})
            try:
                categories.append(int(item["id"]))
            except (TypeError, ValueError) as error:
                raise ValidationError({"relationships.categories.data": "Category IDs must be integers."}) from error
    return attributes, categories


def _apply_group_write(group, attributes, category_ids, *, partial, creating=False):
    allowed_access = {value for value, _label in GroupProfile.GROUP_CHOICES}
    if not partial:
        for required in ("title", "description", "access"):
            if required not in attributes:
                raise ValidationError({f"attributes.{required}": "This field is required."})
    values = dict(attributes)
    for field, value in values.items():
        if contains_disallowed_template_tokens(value):
            raise ValidationError({f"attributes.{field}": "Template tokens are not allowed."})
    if "title" in values:
        title = values["title"]
        if not isinstance(title, str) or not title.strip() or len(title) > 1000:
            raise ValidationError({"attributes.title": "Must be a non-empty string of at most 1000 characters."})
        title = title.strip()
        if GroupProfile.objects.filter(title__iexact=title).exclude(pk=getattr(group, "pk", None)).exists():
            raise ValidationError({"attributes.title": "A group already exists with that title."})
        group.title = title
        if creating:
            generated_slug = slugify(title)
            if not generated_slug:
                raise ValidationError({"attributes.title": "This title cannot be converted to a group slug."})
            if generated_slug == "anonymous":
                raise ValidationError({"attributes.title": "The reserved anonymous group name cannot be used."})
            if GroupProfile.objects.filter(slug__iexact=generated_slug).exists():
                raise ValidationError({"attributes.title": "A group already exists with the generated slug."})
            group.slug = generated_slug
    if "description" in values:
        if not isinstance(values["description"], str):
            raise ValidationError({"attributes.description": "Must be a string."})
        group.description = values["description"]
    if "email" in values:
        email = values["email"]
        if email not in (None, ""):
            if not isinstance(email, str) or len(email) > 254:
                raise ValidationError({"attributes.email": "Must be a valid email address of at most 254 characters."})
            try:
                validate_email(email)
            except Exception as error:
                raise ValidationError({"attributes.email": "Enter a valid email address."}) from error
        group.email = email or None
    if "access" in values:
        if not isinstance(values["access"], str) or values["access"] not in allowed_access:
            raise ValidationError({"attributes.access": f"Supported values: {', '.join(sorted(allowed_access))}."})
        group.access = values["access"]
    keywords = values.get("keywords")
    if "keywords" in values and (
        not isinstance(keywords, list) or any(not isinstance(item, str) for item in keywords)
    ):
        raise ValidationError({"attributes.keywords": "Must be an array of strings."})
    categories = None
    if category_ids is not None:
        categories = list(GroupCategory.objects.filter(pk__in=category_ids))
        if len(categories) != len(set(category_ids)):
            raise ValidationError({"relationships.categories": "One or more categories do not exist."})
    if creating:
        group.group = Group.objects.create(name=group.slug)
    group.save()
    if categories is not None:
        group.categories.set(categories)
    if "keywords" in values:
        group.keywords.set(keywords)
    return group


def _admin_user(user):
    return user.is_authenticated and (user.is_staff or user.is_superuser)


class GroupConflict(APIException):
    status_code = 409
    default_detail = "A group with this title or slug already exists."
    default_code = "conflict"


def _editable_group(request, pk, *, delete=False, full_update=False):
    try:
        group = _visible_groups(request).get(pk=pk)
    except GroupProfile.DoesNotExist as error:
        raise Http404 from error
    if _admin_user(request.user):
        return group
    if not delete and not full_update and request.user.is_authenticated and group.user_is_role(request.user, "manager"):
        return group
    raise PermissionDenied("Only a group manager or staff user may update this group.")


def _reload_group(pk):
    return GroupProfile.objects.annotate(
        member_count=Count("groupmember", distinct=True),
        manager_count=Count("groupmember", filter=Q(groupmember__role="manager"), distinct=True),
    ).prefetch_related("categories", "keywords").get(pk=pk)


class GroupListView(JSONAPIErrorMixin, APIView):
    """Read-only JSON:API collection of canonical GroupProfile resources."""

    permission_classes = [AllowAny]
    renderer_classes = [JSONAPIRenderer]
    openapi_filter_fields = GROUP_FILTERS
    openapi_filter_descriptions = GROUP_FILTER_DESCRIPTIONS
    openapi_sort_fields = ALLOWED_SORTS
    openapi_sort_default = "title"

    def get(self, request):
        validate_query_parameters(
            request.query_params,
            allowed={"sort", "page[number]", "page[size]"},
            filter_names=GROUP_FILTERS,
        )
        queryset = _filtered_groups(request).annotate(
            member_count=Count("groupmember", distinct=True),
            manager_count=Count("groupmember", filter=Q(groupmember__role="manager"), distinct=True),
        ).prefetch_related("categories", "keywords")

        page, page_size = parse_page(request.query_params, default_size=DEFAULT_PAGE_SIZE)

        total = queryset.count()
        start = (page - 1) * page_size
        rows = list(queryset[start : start + page_size])
        base_query = {key: value for key, value in request.query_params.items() if key not in {"page[number]", "page[size]"}}

        def page_link(number):
            return _absolute_url(request, {**base_query, "page[number]": number, "page[size]": page_size})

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
            "data": [_group_resource(group) for group in rows],
            "meta": {"page": {"number": page, "size": page_size, "total": total, "pages": last_page}},
        })

    @staticmethod
    def _create_permission(request):
        if not _admin_user(request.user):
            raise PermissionDenied("Only staff users may create groups.")

    @staticmethod
    def _create_group(request, attributes, categories):
        group = GroupProfile(group=Group(), title="", slug="", description="")
        try:
            with transaction.atomic():
                _apply_group_write(group, attributes, categories, partial=False, creating=True)
                group.join(request.user, role="manager")
        except IntegrityError as error:
            raise GroupConflict() from error
        return _reload_group(group.pk)

    def post(self, request):
        self._create_permission(request)
        attributes, categories = _write_payload(request.data)
        group = self._create_group(request, attributes, categories)
        detail_path = reverse("veogeo_groups_v4:group-detail", kwargs={"pk": group.pk})
        response = Response(
            {"jsonapi": {"version": "1.1"}, "data": _group_resource(group)},
            status=201,
            headers={"Location": request.build_absolute_uri(detail_path)},
        )
        return response


class GroupDetailView(JSONAPIErrorMixin, APIView):
    """Read-only detail lookup scoped to the same visibility queryset."""

    permission_classes = [AllowAny]
    renderer_classes = [JSONAPIRenderer]

    def get(self, request, pk):
        validate_query_parameters(request.query_params)
        queryset = _visible_groups(request).annotate(
            member_count=Count("groupmember", distinct=True),
            manager_count=Count("groupmember", filter=Q(groupmember__role="manager"), distinct=True),
        ).prefetch_related("categories", "keywords")
        try:
            group = queryset.get(pk=pk)
        except GroupProfile.DoesNotExist as error:
            raise Http404 from error
        return Response({"jsonapi": {"version": "1.1"}, "data": _group_resource(group)})

    def patch(self, request, pk):
        group = _editable_group(request, pk)
        attributes, categories = _write_payload(request.data)
        try:
            with transaction.atomic():
                _apply_group_write(group, attributes, categories, partial=True)
        except IntegrityError as error:
            raise GroupConflict() from error
        group = _reload_group(group.pk)
        return Response({"jsonapi": {"version": "1.1"}, "data": _group_resource(group)})

    def put(self, request, pk):
        group = _editable_group(request, pk, full_update=True)
        attributes, categories = _write_payload(request.data)
        attributes.setdefault("keywords", [])
        categories = categories if categories is not None else []
        try:
            with transaction.atomic():
                _apply_group_write(group, attributes, categories, partial=False)
        except IntegrityError as error:
            raise GroupConflict() from error
        group = _reload_group(group.pk)
        return Response({"jsonapi": {"version": "1.1"}, "data": _group_resource(group)})

    def delete(self, request, pk):
        group = _editable_group(request, pk, delete=True)
        with transaction.atomic():
            group.delete()
        return Response(status=204)


class GroupRelationshipView(JSONAPIErrorMixin, APIView):
    """Permission-scoped read actions replacing the old group detail actions."""

    renderer_classes = [JSONAPIRenderer]
    permission_classes = [AllowAny]

    def _group(self, request, pk):
        try:
            return _visible_groups(request).get(pk=pk)
        except GroupProfile.DoesNotExist as error:
            raise Http404 from error

    def _require_membership(self, request, group):
        if not request.user.is_authenticated:
            self.permission_denied(request)
        if not (group.user_is_role(request.user, "member") or group.user_is_role(request.user, "manager")):
            self.permission_denied(request, message="Group membership is required.")

    @staticmethod
    def _page(request, queryset):
        number, size = parse_page(request.query_params)
        total = queryset.count()
        items = list(queryset[(number - 1) * size:number * size])
        pages = max(1, (total + size - 1) // size)
        query = {key: value for key, value in request.query_params.items() if key not in {"page[number]", "page[size]"}}
        def link(page):
            return _absolute_url(request, {**query, "page[number]": page, "page[size]": size})
        return items, {
            "self": request.build_absolute_uri(), "first": link(1), "last": link(pages),
            "prev": link(number - 1) if number > 1 else None,
            "next": link(number + 1) if number < pages else None,
        }, {"number": number, "size": size, "total": total, "pages": pages}

    @extend_schema(parameters=pagination_parameters())
    def get(self, request, pk, relation):
        validate_query_parameters(request.query_params, allowed={"page[number]", "page[size]"})
        if relation not in {"members", "managers", "resources"}:
            raise Http404
        group = self._group(request, pk)
        if relation in {"members", "managers"}:
            self._require_membership(request, group)
            role = "member" if relation == "members" else "manager"
            users = get_user_model().objects.filter(
                pk__in=group.groupmember_set.filter(role=role).values("user_id"),
                is_active=True,
            ).order_by("username", "pk")
            items, links, page = self._page(request, users)
            data = [{
                "type": "users", "id": str(user.pk), "attributes": {
                    "username": user.username, "first-name": user.first_name, "last-name": user.last_name,
                    "full-name": user.get_full_name() or user.username,
                    "email": user.email if request.user.pk == user.pk or request.user.is_staff else None,
                },
            } for user in items]
        else:
            from guardian.shortcuts import get_objects_for_group
            resource_query = get_objects_for_group(
                group.group, ["base.view_resourcebase", "base.change_resourcebase"], any_perm=True
            )
            resources = get_visible_resources(
                queryset=resource_query, user=request.user, request=request,
                admin_approval_required=settings.ADMIN_MODERATE_UPLOADS,
                unpublished_not_visible=settings.RESOURCE_PUBLISHING,
                private_groups_not_visibile=settings.GROUP_PRIVATE_RESOURCES,
            ).select_related("owner", "polymorphic_ctype").order_by("-created", "pk")
            items, links, page = self._page(request, resources)
            data = [{
                "type": "resources", "id": str(item.pk), "attributes": {
                    "uuid": str(item.uuid), "resource-type": item.polymorphic_ctype.model,
                    "title": item.title, "abstract": item.abstract,
                    "detail-url": item.detail_url, "thumbnail-url": item.thumbnail_url,
                },
                "relationships": {"owner": {"data": {
                    "type": "users", "id": str(item.owner_id),
                } if item.owner_id else None}},
            } for item in items]
        return Response({
            "jsonapi": {"version": "1.1"}, "links": links, "data": data,
            "meta": {"page": page},
        })
