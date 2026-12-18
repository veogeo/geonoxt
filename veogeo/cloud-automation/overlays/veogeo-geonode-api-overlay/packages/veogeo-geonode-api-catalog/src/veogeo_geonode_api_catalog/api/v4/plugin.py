from veogeo_geonode_api.discovery import ApiV4Plugin

plugin = ApiV4Plugin(
    name="reference-catalog",
    prefix="",
    namespace="veogeo_catalog_v4",
    urlconf="veogeo_geonode_api_catalog.api.v4.urls",
    order=900,
)
