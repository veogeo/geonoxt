"""Describe the installed v4 URL contracts without calling individual views."""

from importlib import import_module

from django.conf import settings
from django.http import Http404
from django.urls import URLResolver, reverse
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema
from rest_framework.exceptions import PermissionDenied
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from .http import V4ExceptionMixin


def _routes(patterns, prefix):
    for pattern in patterns:
        path = prefix + str(pattern.pattern).removeprefix("^").removesuffix("$").removesuffix(r"\Z")
        if isinstance(pattern, URLResolver):
            yield from _routes(pattern.url_patterns, path)
            continue
        callback = pattern.callback
        view = getattr(callback, "view_class", None)
        if view is None:
            continue
        options = callback.view_initkwargs.get("http_method_names", view.http_method_names)
        methods = [method.upper() for method in options if hasattr(view, method) or (method == "head" and hasattr(view, "get"))]
        yield path, methods


def describe_collections(plugins):
    collections = {}
    for _, plugin in plugins:
        urlconf = import_module(plugin.urlconf)
        prefix = f"{plugin.prefix}/" if plugin.prefix else ""
        declarations = getattr(urlconf, "schema_contracts", {})
        for path, methods in _routes(urlconf.urlpatterns, prefix):
            collection = path.split("/", 1)[0]
            if not collection or not collection.replace("-", "").replace("_", "").isalnum():
                continue
            item = collections.setdefault(collection, {"routes": []})
            item["routes"].append({"path": path, "methods": methods})
            item.update(declarations.get(collection, {}))
    return collections


def resource_contract(resource_type, attributes, *, filters=(), sort=(), relationships=(), writable=(), page_size=None, max_page_size=100):
    """Declare the public fields without guessing value types from internal models."""
    return {
        "resource": {
            "$schema": "https://json-schema.org/draft/2020-12/schema",
            "type": "object",
            "required": ["type", "id", "attributes"],
            "properties": {
                "type": {"const": resource_type},
                "id": {"type": "string", "pattern": r"^[1-9][0-9]*$"},
                "attributes": {"type": "object", "properties": {name: {} for name in attributes.split()}},
                "relationships": {"type": "object", "properties": {name: {} for name in relationships}},
            },
        },
        "filters": [f"filter[{name}]" for name in sorted(filters)],
        "sort": sorted(sort),
        "writable-fields": list(writable),
        **({"pagination": {"default-size": page_size, "max-size": max_page_size, "first-page": 1}} if page_size else {}),
    }


class ApiDiscoveryView(V4ExceptionMixin, APIView):
    permission_classes = [AllowAny]
    collections = None

    @extend_schema(responses={200: OpenApiTypes.OBJECT})
    def get(self, request, collection=None):
        if getattr(settings, "API_LOCKDOWN", False) and not request.user.is_authenticated:
            raise PermissionDenied("Sign in to discover API contracts.")
        if collection is not None:
            contract = self.collections.get(collection)
            if contract is None:
                raise Http404
            return Response({"collection": collection, **contract})
        match = request.resolver_match
        prefix = f"{match.namespace}:" if match and match.namespace else ""
        return Response({
            "version": "4",
            "schema": request.build_absolute_uri(reverse(f"{prefix}api-v4-schema")),
            "collections": {
                key: request.build_absolute_uri(reverse(f"{prefix}api-v4-collection-schema", kwargs={"collection": key}))
                for key in sorted(self.collections)
            },
        })
