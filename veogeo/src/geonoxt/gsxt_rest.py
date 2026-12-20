"""Dataset-scoped GeoServer REST gateway for operations GeoServer ACL cannot express."""

import json
import logging
import re
import uuid
from datetime import timedelta
from urllib.parse import parse_qs, quote, urlencode, urljoin, urlsplit

import requests
from django.conf import settings
from django.core.cache import cache
from django.db.models import Q
from django.http import HttpResponse
from django.http.request import RawPostDataException
from django.utils import timezone
from rest_framework.authentication import SessionAuthentication
from rest_framework.parsers import BaseParser
from rest_framework.permissions import IsAuthenticated
from rest_framework.views import APIView

from geonode.geoserver.helpers import style_update
from geonode.geoserver.signals import geoserver_post_save_local
from geonode.layers.models import Dataset, Style
from geonoxt.models import GeoServerStyleScope
from geonoxt.oauth import GeoNodeCloudJWTAuthentication
from geonoxt.thumbnail_refresh import schedule_thumbnail


logger = logging.getLogger(__name__)

_STYLE_COLLECTION = re.compile(r"^rest/styles(?:\.(?:json|xml))?/?$")
_STYLE_ITEM = re.compile(r"^rest/styles/(?P<name>[^/]+)$")
_WORKSPACE_STYLE = re.compile(
    r"^rest/workspaces/(?P<workspace>[^/]+)/styles(?:/(?P<name>[^/]+))?(?:\.(?:json|xml))?/?$"
)
_LAYER_ITEM = re.compile(r"^rest/layers/(?P<layer>[^/]+?)(?:\.(?:json|xml))?/?$")
_SLD_CAPABILITIES = re.compile(r"^rest/sldservice/capabilities\.(?:json|xml)$")
_SLD_SERVICE = re.compile(r"^rest/sldservice/(?P<layer>[^/]+)/(?P<operation>[^/]+)(?:\.[^/]+)?$")
_IMPORTS = re.compile(
    r"^rest/imports(?:/(?P<import_id>[0-9]+)(?:\.(?:json|xml))?(?:/(?P<tail>.*))?)?/?$"
)
_IMPORT_TASKS = re.compile(
    r"^tasks(?:\.(?:json|xml))?(?:/(?P<task_id>[0-9]+)(?:\.(?:json|xml))?(?:/(?P<resource>.*))?)?$"
)
_TRANSIENT_STYLE = re.compile(r".*_ms_[A-Za-z0-9_-]+$")
_IMPORT_REGISTRY_KEY = "gsxt-import-registry"
_IMPORT_CONTEXT_TTL = 24 * 60 * 60
_PRINT_JOB_PREFIX = "gsxt-print-job:"
_PRINT_JOB_TTL = 10 * 60


def _dataset_typename(dataset):
    return dataset.typename or f"{dataset.workspace}:{dataset.name}"


def _style_name(raw_name, request):
    name = raw_name or request.query_params.get("name")
    if not name:
        return None
    name = name.rsplit("/", 1)[-1]
    if "." in name:
        name = name.rsplit(".", 1)[0]
    return name.rsplit(":", 1)[-1]


def _remember_style_context(dataset, style_name, user):
    if not style_name:
        return
    now = timezone.now()
    GeoServerStyleScope.objects.filter(expires_at__lte=now).delete()
    GeoServerStyleScope.objects.update_or_create(
        dataset_id=dataset.pk,
        user_id=user.pk,
        workspace=dataset.workspace,
        style_name=style_name,
        defaults={"expires_at": now + timedelta(seconds=_IMPORT_CONTEXT_TTL)},
    )


def _forget_style_context(dataset, style_name, user):
    if not style_name:
        return
    GeoServerStyleScope.objects.filter(
        dataset_id=dataset.pk,
        user_id=user.pk,
        workspace=dataset.workspace,
        style_name=style_name,
    ).delete()


def _style_is_attached(dataset, style_name):
    names = {style_name, style_name.rsplit(":", 1)[-1]}
    if dataset.default_style and dataset.default_style.name in names:
        return True
    return dataset.styles.filter(name__in=names).exists()


def _style_datasets(style_name):
    names = {style_name, style_name.rsplit(":", 1)[-1]}
    return list(
        Dataset.objects.filter(Q(styles__name__in=names) | Q(default_style__name__in=names)).distinct()
    )


def _style_visible_to_dataset(dataset, style_name, user):
    if _style_is_attached(dataset, style_name):
        return True
    return GeoServerStyleScope.objects.filter(
        dataset_id=dataset.pk,
        user_id=user.pk,
        workspace=dataset.workspace,
        style_name=style_name,
        expires_at__gt=timezone.now(),
    ).exists()


def _all_style_datasets_editable(user, style_name):
    return all(_has_permission(resource, user, "change_dataset_style") for resource in _style_datasets(style_name))


def _has_permission(dataset, user, permission):
    try:
        return bool(dataset.user_can(user, permission))
    except Exception:
        logger.exception("GeoNode permission lookup failed for dataset %s", dataset.pk)
        return False


def _reject(message, status):
    return HttpResponse(message, status=status, content_type="text/plain; charset=utf-8")


def _safe_rest_path(rest_path):
    path = (rest_path or "").lstrip("/")
    if not path.startswith("rest/") or "\\" in path or "\x00" in path:
        return None
    parts = path.split("/")
    if any(part in ("", ".", "..") for part in parts):
        return None
    if any(char in path for char in "?#"):
        return None
    return path


def _query_string(query_params):
    if hasattr(query_params, "lists"):
        query_params = [(key, value) for key, values in query_params.lists() for value in values]
    return urlencode(query_params, doseq=True)


def _upstream_url(rest_path, query_params=None):
    server = settings.OGC_SERVER["default"]
    rest_location = server.get("REST_LOCATION")
    if rest_location:
        base = rest_location.rstrip("/")
        suffix = rest_path.removeprefix("rest/")
    else:
        base = server["LOCATION"].rstrip("/") + "/rest"
        suffix = rest_path.removeprefix("rest/")
    url = base + "/" + quote(suffix, safe="/:@-._~")
    query = _query_string(query_params or {})
    return f"{url}?{query}" if query else url


