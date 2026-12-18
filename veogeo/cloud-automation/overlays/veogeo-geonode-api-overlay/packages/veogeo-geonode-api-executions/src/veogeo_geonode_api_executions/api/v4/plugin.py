from veogeo_geonode_api.discovery import ApiV4Plugin

plugin = ApiV4Plugin(
    name="executions",
    prefix="executions",
    namespace="veogeo_executions_v4",
    urlconf="veogeo_geonode_api_executions.api.v4.urls",
    order=60,
)
