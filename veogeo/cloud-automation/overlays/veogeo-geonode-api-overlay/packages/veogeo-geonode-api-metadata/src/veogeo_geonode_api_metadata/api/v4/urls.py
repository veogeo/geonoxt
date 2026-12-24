from django.urls import path

from .sparse_bulk import SparseMetadataBulkView

from .views import (
    MetadataInstanceView,
    MetadataOptionsView,
    MetadataSchemaView,
    MetadataView,
    SparseMetadataView,
)

app_name = "veogeo_metadata_v4"

urlpatterns = [
    path("", MetadataView.as_view(), name="metadata-root"),
    path("form-schema/", MetadataSchemaView.as_view(), name="metadata-form-schema"),
    path("options/<str:kind>/", MetadataOptionsView.as_view(), name="metadata-options"),
    path("instances/<int:pk>/schema/", MetadataSchemaView.as_view(), name="metadata-resource-schema"),
    path("instances/<int:pk>/", MetadataInstanceView.as_view(), name="metadata-instance"),
    path("instances/<int:pk>/sparse/bulk/", SparseMetadataBulkView.as_view(), name="metadata-sparse-bulk"),
    path("instances/<int:pk>/sparse/<str:sparse_key>/", SparseMetadataView.as_view(), name="metadata-sparse"),
]
