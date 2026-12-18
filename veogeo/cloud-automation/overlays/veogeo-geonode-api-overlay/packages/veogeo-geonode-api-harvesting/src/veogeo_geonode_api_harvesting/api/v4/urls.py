from django.urls import path

from .views import HarvestableResourceView, HarvesterView, HarvestingSessionView

app_name = "veogeo_harvesting_v4"
urlpatterns = [
    path("harvesters/", HarvesterView.as_view(), name="harvester-list"),
    path("harvesters/<int:pk>/", HarvesterView.as_view(), name="harvester-detail"),
    path("harvesters/<int:pk>/harvestable-resources/", HarvestableResourceView.as_view(), name="harvestable-resources"),
    path("harvesting-sessions/", HarvestingSessionView.as_view(), name="harvesting-session-list"),
    path("harvesting-sessions/<int:pk>/", HarvestingSessionView.as_view(), name="harvesting-session-detail"),
]
