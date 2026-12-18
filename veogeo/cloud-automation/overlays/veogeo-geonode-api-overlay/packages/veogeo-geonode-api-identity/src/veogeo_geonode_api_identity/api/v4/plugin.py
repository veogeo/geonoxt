from veogeo_geonode_api.discovery import ApiV4Plugin

plugin = ApiV4Plugin(
    name="identity",
    prefix="",
    namespace="veogeo_identity_v4",
    urlconf="veogeo_geonode_api_identity.api.v4.urls",
    order=5,
)
