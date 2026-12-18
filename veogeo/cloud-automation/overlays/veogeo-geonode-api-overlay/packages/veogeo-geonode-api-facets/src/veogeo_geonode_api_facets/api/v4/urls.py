from django.urls import path

from .views import FacetCollectionView, FacetDetailView

app_name = "veogeo_facets_v4"

urlpatterns = [
    path("", FacetCollectionView.as_view(), name="facet-list"),
    path("<str:facet>/", FacetDetailView.as_view(), name="facet-detail"),
]
