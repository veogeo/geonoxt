from django.urls import path
from veogeo_geonode_api.schema import resource_contract

from .views import PAGE_SIZE, StyleView

app_name = "veogeo_styles_v4"

urlpatterns = [
    path("", StyleView.as_view(), name="style-list"),
    path("<int:pk>/", StyleView.as_view(), name="style-detail"),
]


schema_contracts = {
    "styles": resource_contract(
        "styles", "name title version style-url workspace type body", filters=("ids", "id", "title", "name", "layer", "dataset"),
        relationships=("datasets",), page_size=PAGE_SIZE,
    ),
}
