from django.urls import path
from veogeo_geonode_api.parameters import DEFAULT_PAGE_SIZE, MAX_PAGE_SIZE
from veogeo_geonode_api.schema import resource_contract

from .views import (
    CategoryView,
    GroupCategoryView,
    HierarchicalKeywordView,
    LicenseView,
    RegionView,
    RestrictionCodeTypeView,
    SpatialRepresentationTypeView,
    ThesaurusKeywordView,
)

app_name = "veogeo_catalog_v4"

urlpatterns = [
    path("categories/", CategoryView.as_view(), name="category-list"),
    path("categories/<int:pk>/", CategoryView.as_view(collection=False), name="category-detail"),
    path("regions/", RegionView.as_view(), name="region-list"),
    path("regions/<int:pk>/", RegionView.as_view(collection=False), name="region-detail"),
    path("keywords/", HierarchicalKeywordView.as_view(), name="keyword-list"),
    path("keywords/<int:pk>/", HierarchicalKeywordView.as_view(collection=False), name="keyword-detail"),
    path("thesaurus-keywords/", ThesaurusKeywordView.as_view(), name="thesaurus-keyword-list"),
    path("thesaurus-keywords/<int:pk>/", ThesaurusKeywordView.as_view(collection=False), name="thesaurus-keyword-detail"),
    path("group-categories/", GroupCategoryView.as_view(), name="group-category-list"),
    path("group-categories/<int:pk>/", GroupCategoryView.as_view(collection=False), name="group-category-detail"),
    path("licenses/", LicenseView.as_view(), name="license-list"),
    path("licenses/<int:pk>/", LicenseView.as_view(collection=False), name="license-detail"),
    path("restriction-code-types/", RestrictionCodeTypeView.as_view(), name="restriction-code-type-list"),
    path("restriction-code-types/<int:pk>/", RestrictionCodeTypeView.as_view(collection=False), name="restriction-code-type-detail"),
    path("spatial-representation-types/", SpatialRepresentationTypeView.as_view(), name="spatial-representation-type-list"),
    path("spatial-representation-types/<int:pk>/", SpatialRepresentationTypeView.as_view(collection=False), name="spatial-representation-type-detail"),
]


schema_contracts = {
    view.resource_type: resource_contract(
        view.resource_type, fields, filters={
            "ids", *view.filter_fields, *({"search"} if view.search_fields else ()),
            *({"with-resources", "resource-type", "resource-title"} if view.count_relation else ()),
        },
        sort=view.ordering_fields, page_size=DEFAULT_PAGE_SIZE, max_page_size=MAX_PAGE_SIZE,
    )
    for view, fields in (
        (CategoryView, "identifier description gn-description is-choice fa-class count"),
        (RegionView, "code name parent-id bbox-x0 bbox-x1 bbox-y0 bbox-y1 srid count"),
        (HierarchicalKeywordView, "name slug path depth numchild count"),
        (ThesaurusKeywordView, "about alt-label label label-id image thesaurus-identifier thesaurus-title thesaurus-uri i18n count"),
        (GroupCategoryView, "name slug description group-count resource-counts detail-url"),
        (LicenseView, "identifier name name-long abbreviation description url"),
        (RestrictionCodeTypeView, "identifier description gn-description is-choice"),
        (SpatialRepresentationTypeView, "identifier description gn-description is-choice"),
    )
}
