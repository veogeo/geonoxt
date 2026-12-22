"""Public API reference; documented operations retain their own access checks."""
from importlib.resources import files

from django.conf import settings
from django.contrib.auth.decorators import login_not_required
from django.http import FileResponse, Http404, HttpResponse, JsonResponse
from django.middleware.csrf import get_token
from django.urls import NoReverseMatch, reverse
from django.utils.html import format_html
from django.views.decorators.cache import never_cache
from urllib.parse import urlencode
from django.views.decorators.http import require_safe

from .openapi import OpenAPISchemaView

BASE_PATH = "/api/v4"
ASSETS = {
    "swagger-ui.css": ("swagger-ui-dist/swagger-ui.css", "text/css"),
    "swagger-ui-bundle.js": ("swagger-ui-dist/swagger-ui-bundle.js", "text/javascript"),
    "redoc.standalone.js": ("redoc/bundles/redoc.standalone.js", "text/javascript"),
}
JS = br"""const docs = document.getElementById("swagger-ui").dataset;
SwaggerUIBundle({
  url: docs.schema,
  dom_id: "#swagger-ui",
  persistAuthorization: false,
  validatorUrl: null,
  requestInterceptor(request) {
    const target = new URL(request.url, window.location.href);
    if (target.origin !== window.location.origin) throw new Error("Cross-origin API request disabled");
    const auth = Object.keys(request.headers || {}).some(key => key.toLowerCase() === "authorization");
    if (auth && target.protocol !== "https:") throw new Error("Use HTTPS for authenticated API requests");
    const method = String(request.method || "GET").toUpperCase();
    const safe = ["GET", "HEAD", "OPTIONS", "TRACE"].includes(method);
    if (docs.csrfToken && docs.csrfHeader &&
        target.protocol === "https:" && !safe && target.pathname.startsWith("/api/v4/") &&
        !/^\/api\/v4\/(?:swagger(?:\/|$)|redoc(?:\/|$)|docs-assets(?:\/|$)|openapi(?:-public)?\.json$)/.test(target.pathname) &&
        !/%(?:2e|2f|5c|25)/i.test(target.pathname)) {
      request.headers = request.headers || {};
      const headerExists = Object.keys(request.headers).some(key => key.toLowerCase() === docs.csrfHeader.toLowerCase());
      if (!headerExists) request.headers[docs.csrfHeader] = docs.csrfToken;
      request.redirect = "error";
    }
    return request;
  },
  presets: [SwaggerUIBundle.presets.apis]
});"""


# These OpenAPI objects are name-indexed maps, not annotation objects. For
# example, a schema property named "default" or a response named "default"
# remains a meaningful part of the contract after removing literal examples.
_NAME_MAPS = frozenset({
    "paths", "properties", "patternProperties", "$defs", "definitions",
    "dependentSchemas", "schemas", "parameters", "headers", "responses",
    "requestBodies", "callbacks", "links", "securitySchemes", "content",
    "encoding", "webhooks",
})


def _public_contract(node, *, name_map=False):
    """Copy structure, not example/default payloads or deployment URLs."""
    if isinstance(node, list):
        return [_public_contract(item) for item in node]
    if not isinstance(node, dict):
        return node
    if name_map:
        return {name: _public_contract(value) for name, value in node.items()}
    result = {}
    for key, value in node.items():
        if key in {"example", "examples", "default", "externalDocs"}:
            continue
        if key == "servers":
            result[key] = [{"url": BASE_PATH}]
        else:
            result[key] = _public_contract(value, name_map=key in _NAME_MAPS and isinstance(value, dict))
    return result


@login_not_required
@require_safe
@never_cache
def public_schema(request):
    # Use the same generator and installed v4 URLConf as the full reference.
    # In particular, do not pass the caller's request/User/headers or invoke
    # API operations. Public means "document all operations", not "allow them".
    generator = OpenAPISchemaView.generator_class(urlconf=OpenAPISchemaView.urlconf)
    schema = _public_contract(generator.get_schema(request=None, public=True))
    schema["servers"] = [{"url": BASE_PATH}]
    schema["info"]["title"] = "GeoNoXT API v4 — API reference"
    schema["info"]["description"] = (
        "Complete reference of the installed API v4 routes. "
        "Sign in to GeoNoXT or use Authorize in Swagger with an existing access token over HTTPS. "
        "Each request still enforces its own authentication, authorization and resource permissions. "
        "Service-only operations may require additional credentials. "
        "ReDoc is reference-only."
    )
    return JsonResponse(schema)


def _html(body):
    response = HttpResponse("<!doctype html><html lang='en'><meta charset='utf-8'>"
                            "<meta name='viewport' content='width=device-width,initial-scale=1'>"
                            "<title>GeoNoXT API v4</title>" + body + "</html>")
    response["Content-Security-Policy"] = (
        "default-src 'none'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
        "connect-src 'self'; img-src 'self' data:; font-src 'self'; base-uri 'none'; "
        "frame-ancestors 'none'; form-action 'none'; worker-src 'self' blob:"
    )
    response["Referrer-Policy"] = "no-referrer"
    return response


def _docs_mode(request, route):
    signed_in = bool(getattr(getattr(request, "user", None), "is_authenticated", False))
    full = signed_in and request.GET.get("schema") == "full"
    target = reverse(route)
    if signed_in:
        link = format_html('<nav><a href="{}">Public reference</a> · <a href="{}?schema=full">Full reference</a></nav>',
                           target, target)
    else:
        try:
            login = reverse("account_login")
        except NoReverseMatch:
            login = None
        link = (format_html('<nav><a href="{}?{}">Sign in to make authenticated requests</a></nav>',
                            login, urlencode({"next": target}))
                if login and login.startswith("/") and not login.startswith("//") else "")
    return ("../openapi.json" if full else "../openapi-public.json"), link


@login_not_required
@require_safe
@never_cache
def public_swagger(request):
    schema, navigation = _docs_mode(request, "api-v4-swagger")
    csrf = ""
    if getattr(getattr(request, "user", None), "is_authenticated", False) and request.is_secure():
        header = settings.CSRF_HEADER_NAME.removeprefix("HTTP_").replace("_", "-")
        csrf = format_html(' data-csrf-token="{}" data-csrf-header="{}"', get_token(request), header)
    return _html(format_html(
        '{}<link rel="stylesheet" href="../docs-assets/swagger-ui.css">'
        '<div id="swagger-ui" data-schema="{}"{}></div>'
        '<script src="../docs-assets/swagger-ui-bundle.js"></script>'
        '<script src="../docs-assets/swagger-init.js?v=3"></script>', navigation, schema, csrf))


@login_not_required
@require_safe
@never_cache
def public_redoc(request):
    schema, navigation = _docs_mode(request, "api-v4-redoc")
    return _html(format_html(
        '{}<redoc spec-url="{}" disable-google-font></redoc>'
        '<script src="../docs-assets/redoc.standalone.js"></script>', navigation, schema))


@login_not_required
@require_safe
def public_asset(request, name):
    if name == "swagger-init.js":
        response = HttpResponse(JS, content_type="text/javascript")
    elif name in ASSETS:
        relative_path, content_type = ASSETS[name]
        path = files("drf_spectacular_sidecar").joinpath("static", "drf_spectacular_sidecar", *relative_path.split("/"))
        response = FileResponse(path.open("rb"), content_type=content_type)
    else:
        raise Http404
    response["X-Content-Type-Options"] = "nosniff"
    response["Cache-Control"] = "public, max-age=86400"
    return response
