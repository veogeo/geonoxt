"""Keep GeoNode's routes and append the isolated GSXT REST/print routes."""

from django.urls import re_path

from geonode import urls as geonode_urls

from .gsxt_rest import (
    DatasetScopedGeoServerRESTView,
    GeoServerPrintOverlayView,
    GeoServerSLDServiceCapabilitiesView,
)


urlpatterns = list(geonode_urls.urlpatterns)
urlpatterns.append(
    re_path(
        r"^gsxt/rest/sldservice/capabilities\.(?P<output_format>json|xml)/?$",
        GeoServerSLDServiceCapabilitiesView.as_view(),
        name="gsxt_sldservice_capabilities",
    )
)
urlpatterns.append(
    re_path(
        r"^gsxt/pdf/(?P<print_path>.+)$",
        GeoServerPrintOverlayView.as_view(),
        name="gsxt_geoserver_print",
    )
)
urlpatterns.append(
    re_path(
        r"^gsxt/datasets/(?P<dataset_id>[0-9]+)/(?P<rest_path>rest/.+)$",
        DatasetScopedGeoServerRESTView.as_view(),
        name="gsxt_dataset_geoserver_rest",
    )
)
