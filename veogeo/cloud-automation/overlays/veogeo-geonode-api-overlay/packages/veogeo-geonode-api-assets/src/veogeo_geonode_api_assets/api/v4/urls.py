from django.urls import path, re_path
from veogeo_geonode_api.parameters import DEFAULT_PAGE_SIZE
from veogeo_geonode_api.schema import resource_contract

from .bulk import AssetBulkView
from .views import ASSET_FILTERS, AssetDetailView, AssetDownloadView, AssetListView

app_name = "veogeo_assets_v4"

urlpatterns = [
    path("bulk/", AssetBulkView.as_view(), name="asset-bulk"),
    path("", AssetListView.as_view(), name="asset-list"),
    re_path(r"^(?P<pk>\d+)/download(?:/(?P<path>.*))?$", AssetDownloadView.as_view(attachment=True), name="asset-download"),
    re_path(r"^(?P<pk>\d+)/link(?:/(?P<path>.*))?$", AssetDownloadView.as_view(attachment=False), name="asset-link"),
    path("<int:pk>/", AssetDetailView.as_view(), name="asset-detail"),
]


schema_contracts = {
    "assets": resource_contract(
        "assets", "title description type asset-type created deletable",
        filters=ASSET_FILTERS, relationships=("owner",), page_size=DEFAULT_PAGE_SIZE,
    ),
}