def _raw_request_body(request):
    """Return the original body, including when a DRF parser already consumed it."""
    django_request = getattr(request, "_request", request)
    try:
        return django_request.body
    except RawPostDataException:
        # SLDXMLParser returns the untouched bytes. Restore them on Django's
        # request so GeoNode's style_update helper can read request.body too.
        parsed_body = getattr(request, "_data", None)
        if not isinstance(parsed_body, bytes):
            raise
        django_request._body = parsed_body
        return parsed_body


def _upstream_request(method, rest_path, request=None, query_params=None, body=None, extra_headers=None):
    headers = dict(extra_headers or {})
    if request is not None:
        content_type = getattr(request, "content_type", None)
        accept = request.headers.get("Accept")
        if content_type:
            headers.setdefault("Content-Type", content_type)
        if accept:
            headers.setdefault("Accept", accept)
    timeout = settings.OGC_SERVER["default"].get("TIMEOUT") or 60
    try:
        headers["Authorization"] = _geoserver_auth_header(request)
    except ValueError as error:
        response = requests.Response()
        response.status_code = 401
        response.headers["Content-Type"] = "text/plain; charset=utf-8"
        response._content = str(error).encode("utf-8")
        response._content_consumed = True
        return response
    try:
        return requests.request(
            method=method,
            url=_upstream_url(rest_path, query_params),
            data=body,
            headers=headers,
            timeout=timeout,
            allow_redirects=False,
        )
    except requests.RequestException:
        logger.exception("GeoServer REST request failed for %s %s", method, rest_path)
        response = requests.Response()
        response.status_code = 502
        response.headers["Content-Type"] = "text/plain; charset=utf-8"
        response._content = b"GeoServer REST service is unavailable."
        response._content_consumed = True
        return response


def _gateway_base(dataset):
    return f"{settings.SITEURL.rstrip('/')}/gsxt/datasets/{dataset.pk}/"


def _rewrite_response_urls(content, dataset):
    gateway = _gateway_base(dataset).encode()
    rest_gateway = gateway + b"rest/"
    server = settings.OGC_SERVER["default"]
    prefixes = {}
    rest_location = server.get("REST_LOCATION")
    if rest_location:
        prefixes[(rest_location.rstrip("/") + "/").encode()] = rest_gateway
    for source in (server.get("PUBLIC_LOCATION"), server.get("LOCATION")):
        if not source:
            continue
        prefixes.setdefault((source.rstrip("/") + "/").encode(), gateway)
        # GeoServer may advertise root-relative links instead of absolute URLs.
        path = urlsplit(source).path.rstrip("/")
        if path:
            prefixes[(path + "/rest/").encode()] = rest_gateway
    if not prefixes:
        return content
    # Consume the original separator with the prefix. Match the most specific
    # prefix first and replace in one pass so rewritten URLs stay untouched.
    by_length = sorted(prefixes, key=len, reverse=True)
    pattern = b"|".join(re.escape(prefix) for prefix in by_length)
    return re.sub(pattern, lambda match: prefixes[match.group()], content)


def _style_resource_extra_headers(method, path):
    """Avoid JSON content negotiation for raw SLD reads from GeoServer."""
    if method in ("GET", "HEAD") and path.lower().endswith(".sld"):
        return {"Accept": "*/*"}
    return None


def _response(upstream, dataset):
    content = _rewrite_response_urls(upstream.content, dataset) if upstream.content else b""
    content_type = upstream.headers.get("Content-Type", "application/octet-stream")
    result = HttpResponse(content, status=upstream.status_code, content_type=content_type)
    for header in ("Cache-Control", "Content-Disposition", "ETag", "Last-Modified", "Location"):
        value = upstream.headers.get(header)
        if value:
            if header == "Location":
                parsed = urlsplit(value)
                path = parsed.path
                if "/rest/" in path:
                    suffix = path.split("/rest/", 1)[1]
                    value = f"{_gateway_base(dataset)}rest/{suffix}"
                    if parsed.query:
                        value += f"?{parsed.query}"
            result[header] = value
    return result


def _print_base_url():
    configured = getattr(settings, "GSXT_PRINT_UPSTREAM_URL", None)
    if configured:
        return configured.rstrip("/") + "/"
    location = (
        settings.OGC_SERVER["default"].get("LOCATION")
        or settings.OGC_SERVER["default"].get("PUBLIC_LOCATION")
        or settings.GEOSERVER_PUBLIC_LOCATION
    )
    if not location:
        return None
    return urljoin(location.rstrip("/") + "/", "pdf/")


def _print_service_url(path, query_params=None):
    base = _print_base_url()
    if not base:
        return None
    url = urljoin(base, path)
    query = _query_string(query_params or {})
    return f"{url}?{query}" if query else url


def _geoserver_auth_header(request):
    if request is None:
        raise ValueError("GeoServer Cloud Bearer token is required.")
    authorization = request.headers.get("Authorization", "")
    if authorization.lower().startswith("bearer "):
        return authorization
    # Session-authenticated MapStore users are represented downstream by a JWT
    # minted for the same GeoNode user and the user's actual OIDC groups.
    from geonoxt.oauth import geonode_cloud_access_token_generator

    try:
        token = geonode_cloud_access_token_generator(getattr(request, "_request", request))
    except Exception as error:
        logger.exception("Could not mint a GeoServer Cloud token for the request")
        raise ValueError("GeoServer Cloud Bearer token is required.") from error
    return f"Bearer {token}"


def _print_upstream_request(method, path, request, query_params=None, body=None):
    url = _print_service_url(path, query_params)
    if not url:
        response = requests.Response()
        response.status_code = 503
        response.headers["Content-Type"] = "text/plain; charset=utf-8"
        response._content = b"GeoServer print service is not configured."
        response._content_consumed = True
        return response
    try:
        headers = {"Authorization": _geoserver_auth_header(request)}
        for header in ("Accept", "Content-Type"):
            if request.headers.get(header):
                headers[header] = request.headers[header]
    except ValueError as error:
        response = requests.Response()
        response.status_code = 401
        response.headers["Content-Type"] = "text/plain; charset=utf-8"
        response._content = str(error).encode("utf-8")
        response._content_consumed = True
        return response
    timeout = settings.OGC_SERVER["default"].get("TIMEOUT") or 60
    try:
        return requests.request(
            method=method,
            url=url,
            data=body,
            headers=headers,
            timeout=timeout,
            allow_redirects=False,
        )
    except requests.RequestException:
        logger.exception("GeoServer print request failed for %s", path)
        response = requests.Response()
        response.status_code = 502
        response.headers["Content-Type"] = "text/plain; charset=utf-8"
        response._content = b"GeoServer print service is unavailable."
        response._content_consumed = True
        return response


