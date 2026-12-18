from veogeo_geonode_api.discovery import ApiV4Plugin

plugin = ApiV4Plugin(
    name="styles",
    prefix="styles",
    namespace="veogeo_styles_v4",
    urlconf="veogeo_geonode_api_styles.api.v4.urls",
    order=75,
)
