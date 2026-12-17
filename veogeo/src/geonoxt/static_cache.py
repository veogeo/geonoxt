"""Cache versioned MapStore entry points across normal browser reloads."""

import re

_VERSION = re.compile(r"geonode-mapstore-client-v[^&]+-[0-9a-f]{40}")


class VersionedStaticCacheMiddleware:
    """Add immutable only to public, versioned MapStore JS and CSS responses."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        path = request.path_info
        version = request.META.get("QUERY_STRING", "")
        if (
            request.method in {"GET", "HEAD"}
            and path.startswith("/static/mapstore/")
            and path.endswith((".js", ".css"))
            and _VERSION.fullmatch(version)
            and response.status_code in {200, 304}
            and "public" in response.get("Cache-Control", "").lower()
        ):
            response["Cache-Control"] = "max-age=315360000, public, immutable"
        return response