def _print_gateway_url(path):
    return f"{settings.SITEURL.rstrip('/')}/gsxt/pdf/{path}"


def _print_response(upstream):
    content = upstream.content or b""
    content_type = upstream.headers.get("Content-Type", "application/octet-stream")
    result = HttpResponse(content, status=upstream.status_code, content_type=content_type)
    for header in ("Cache-Control", "Content-Disposition", "ETag", "Last-Modified"):
        if upstream.headers.get(header):
            result[header] = upstream.headers[header]
    return result


def _validate_layer_reference(dataset, layer_name):
    return layer_name in {dataset.name, _dataset_typename(dataset)}


def _configured_geoserver_locations():
    server = settings.OGC_SERVER["default"]
    return tuple(
        location for location in (server.get("PUBLIC_LOCATION"), server.get("LOCATION")) if location
    )


def _is_geoserver_service_url(raw_url):
    if not isinstance(raw_url, str) or not raw_url:
        return False
    url = urljoin(settings.SITEURL, raw_url)
    parsed = urlsplit(url)
    for location in _configured_geoserver_locations():
        configured = urlsplit(location)
        root_path = configured.path.rstrip("/")
        if (parsed.scheme, parsed.netloc) == (configured.scheme, configured.netloc) and (
            parsed.path == root_path or parsed.path.startswith(root_path + "/")
        ):
            return True
    return False


def _print_allowed_external_host(host):
    host = (host or "").lower().rstrip(".")
    allowed = getattr(
        settings,
        "GSXT_PRINT_ALLOWED_HOSTS",
        ("tile.openstreetmap.org", "*.tile.openstreetmap.org"),
    )
    for entry in allowed:
        entry = str(entry).lower().strip().rstrip(".")
        if entry.startswith("*."):
            if host.endswith(entry[1:]):
                return True
        elif host == entry:
            return True
    return False


def _print_dataset_ids_for_layer(user, layer_name):
    layer_name = str(layer_name).strip()
    if not layer_name:
        return None
    if ":" in layer_name:
        workspace, name = layer_name.split(":", 1)
        matches = list(
            Dataset.objects.filter(workspace=workspace).filter(
                Q(typename=layer_name) | Q(name=name)
            )[:2]
        )
    else:
        matches = list(Dataset.objects.filter(Q(typename=layer_name) | Q(name=layer_name))[:2])
    if len(matches) != 1 or not _has_permission(matches[0], user, "view_resourcebase"):
        return None
    return {str(matches[0].pk)}


def _authorize_print_layer(user, layer):
    if not isinstance(layer, dict):
        return None, _reject("Print layer entries must be objects.", 400)
    layer_type = str(layer.get("type", "")).lower()
    if layer_type == "vector":
        return set(), None
    base_url = layer.get("baseURL") or layer.get("url")
    if not base_url:
        return None, _reject("Print layer is missing its service URL.", 400)
    parsed = urlsplit(urljoin(settings.SITEURL, str(base_url)))
    if _is_geoserver_service_url(str(base_url)):
        raw_names = layer.get("layers") or layer.get("layer")
        names = raw_names if isinstance(raw_names, list) else str(raw_names or "").split(",")
        if not names or any(not str(name).strip() for name in names):
            return None, _reject("GeoServer print layers must name their datasets.", 400)
        dataset_ids = set()
        for raw_name in names:
            authorized_ids = _print_dataset_ids_for_layer(user, raw_name)
            if authorized_ids is None:
                return None, _reject("A GeoServer print layer does not resolve to one GeoNode dataset.", 403)
            dataset_ids.update(authorized_ids)
        return dataset_ids, None

    # External basemaps can be enabled explicitly, but remote WMS/WMTS and
    # arbitrary image URLs cannot use this server-side renderer by default.
    if layer_type in ("osm", "xyz") and parsed.scheme == "https" and _print_allowed_external_host(parsed.hostname):
        return set(), None
    return None, _reject("Print requests may use GeoServer datasets and approved HTTPS basemaps only.", 403)


def _authorize_print_embedded_urls(user, value, key=""):
    if isinstance(value, dict):
        for child_key, child_value in value.items():
            error = _authorize_print_embedded_urls(user, child_value, str(child_key).lower())
            if error:
                return error
        return None
    if isinstance(value, list):
        for child_value in value:
            error = _authorize_print_embedded_urls(user, child_value, key)
            if error:
                return error
        return None
    if key == "baseurl" or not isinstance(value, str):
        return None
    if not any(marker in key for marker in ("url", "href", "src", "icon", "image")):
        return None
    if not value.lower().startswith(("http://", "https://")):
        return None
    resolved = urljoin(settings.SITEURL, value)
    parsed = urlsplit(resolved)
    if _is_geoserver_service_url(resolved):
        query = {name.lower(): items for name, items in parse_qs(parsed.query).items()}
        names = query.get("layer") or query.get("layers") or []
        if not names:
            return _reject("GeoServer print resources must identify their dataset.", 403)
        for name_group in names:
            for layer_name in name_group.split(","):
                if _print_dataset_ids_for_layer(user, layer_name) is None:
                    return _reject("You cannot print a legend or resource for this dataset.", 403)
        return None
    if parsed.scheme == "https" and _print_allowed_external_host(parsed.hostname):
        return None
    return _reject("Print requests cannot fetch unapproved external resources.", 403)


