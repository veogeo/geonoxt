"""Cloud Run settings extension for the separately packaged API v4."""

import os

from geonoxt.settings_gsxt_overlay import *  # noqa: F401,F403


AUTH_EXEMPT_URLS = (
    *AUTH_EXEMPT_URLS,
    rf"^{FORCE_SCRIPT_NAME or ''}/api/v4/(?:swagger/|redoc/|openapi-public\.json|docs-assets/"
    r"(?:swagger-ui\.css|swagger-ui-bundle\.js|swagger-init\.js|redoc\.standalone\.js))$",
)

API_V4_APPS = (
    "drf_spectacular",
    "veogeo_geonode_api.apps.VeoGeoGeoNodeApiConfig",
    "veogeo_geonode_api_assets.apps.VeoGeoGeoNodeApiAssetsConfig",
    "veogeo_geonode_api_catalog.apps.VeoGeoGeoNodeApiCatalogConfig",
    "veogeo_geonode_api_executions.apps.VeoGeoGeoNodeApiExecutionsConfig",
    "veogeo_geonode_api_facets.apps.VeoGeoGeoNodeApiFacetsConfig",
    "veogeo_geonode_api_groups.apps.VeoGeoGeoNodeApiGroupsConfig",
    "veogeo_geonode_api_harvesting.apps.VeoGeoGeoNodeApiHarvestingConfig",
    "veogeo_geonode_api_identity.apps.VeoGeoGeoNodeApiIdentityConfig",
    "veogeo_geonode_api_metadata.apps.VeoGeoGeoNodeApiMetadataConfig",
    "veogeo_geonode_api_operations.apps.VeoGeoGeoNodeApiOperationsConfig",
    "veogeo_geonode_api_resources.apps.VeoGeoGeoNodeApiResourcesConfig",
    "veogeo_geonode_api_styles.apps.VeoGeoGeoNodeApiStylesConfig",
    "veogeo_geonode_api_upload_settings.apps.VeoGeoGeoNodeApiUploadSettingsConfig",
    "veogeo_geonode_api_users.apps.VeoGeoGeoNodeApiUsersConfig",
)
INSTALLED_APPS = [
    *INSTALLED_APPS,
    *[app for app in API_V4_APPS if app not in INSTALLED_APPS],
]

REST_FRAMEWORK = {
    **REST_FRAMEWORK,
    "DEFAULT_SCHEMA_CLASS": "veogeo_geonode_api.openapi.JSONAPIAutoSchema",
}
SPECTACULAR_SETTINGS = {
    **globals().get("SPECTACULAR_SETTINGS", {}),
    "TITLE": "GeoNoXT API v4",
    "VERSION": "4",
    "DESCRIPTION": "GeoNode resources and actions exposed by the installed API v4 plugins.",
    "OAS_VERSION": "3.1.0",
    "SERVERS": [{"url": "/api/v4", "description": "This GeoNoXT service"}],
}
ROOT_URLCONF = "geonoxt.urls_gsxt_api_v4_overlay"

# API v4 and the legacy MapStore rule source use the active OIDC token only on
# the configured GeoServer host. VM/Compose can disable this rule at runtime.
NOXT_GEOSERVER_BEARER_ENABLED = (
    os.getenv(
        "NOXT_GEOSERVER_BEARER_ENABLED",
        os.getenv("NOXT_MAPSTORE_GEOSERVER_BEARER_ENABLED", "true"),
    ).strip().lower()
    in {"1", "true", "yes", "on"}
)
NOXT_MAPSTORE_GEOSERVER_BEARER_ENABLED = NOXT_GEOSERVER_BEARER_ENABLED
if NOXT_MAPSTORE_GEOSERVER_BEARER_ENABLED:
    REQUEST_CONFIGURATION_RULES_HANDLERS = [
        *globals().get("REQUEST_CONFIGURATION_RULES_HANDLERS", []),
        "geonoxt.mapstore_auth.GeoServerBearerRuleHandler",
    ]
