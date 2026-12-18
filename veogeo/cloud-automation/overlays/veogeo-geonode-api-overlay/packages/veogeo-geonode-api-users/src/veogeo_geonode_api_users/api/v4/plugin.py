from veogeo_geonode_api.discovery import ApiV4Plugin

plugin = ApiV4Plugin(
    name="users",
    prefix="users",
    namespace="veogeo_users_v4",
    urlconf="veogeo_geonode_api_users.api.v4.urls",
    order=30,
)
