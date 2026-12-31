from django.urls import path
from veogeo_geonode_api.schema import resource_contract

from .actions import DatasetAttributesView, DatasetTimeView, ResourceISOView, ResourceTypesView, ThumbnailFromExtentView
from .bulk import ResourceBulkView
from .discovery import OWSEndpointsView
from .grants import ResourcePermissionsView
from .imports import ImportView
from .subtype import ResourceConfigurationView
from .views import (
    FILTERS,
    PAGE_SIZE,
    DatasetBboxRecalculationView,
    FavoriteListView,
    LinkedResourcesView,
    ResourceAssetDeleteView,
    ResourceAssetsView,
    ResourceCopyView,
    ResourceFavoriteView,
    ResourceRelationshipView,
    ResourceThumbnailView,
    ResourceView,
    resource_filter_fields,
)

app_name = "veogeo_resources_v4"

READ = ["get", "head", "options"]
CREATE = ["get", "head", "post", "options"]
DETAIL = ["get", "head", "patch", "put", "delete", "options"]

urlpatterns = [
    # Keep the local URL name used by GeoNode's streaming upload validators.
    path("uploads/upload/", ImportView.as_view(), name="importer_upload"),
    path("resource-types/", ResourceTypesView.as_view(), name="resource-type-list"),
    path("ows-endpoints/", OWSEndpointsView.as_view(), name="ows-endpoints"),
    path("resources/", ResourceView.as_view(http_method_names=CREATE), name="resource-list"),
    path("resources/bulk/", ResourceBulkView.as_view(), name="resource-bulk"),
    path("resources/<str:pk>/", ResourceView.as_view(
        collection=False, http_method_names=DETAIL, openapi_sort_fields=(),
    ), name="resource-detail"),
    path("resources/<str:pk>/configuration/", ResourceConfigurationView.as_view(), name="resource-configuration"),
    path("resources/<str:pk>/favorite/", ResourceFavoriteView.as_view(), name="resource-favorite"),
    path("resources/<str:pk>/permissions/", ResourcePermissionsView.as_view(), name="resource-permissions"),
    path("resources/<str:pk>/copy/", ResourceCopyView.as_view(), name="resource-copy"),
    path("resources/<str:pk>/iso-metadata/", ResourceISOView.as_view(), name="resource-iso-metadata"),
    path("resources/<str:pk>/thumbnail/from-extent/", ThumbnailFromExtentView.as_view(), name="resource-thumbnail-from-extent"),
    path("resources/<str:pk>/thumbnail/", ResourceThumbnailView.as_view(), name="resource-thumbnail"),
    path("resources/<str:pk>/linked-resources/", LinkedResourcesView.as_view(), name="resource-linked-resources"),
    path("resources/<str:pk>/assets/", ResourceAssetsView.as_view(), name="resource-assets"),
    path("resources/<str:pk>/assets/<int:asset_id>/", ResourceAssetDeleteView.as_view(), name="resource-asset-delete"),
    path("favorites/", FavoriteListView.as_view(), name="favorite-list"),
    path("datasets/", ResourceView.as_view(resource_kind="dataset", http_method_names=READ), name="dataset-list"),
    path("datasets/<str:pk>/", ResourceView.as_view(
        resource_kind="dataset", collection=False, http_method_names=DETAIL, openapi_sort_fields=(),
    ), name="dataset-detail"),
    path("datasets/<str:pk>/configuration/", ResourceConfigurationView.as_view(kind="dataset"), name="dataset-configuration"),
    path("datasets/<str:pk>/maps/", ResourceRelationshipView.as_view(http_method_names=READ), {"relation": "maps"}, name="dataset-maps"),
    path(
        "datasets/<str:pk>/maplayers/", ResourceRelationshipView.as_view(http_method_names=READ),
        {"relation": "maplayers"}, name="dataset-maplayers",
    ),
    path("datasets/<str:pk>/attributes/", DatasetAttributesView.as_view(), name="dataset-attributes"),
    path("datasets/<str:pk>/timeseries/", DatasetTimeView.as_view(), name="dataset-timeseries"),
    path("datasets/<str:pk>/recalc-bbox/", DatasetBboxRecalculationView.as_view(), name="dataset-recalc-bbox"),
    path("maps/", ResourceView.as_view(resource_kind="map", http_method_names=CREATE), name="map-list"),
    path("maps/bulk/", ResourceBulkView.as_view(resource_kind="map", http_method_names=["post", "options"]), name="map-bulk"),
    path("maps/<str:pk>/", ResourceView.as_view(
        resource_kind="map", collection=False, http_method_names=DETAIL, openapi_sort_fields=(),
    ), name="map-detail"),
    path("maps/<str:pk>/configuration/", ResourceConfigurationView.as_view(kind="map"), name="map-configuration"),
    path(
        "maps/<str:pk>/datasets/", ResourceRelationshipView.as_view(http_method_names=READ),
        {"relation": "datasets"}, name="map-datasets",
    ),
    path("maps/<str:pk>/maplayers/", ResourceRelationshipView.as_view(), {"relation": "maplayers"}, name="map-maplayers"),
    path("documents/", ResourceView.as_view(resource_kind="document", http_method_names=READ), name="document-list"),
    path("documents/<str:pk>/", ResourceView.as_view(
        resource_kind="document", collection=False, http_method_names=DETAIL, openapi_sort_fields=(),
    ), name="document-detail"),
    path("geoapps/", ResourceView.as_view(resource_kind="geoapp", http_method_names=CREATE), name="geoapp-list"),
    path("geoapps/bulk/", ResourceBulkView.as_view(resource_kind="geoapp", http_method_names=["post", "options"]), name="geoapp-bulk"),
    path("geoapps/<str:pk>/", ResourceView.as_view(
        resource_kind="geoapp", collection=False, http_method_names=DETAIL, openapi_sort_fields=(),
    ), name="geoapp-detail"),
    path("geoapps/<str:pk>/configuration/", ResourceConfigurationView.as_view(kind="geoapp"), name="geoapp-configuration"),
]


_resource_fields = (
    "uuid resource-type subtype application-type title abstract date date-type created last-updated is-published "
    "is-approved featured advertised metadata-only dirty-state online thumbnail-url detail-url embed-url bbox extent language srid "
    "temporal-extent-start temporal-extent-end attribution alternate raw-abstract doi edition purpose maintenance-frequency "
    "constraints-other supplemental-information data-quality-statement popular-count share-count rating processed "
    "state source-type metadata-uploaded-preserve download-url download-urls is-copyable links link perms permissions "
    "favorite poc metadata-author processor publisher custodian distributor resource-user resource-provider originator "
    "principal-investigator"
)
_subtype_fields = {
    "resources": "name alternate has-time mime-type extension url-suffix featured-url",
    "datasets": "name alternate has-time",
    "documents": "name mime-type extension",
    "maps": "url-suffix featured-url",
    "geoapps": "name",
}
_collection_resource_kinds = {
    "resources": None,
    "datasets": "dataset",
    "documents": "document",
    "maps": "map",
    "geoapps": "geoapp",
}
schema_contracts = {
    name: resource_contract(
        "resources", f"{_resource_fields} {extra}",
        filters=resource_filter_fields(_collection_resource_kinds[name]),
        sort=ResourceView.ordering_fields,
        relationships=("owner", "category", "group", "keywords", "thesaurus-keywords", "regions", "license",
                       "restriction-code-type", "spatial-representation-type", "executions"),
        writable=(*ResourceView.metadata_fields, "extent"), page_size=PAGE_SIZE,
    )
    for name, extra in _subtype_fields.items()
}