def _authorize_print_spec(user, spec):
    if not isinstance(spec, dict):
        return None, _reject("Print request body must be a JSON object.", 400)
    layers = list(spec.get("layers") or []) if isinstance(spec.get("layers", []), list) else []
    maps = spec.get("maps")
    if isinstance(maps, dict):
        for map_spec in maps.values():
            if isinstance(map_spec, dict) and isinstance(map_spec.get("layers"), list):
                layers.extend(map_spec["layers"])
    for page in spec.get("pages", []) if isinstance(spec.get("pages", []), list) else []:
        page_maps = page.get("maps") if isinstance(page, dict) else None
        if isinstance(page_maps, dict):
            for map_spec in page_maps.values():
                if isinstance(map_spec, dict) and isinstance(map_spec.get("layers"), list):
                    layers.extend(map_spec["layers"])
    if not layers:
        return None, _reject("Print request has no layers to authorize.", 400)
    dataset_ids = set()
    for layer in layers:
        layer_ids, error = _authorize_print_layer(user, layer)
        if error:
            return None, error
        dataset_ids.update(layer_ids)
    error = _authorize_print_embedded_urls(user, spec)
    if error:
        return None, error
    return sorted(dataset_ids), None


def _safe_print_result_url(result_url):
    base = _print_base_url()
    if not base or not isinstance(result_url, str):
        return None
    candidate = urljoin(base, result_url)
    base_parts = urlsplit(base)
    candidate_parts = urlsplit(candidate)
    base_path = base_parts.path.rstrip("/") + "/"
    if (candidate_parts.scheme, candidate_parts.netloc) != (base_parts.scheme, base_parts.netloc):
        return None
    if not candidate_parts.path.startswith(base_path) or ".." in candidate_parts.path.split("/"):
        return None
    return candidate


def _style_access(dataset, user, method, rest_path, request):
    collection = _STYLE_COLLECTION.fullmatch(rest_path)
    item = _STYLE_ITEM.fullmatch(rest_path)
    workspace = _WORKSPACE_STYLE.fullmatch(rest_path)
    if collection:
        style_name = _style_name(None, request)
    elif item:
        style_name = _style_name(item.group("name"), request)
    elif workspace:
        if workspace.group("workspace") != dataset.workspace:
            return None, _reject("Workspace does not match the GeoNode dataset.", 404)
        style_name = _style_name(workspace.group("name"), request)
    else:
        return None, _reject("Only GeoServer style resources are available under this workspace route.", 404)

    requested_workspace = request.query_params.get("workspace")
    if requested_workspace and requested_workspace != dataset.workspace:
        return None, _reject("Workspace does not match the GeoNode dataset.", 404)

    if method in ("GET", "HEAD"):
        if not _has_permission(dataset, user, "view_resourcebase"):
            return None, _reject("You cannot view this dataset.", 403)
        if style_name and not _style_visible_to_dataset(dataset, style_name, user):
            return None, _reject("Style is not associated with this dataset.", 404)
        if not style_name:
            return None, _reject("Unfiltered style collection reads are not exposed.", 405)
        return style_name, None

    if method not in ("POST", "PUT", "DELETE"):
        return None, _reject("Method is not supported for GeoServer styles.", 405)
    if not _has_permission(dataset, user, "change_dataset_style"):
        return None, _reject("You cannot change this dataset's style.", 403)
    if method == "POST" and not style_name:
        return None, _reject("Style creation requires a style name.", 400)

    if style_name:
        associated = _style_datasets(style_name)
        known_style = Style.objects.filter(name__in={style_name, style_name.rsplit(":", 1)[-1]}).exists()
        in_user_context = _style_visible_to_dataset(dataset, style_name, user)
        if known_style and not in_user_context:
            return None, _reject("Style is not associated with this dataset.", 403)
        if method in ("PUT", "DELETE") and not in_user_context:
            return None, _reject("Style is not scoped to this dataset.", 404)
        if associated and not _all_style_datasets_editable(user, style_name):
            return None, _reject("You cannot change a style shared with another dataset.", 403)
    return style_name, None


def _decode_layer_payload(request):
    try:
        payload = json.loads(request._request.body.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError, AttributeError):
        return None, _reject("Layer style updates require a JSON layer payload.", 400)
    layer = payload.get("layer") if isinstance(payload, dict) else None
    if not isinstance(layer, dict):
        return None, _reject("Layer style updates require a JSON layer object.", 400)
    return layer, None


def _layer_access(dataset, user, method, rest_path, request):
    match = _LAYER_ITEM.fullmatch(rest_path)
    if not match or not _validate_layer_reference(dataset, match.group("layer")):
        return None, _reject("Only the dataset's own GeoServer layer is available here.", 404)
    if method in ("GET", "HEAD"):
        if not _has_permission(dataset, user, "view_resourcebase"):
            return None, _reject("You cannot view this dataset.", 403)
        return None, None
    if method not in ("PUT", "PATCH"):
        return None, _reject("Only the dataset's default and available styles can be changed here.", 405)
    if not _has_permission(dataset, user, "change_dataset_style"):
        return None, _reject("You cannot change this dataset's style.", 403)

    layer_payload, error = _decode_layer_payload(request)
    if error:
        return None, error
    current_response = _upstream_request(
        "GET", rest_path, request=request, query_params={"quietOnNotFound": "true"},
        extra_headers={"Accept": "application/json"}
    )
    current_payload = _import_json(current_response) or {}
    current_layer = current_payload.get("layer", {})
    if current_response.status_code >= 300 or not isinstance(current_layer, dict):
        return None, _reject("Could not load the current GeoServer layer configuration.", 502)
    changed_fields = {
        key for key, value in layer_payload.items()
        if value != current_layer.get(key)
    }
    if changed_fields - {"defaultStyle", "styles"}:
        return None, _reject("Only defaultStyle and styles can be changed through this route.", 400)

    styles_value = layer_payload.get("styles", {})
    if styles_value:
        if not isinstance(styles_value, dict):
            return None, _reject("styles must be an object.", 400)
        styles = styles_value.get("style", [])
        styles = styles if isinstance(styles, list) else [styles]
        for style in styles:
            name = style.get("name") if isinstance(style, dict) else None
            if not name or not _style_visible_to_dataset(dataset, name, user):
                return None, _reject("Every selected style must be associated with this dataset.", 403)

    default_style = layer_payload.get("defaultStyle")
    if default_style:
        if not isinstance(default_style, dict):
            return None, _reject("defaultStyle must be an object.", 400)
        style_name = default_style.get("name")
        if style_name and not _style_visible_to_dataset(dataset, style_name, user):
            return None, _reject("The selected default style is not associated with this dataset.", 403)
    return None, None


