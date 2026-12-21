"""Public, read-only API documentation; never introspects private operations."""
from importlib.resources import files

from django.conf import settings
from django.contrib.auth.decorators import login_not_required
from django.http import FileResponse, Http404, HttpResponse, JsonResponse
from django.middleware.csrf import get_token
from django.urls import NoReverseMatch, Resolver404, resolve, reverse
from django.utils.html import format_html
from django.views.decorators.cache import never_cache
from urllib.parse import urlencode
from django.views.decorators.http import require_safe

BASE_PATH = "/api/v4"
COLLECTIONS = {
    "resources": ("resource-list", "List visible resources"),
    "datasets": ("dataset-list", "List visible datasets"),
    "maps": ("map-list", "List visible maps"),
    "documents": ("document-list", "List visible documents"),
    "geoapps": ("geoapp-list", "List visible GeoApps"),
}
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
    if (docs.schema === "../openapi.json" && docs.csrfToken && docs.csrfHeader &&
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


def _is_installed(name, route_name, namespace):
    try:
        match = resolve(f"{BASE_PATH}/{name}/")
    except Resolver404:
        return False
    return match.url_name == route_name and namespace in match.namespaces


@login_not_required
@require_safe
def public_schema(request):
    bearer = [{"BearerAuth": []}]
    paths = {}
    for name, (route, summary) in COLLECTIONS.items():
        if not _is_installed(name, route, "veogeo_resources_v4"):
            continue
        paths[f"/{name}/"] = {"get": {
            "operationId": f"list_{name}",
            "summary": summary,
            "security": bearer + [{}],
            "parameters": [{
                "name": "filter[ids]",
                "in": "query",
                "schema": {"type": "string"},
                "description": "Comma-separated positive resource IDs.",
            }],
            "responses": {
                "200": {
                    "description": "Visible resources in a JSON:API document.",
                    "content": {"application/vnd.api+json": {
                        "schema": {"type": "object", "required": ["data"],
                                   "properties": {"data": {"type": "array", "items": {"type": "object"}}}},
                    }},
                },
                "401": {"description": "Invalid bearer token."},
                "403": {"description": "Permission denied."},
            },
        }}
    if _is_installed("userinfo", "userinfo", "veogeo_identity_v4"):
        paths["/userinfo/"] = {"get": {
            "operationId": "read_own_userinfo",
            "summary": "Read the signed-in user's own information",
            "security": bearer,
            "responses": {
                "200": {"description": "Current user's own information."},
                "401": {"description": "Authentication required."},
                "403": {"description": "Permission denied."},
            },
        }}
    return JsonResponse({
        "openapi": "3.1.0",
        "info": {
            "title": "GeoNoXT API v4 — Public reference",
            "version": "4",
            "description": (
                "Read-only public reference. For protected requests, open Authorization in Swagger "
                "and provide an existing GeoNoXT access token over HTTPS. "
                "API permissions still apply. ReDoc is reference-only."
            ),
        },
        "servers": [{"url": BASE_PATH}],
        "paths": paths,
        "components": {"securitySchemes": {"BearerAuth": {"type": "http", "scheme": "bearer"}}},
    })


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
        link = (format_html('<nav><a href="{}?{}">Sign in for the full reference</a></nav>',
                            login, urlencode({"next": target + "?schema=full"}))
                if login and login.startswith("/") and not login.startswith("//") else "")
    return ("../openapi.json" if full else "../openapi-public.json"), link


@login_not_required
@require_safe
@never_cache
def public_swagger(request):
    schema, navigation = _docs_mode(request, "api-v4-swagger")
    csrf = ""
    if schema == "../openapi.json" and request.is_secure():
        header = settings.CSRF_HEADER_NAME.removeprefix("HTTP_").replace("_", "-")
        csrf = format_html(' data-csrf-token="{}" data-csrf-header="{}"', get_token(request), header)
    return _html(format_html(
        '{}<link rel="stylesheet" href="../docs-assets/swagger-ui.css">'
        '<div id="swagger-ui" data-schema="{}"{}></div>'
        '<script src="../docs-assets/swagger-ui-bundle.js"></script>'
        '<script src="../docs-assets/swagger-init.js?v=2"></script>', navigation, schema, csrf))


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
