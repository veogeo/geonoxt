from django.urls import path, re_path

from .bulk import AssetBulkView
from .views import AssetDetailView, AssetDownloadView, AssetListView

app_name = "veogeo_assets_v4"

urlpatterns = [
    path("bulk/", AssetBulkView.as_view(), name="asset-bulk"),
    path("", AssetListView.as_view(), name="asset-list"),
    re_path(r"^(?P<pk>\d+)/download(?:/(?P<path>.*))?$", AssetDownloadView.as_view(attachment=True), name="asset-download"),
    re_path(r"^(?P<pk>\d+)/link(?:/(?P<path>.*))?$", AssetDownloadView.as_view(attachment=False), name="asset-link"),
    path("<int:pk>/", AssetDetailView.as_view(), name="asset-detail"),
]
