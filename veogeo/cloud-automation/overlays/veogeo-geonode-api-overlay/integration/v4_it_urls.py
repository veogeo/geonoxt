from django.urls import include, path
from geonoxt.urls_gsxt_overlay import urlpatterns as legacy

urlpatterns = [path("api/v4/", include("veogeo_geonode_api.urls")), *legacy]
