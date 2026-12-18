from veogeo_geonode_api.discovery import ApiV4Plugin

plugin = ApiV4Plugin(
    name="groups",
    prefix="groups",
    namespace="veogeo_groups_v4",
    urlconf="veogeo_geonode_api_groups.api.v4.urls",
    order=20,
)
