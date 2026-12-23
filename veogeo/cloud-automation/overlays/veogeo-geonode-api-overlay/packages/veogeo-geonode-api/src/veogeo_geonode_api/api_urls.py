"""API v4 routes used by both the host URLConf and schema generator."""

from importlib.util import find_spec

from django.conf import settings
from django.urls import include, path, re_path
from oauth2_provider.urls import app_name as oauth2_app_name, base_urlpatterns, oidc_urlpatterns

from .discovery import discover_plugins
from .oauth_aliases import V4AuthorizationView
from .schema import ApiDiscoveryView, describe_collections

plugins = discover_plugins()
discovery = ApiDiscoveryView.as_view(collections=describe_collections(plugins))
urlpatterns = [
    path("", discovery, name="api-v4-root"),
    path("schema/", discovery, name="api-v4-schema"),
    path("<slug:collection>/schema/", discovery, name="api-v4-collection-schema"),
    path("schema/<slug:collection>/", discovery, name="api-v4-collection-schema-legacy"),
]
if find_spec("geonoxt") is not None and find_spec("geonoxt.oidc_logout") is not None:
    from geonoxt.oidc_logout import GeoNodeOIDCDiscoveryView, GeoNodeOIDCLogoutView

    # Cloud Run has these two specialized handlers before GeoNode's /o/ URLs.
    urlpatterns.extend([
        re_path(r"^o/\.well-known/openid-configuration/?$", GeoNodeOIDCDiscoveryView.as_view(), name="api-v4-oidc-discovery"),
        re_path(r"^o/logout/?$", GeoNodeOIDCLogoutView.as_view(), name="api-v4-oidc-logout"),
    ])

# Expose the existing provider views at a v4-owned URL while clients migrate.
# The original /o/ routes keep their canonical reverse names and issuer URLs.
urlpatterns.extend([
    path("o/", include(([
        re_path(r"^authorize/$", V4AuthorizationView.as_view(), name="authorize"),
        *(route for route in base_urlpatterns if route.name != "authorize"),
        *oidc_urlpatterns,
    ], oauth2_app_name), namespace="oauth2_provider_v4")),
    path("api-auth/", include(("rest_framework.urls", "rest_framework"), namespace="rest_framework_v4")),
])
if "geonode_mapstore_client" in settings.INSTALLED_APPS:
    from geonode_mapstore_client.noxt.oidc import OIDCClientConfigView
    from geonode_mapstore_client.views import RequestConfigurationView

    urlpatterns.extend([
        path("reqrules", RequestConfigurationView.as_view(), name="api-v4-request-rules"),
        re_path(r"^oidc/config/?$", OIDCClientConfigView.as_view(), name="api-v4-mapstore-oidc-config"),
    ])
for _app_config, plugin in plugins:
    urlpatterns.append(
        path(
            f"{plugin.prefix}/" if plugin.prefix else "",
            include(plugin.urlconf, namespace=plugin.namespace),
        )
    )
