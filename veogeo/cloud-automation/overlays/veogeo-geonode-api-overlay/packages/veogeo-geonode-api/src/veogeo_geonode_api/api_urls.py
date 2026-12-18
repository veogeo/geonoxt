"""API v4 routes used by both the host URLConf and schema generator."""

from django.urls import include, path

from .discovery import discover_plugins
from .schema import ApiDiscoveryView, describe_collections

plugins = discover_plugins()
discovery = ApiDiscoveryView.as_view(collections=describe_collections(plugins))
urlpatterns = [
    path("", discovery, name="api-v4-root"),
    path("schema/", discovery, name="api-v4-schema"),
    path("schema/<slug:collection>/", discovery, name="api-v4-collection-schema"),
]
for _app_config, plugin in plugins:
    urlpatterns.append(
        path(
            f"{plugin.prefix}/" if plugin.prefix else "",
            include(plugin.urlconf, namespace=plugin.namespace),
        )
    )
