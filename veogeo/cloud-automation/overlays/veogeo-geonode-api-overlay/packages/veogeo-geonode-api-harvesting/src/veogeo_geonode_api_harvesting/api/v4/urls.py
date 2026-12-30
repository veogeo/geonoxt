from django.urls import path

from .views import (
    HarvestableResourceView,
    HarvesterDetailView,
    HarvesterView,
    HarvestingSessionDetailView,
    HarvestingSessionListView,
)

app_name = "veogeo_harvesting_v4"
urlpatterns = [
    path("harvesters/", HarvesterView.as_view(http_method_names=["get", "post", "head", "options"]), name="harvester-list"),
    path(
        "harvesters/<int:pk>/",
        HarvesterDetailView.as_view(http_method_names=["get", "put", "patch", "delete", "head", "options"]),
        name="harvester-detail",
    ),
    path("harvesters/<int:pk>/harvestable-resources/", HarvestableResourceView.as_view(), name="harvestable-resources"),
    path("harvesting-sessions/", HarvestingSessionListView.as_view(), name="harvesting-session-list"),
    path("harvesting-sessions/<int:pk>/", HarvestingSessionDetailView.as_view(), name="harvesting-session-detail"),
]
