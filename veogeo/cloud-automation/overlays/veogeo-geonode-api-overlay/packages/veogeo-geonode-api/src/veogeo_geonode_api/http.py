"""Shared HTTP contract for the v4 plugins."""

from rest_framework.parsers import JSONParser
from rest_framework.renderers import BrowsableAPIRenderer, JSONRenderer
from rest_framework.views import exception_handler


class JSONAPIRenderer(JSONRenderer):
    media_type = "application/vnd.api+json"
    format = "jsonapi"


class JSONAPIParser(JSONParser):
    media_type = JSONAPIRenderer.media_type


class V4ExceptionMixin:
    def get_exception_handler(self):
        # GeoNode's v2 handler changes the envelope and strips authentication challenges.
        return exception_handler


class JSONAPIErrorMixin(V4ExceptionMixin):
    parser_classes = [JSONAPIParser, JSONParser]

    def get_renderers(self):
        renderers = super().get_renderers()
        if not any(isinstance(renderer, BrowsableAPIRenderer) for renderer in renderers):
            renderers.append(BrowsableAPIRenderer())
        return renderers

    def handle_exception(self, exc):
        response = super().handle_exception(exc)
        detail = response.data
        if isinstance(detail, dict):
            detail = detail.get("detail") if set(detail) == {"detail"} else "; ".join(
                f"{key}: {value}" for key, value in detail.items()
            )
        elif isinstance(detail, list):
            detail = "; ".join(str(value) for value in detail)
        response.data = {"jsonapi": {"version": "1.1"}, "errors": [{
            "status": str(response.status_code), "title": response.status_text, "detail": str(detail),
        }]}
        return response
