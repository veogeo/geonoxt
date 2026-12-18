from veogeo_geonode_api.discovery import ApiV4Plugin

plugin = ApiV4Plugin(
    name="resources",
    prefix="",
    namespace="veogeo_resources_v4",
    urlconf="veogeo_geonode_api_resources.api.v4.urls",
    order=40,
    requires=("executions",),
)
