from django.urls import path
from veogeo_geonode_api.schema import resource_contract

from .bulk import GroupBulkView
from .views import ALLOWED_FILTERS, ALLOWED_SORTS, DEFAULT_PAGE_SIZE, GroupDetailView, GroupListView, GroupRelationshipView

app_name = "veogeo_groups_v4"

urlpatterns = [
    path("bulk/", GroupBulkView.as_view(), name="group-bulk"),
    path("", GroupListView.as_view(), name="group-list"),
    path("<int:pk>/", GroupDetailView.as_view(), name="group-detail"),
    path("<int:pk>/<str:relation>/", GroupRelationshipView.as_view(), name="group-relationship"),
]


schema_contracts = {
    "groups": {"id-source": "GroupProfile.pk", **resource_contract(
        "groups", "title slug description email access keywords member-count manager-count logo-url detail-url created last-modified",
        filters=ALLOWED_FILTERS | {"ids", "auth-group-ids"}, sort=ALLOWED_SORTS, relationships=("categories",),
        writable=("title", "description", "email", "access", "keywords", "relationships.categories"), page_size=DEFAULT_PAGE_SIZE,
    )},
}
