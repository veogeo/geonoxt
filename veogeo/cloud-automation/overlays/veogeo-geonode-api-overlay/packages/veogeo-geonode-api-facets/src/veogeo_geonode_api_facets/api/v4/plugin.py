from veogeo_geonode_api.discovery import ApiV4Plugin

plugin = ApiV4Plugin(
    name="facets",
    prefix="facets",
    namespace="veogeo_facets_v4",
    urlconf="veogeo_geonode_api_facets.api.v4.urls",
    order=90,
    requires=("resources",),
)