def _sld_service_access(dataset, user, method, rest_path):
    if _SLD_CAPABILITIES.fullmatch(rest_path):
        if method not in ("GET", "HEAD"):
            return _reject("SLDService capabilities are read-only through this route.", 405)
        if not _has_permission(dataset, user, "view_resourcebase"):
            return _reject("You cannot view this dataset.", 403)
        return None
    match = _SLD_SERVICE.fullmatch(rest_path)
    if not match or not _validate_layer_reference(dataset, match.group("layer")):
        return _reject("SLDService can only query the dataset in context.", 404)
    if method not in ("GET", "HEAD"):
        return _reject("SLDService is read-only through this route.", 405)
    if not _has_permission(dataset, user, "view_resourcebase"):
        return _reject("You cannot view this dataset.", 403)
    return None


def _import_registry():
    value = cache.get(_IMPORT_REGISTRY_KEY, {})
    return value if isinstance(value, dict) else {}


def _remember_import(dataset, import_id):
    registry = _import_registry()
    registry[str(import_id)] = str(dataset.pk)
    cache.set(_IMPORT_REGISTRY_KEY, registry, timeout=_IMPORT_CONTEXT_TTL)


def _forget_import(import_id):
    registry = _import_registry()
    registry.pop(str(import_id), None)
    if registry:
        cache.set(_IMPORT_REGISTRY_KEY, registry, timeout=_IMPORT_CONTEXT_TTL)
    else:
        cache.delete(_IMPORT_REGISTRY_KEY)


def _nested_value(value, *keys):
    for key in keys:
        if not isinstance(value, dict):
            return None
        value = value.get(key)
    return value


def _import_context_matches(import_obj, dataset):
    workspace = _nested_value(import_obj, "targetWorkspace", "workspace", "name")
    store = None
    for store_type in ("dataStore", "coverageStore", "wmsStore"):
        store = _nested_value(import_obj, "targetStore", store_type, "name")
        if store:
            break
    return bool(dataset.store and workspace == dataset.workspace and store == dataset.store)


def _import_task_matches(task, dataset):
    layer_name = _nested_value(task, "layer", "name")
    target_store = None
    for store_type in ("dataStore", "coverageStore", "wmsStore"):
        target_store = _nested_value(task, "target", store_type, "name")
        if target_store:
            break
    return layer_name in {dataset.name, _dataset_typename(dataset)} and target_store == dataset.store


def _import_json(upstream):
    try:
        return upstream.json()
    except ValueError:
        return None


def _get_import_context(import_id, dataset, request):
    if _import_registry().get(str(import_id)) != str(dataset.pk):
        return None
    response = _upstream_request(
        "GET",
        f"rest/imports/{import_id}.json",
        request=request,
        extra_headers={"Accept": "application/json"},
    )
    if response.status_code >= 400:
        return None
    payload = _import_json(response)
    if not payload:
        return None
    context = payload.get("import", payload)
    return context if _import_context_matches(context, dataset) else None


def _get_import_tasks(import_id, request):
    response = _upstream_request(
        "GET",
        f"rest/imports/{import_id}/tasks.json",
        request=request,
        extra_headers={"Accept": "application/json"},
    )
    if response.status_code >= 400:
        return None, response
    payload = _import_json(response) or {}
    return payload.get("tasks", []), response


def _force_uploaded_task_to_dataset(import_id, task, dataset, request):
    task_id = task.get("id")
    if task_id is None:
        return None
    task_prefix = f"rest/imports/{import_id}/tasks/{task_id}"
    layer_response = _upstream_request(
        "GET",
        f"{task_prefix}/layer.json",
        request=request,
        extra_headers={"Accept": "application/json"},
    )
    layer_payload = _import_json(layer_response)
    if layer_response.status_code >= 400 or not isinstance(layer_payload, dict):
        return None
    layer_obj = layer_payload.get("layer", layer_payload)
    if not isinstance(layer_obj, dict):
        return None
    layer_obj["name"] = dataset.name
    changed_layer = _upstream_request(
        "PUT",
        f"{task_prefix}/layer.json",
        request=request,
        body=json.dumps({"layer": layer_obj}).encode("utf-8"),
        extra_headers={"Content-Type": "application/json", "Accept": "application/json"},
    )
    if changed_layer.status_code >= 400:
        return None
    updated_task = _upstream_request(
        "PUT",
        f"{task_prefix}.json",
        request=request,
        body=json.dumps({"task": {"updateMode": "REPLACE"}}).encode("utf-8"),
        extra_headers={"Content-Type": "application/json", "Accept": "application/json"},
    )
    if updated_task.status_code >= 400:
        _upstream_request("DELETE", f"{task_prefix}.json", request=request)
        return None
    return updated_task


