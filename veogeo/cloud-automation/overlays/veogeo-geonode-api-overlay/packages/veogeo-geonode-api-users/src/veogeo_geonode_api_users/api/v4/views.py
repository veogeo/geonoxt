from urllib.parse import urlencode

from avatar.templatetags.avatar_tags import avatar_url
from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError as DjangoValidationError
from django.core.validators import validate_email
from django.db import IntegrityError, transaction
from django.db.models import Count, Q, Subquery
from django.http import Http404
from django.urls import reverse
from drf_spectacular.utils import extend_schema
from geonode.base.models import ResourceBase
from geonode.groups.models import GroupMember, GroupProfile
from geonode.people.utils import (
    check_user_deletion_rules,
    contains_disallowed_template_tokens,
    get_available_users,
)
from geonode.resource.registry import resource_manager_registry
from geonode.security.utils import (
    get_resources_with_perms,
    get_user_visible_groups,
    get_visible_resources,
)
from geonode.utils import build_absolute_uri
from guardian.shortcuts import get_objects_for_user
from rest_framework.exceptions import (
    APIException,
    MethodNotAllowed,
    PermissionDenied,
    ValidationError,
)
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView
from veogeo_geonode_api.http import JSONAPIErrorMixin, JSONAPIRenderer
from veogeo_geonode_api.parameters import DEFAULT_PAGE_SIZE, pagination_parameters, parse_page, validate_query_parameters
from veogeo_geonode_api.query import (
    IDS_FILTER,
    csv_values,
    filter_ids,
    normalize_resource_kind,
    parse_sort_fields,
    positive_id,
    resource_kind_model_names,
)

USER_FILTERS = frozenset({
    "ids", "exclude-ids", "owners-only", "is-superuser", "resource-type", "resource-title",
    "group", "username", "search",
})
USER_FILTER_DESCRIPTIONS = {
    "ids": "Comma-separated positive numeric user IDs.",
    "exclude-ids": "Comma-separated positive numeric user IDs to omit.",
    "owners-only": "Strict boolean; true lists owners of visible resources, while false uses the authenticated profile scope. Anonymous callers remain owner-scoped.",
    "is-superuser": "Strict boolean for the user's superuser flag; sensitive attributes remain permission-scoped.",
    "resource-type": "Limit visible-resource counts to dataset, map, document, geoapp, or service; layer aliases dataset. Also narrows owners when owners-only=true.",
    "resource-title": "Limit visible-resource counts to a case-insensitive title substring; also narrows owners when owners-only=true.",
    "group": "Exact GroupProfile slug in which the user is a member.",
    "username": "Exact username.",
    "search": "Case-insensitive substring in username, first name, or last name.",
}


def _is_admin(user):
    return user.is_authenticated and (user.is_staff or user.is_superuser)


def _is_superuser(user):
    return user.is_authenticated and user.is_superuser


class UserConflict(APIException):
    status_code = 409
    default_detail = "A user with this username or email already exists."
    default_code = "conflict"


