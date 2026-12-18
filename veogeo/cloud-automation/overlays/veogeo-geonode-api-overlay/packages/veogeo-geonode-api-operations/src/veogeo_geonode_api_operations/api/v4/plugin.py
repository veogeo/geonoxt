from veogeo_geonode_api.discovery import ApiV4Plugin

plugin = ApiV4Plugin(
    name="operations", prefix="management", namespace="veogeo_operations_v4",
    urlconf="veogeo_geonode_api_operations.api.v4.urls", order=150,
)