def _import_access(dataset, user, method, rest_path, request):
    match = _IMPORTS.fullmatch(rest_path)
    if not match:
        return None, _reject("Invalid GeoServer Importer REST path.", 404)
    if method not in ("GET", "HEAD", "POST", "PUT", "DELETE"):
        return None, _reject("Method is not supported for GeoServer imports.", 405)
    permission = "view_resourcebase" if method in ("GET", "HEAD") else "change_dataset_data"
    if not _has_permission(dataset, user, permission):
        return None, _reject("You do not have permission for this dataset import operation.", 403)

    import_id = match.group("import_id")
    tail = match.group("tail") or ""
    if not import_id:
        if method in ("GET", "HEAD"):
            return "list", None
        if method != "POST":
            return None, _reject("Only POST can create a scoped import.", 405)
        if not dataset.store:
            return None, _reject("This dataset has no GeoServer store for a scoped import.", 400)
        if request.query_params.get("execute", "false").lower() == "true":
            return None, _reject("Create, upload, and bind the task before executing the import.", 400)
        try:
            payload = json.loads(request._request.body.decode("utf-8"))
            import_obj = payload.get("import", payload)
        except (UnicodeDecodeError, json.JSONDecodeError, AttributeError):
            return None, _reject("Import creation requires a JSON payload.", 400)
        if not isinstance(import_obj, dict) or set(import_obj) - {"targetWorkspace", "targetStore"}:
            return None, _reject("Scoped imports accept only a target workspace and store.", 400)
        if not _import_context_matches(import_obj, dataset):
            return None, _reject("Import target workspace and store must match the GeoNode dataset.", 403)
        store_type = next(
            key for key in ("dataStore", "coverageStore", "wmsStore")
            if _nested_value(import_obj, "targetStore", key, "name")
        )
        scoped_payload = {
            "import": {
                "targetWorkspace": {"workspace": {"name": dataset.workspace}},
                "targetStore": {store_type: {"name": dataset.store}},
            }
        }
        return {"create": scoped_payload}, None

    context = _get_import_context(import_id, dataset, request)
    if context is None:
        return None, _reject("Import does not belong to this GeoNode dataset.", 404)
    tasks = context.get("tasks") or []
    if not isinstance(tasks, list):
        tasks = []
    if not tail:
        if method in ("GET", "HEAD"):
            return {"context": context}, None
        if method == "POST":
            if not tasks or not all(_import_task_matches(task, dataset) for task in tasks):
                return None, _reject("Import tasks must target this dataset before execution.", 403)
            return {"execute": True}, None
        if method == "DELETE":
            if tasks and not all(_import_task_matches(task, dataset) for task in tasks):
                return None, _reject("Import tasks must target this dataset before deletion.", 403)
            return {"delete_import": True}, None
        return None, _reject("Import target changes are not exposed.", 405)

    task_match = _IMPORT_TASKS.fullmatch(tail)
    if not task_match:
        return None, _reject("Only scoped Importer task resources are exposed.", 404)
    task_id = task_match.group("task_id")
    resource = (task_match.group("resource") or "").removesuffix(".json").removesuffix(".xml")
    if not task_id:
        if method == "GET":
            return {"tasks": [task for task in tasks if _import_task_matches(task, dataset)]}, None
        if method == "POST" and not resource:
            if request.content_type != "multipart/form-data":
                return None, _reject("Task creation requires a multipart file upload.", 400)
            try:
                raw_body = request._request.body
                uploaded_files = request._request.FILES
                form_fields = request._request.POST
            except Exception:
                return None, _reject("Importer upload could not be read safely.", 400)
            if not uploaded_files:
                return None, _reject("Task creation requires a multipart file upload.", 400)
            if "url" in form_fields or "url" in request.query_params:
                return None, _reject("URL and server-local file imports are disabled.", 400)
            return {"upload_task": True, "body": raw_body}, None
        return None, _reject("Only multipart task uploads are supported.", 405)

    task = next((item for item in tasks if str(item.get("id")) == task_id), None)
    if not task or not _import_task_matches(task, dataset):
        return None, _reject("Task does not target the GeoNode dataset in context.", 404)
    if resource in ("", "progress", "layer", "target"):
        if method in ("GET", "HEAD"):
            return {"task": task}, None
        if resource == "" and method == "PUT":
            try:
                payload = json.loads(request._request.body.decode("utf-8"))
                task_obj = payload.get("task", payload)
            except (UnicodeDecodeError, json.JSONDecodeError, AttributeError):
                return None, _reject("Task updates require a JSON payload.", 400)
            if not isinstance(task_obj, dict) or set(task_obj) != {"updateMode"}:
                return None, _reject("Only the import updateMode can be changed.", 400)
            if task_obj.get("updateMode") not in ("REPLACE", "APPEND"):
                return None, _reject("Scoped imports must replace or append to the existing dataset.", 400)
            return {"task_update": True}, None
        if resource == "" and method == "DELETE":
            return {"delete_task": True}, None
    return None, _reject("This Importer task operation is outside the dataset scope.", 405)


class SLDXMLParser(BaseParser):
    """Read GeoServer SLD XML as raw bytes without decoding or reshaping it."""

    media_type = "application/vnd.ogc.sld+xml"

    def parse(self, stream, media_type=None, parser_context=None):
        body = stream.read()
        request = (parser_context or {}).get("request")
        django_request = getattr(request, "_request", request)
        if django_request is not None:
            # Preserve the raw bytes for the REST forwarder and GeoNode helpers.
            django_request._body = body
        return body


