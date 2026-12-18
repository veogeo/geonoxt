from veogeo_geonode_api.discovery import ApiV4Plugin

plugin = ApiV4Plugin(
    name="harvesting",
    prefix="",
    namespace="veogeo_harvesting_v4",
    urlconf="veogeo_geonode_api_harvesting.api.v4.urls",
    order=20,
)
