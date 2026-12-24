"""GeoNoXT-owned request authentication rules for API v4 clients."""

import re
from datetime import timedelta
from urllib.parse import urlsplit

from django.conf import settings
from django.core.exceptions import ImproperlyConfigured
from django.utils import timezone
from django.utils.module_loading import import_string
from drf_spectacular.utils import extend_schema
from rest_framework import serializers
from rest_framework.permissions import AllowAny
from rest_framework.renderers import JSONRenderer
from rest_framework.response import Response
from rest_framework.views import APIView

from .http import V4ExceptionMixin


class RequestRulesDocumentSerializer(serializers.Serializer):
    rules = serializers.ListField(child=serializers.DictField())


class BaseRequestRulesHandler:
    """Base for optional request rule providers configured by GeoNoXT."""

    def get_rules(self, request):
        return []


def _escaped_url(value, setting_name):
    value = (value or "").rstrip("/")
    if not value:
        return ""
    parsed = urlsplit(value)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        raise ImproperlyConfigured(f"{setting_name} must be an absolute HTTP(S) URL.")
    if parsed.username or parsed.password:
        raise ImproperlyConfigured(f"{setting_name} must not contain embedded credentials.")
    return re.escape(value)


def _geoserver_location():
    ogc_server = getattr(settings, "OGC_SERVER", {}) or {}
    default_server = ogc_server.get("default", {}) or {}
    return default_server.get("PUBLIC_LOCATION") or getattr(settings, "GEOSERVER_PUBLIC_LOCATION", "")


def _geoserver_bearer_enabled():
    # Keep the old setting as a compatibility fallback for deployments that
    # have not yet adopted the GeoNoXT-wide name.
    return getattr(
        settings,
        "NOXT_GEOSERVER_BEARER_ENABLED",
        getattr(settings, "NOXT_MAPSTORE_GEOSERVER_BEARER_ENABLED", False),
    )


def _builtin_rules(request):
    rules = []
    if _geoserver_bearer_enabled():
        location = _escaped_url(getattr(settings, "GEOSERVER_PUBLIC_LOCATION", ""), "GEOSERVER_PUBLIC_LOCATION")
        if not location:
            raise ImproperlyConfigured(
                "GEOSERVER_PUBLIC_LOCATION is required when GeoServer bearer rules are enabled."
            )
        django_request = getattr(request, "_request", request)
        expires_in = int(
            getattr(django_request, "expires_in", getattr(settings, "ACCESS_TOKEN_EXPIRE_SECONDS", 3600))
        )
        rules.append({
            "urlPattern": f"^{location}(?:/|$).*",
            "headers": {"Authorization": "Bearer ${securityToken}"},
            "expires": (timezone.now() + timedelta(seconds=expires_in)).isoformat(),
        })

    if getattr(settings, "NOXT_GEOSERVER_CLOUD_ENABLED", False):
        geoserver_location = _escaped_url(_geoserver_location(), "GEOSERVER_PUBLIC_LOCATION")
        if geoserver_location:
            rules.append({
                "urlPattern": (
                    f"^{geoserver_location}/(?:[^/?#]+/)*(?:ows|wms|wfs|wcs|wps)/?(?:[?#].*)?$"
                ),
                "headers": {"Authorization": "Bearer ${securityToken}"},
            })

    geonode_url = _escaped_url(getattr(settings, "SITEURL", ""), "SITEURL")
    if geonode_url:
        rules.extend([
            {
                "urlPattern": f"^(?:{geonode_url})?/api/v4(?:/.*)?(?:[?#].*)?$",
                "headers": {"Authorization": "Bearer ${securityToken}"},
            },
            {
                "urlPattern": f"^(?:{geonode_url})?/gsxt(?:/.*)?(?:[?#].*)?$",
                "headers": {"Authorization": "Bearer ${securityToken}"},
            },
        ])
    return rules


def _extension_rules(request):
    rules = []
    for handler_path in getattr(settings, "GEONODE_API_V4_REQUEST_RULE_HANDLERS", ()):
        handler_class = import_string(handler_path) if isinstance(handler_path, str) else handler_path
        if not isinstance(handler_class, type) or not issubclass(handler_class, BaseRequestRulesHandler):
            raise ImproperlyConfigured(
                "GEONODE_API_V4_REQUEST_RULE_HANDLERS entries must be "
                "BaseRequestRulesHandler subclasses."
            )
        rules.extend(handler_class().get_rules(request) or [])
    return rules


def get_request_rules(request):
    if not getattr(getattr(request, "user", None), "is_authenticated", False):
        return []
    return [*_builtin_rules(request), *_extension_rules(request)]


class RequestRulesView(V4ExceptionMixin, APIView):
    """Return request rules using GeoNoXT's API v4 contract, independently of MapStore."""

    permission_classes = [AllowAny]
    renderer_classes = [JSONRenderer]
    openapi_response_serializers = {200: RequestRulesDocumentSerializer}

    @extend_schema(responses={200: RequestRulesDocumentSerializer})
    def get(self, request):
        response = Response({"rules": get_request_rules(request)})
        response["Cache-Control"] = "private, no-store"
        return response
