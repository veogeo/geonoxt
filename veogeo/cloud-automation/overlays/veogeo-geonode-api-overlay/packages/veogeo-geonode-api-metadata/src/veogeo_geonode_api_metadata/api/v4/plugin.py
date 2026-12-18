from veogeo_geonode_api.discovery import ApiV4Plugin

plugin = ApiV4Plugin(
    name="metadata",
    prefix="metadata",
    namespace="veogeo_metadata_v4",
    urlconf="veogeo_geonode_api_metadata.api.v4.urls",
    order=80,
)
