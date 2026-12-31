from django.conf import global_settings
from geonoxt.settings_gsxt_overlay import *  # noqa: F403

INSTALLED_APPS = [
    # GeoNode's base settings already registers django.contrib.postgres.
    *INSTALLED_APPS,  # noqa: F405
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
]
REST_FRAMEWORK = {
    **REST_FRAMEWORK,  # noqa: F405
    "DEFAULT_SCHEMA_CLASS": "veogeo_geonode_api.openapi.JSONAPIAutoSchema",
}
SPECTACULAR_SETTINGS = {
    "TITLE": "GeoNoXT API v4",
    "VERSION": "4",
    "DESCRIPTION": "GeoNode resources and actions exposed by the installed API v4 plugins.",
    "OAS_VERSION": "3.1.0",
    "SERVERS": [{"url": "/api/v4", "description": "This GeoNoXT service"}],
}
DATABASES = {
    **DATABASES,  # noqa: F405
    "geoserver_catalog": {**DATABASES["default"], "NAME": "geoserver_v4_it"},  # noqa: F405
}
ROOT_URLCONF = "geonoxt.urls_gsxt_api_v4_overlay"
ALLOWED_HOSTS = ["api", "localhost", "127.0.0.1"]
SECRET_KEY = "v4-integration-disposable-not-used-outside-compose"
EMAIL_BACKEND = "django.core.mail.backends.locmem.EmailBackend"
CACHES = {
    **CACHES,  # noqa: F405
    "default": {"BACKEND": "django.core.cache.backends.redis.RedisCache", "LOCATION": "redis://redis:6379/2"},
}
STORAGES = {
    **global_settings.STORAGES,
    "default": {
        "BACKEND": "django.core.files.storage.FileSystemStorage",
        "OPTIONS": {"location": MEDIA_ROOT},
    },
    "media": {
        "BACKEND": "django.core.files.storage.FileSystemStorage",
        "OPTIONS": {"location": MEDIA_ROOT},
    },
    "datasets": {
        "BACKEND": "django.core.files.storage.FileSystemStorage",
        "OPTIONS": {"location": ASSETS_ROOT},
    },
    "legacy_assets": {
        "BACKEND": "django.core.files.storage.FileSystemStorage",
        "OPTIONS": {"location": ASSETS_ROOT},
    },
}
CELERY_TASK_ALWAYS_EAGER = False
CELERY_TASK_IGNORE_RESULT = False
