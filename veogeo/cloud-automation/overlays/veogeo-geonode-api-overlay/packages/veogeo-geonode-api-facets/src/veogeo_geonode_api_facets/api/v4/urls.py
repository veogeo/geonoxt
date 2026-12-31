from django.urls import path

from .views import FILTERS, FacetCollectionView, FacetDetailView

app_name = "veogeo_facets_v4"

urlpatterns = [
    path("", FacetCollectionView.as_view(), name="facet-list"),
    path("<str:facet>/", FacetDetailView.as_view(), name="facet-detail"),
]


schema_contracts = {
    "facets": {"filters": [f"filter[{name}]" for name in sorted(FILTERS)]},
}
