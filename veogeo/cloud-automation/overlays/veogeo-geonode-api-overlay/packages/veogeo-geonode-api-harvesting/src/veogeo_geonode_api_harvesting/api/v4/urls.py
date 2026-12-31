from django.urls import path
from veogeo_geonode_api.parameters import DEFAULT_PAGE_SIZE
from veogeo_geonode_api.schema import resource_contract

from .views import (
    HARVESTER_FILTERS,
    SESSION_FILTERS,
    HarvestableResourceView,
    HarvesterDetailView,
    HarvesterView,
    HarvestingSessionView,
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


schema_contracts = {
    "harvesters": resource_contract(
        "harvesters",
        "name status remote-url remote-available scheduling-enabled harvesting-session-update-frequency "
        "refresh-harvestable-resources-update-frequency check-availability-frequency default-owner "
        "harvestable-resource-count harvester-type harvester-type-specific-configuration last-checked-availability "
        "last-checked-harvestable-resources last-check-harvestable-resources-message harvest-new-resources-by-default "
        "delete-orphan-resources-automatically last-updated",
        filters=HARVESTER_FILTERS, relationships=("default-owner",), page_size=DEFAULT_PAGE_SIZE,
    ),
    "harvesting-sessions": resource_contract(
        "harvesting-sessions", "started updated ended total-records-to-process records-done status session-type",
        filters=SESSION_FILTERS, sort=HarvestingSessionView.sort_fields,
        relationships=("harvester",), page_size=DEFAULT_PAGE_SIZE,
    ),
}
