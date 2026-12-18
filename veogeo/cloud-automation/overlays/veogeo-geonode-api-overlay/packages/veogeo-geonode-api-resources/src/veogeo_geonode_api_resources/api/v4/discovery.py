from urllib.parse import parse_qsl, urlencode, urljoin, urlsplit, urlunsplit

from django.conf import settings
from geonode.utils import OGC_Servers_Handler
from rest_framework.exceptions import PermissionDenied
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView
from veogeo_geonode_api.http import JSONAPIErrorMixin, JSONAPIRenderer

OGC_VERSIONS = {"WMS": "1.3.0", "WCS": "2.0.1", "WFS": "1.1.0"}
CAPABILITIES_KEYS = {"service", "request", "version", "acceptversions", "acceptformats", "sections", "updatesequence"}


def _public_url(value, *, extra_query=None):
    if not value:
        return None
    parsed = urlsplit(urljoin(settings.SITEURL, value))
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        return None
    # Only publish OGC query parameters. Credentials belong in HTTP authorization.
    query = {
        key.lower(): value
        for key, value in parse_qsl(parsed.query)
        if key.lower() in CAPABILITIES_KEYS
    }
    query.update(extra_query or {})
    return urlunsplit((parsed.scheme, parsed.netloc.rsplit("@", 1)[-1], parsed.path, urlencode(query), ""))


class OWSEndpointsView(JSONAPIErrorMixin, APIView):
    permission_classes = [AllowAny]
    renderer_classes = [JSONAPIRenderer]

    def get(self, request):
        if getattr(settings, "API_LOCKDOWN", False) and not request.user.is_authenticated:
            raise PermissionDenied("Sign in to discover this site's OWS endpoints.")

        ogc = OGC_Servers_Handler(settings.OGC_SERVER)["default"]
        public_location = ogc.PUBLIC_LOCATION
        ows_url = getattr(settings, "VEOGEO_API_V4_OWS_URL", ogc.OWS_LOCATION)
        if ows_url is None and public_location:
            base = _public_url(public_location)
            if base:
                parsed = urlsplit(base)
                ows_url = urlunsplit((parsed.scheme, parsed.netloc, parsed.path.rstrip("/") + "/ows", "", ""))

        def endpoint(identifier, kind, url):
            return {"type": "ows-endpoints", "id": identifier, "attributes": {"service": kind, "url": url}}

        data = []
        for service, version in OGC_VERSIONS.items():
            url = _public_url(ows_url, extra_query={
                "service": service, "request": "GetCapabilities", "version": version,
            })
            if url:
                data.append(endpoint(service.lower(), f"OGC:{service}", url))
        for name, config in settings.CATALOGUE.items():
            url = _public_url(config.get("URL"))
            if url:
                data.append(endpoint(f"csw:{name}", "OGC:CSW", url))
        if site_url := _public_url(settings.SITEURL):
            data.append(endpoint("site", "WWW:LINK", site_url))

        return Response({"jsonapi": {"version": "1.1"}, "data": data})
