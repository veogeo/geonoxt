"""Keep GeoNode routes and add the GeoNoXT Cloud integration routes."""

from django.conf import settings
from django.urls import re_path

from geonode import urls as geonode_urls

from .gsxt_rest import (
    DatasetScopedGeoServerRESTView,
    GeoServerPrintOverlayView,
    GeoServerSLDServiceCapabilitiesView,
)
from .media import resource_thumbnail, uploaded_media
from .cog_export import DatasetCOGExportView


def _uploaded_media_patterns(media_serving_mode):
    """Register the protected media route for both Cloud Run and Compose."""
    if media_serving_mode not in {"nginx", "django"}:
        return []

    # Cloud Run reaches this view directly. In Compose, Nginx proxies this URL
    # to Django instead of serving MEDIA_ROOT as an unprotected filesystem alias.
    return [
        re_path(
            r"^uploaded/(?P<path>.+)$",
            uploaded_media,
            name="geonoxt_media_file",
        )
    ]


urlpatterns = [
    re_path(
        r"^gsxt/datasets/(?P<dataset_id>[0-9]+)/cog/?$",
        DatasetCOGExportView.as_view(),
        name="gsxt_dataset_cog_export",
    ),
    re_path(
        r"^api/v2/resources/(?P<resource_id>[0-9]+)/thumbnail/?$",
        resource_thumbnail,
        name="geonoxt_resource_thumbnail",
    ),
]
urlpatterns.extend(_uploaded_media_patterns(settings.NOXT_MEDIA_SERVING_MODE))
urlpatterns.extend(geonode_urls.urlpatterns)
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
