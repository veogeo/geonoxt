"""Compose the installed API v4 host with the existing GeoNoXT routes."""

from django.urls import include, re_path

from geonoxt.netcdf_export import DatasetNetCDFExportView
from geonoxt.oidc_logout import GeoNodeOIDCDiscoveryView, GeoNodeOIDCLogoutView
from geonoxt.urls_gsxt_overlay import urlpatterns as gsxt_urlpatterns


urlpatterns = [
    # Resolve v4 before the legacy API catch-alls while retaining every route.
    re_path(r"^api/v4/", include("veogeo_geonode_api.urls")),
    # Keep Cloud Run additions in this injected module, not the legacy URLConf.
    re_path(
        r"^gsxt/datasets/(?P<dataset_id>[0-9]+)/netcdf/?$",
        DatasetNetCDFExportView.as_view(),
        name="gsxt_dataset_netcdf_export",
    ),
    re_path(
        r"^o/\.well-known/openid-configuration/?$",
        GeoNodeOIDCDiscoveryView.as_view(),
        name="gsxt_oidc_discovery",
    ),
    re_path(
        r"^o/logout/?$",
        GeoNodeOIDCLogoutView.as_view(),
        name="gsxt_oidc_logout",
    ),
    *gsxt_urlpatterns,
]
