from django.urls import path
from veogeo_geonode_api.schema import resource_contract

from .bulk import UserBulkView
from .views import (
    DEFAULT_PAGE_SIZE,
    UserActionView,
    UserCollectionView,
    UserDetailView,
    UserRelationshipView,
    UserView,
)

app_name = "veogeo_users_v4"

urlpatterns = [
    path("", UserCollectionView.as_view(), name="user-list"),
    path("bulk/", UserBulkView.as_view(), name="user-bulk"),
    path("<int:pk>/", UserDetailView.as_view(), name="user-detail"),
    path("<int:pk>/<str:relation>/", UserRelationshipView.as_view(), name="user-relationship"),
    path("<int:pk>/actions/<str:action>/", UserActionView.as_view(), name="user-action"),
]


schema_contracts = {
    "users": resource_contract(
        "users", "username first-name last-name full-name avatar-url profile-url current-user resource-count dataset-count "
        "map-count document-count geoapp-count email is-staff is-superuser",
        filters=("ids", "owners-only", "resource-type", "resource-title", "group", "username", "search"),
        sort=UserView.ordering_fields, writable=("email", "first-name", "last-name", "password", "is-staff", "is-superuser"),
        page_size=DEFAULT_PAGE_SIZE,
    ),
}