class UserView(JSONAPIErrorMixin, APIView):
    """Permission-scoped profile/owner resource with authorized account writes."""

    permission_classes = [AllowAny]
    renderer_classes = [JSONAPIRenderer]
    search_fields = ("username", "first_name", "last_name")
    ordering_fields = ("username", "date_joined")
    openapi_filter_fields = USER_FILTERS
    openapi_filter_descriptions = USER_FILTER_DESCRIPTIONS
    openapi_sort_fields = ordering_fields
    openapi_sort_default = "username"

    def visible_resources(self, request):
        resource_type = request.query_params.get("filter[resource-type]")
        if resource_type is not None:
            try:
                resource_type = normalize_resource_kind(resource_type)
            except ValueError as error:
                raise ValidationError({"filter[resource-type]": str(error)}) from error
        resources = get_resources_with_perms(request.user, {
            "title_filter": request.query_params.get("filter[resource-title]"),
        })
        if resource_type is not None:
            resources = resources.filter(polymorphic_ctype__model__in=resource_kind_model_names(resource_type))
        return resources

    def get_queryset(self, request):
        filters = request.query_params
        is_owner_filter = request.query_params.get("filter[owners-only]", "false").lower()
        if is_owner_filter not in {"true", "false"}:
            raise ValidationError({"filter[owners-only]": "Use true or false."})

        if not request.user.is_authenticated:
            is_owner_filter = "true"

        User = get_user_model()
        queryset = User._default_manager.exclude(username="AnonymousUser").filter(is_active=True)
        if request.user.is_authenticated and is_owner_filter == "false":
            queryset = get_available_users(request.user).filter(is_active=True).exclude(username="AnonymousUser")

        if is_owner_filter == "true":
            owners = self.visible_resources(request).values("owner_id").distinct()
            queryset = queryset.filter(pk__in=Subquery(owners))

        group_slug = request.query_params.get("filter[group]")
        if group_slug:
            queryset = queryset.filter(groupmember__group__slug=group_slug)

        queryset = filter_ids(queryset, filters)
        if "filter[exclude-ids]" in filters:
            try:
                excluded_ids = [positive_id(item) for item in csv_values(filters, "filter[exclude-ids]", max_length=19)]
            except ValueError as error:
                raise ValidationError({"filter[exclude-ids]": str(error)}) from error
            queryset = queryset.exclude(pk__in=excluded_ids)
        if "filter[is-superuser]" in filters:
            is_superuser = filters["filter[is-superuser]"].lower()
            if is_superuser not in {"true", "false"}:
                raise ValidationError({"filter[is-superuser]": "Use true or false."})
            queryset = queryset.filter(is_superuser=is_superuser == "true")
        username = filters.get("filter[username]")
        if username:
            queryset = queryset.filter(username=username)
        search = filters.get("filter[search]")
        if search:
            clause = Q()
            for field in self.search_fields:
                clause |= Q(**{f"{field}__icontains": search})
            queryset = queryset.filter(clause)

        allowed_filters = {IDS_FILTER, *(f"filter[{name}]" for name in USER_FILTERS - {"ids"})}
        unknown = [key for key in filters if key.startswith("filter") and key not in allowed_filters]
        if unknown:
            raise ValidationError({key: "Unsupported user filter." for key in unknown})
        return queryset.distinct()

    def counts_by_user(self, request, users):
        if not users:
            return {}
        rows = (
            self.visible_resources(request)
            .filter(owner_id__in=[user.pk for user in users])
            .values("owner_id", "polymorphic_ctype__model")
            .annotate(total=Count("pk", distinct=True))
        )
        counts = {}
        geoapp_models = resource_kind_model_names("geoapp")
        for row in rows:
            user_counts = counts.setdefault(
                row["owner_id"], {"all": 0, "dataset": 0, "map": 0, "document": 0, "geoapp": 0, "service": 0}
            )
            model_name = row["polymorphic_ctype__model"]
            resource_type = model_name if model_name in {"dataset", "map", "document", "service"} else (
                "geoapp" if model_name in geoapp_models else None
            )
            user_counts["all"] += row["total"]
            if resource_type is not None:
                user_counts[resource_type] += row["total"]
        return counts

    def serialize_user(self, request, user, counts):
        requester = request.user
        is_self = requester.is_authenticated and requester.pk == user.pk
        is_admin = requester.is_authenticated and (requester.is_staff or requester.is_superuser)
        owner_counts = counts.get(user.pk, {"all": 0, "dataset": 0, "map": 0, "document": 0, "geoapp": 0, "service": 0})
        data = {
            "type": "users",
            "id": str(user.pk),
            "attributes": {
                "username": user.username,
                "first-name": user.first_name,
                "last-name": user.last_name,
                "full-name": user.get_full_name() or user.username,
                "avatar-url": build_absolute_uri(avatar_url(user, 240)),
                "profile-url": user.get_absolute_url(),
                "current-user": is_self,
                "resource-count": owner_counts["all"],
                "dataset-count": owner_counts["dataset"],
                "map-count": owner_counts["map"],
                "document-count": owner_counts["document"],
                "geoapp-count": owner_counts["geoapp"],
                "service-count": owner_counts["service"],
            },
        }
        if is_self or is_admin:
            data["attributes"].update({"email": user.email})
        if is_admin:
            data["attributes"].update({"is-staff": user.is_staff, "is-superuser": user.is_superuser})
        return data

    def get(self, request, pk=None):
        validate_query_parameters(
            request.query_params,
            allowed={"sort", "page[number]", "page[size]"} if pk is None else (),
            filter_names=USER_FILTERS if pk is None else (),
        )
        queryset = self.get_queryset(request)
        sort_fields = parse_sort_fields(request.query_params.get("sort"), default="username")
        order_by = []
        for requested in sort_fields:
            descending = requested.startswith("-")
            order_field = requested[1:] if descending else requested
            if order_field not in self.ordering_fields:
                raise ValidationError({
                    "sort": f"Supported fields: {', '.join(self.ordering_fields)} (prefix fields with - for descending)."
                })
            order_by.append(("-" if descending else "") + order_field)
        queryset = queryset.order_by(*order_by, "pk")

        if pk is not None:
            try:
                user = queryset.get(pk=pk)
            except get_user_model().DoesNotExist as error:
                raise Http404 from error
            counts = self.counts_by_user(request, [user])
            return Response({"jsonapi": {"version": "1.1"}, "data": self.serialize_user(request, user, counts)})

        page, page_size = parse_page(request.query_params, default_size=DEFAULT_PAGE_SIZE)

        total = queryset.count()
        start = (page - 1) * page_size
        users = list(queryset[start : start + page_size])
        counts = self.counts_by_user(request, users)
        query = {key: value for key, value in request.query_params.items() if key not in {"page[number]", "page[size]"}}

        def page_link(number):
            values = {**query, "page[number]": number, "page[size]": page_size}
            return request.build_absolute_uri(request.path + "?" + urlencode(values))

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
            "data": [self.serialize_user(request, user, counts) for user in users],
            "meta": {"page": {"number": page, "size": page_size, "total": total, "pages": last_page}},
        })

    @staticmethod
    def _payload(request, body, *, creating):
        if not isinstance(body, dict) or not isinstance(body.get("data"), dict):
            raise ValidationError({"data": "Send a JSON:API user resource in data."})
        data = body["data"]
        if data.get("type") != "users":
            raise ValidationError({"data.type": "Expected resource type 'users'."})
        attributes = data.get("attributes", {})
        if not isinstance(attributes, dict):
            raise ValidationError({"data.attributes": "Must be an object."})
        allowed = {"username", "email", "first-name", "last-name", "password", "is-staff", "is-superuser"}
        unknown = set(attributes) - allowed
        if unknown:
            raise ValidationError({f"attributes.{key}": "This field is not writable." for key in sorted(unknown)})
        if not creating and "username" in attributes:
            raise ValidationError({"attributes.username": "Username is immutable."})
        if not _is_superuser(request.user) and {"is-staff", "is-superuser"}.intersection(attributes):
            raise PermissionDenied("Only superusers may change staff or superuser status.")
        for field in ("username", "email", "first-name", "last-name", "password"):
            if field in attributes and not isinstance(attributes[field], str):
                raise ValidationError({f"attributes.{field}": "Must be a string."})
        if "password" in attributes and not attributes["password"]:
            raise ValidationError({"attributes.password": "Password must not be empty."})
        for field in ("is-staff", "is-superuser"):
            if field in attributes and not isinstance(attributes[field], bool):
                raise ValidationError({f"attributes.{field}": "Must be a boolean."})
        for field, value in attributes.items():
            if field != "password" and contains_disallowed_template_tokens(value):
                raise ValidationError({f"attributes.{field}": "Template tokens are not allowed."})
        if creating and not attributes.get("username", "").strip():
            raise ValidationError({"attributes.username": "This field is required."})
        if creating and not attributes.get("password"):
            raise ValidationError({"attributes.password": "A password is required when creating a user."})
        return attributes

    @staticmethod
    def _admin_create_permission(request):
        if not _is_admin(request.user):
            raise PermissionDenied("Only staff users may create accounts.")

    def post(self, request, pk=None):
        if pk is not None:
            raise MethodNotAllowed("POST")
        self._admin_create_permission(request)
        attributes = self._payload(request, request.data, creating=True)
        user = self._create_user(request, attributes)
        data = self.serialize_user(request, user, self.counts_by_user(request, [user]))
        detail_path = reverse("veogeo_users_v4:user-detail", kwargs={"pk": user.pk})
        return Response({"jsonapi": {"version": "1.1"}, "data": data}, status=201,
                        headers={"Location": request.build_absolute_uri(detail_path)})

    @staticmethod
    def _create_user(request, attributes):
        User = get_user_model()
        username_field = User.USERNAME_FIELD
        username = attributes["username"]
        if User._default_manager.filter(**{f"{username_field}__iexact": username}).exists():
            raise UserConflict({"username": "A user with this username already exists."})
        email = attributes.get("email") or ""
        if email and User._default_manager.filter(email__iexact=email).exists():
            raise UserConflict({"email": "A user with this email already exists."})
        signup_fields = getattr(settings, "ACCOUNT_SIGNUP_FIELDS", ())
        if "email*" in signup_fields and not email:
            raise ValidationError({"attributes.email": "Email is required by this deployment."})
        if not _is_superuser(request.user) and {"is-staff", "is-superuser"}.intersection(attributes):
            raise PermissionDenied("Only superusers may create staff or superuser accounts.")
        user = User(**{
            username_field: username,
            "email": email,
            "first_name": attributes.get("first-name", ""),
            "last_name": attributes.get("last-name", ""),
            "is_staff": attributes.get("is-staff", False),
            "is_superuser": attributes.get("is-superuser", False),
        })
        password = attributes["password"]
        try:
            validate_password(password, user=user)
        except DjangoValidationError as error:
            raise ValidationError({"attributes.password": error.messages}) from error
        user.set_password(password)
        try:
            user.full_clean(exclude=["password"])
            with transaction.atomic():
                user.save(force_insert=True)
        except DjangoValidationError as error:
            raise ValidationError(error.message_dict if hasattr(error, "message_dict") else error.messages) from error
        except IntegrityError as error:
            raise UserConflict("A user with this username or email already exists.") from error
        return user

    def patch(self, request, pk):
        try:
            user = get_user_model()._default_manager.exclude(username="AnonymousUser").get(pk=pk, is_active=True)
        except get_user_model().DoesNotExist as error:
            raise Http404 from error
        if not _is_admin(request.user) and request.user.pk != user.pk:
            raise PermissionDenied("You may edit only your own account.")
        attributes = self._payload(request, request.data, creating=False)
        User = get_user_model()
        email = attributes.get("email")
        signup_fields = getattr(settings, "ACCOUNT_SIGNUP_FIELDS", ())
        if "email*" in signup_fields and "email" in attributes and not email:
            raise ValidationError({"attributes.email": "Email is required by this deployment."})
        if email:
            try:
                validate_email(email)
            except DjangoValidationError as error:
                raise ValidationError({"attributes.email": error.messages}) from error
            if User._default_manager.filter(email__iexact=email).exclude(pk=user.pk).exists():
                raise UserConflict({"email": "A user with this email already exists."})
        field_map = {"email": "email", "first-name": "first_name", "last-name": "last_name",
                     "is-staff": "is_staff", "is-superuser": "is_superuser"}
        for external, internal in field_map.items():
            if external in attributes:
                setattr(user, internal, attributes[external])
        if password := attributes.get("password"):
            try:
                validate_password(password, user=user)
            except DjangoValidationError as error:
                raise ValidationError({"attributes.password": error.messages}) from error
            user.set_password(password)
        try:
            with transaction.atomic():
                user.full_clean(exclude=["password"])
                user.save()
        except DjangoValidationError as error:
            raise ValidationError(error.message_dict if hasattr(error, "message_dict") else error.messages) from error
        except IntegrityError as error:
            raise UserConflict("A user with this email already exists.") from error
        data = self.serialize_user(request, user, self.counts_by_user(request, [user]))
        return Response({"jsonapi": {"version": "1.1"}, "data": data})

    def delete(self, request, pk):
        try:
            user = get_user_model()._default_manager.exclude(username="AnonymousUser").get(pk=pk, is_active=True)
        except get_user_model().DoesNotExist as error:
            raise Http404 from error
        if not _is_admin(request.user) and request.user.pk != user.pk:
            raise PermissionDenied("You may delete only your own account.")
        deletable, errors = check_user_deletion_rules(user)
        if not deletable:
            raise PermissionDenied({"detail": "User deletion rules prevent this account from being deleted.",
                                    "reasons": errors})
        with transaction.atomic():
            user.delete()
        return Response(status=204)


