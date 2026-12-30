from django.urls import path

from .service import AdminRoleView, RolesView, ServiceUserDetailView, ServiceUsersView, TokenInfoView
from .views import UserInfoView

app_name = "veogeo_identity_v4"
urlpatterns = [
    path("userinfo/", UserInfoView.as_view(), name="userinfo"),
    path("identity/roles/", RolesView.as_view(), name="service-roles"),
    path("identity/admin-role/", AdminRoleView.as_view(), name="service-admin-role"),
    path("identity/users/", ServiceUsersView.as_view(), name="service-users"),
    path("identity/users/<str:identifier>/", ServiceUserDetailView.as_view(), name="service-user-detail"),
    path("identity/token-info/", TokenInfoView.as_view(), name="service-token-info"),
]
