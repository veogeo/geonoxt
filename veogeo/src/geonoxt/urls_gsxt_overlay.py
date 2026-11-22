"""Keep GeoNode's routes and append the isolated dataset-scoped REST gateway."""

from django.urls import re_path

from geonode import urls as geonode_urls

from .gsxt_rest import DatasetScopedGeoServerRESTView, GeoServerPrintOverlayView


urlpatterns = list(geonode_urls.urlpatterns)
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