class DatasetScopedGeoServerRESTView(APIView):
    """GeoNode-authorized gateway for a small, explicit GeoServer REST surface."""

    parser_classes = (*APIView.parser_classes, SLDXMLParser)
    authentication_classes = (GeoNodeCloudJWTAuthentication, SessionAuthentication)
    permission_classes = (IsAuthenticated,)

    def dispatch(self, request, *args, **kwargs):
        if not getattr(settings, "NOXT_GEOSERVER_CLOUD_ENABLED", False):
            return _reject("GeoServer Cloud Bearer authentication is required.", 503)
        return super().dispatch(request, *args, **kwargs)

    def get(self, request, dataset_id, rest_path):
        return self._handle(request, dataset_id, rest_path)

    def head(self, request, dataset_id, rest_path):
        return self._handle(request, dataset_id, rest_path)

    def post(self, request, dataset_id, rest_path):
        return self._handle(request, dataset_id, rest_path)

    def put(self, request, dataset_id, rest_path):
        return self._handle(request, dataset_id, rest_path)

    def patch(self, request, dataset_id, rest_path):
        return self._handle(request, dataset_id, rest_path)

    def delete(self, request, dataset_id, rest_path):
        return self._handle(request, dataset_id, rest_path)

    def _handle(self, request, dataset_id, rest_path):
        path = _safe_rest_path(rest_path)
        if not path:
            return _reject("Unsafe or invalid GeoServer REST path.", 404)
        dataset = Dataset.objects.filter(pk=dataset_id).first()
        if dataset is None:
            return _reject("GeoNode dataset not found.", 404)

        method = request.method.upper()
        if _STYLE_COLLECTION.fullmatch(path) or _STYLE_ITEM.fullmatch(path) or _WORKSPACE_STYLE.fullmatch(path):
            style_name, error = _style_access(dataset, request.user, method, path, request)
            if error:
                return error
            body = _raw_request_body(request)
            extra_headers = _style_resource_extra_headers(method, path)
            upstream = _upstream_request(
                method,
                path,
                request=request,
                query_params=request.query_params,
                body=body,
                extra_headers=extra_headers,
            )
            if upstream.status_code < 300 and method in ("POST", "PUT", "DELETE"):
                try:
                    affected = style_update(request, _upstream_url(path, request.query_params), dataset.workspace)
                    for resource in affected or []:
                        geoserver_post_save_local(resource)
                except Exception:
                    logger.exception("Could not synchronize GeoNode style state for dataset %s", dataset.pk)
                if method in ("POST", "PUT") and style_name and not _TRANSIENT_STYLE.fullmatch(style_name):
                    style = Style.objects.filter(name__in={style_name, style_name.rsplit(":", 1)[-1]}).first()
                    if style:
                        style.workspace = dataset.workspace
                        style.dataset_styles.add(dataset)
                        style.save()
                if method == "PUT" and style_name and dataset.default_style_id:
                    if dataset.default_style.name in {style_name, style_name.rsplit(":", 1)[-1]}:
                        schedule_thumbnail(dataset.pk)
                if method == "POST" and style_name:
                    _remember_style_context(dataset, style_name, request.user)
                if method == "DELETE" and style_name:
                    _forget_style_context(dataset, style_name, request.user)
            return _response(upstream, dataset)

        if path.startswith("rest/workspaces/"):
            return _reject("Only this dataset's workspace style resources are exposed.", 404)

        if path.startswith("rest/layers/"):
            _style_name_value, error = _layer_access(dataset, request.user, method, path, request)
            if error:
                return error
            upstream = _upstream_request(
                method,
                path,
                request=request,
                query_params=request.query_params,
                body=request._request.body,
            )
            if upstream.status_code < 300 and method in ("PUT", "PATCH"):
                geoserver_post_save_local(dataset)
                schedule_thumbnail(dataset.pk)
            return _response(upstream, dataset)

        if path == "rest/sldservice/capabilities.json" or path == "rest/sldservice/capabilities.xml":
            error = _sld_service_access(dataset, request.user, method, path)
            if error:
                return error
            upstream = _upstream_request(method, path, request=request, query_params=request.query_params)
            return _response(upstream, dataset)

        if path.startswith("rest/sldservice/"):
            error = _sld_service_access(dataset, request.user, method, path)
            if error:
                return error
            upstream = _upstream_request(method, path, request=request, query_params=request.query_params)
            return _response(upstream, dataset)

        if path == "rest/about/version" or path == "rest/about/manifest" or path == "rest/fonts":
            if method not in ("GET", "HEAD"):
                return _reject("GeoServer version metadata is read-only through this route.", 405)
            if not _has_permission(dataset, request.user, "view_resourcebase"):
                return _reject("You cannot view this dataset.", 403)
            upstream = _upstream_request(method, path, request=request, query_params=request.query_params)
            return _response(upstream, dataset)

        if path == "rest/imports" or path.startswith("rest/imports/"):
            scope, error = _import_access(dataset, request.user, method, path, request)
            if error:
                return error
            if scope == "list":
                upstream = _upstream_request(
                    "GET", path, request=request, query_params=request.query_params,
                    extra_headers={"Accept": "application/json"}
                )
                if upstream.status_code >= 300:
                    return _response(upstream, dataset)
                payload = _import_json(upstream) or {}
                imports = payload.get("imports", [])
                registry = _import_registry()
                payload["imports"] = [
                    item for item in imports
                    if registry.get(str(item.get("id"))) == str(dataset.pk)
                ]
                filtered = requests.Response()
                filtered.status_code = upstream.status_code
                filtered.headers["Content-Type"] = "application/json"
                filtered._content = json.dumps(payload).encode("utf-8")
                return _response(filtered, dataset)
            if isinstance(scope, dict) and "create" in scope:
                query_params = [
                    (key, value)
                    for key, values in request.query_params.lists()
                    if key != "execute"
                    for value in values
                ]
                upstream = _upstream_request(
                    "POST", path, request=request,
                    query_params=query_params,
                    body=json.dumps(scope["create"]).encode("utf-8"),
                    extra_headers={"Content-Type": "application/json", "Accept": "application/json"},
                )
                if upstream.status_code < 300:
                    payload = _import_json(upstream) or {}
                    import_obj = payload.get("import", payload)
                    if import_obj.get("id") is not None:
                        _remember_import(dataset, import_obj["id"])
                    else:
                        logger.warning("GeoServer Importer created a context without returning an id")
                return _response(upstream, dataset)
            import_id = _IMPORTS.fullmatch(path).group("import_id")
            if isinstance(scope, dict) and scope.get("upload_task"):
                upstream = _upstream_request(
                    "POST", path, request=request,
                    query_params=request.query_params,
                    body=scope["body"],
                    extra_headers={"Accept": "application/json"},
                )
                if upstream.status_code >= 300:
                    return _response(upstream, dataset)
                payload = _import_json(upstream) or {}
                task = payload.get("task", payload)
                updated_task = _force_uploaded_task_to_dataset(import_id, task, dataset, request)
                if updated_task is None:
                    logger.error("Could not bind uploaded Importer task to dataset %s", dataset.pk)
                    return _reject("Uploaded task could not be safely bound to this dataset.", 502)
                return _response(updated_task, dataset)
            if isinstance(scope, dict) and "tasks" in scope:
                response = requests.Response()
                response.status_code = 200
                response.headers["Content-Type"] = "application/json"
                response._content = json.dumps({"tasks": scope["tasks"]}).encode("utf-8")
                return _response(response, dataset)
            if isinstance(scope, dict) and "context" in scope:
                upstream = _upstream_request(method, path, request=request, query_params=request.query_params)
                return _response(upstream, dataset)
            if isinstance(scope, dict) and scope.get("execute"):
                upstream = _upstream_request(method, path, request=request, query_params=request.query_params)
                if upstream.status_code < 300:
                    geoserver_post_save_local(dataset)
                return _response(upstream, dataset)
            if isinstance(scope, dict) and scope.get("delete_import"):
                upstream = _upstream_request(method, path, request=request, query_params=request.query_params)
                if upstream.status_code < 300:
                    _forget_import(import_id)
                return _response(upstream, dataset)
            if isinstance(scope, dict) and scope.get("task_update"):
                upstream = _upstream_request(
                    "PUT", path, request=request, query_params=request.query_params,
                    body=request._request.body,
                )
                return _response(upstream, dataset)
            if isinstance(scope, dict) and scope.get("delete_task"):
                upstream = _upstream_request(method, path, request=request, query_params=request.query_params)
                return _response(upstream, dataset)
            if isinstance(scope, dict) and "task" in scope:
                upstream = _upstream_request(method, path, request=request, query_params=request.query_params)
                return _response(upstream, dataset)
            return _reject("This Importer operation is not exposed through the dataset gateway.", 405)

        return _reject("This GeoServer REST endpoint is not exposed by the GSXT overlay.", 404)


