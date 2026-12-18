from veogeo_geonode_api.discovery import ApiV4Plugin

plugin = ApiV4Plugin(
    name="assets",
    prefix="assets",
    namespace="veogeo_assets_v4",
    urlconf="veogeo_geonode_api_assets.api.v4.urls",
    order=70,
)