class UserCollectionView(UserView):
    """Collection routes support reads and account creation only."""

    http_method_names = ["get", "post", "head", "options"]


class UserDetailView(UserView):
    """Detail routes support reads and authorized account edits/deletes."""

    http_method_names = ["get", "patch", "delete", "head", "options"]
    openapi_filter_fields = ()
    openapi_sort_fields = ()


class UserRelationshipView(JSONAPIErrorMixin, APIView):
    """Read-only user detail actions for resources and groups."""

    permission_classes = [IsAuthenticated]
    renderer_classes = [JSONAPIRenderer]

    def _target(self, request, pk):
        try:
            return UserView().get_queryset(request).get(pk=pk)
        except get_user_model().DoesNotExist as error:
            raise Http404 from error

    @staticmethod
    def _page(request, queryset):
        number, size = parse_page(request.query_params, default_size=DEFAULT_PAGE_SIZE)
        total = queryset.count()
        items = list(queryset[(number - 1) * size:number * size])
        pages = max(1, (total + size - 1) // size)
        query = {key: value for key, value in request.query_params.items() if key not in {"page[number]", "page[size]"}}
        def link(page):
            return request.build_absolute_uri(request.path + "?" + urlencode({
                **query, "page[number]": page, "page[size]": size,
            }))
        links = {
            "self": request.build_absolute_uri(), "first": link(1), "last": link(pages),
            "prev": link(number - 1) if number > 1 else None,
            "next": link(number + 1) if number < pages else None,
        }
        return items, links, {"number": number, "size": size, "total": total, "pages": pages}

    @extend_schema(parameters=pagination_parameters())
    def get(self, request, pk, relation):
        validate_query_parameters(request.query_params, allowed={"page[number]", "page[size]"})
        if relation not in {"resources", "groups"}:
            raise Http404
        target = self._target(request, pk)
        if relation == "resources":
            permitted = get_objects_for_user(target, "base.view_resourcebase")
            queryset = ResourceBase.objects.filter(pk__in=permitted.values("pk")).order_by("title", "pk")
            queryset = get_visible_resources(
                queryset, request.user, request=request,
                admin_approval_required=settings.ADMIN_MODERATE_UPLOADS,
                unpublished_not_visible=settings.RESOURCE_PUBLISHING,
                private_groups_not_visibile=settings.GROUP_PRIVATE_RESOURCES,
            )
            items, links, page = self._page(request, queryset)
            data = [{
                "type": "resources", "id": str(resource.pk), "attributes": {
                    "uuid": str(resource.uuid), "title": resource.title,
                    "resource-type": resource.polymorphic_ctype.model,
                    "detail-url": resource.detail_url, "thumbnail-url": resource.thumbnail_url,
                },
                "relationships": {"owner": {"data": {
                    "type": "users", "id": str(resource.owner_id),
                } if resource.owner_id else None}},
            } for resource in items]
        else:
            memberships = GroupMember.objects.filter(user=target).values("group_id")
            visible_groups = get_user_visible_groups(request.user, include_public_invite=True)
            visible_ids = [group.pk for group in visible_groups]
            queryset = GroupProfile.objects.filter(pk__in=memberships).filter(pk__in=visible_ids).order_by("title", "pk")
            items, links, page = self._page(request, queryset)
            data = [{
                "type": "groups", "id": str(group.pk), "attributes": {
                    "title": group.title, "slug": group.slug, "access": group.access,
                },
            } for group in items]
        return Response({
            "jsonapi": {"version": "1.1"}, "links": links, "data": data,
            "meta": {"page": page},
        })


class UserActionView(JSONAPIErrorMixin, APIView):
    """Explicit, auditable replacements for the two mutating v2 user actions."""

    permission_classes = [IsAuthenticated]
    renderer_classes = [JSONAPIRenderer]

    @staticmethod
    def _attributes(request, expected_type):
        body = request.data
        data = body.get("data") if isinstance(body, dict) else None
        if not isinstance(data, dict) or data.get("type") != expected_type:
            raise ValidationError({"data": f"Send a JSON:API resource of type '{expected_type}'."})
        attributes = data.get("attributes", {})
        if not isinstance(attributes, dict):
            raise ValidationError({"data.attributes": "Must be an object."})
        return attributes

    @staticmethod
    def _target(request, pk):
        try:
            return UserView().get_queryset(request).get(pk=pk)
        except get_user_model().DoesNotExist as error:
            raise Http404 from error

    def post(self, request, pk, action):
        if action == "remove-group-manager":
            return self.remove_group_manager(request, pk)
        if action == "transfer-resources":
            return self.transfer_resources(request, pk)
        raise Http404

    def remove_group_manager(self, request, pk):
        target = self._target(request, pk)
        if not _is_admin(request.user):
            raise PermissionDenied("Only staff users may change group managers.")
        attributes = self._attributes(request, "user-group-manager-removals")
        unknown = set(attributes) - {"groups", "all"}
        if unknown:
            raise ValidationError({f"attributes.{field}": "This field is not supported." for field in sorted(unknown)})
        all_groups = attributes.get("all", False)
        group_ids = attributes.get("groups", [])
        if not isinstance(all_groups, bool) or not isinstance(group_ids, list) or any(
            isinstance(value, bool) or not str(value).isdigit() for value in group_ids
        ):
            raise ValidationError({"attributes.groups": "Use an array of GroupProfile IDs and a boolean 'all'."})
        if all_groups and group_ids:
            raise ValidationError({"attributes": "Choose either 'all' or explicit 'groups', not both."})
        if not all_groups and not group_ids:
            raise ValidationError({"attributes.groups": "At least one group ID is required."})

        managed = GroupProfile.objects.filter(
            groupmember__user=target, groupmember__role=GroupMember.MANAGER
        ).select_related("group").distinct()
        if all_groups:
            selected = list(managed)
            invalid_ids = []
        else:
            requested_ids = {int(value) for value in group_ids}
            selected = list(managed.filter(pk__in=requested_ids))
            invalid_ids = sorted(requested_ids - {group.pk for group in selected})
        with transaction.atomic():
            for group in selected:
                group.demote(target)
        return Response({
            "jsonapi": {"version": "1.1"},
            "meta": {"demoted": [str(group.pk) for group in selected], "invalid-group-ids": invalid_ids},
        }, status=400 if invalid_ids else 200)

    def transfer_resources(self, request, pk):
        if not _is_admin(request.user):
            raise PermissionDenied("Staff access is required to transfer resources.")
        target_user = self._target(request, pk)
        attributes = self._attributes(request, "resource-ownership-transfer")
        unknown = set(attributes) - {"new-owner", "current-owner", "resources"}
        if unknown:
            raise ValidationError({f"attributes.{field}": "This field is not supported." for field in sorted(unknown)})
        new_owner_id = attributes.get("new-owner")
        if new_owner_id is None:
            raise ValidationError({"attributes.new-owner": "This field is required."})
        resource_ids = attributes.get("resources")
        if resource_ids is not None and (
            not isinstance(resource_ids, list)
            or not resource_ids
            or any(isinstance(value, bool) or not str(value).isdigit() for value in resource_ids)
        ):
            raise ValidationError({"attributes.resources": "Use a non-empty array of resource IDs, or omit it to transfer all."})
        try:
            new_owner = get_user_model()._default_manager.get(pk=new_owner_id, is_active=True)
            source_owner = get_user_model()._default_manager.get(
                pk=attributes.get("current-owner", target_user.pk), is_active=True
            )
        except (get_user_model().DoesNotExist, ValueError, TypeError) as error:
            raise ValidationError({"attributes": "The new or current owner does not identify an active user."}) from error
        if new_owner.pk == source_owner.pk:
            raise ValidationError({"attributes.new-owner": "Resources cannot be transferred to their current owner."})

        queryset = ResourceBase.objects.filter(owner=source_owner)
        if resource_ids is not None:
            resource_ids = {int(value) for value in resource_ids}
            found_ids = set(queryset.filter(pk__in=resource_ids).values_list("pk", flat=True))
            if found_ids != resource_ids:
                raise PermissionDenied("One or more resources do not belong to the current owner.")
            queryset = queryset.filter(pk__in=resource_ids)
        if source_owner.pk != target_user.pk and not request.user.is_superuser:
            raise PermissionDenied("Staff may transfer resources only from the selected user.")

        transferred = 0
        with transaction.atomic():
            for resource in queryset.iterator():
                resource_manager_registry.get_for_instance(resource).transfer_ownership(
                    resource, new_owner, source_owner
                )
                transferred += 1
        return Response({"jsonapi": {"version": "1.1"}, "meta": {"transferred": transferred}})
