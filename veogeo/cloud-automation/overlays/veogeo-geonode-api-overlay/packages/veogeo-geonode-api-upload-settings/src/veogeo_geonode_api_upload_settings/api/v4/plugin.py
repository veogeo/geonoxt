from veogeo_geonode_api.discovery import ApiV4Plugin

plugin = ApiV4Plugin(
    name="upload-settings",
    prefix="uploads",
    namespace="veogeo_upload_settings_v4",
    urlconf="veogeo_geonode_api_upload_settings.api.v4.urls",
    order=50,
)