class GeoServerSLDServiceCapabilitiesView(APIView):
    """Expose only SLDService's global, read-only format capabilities."""

    authentication_classes = (GeoNodeCloudJWTAuthentication, SessionAuthentication)
    permission_classes = (IsAuthenticated,)

    def dispatch(self, request, *args, **kwargs):
        if not getattr(settings, "NOXT_GEOSERVER_CLOUD_ENABLED", False):
            return _reject("GeoServer Cloud Bearer authentication is required.", 503)
        return super().dispatch(request, *args, **kwargs)

    def get(self, request, output_format):
        rest_path = f"rest/sldservice/capabilities.{output_format}"
        upstream = _upstream_request("GET", rest_path, request=request, query_params=request.query_params)
        response = HttpResponse(
            upstream.content,
            status=upstream.status_code,
            content_type=upstream.headers.get("Content-Type", "application/octet-stream"),
        )
        for header in ("Cache-Control", "ETag", "Last-Modified"):
            value = upstream.headers.get(header)
            if value:
                response[header] = value
        return response


class GeoServerPrintOverlayView(APIView):
    """Print gateway that authorizes GeoServer layers before creating a PDF."""

    authentication_classes = (GeoNodeCloudJWTAuthentication, SessionAuthentication)
    permission_classes = (IsAuthenticated,)

    def get(self, request, print_path):
        if print_path == "info.json":
            upstream = _print_upstream_request(
                "GET",
                "info.json",
                request,
                query_params={"url": _print_service_url("info.json")},
            )
            if upstream.status_code >= 300:
                return _print_response(upstream)
            try:
                config = upstream.json()
            except ValueError:
                return _reject("GeoServer returned an invalid print configuration.", 502)
            if not isinstance(config, dict):
                return _reject("GeoServer returned an invalid print configuration.", 502)
            config["printURL"] = _print_gateway_url("print.pdf")
            config["createURL"] = _print_gateway_url("create.json")
            response = HttpResponse(json.dumps(config), status=upstream.status_code, content_type="application/json")
            response["Cache-Control"] = "no-store"
            return response

        job = re.fullmatch(r"jobs/(?P<job_id>[a-f0-9]{32})\.pdf", print_path)
        if not job:
            return _reject("Only print capabilities and authorized PDF downloads are exposed.", 404)
        job_id = job.group("job_id")
        job_context = cache.get(_PRINT_JOB_PREFIX + job_id)
        if not isinstance(job_context, dict) or job_context.get("user_id") != str(request.user.pk):
            return _reject("Print job was not created by this user or has expired.", 404)
        for dataset_id in job_context.get("datasets", []):
            dataset = Dataset.objects.filter(pk=dataset_id).first()
            if dataset is None or not _has_permission(dataset, request.user, "view_resourcebase"):
                cache.delete(_PRINT_JOB_PREFIX + job_id)
                return _reject("Access to a dataset in this print job has changed.", 403)
        target_url = _safe_print_result_url(job_context.get("url"))
        if not target_url:
            cache.delete(_PRINT_JOB_PREFIX + job_id)
            return _reject("GeoServer returned an invalid PDF download URL.", 502)
        upstream = _print_upstream_request("GET", target_url, request)
        response = _print_response(upstream)
        if upstream.status_code < 300:
            cache.delete(_PRINT_JOB_PREFIX + job_id)
        return response

    def post(self, request, print_path):
        if print_path not in ("print.pdf", "create.json"):
            return _reject("Only synchronous PDF printing and asynchronous PDF creation are exposed.", 404)
        if len(request._request.body) > getattr(settings, "GSXT_PRINT_MAX_REQUEST_BYTES", 5 * 1024 * 1024):
            return _reject("Print request is too large.", 413)
        try:
            spec = json.loads(request._request.body.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError, AttributeError):
            return _reject("Print request body must be valid JSON.", 400)
        datasets, error = _authorize_print_spec(request.user, spec)
        if error:
            return error
        upstream_path = print_path
        upstream = _print_upstream_request(
            "POST",
            upstream_path,
            request,
            query_params={"url": _print_service_url(upstream_path)},
            body=request._request.body,
        )
        if print_path == "print.pdf" or upstream.status_code >= 300:
            return _print_response(upstream)
        try:
            payload = upstream.json()
        except ValueError:
            return _reject("GeoServer returned an invalid asynchronous print response.", 502)
        if not isinstance(payload, dict):
            return _reject("GeoServer returned an invalid asynchronous print response.", 502)
        result_url = _safe_print_result_url(payload.get("getURL"))
        if not result_url:
            return _reject("GeoServer returned an unsafe PDF download URL.", 502)
        job_id = uuid.uuid4().hex
        cache.set(
            _PRINT_JOB_PREFIX + job_id,
            {"user_id": str(request.user.pk), "datasets": datasets, "url": result_url},
            timeout=_PRINT_JOB_TTL,
        )
        payload["getURL"] = _print_gateway_url(f"jobs/{job_id}.pdf")
        response = HttpResponse(json.dumps(payload), status=upstream.status_code, content_type="application/json")
        response["Cache-Control"] = "no-store"
        return response
