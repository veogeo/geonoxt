locals {
  # Stagger requests by two minutes and repeat each service at the configured
  # interval. Group identical minute lists across hours into valid cron jobs.
  keepalive_services = ["acl", "restconfig", "wms", "wfs", "wps", "wcs", "gwc"]
  keepalive_minutes = {
    for index, service in local.keepalive_services : service => {
      for hour in range(var.geoserver_keepalive_start_hour, var.geoserver_keepalive_end_hour + 1) : tostring(hour) => [
        for minute in range(60) : minute if
        hour * 60 + minute >= var.geoserver_keepalive_start_hour * 60 + index * 2 &&
        hour * 60 + minute <= var.geoserver_keepalive_end_hour * 60 + var.geoserver_keepalive_end_minute &&
        (hour * 60 + minute - var.geoserver_keepalive_start_hour * 60 - index * 2) % var.geoserver_keepalive_interval_minutes == 0
      ]
    }
  }
  keepalive_patterns = {
    for service, hours in local.keepalive_minutes : service => {
      for hour, minutes in hours : join(",", [for minute in minutes : tostring(minute)]) => hour... if length(minutes) > 0
    }
  }
  keepalive_schedules = merge([
    for service, patterns in local.keepalive_patterns : {
      for index, minutes in sort(keys(patterns)) : "${service}-${index}" => {
        service  = service
        schedule = "${minutes} ${join(",", sort(patterns[minutes]))} * * *"
      }
    }
  ]...)

  release              = jsondecode(file("${path.module}/overlays/geonode-cloud-runtime/environment.lock.json"))
  geonode_image_digest = local.release.profiles.cloud_run.geonode_image_digest
  capacity_profiles    = jsondecode(file("${path.module}/sizing/profiles.json"))
  capacity             = local.capacity_profiles[var.capacity_profile]
  # Upper bound, not a traffic forecast: five GeoServer services use the
  # general pgconfig pool, WFS has a two-connection floor for nested EPSG
  # catalog reads, and each of seven JVMs can own each datastore pool.
  # Each Django worker thread can open both Django databases.
  capacity_geoserver_connections = local.capacity.geoserver_max_instances * (
    5 * local.capacity.pgconfig_max + local.capacity.pgconfig_wfs_max + local.capacity.pgconfig_rest_max +
    local.capacity.acl_max + 7 * local.capacity.active_datastores * local.capacity.datastore_max
  )
  capacity_geonode_connections = local.capacity.geonode_max_instances * local.capacity.geonode_processes * local.capacity.geonode_threads * 2
  # Gateway and WebUI each use a two-connection session pool per instance.
  capacity_session_connections = 4 * local.capacity.geoserver_max_instances
  capacity_connections         = local.capacity_geoserver_connections + local.capacity_geonode_connections + local.capacity_session_connections

  required_apis = toset([
    "artifactregistry.googleapis.com",
    "cloudbuild.googleapis.com",
    "cloudtasks.googleapis.com",
    "cloudresourcemanager.googleapis.com",
    "compute.googleapis.com",
    "iam.googleapis.com",
    "pubsub.googleapis.com",
    "run.googleapis.com",
    "secretmanager.googleapis.com",
    "servicenetworking.googleapis.com",
    "sqladmin.googleapis.com",
    "storage.googleapis.com",
  ])

  databases = {
    geonode      = { name = "geonode" }
    geonode_data = { name = "geonode_data" }
    geoserver    = { name = "geoserver" }
  }

  run_secret_refs = flatten([
    for service_name, service in var.run_services : [
      for env_name, secret_name in service.secret_env : {
        key          = "${service_name}-${env_name}"
        service_name = service_name
        secret_name  = secret_name
      }
    ]
  ])

  geoserver_cloud_image_root = "${var.region}-docker.pkg.dev/${var.project_id}/${google_artifact_registry_repository.images.repository_id}"
  geonode_site_origin        = trimsuffix(var.geonode_site_url, "/")
  geoserver_cloud_url        = var.geoserver_cloud_site_url
  geoserver_cloud_host       = trimprefix(local.geoserver_cloud_url, "https://")
  geonode_oidc_issuer        = "${local.geonode_site_origin}/o/"
  geonode_oidc_discovery     = "${local.geonode_site_origin}/o/.well-known/openid-configuration/"
  geonode_oidc_jwks          = "${local.geonode_site_origin}/o/.well-known/jwks.json"

  geoserver_cloud_containers = {
    acl = {
      image       = local.release.profiles.cloud_run.acl_image
      port        = 8180
      health_path = "/acl/actuator/health/liveness"
      cpu         = "1"
      memory      = "512Mi"
      depends_on  = []
      env = {
        SERVER_PORT                               = "8180"
        MANAGEMENT_SERVER_PORT                    = "8180"
        MANAGEMENT_ENDPOINT_HEALTH_PROBES_ENABLED = "true"
        # Cloud Run's JVM sees the whole multi-container instance (8 GiB),
        # not this container's 512 MiB limit. Bound heap and processor count
        # explicitly so the ACL process cannot size itself to the whole group.
        JAVA_OPTS                          = "-Xms64m -Xmx256m -XX:ActiveProcessorCount=1"
        SPRING_CLOUD_GCP_PROJECT_ID        = var.project_id
        SPRING_CLOUD_GCP_PUBSUB_ENABLED    = "true"
        SPRING_CLOUD_STREAM_DEFAULT_BINDER = "pubsub"
        # Bound inactive subscriptions to a TTL longer than the seven-day message retention.
        SPRING_CLOUD_STREAM_GCP_PUBSUB_DEFAULT_CONSUMER_EXPIRATION_POLICY_TTL = "8d"
        GEOSERVER_BUS_ENABLED                                                 = "true"
        PG_HOST                                                               = try(google_sql_database_instance.postgres[0].private_ip_address, "")
        PG_PORT                                                               = "5432"
        PG_DB                                                                 = "geoserver"
        PG_SCHEMA                                                             = "acl"
        PG_USERNAME                                                           = "geoserver"
        SPRING_DATASOURCE_HIKARI_MAXIMUM_POOL_SIZE                            = tostring(local.capacity.acl_max)
        SPRING_DATASOURCE_HIKARI_MINIMUM_IDLE                                 = "0"
      }
      secret_env = {
        PG_PASSWORD                  = try(google_secret_manager_secret.application_password["geoserver"].secret_id, "")
        ACL_USERS_ADMIN_PASSWORD     = try(google_secret_manager_secret.acl_users_password[0].secret_id, "")
        ACL_USERS_GEOSERVER_PASSWORD = try(google_secret_manager_secret.acl_users_password[0].secret_id, "")
      }
    }
    restconfig = {
      image      = local.release.profiles.cloud_run.geoserver_images["rest"]
      port       = 8101
      cpu        = "1"
      memory     = "1Gi"
      depends_on = ["acl"]
      env        = local.geoserver_service_environment[8101]
      secret_env = local.geoserver_service_secret_environment
    }
    webui = {
      image      = local.release.profiles.cloud_run.geoserver_images["webui"]
      port       = 8102
      cpu        = "1"
      memory     = "1Gi"
      depends_on = ["acl", "restconfig"]
      env        = local.geoserver_service_environment[8102]
      secret_env = merge(local.geoserver_service_secret_environment, local.geoserver_webui_secret_environment)
    }
    wfs = {
      image      = local.release.profiles.cloud_run.geoserver_images["wfs"]
      port       = 8103
      cpu        = "1"
      memory     = "1Gi"
      depends_on = ["acl", "restconfig"]
      env        = local.geoserver_service_environment[8103]
      secret_env = local.geoserver_service_secret_environment
    }
    wms = {
      image      = local.release.profiles.cloud_run.geoserver_images["wms"]
      port       = 8104
      cpu        = "1"
      memory     = "1Gi"
      depends_on = ["acl", "restconfig"]
      env        = local.geoserver_service_environment[8104]
      secret_env = local.geoserver_service_secret_environment
    }
    wcs = {
      image      = local.release.profiles.cloud_run.geoserver_images["wcs"]
      port       = 8105
      cpu        = "1"
      memory     = "1Gi"
      depends_on = ["acl", "restconfig"]
      env        = local.geoserver_service_environment[8105]
      secret_env = local.geoserver_service_secret_environment
    }
    wps = {
      image      = local.release.profiles.cloud_run.geoserver_images["wps"]
      port       = 8106
      cpu        = "1"
      memory     = "1Gi"
      depends_on = ["acl", "restconfig"]
      env        = local.geoserver_service_environment[8106]
      secret_env = local.geoserver_service_secret_environment
    }
    gwc = {
      image      = local.release.profiles.cloud_run.geoserver_images["gwc"]
      port       = 8107
      cpu        = "1"
      memory     = "1Gi"
      depends_on = ["acl", "restconfig"]
      env        = local.geoserver_service_environment[8107]
      secret_env = local.geoserver_service_secret_environment
    }
    gateway = {
      image      = local.release.profiles.cloud_run.geoserver_images["gateway"]
      port       = 8080
      cpu        = "1"
      memory     = "512Mi"
      depends_on = ["acl", "restconfig", "webui", "wfs", "wms", "wcs", "wps", "gwc"]
      env = {
        SERVER_PORT                               = "8080"
        MANAGEMENT_SERVER_PORT                    = "8080"
        MANAGEMENT_ENDPOINT_HEALTH_PROBES_ENABLED = "true"
        # The gateway shares an 8 GiB Cloud Run instance with all GeoServer
        # services; its JVM must respect its own 512 MiB allocation.
        JAVA_OPTS                                      = "-Xms64m -Xmx256m -XX:ActiveProcessorCount=1"
        SPRING_PROFILES_ACTIVE                         = "bootstrap-standalone,bus-pubsub"
        SPRING_CLOUD_GCP_PROJECT_ID                    = var.project_id
        GEOSERVER_BASE_PATH                            = ""
        GEOSERVER_SECURITY_GATEWAY_SHARED_AUTH_ENABLED = "true"
        NOXT_CLOUDRUN_DEPLOYMENT_REVISION              = var.geoserver_cloud_runtime_revision
        GEOSERVER_BUS_ENABLED                          = "true"
        TARGETS_ACL                                    = "http://localhost:8180"
        TARGETS_REST                                   = "http://localhost:8101"
        TARGETS_WEBUI                                  = "http://localhost:8102"
        TARGETS_WEBUI_DEMO                             = "http://localhost:8102"
        TARGETS_WFS                                    = "http://localhost:8103"
        TARGETS_WMS                                    = "http://localhost:8104"
        TARGETS_WCS                                    = "http://localhost:8105"
        TARGETS_WPS                                    = "http://localhost:8106"
        TARGETS_GWC                                    = "http://localhost:8107"
        SPRING_APPLICATION_JSON = jsonencode({
          spring = {
            cloud = {
              gateway = {
                server = {
                  webmvc = {
                    globalcors = {
                      cors-configurations = {
                        "[/**]" = {
                          allowedOrigins = var.geoserver_cors_allowed_origins
                          # Authorization is not covered by the CORS wildcard; list it
                          # explicitly so browser OIDC Bearer requests can pass preflight.
                          allowedHeaders = ["*", "Authorization"]
                          allowedMethods = ["GET", "PUT", "POST", "DELETE", "OPTIONS", "HEAD", "PATCH"]
                        }
                      }
                    }
                  }
                }
              }
            }
          }
        })
      }
      secret_env = {}
    }
  }

  geoserver_service_secret_environment = {
    PGCONFIG_PASSWORD        = try(google_secret_manager_secret.application_password["geoserver"].secret_id, "")
    ACL_PASSWORD             = try(google_secret_manager_secret.geoserver_admin_password[0].secret_id, "")
    GEOSERVER_ADMIN_PASSWORD = try(google_secret_manager_secret.geoserver_admin_password[0].secret_id, "")
  }

  geoserver_webui_secret_environment = {
    for name, secret_id in(var.enable_geonode ? {
      NOXT_GEOSERVER_CLOUD_OIDC_CLIENT_ID                   = google_secret_manager_secret.geonode["oauth_client_id"].secret_id
      NOXT_GEOSERVER_CLOUD_OIDC_CLIENT_SECRET               = google_secret_manager_secret.geonode["oauth_client_secret"].secret_id
      GEOSERVER_EXTENSION_SECURITY_OIDC_LOGIN_CLIENT_ID     = google_secret_manager_secret.geonode["oauth_client_id"].secret_id
      GEOSERVER_EXTENSION_SECURITY_OIDC_LOGIN_CLIENT_SECRET = google_secret_manager_secret.geonode["oauth_client_secret"].secret_id
    } : {}) : name => secret_id
  }

  geoserver_service_environment = {
    for port in [8101, 8102, 8103, 8104, 8105, 8106, 8107] : port => {
      SERVER_PORT                                             = tostring(port)
      MANAGEMENT_SERVER_PORT                                  = tostring(port)
      MANAGEMENT_ENDPOINT_HEALTH_PROBES_ENABLED               = "true"
      SPRING_PROFILES_ACTIVE                                  = "bootstrap-standalone,bus-pubsub,pgconfig,acl"
      SPRING_CLOUD_GCP_PROJECT_ID                             = var.project_id
      SPRING_CLOUD_BUS_ENABLED                                = "true"
      GEOSERVER_BUS_ENABLED                                   = "true"
      GEOSERVER_BASE_PATH                                     = ""
      GEOSERVER_SECURITY_GEONODE_ENABLED                      = "false"
      GEOSERVER_EXTENSION_SECURITY_BEARER_AUTH_ENABLED        = var.enable_geonode ? "true" : "false"
      GEOSERVER_EXTENSION_SECURITY_BEARER_AUTH_ISSUER_URI     = local.geonode_oidc_issuer
      GEOSERVER_EXTENSION_SECURITY_BEARER_AUTH_JWK_SET_URI    = local.geonode_oidc_jwks
      GEOSERVER_EXTENSION_SECURITY_BEARER_AUTH_AUDIENCE       = "geoserver-cloud"
      GEOSERVER_EXTENSION_SECURITY_BEARER_AUTH_USERNAME_CLAIM = "preferred_username"
      GEOSERVER_EXTENSION_SECURITY_BEARER_AUTH_ROLES_CLAIM    = "groups"
      GEOSERVER_EXTENSION_SECURITY_BEARER_AUTH_ROLE_PREFIX    = ""
      SPRING_APPLICATION_JSON = jsonencode({
        geoserver = {
          extension = {
            security = {
              "bearer-auth" = {
                "role-mappings" = {
                  admin           = "ADMIN"
                  authenticated   = "ROLE_AUTHENTICATED"
                  private_readers = "ROLE_PRIVATE_READERS"
                }
              }
            }
          }
        }
      })
      GEOSERVER_ADMIN_USERNAME = "admin"
      PGCONFIG_HOST            = try(google_sql_database_instance.postgres[0].private_ip_address, "")
      PGCONFIG_PORT            = "5432"
      PGCONFIG_DATABASE        = "geoserver"
      PGCONFIG_SCHEMA          = "pgconfig"
      PGCONFIG_USERNAME        = "geoserver"
      # restconfig is the one service that runs Flyway migrations; all other
      # GeoServer services depend on it and read the already initialized schema.
      PGCONFIG_INITIALIZE = port == 8101 ? "true" : "false"
      # The sizing profile budgets all seven catalog pools, ACL, data pools
      # and Django threads together, including the horizontal instance limits.
      PGCONFIG_MAXCONNECTIONS = tostring(
        port == 8101 ? local.capacity.pgconfig_rest_max :
        port == 8103 ? local.capacity.pgconfig_wfs_max :
        local.capacity.pgconfig_max
      )
      PGCONFIG_MINCONNECTIONS = "0"
      ACL_URL                 = "http://localhost:8180/acl/api"
      ACL_INITTIMEOUT         = "180"
      ACL_USERNAME            = "geoserver"
      GEOWEBCACHE_CACHE_DIR   = "/tmp/geowebcache"
      GWC_BLOBSTORES_GCS      = "true"
      # MaxRAMPercentage is unsafe in Cloud Run's multi-container service:
      # each JVM sees the 8 GiB instance total, so 40% yielded a 3.2 GiB
      # heap despite each service container having a 1 GiB limit. Give each
      # JVM a 512 MiB heap and size its thread pools for its allocated CPU.
      JAVA_OPTS                                                        = "-Xms64m -Xmx512m -XX:ActiveProcessorCount=1"
      PROXY_BASE_URL                                                   = local.geoserver_cloud_url
      SITEURL                                                          = var.geonode_site_url
      NOXT_GEOSERVER_CLOUD_ISSUER_URI                                  = local.geonode_oidc_issuer
      NOXT_GEOSERVER_CLOUD_DISCOVERY_URI                               = local.geonode_oidc_discovery
      GEOSERVER_EXTENSION_SECURITY_OIDC_LOGIN_ENABLED                  = (var.enable_geonode && port == 8102) ? "true" : "false"
      GEOSERVER_EXTENSION_SECURITY_OIDC_LOGIN_ISSUER_URI               = local.geonode_oidc_issuer
      GEOSERVER_EXTENSION_SECURITY_OIDC_LOGIN_DISCOVERY_URI            = local.geonode_oidc_discovery
      GEOSERVER_EXTENSION_SECURITY_OIDC_LOGIN_LOGOUT_URI               = (var.enable_geonode && port == 8102) ? "${local.geonode_site_origin}/o/logout/" : ""
      GEOSERVER_EXTENSION_SECURITY_OIDC_LOGIN_ALLOW_ADMIN_LOGIN        = "true"
      GEOSERVER_EXTENSION_SECURITY_OIDC_LOGIN_ROLE_CONVERTER           = "admin=ROLE_ADMINISTRATOR;authenticated=ROLE_AUTHENTICATED;private_readers=ROLE_PRIVATE_READERS"
      GEOSERVER_EXTENSION_SECURITY_OIDC_LOGIN_PUBLIC_URL               = local.geoserver_cloud_url
      GEOSERVER_EXTENSION_SECURITY_OIDC_LOGIN_POST_LOGOUT_REDIRECT_URI = "${local.geoserver_cloud_url}/web/"
    }
  }

  geonode_runtime_env = {
    SITEURL                             = var.geonode_site_url
    DJANGO_SETTINGS_MODULE              = "geonoxt.settings_gsxt_overlay"
    GEONODE_INSTANCE_NAME               = "geonode"
    GEONODE_LB_HOST_IP                  = "localhost"
    GEONODE_LB_PORT                     = "80"
    ALLOWED_HOSTS                       = "['*']"
    DEBUG                               = "False"
    DEFAULT_BACKEND_DATASTORE           = "datastore"
    GEOSERVER_DATASTORE_MIN_CONNECTIONS = tostring(local.capacity.datastore_min)
    GEOSERVER_DATASTORE_MAX_CONNECTIONS = tostring(local.capacity.datastore_max)
    GEONODE_DB_CONN_MAX_AGE             = "0"
    GEONODE_DB_CONN_TOUT                = "5"
    CELERY_RESULT_BACKEND               = "cache+memory://"
    ASYNC_SIGNALS                       = "False"
    STATIC_ROOT                         = "/usr/src/geonode/staticfiles/"
    # Keep these legacy path prefixes only so the adapter can translate old
    # absolute paths stored in the database. GeoNoXT does not mount this bucket.
    MEDIA_ROOT              = "/mnt/volumes/app-data/uploaded/"
    NOXT_MEDIA_SERVING_MODE = var.enable_geonode ? "django" : "nginx"
    ASSETS_ROOT             = "/mnt/volumes/app-data/assets/"
    VEOGEO_DJANGO_STORAGES = jsonencode({
      default = {
        BACKEND = "storages.backends.gcloud.GoogleCloudStorage"
        OPTIONS = {
          bucket_name = google_storage_bucket.application_data.name
          location    = "uploaded"
        }
      }
      media = {
        BACKEND = "storages.backends.gcloud.GoogleCloudStorage"
        OPTIONS = {
          bucket_name = google_storage_bucket.application_data.name
          location    = "uploaded"
        }
      }
      datasets = {
        BACKEND = "storages.backends.gcloud.GoogleCloudStorage"
        OPTIONS = { bucket_name = try(google_storage_bucket.geoserver_dataset_sources[0].name, "") }
      }
      # Keep historical assets readable during cutover. New assets use the
      # dedicated datasets alias above.
      legacy_assets = {
        BACKEND = "storages.backends.gcloud.GoogleCloudStorage"
        OPTIONS = {
          bucket_name = google_storage_bucket.application_data.name
          location    = "assets"
        }
      }
      staticfiles = { BACKEND = "whitenoise.storage.CompressedStaticFilesStorage" }
    })
    VEOGEO_STORAGES_VSI = jsonencode({
      datasets = {
        handler = "vsigs"
        bucket  = try(google_storage_bucket.geoserver_dataset_sources[0].name, "")
      }
    })
    VEOGEO_STORAGES_GEOSERVER = jsonencode({
      datasets      = { uri_prefix = "gs://${try(google_storage_bucket.geoserver_dataset_sources[0].name, "")}" }
      legacy_assets = { uri_prefix = "gs://${google_storage_bucket.application_data.name}/assets" }
    })
    VEOGEO_STORAGES_TEMP_ROOT             = "/tmp/veogeo-storages"
    VEOGEO_STORAGES_MAX_MATERIALIZE_BYTES = tostring(20 * 1024 * 1024 * 1024)
    # GDAL's /vsigs/ handler otherwise cannot reliably discover the Cloud Run
    # workload identity inside the container. It uses the attached service
    # account; no key file is stored in the image.
    CPL_MACHINE_IS_GCE                          = "YES"
    CACHE_BUSTING_STATIC_ENABLED                = "False"
    GEOSERVER_CLOUD_ENABLED                     = "True"
    NOXT_GEOSERVER_CLOUD_ENABLED                = "True"
    NOXT_GEOSERVER_CLOUD_OIDC_WEB_LOGIN_ENABLED = "true"
    NOXT_GEOSERVER_CLOUD_ISSUER_URI             = local.geonode_oidc_issuer
    NOXT_GEOSERVER_CLOUD_DISCOVERY_URI          = local.geonode_oidc_discovery
    NOXT_GEOSERVER_CLOUD_JWK_SET_URI            = local.geonode_oidc_jwks
    NOXT_GEOSERVER_CLOUD_AUDIENCE               = "geoserver-cloud"
    NOXT_GEOSERVER_CLOUD_USERNAME_CLAIM         = "preferred_username"
    NOXT_GEOSERVER_CLOUD_USER_FIELD             = "username"
    NOXT_GEOSERVER_CLOUD_BEARER_AUTH_ENABLED    = "true"
    NOXT_MAPSTORE_GEOSERVER_BEARER_ENABLED      = "true"
    NOXT_GEOSERVER_CLOUD_OIDC_REDIRECT_URI      = "${local.geoserver_cloud_url}/web/login/oauth2/code/oidc__oidc"
    NOXT_OIDC_POST_LOGOUT_REDIRECT_URI          = "${local.geoserver_cloud_url}/web/"
    NOXT_MAPSTORE_OIDC_CLIENT_ID                = "noxt-mapstore-client"
    NOXT_MAPSTORE_OIDC_DISCOVERY_URI            = local.geonode_oidc_discovery
    NOXT_MAPSTORE_OIDC_REDIRECT_URI             = "${local.geonode_site_origin}/catalogue/"
    NOXT_MAPSTORE_OIDC_SCOPES                   = "openid groups offline_access"
    GEOSERVER_SECURITY_BACKEND                  = "acl"
    NOXT_GEOSERVER_ACL_ENABLED                  = "True"
    GEOSERVER_ACL_ENABLED                       = "True"
    NOXT_GEOSERVER_ACL_URL                      = "${local.geoserver_cloud_url}/acl/"
    NOXT_GEOSERVER_ACL_HEALTH_URL               = "${local.geoserver_cloud_url}/acl/actuator/health/liveness"
    NOXT_GEOSERVER_ACL_USER                     = "admin"
    GEOSERVER_ACL_USER                          = "admin"
    GEOSERVER_ADMIN_USER                        = "admin"
    NOXT_GEOSERVER_CLOUD_REST_URL               = "${local.geoserver_cloud_url}/rest"
    NOXT_GEOSERVER_CLOUD_WFS_URL                = "${local.geoserver_cloud_url}/wfs"
    NOXT_GEOSERVER_CLOUD_WMS_ENDPOINT           = "geonode/ows"
    NOXT_PROXY_ALLOWED_HOSTS                    = jsonencode([])
    NOXT_SAFE_URL_TRUSTED_HOSTS                 = jsonencode([local.geoserver_cloud_host])
    GEOSERVER_ACL_URL                           = "${local.geoserver_cloud_url}/acl/"
    GEOSERVER_LOCATION                          = "${local.geoserver_cloud_url}/"
    GEOSERVER_PUBLIC_LOCATION                   = "${local.geoserver_cloud_url}/"
    GEOSERVER_WEB_UI_LOCATION                   = "${local.geoserver_cloud_url}/"
    OGC_REQUEST_TIMEOUT                         = "30"
    OGC_REQUEST_MAX_RETRIES                     = "1"
    OGC_REQUEST_BACKOFF_FACTOR                  = "0.3"
    OGC_REQUEST_POOL_MAXSIZE                    = "10"
    OGC_REQUEST_POOL_CONNECTIONS                = "10"
    CORS_ALLOW_ALL_ORIGINS                      = "False"
    INVOKE_LOG_STDOUT                           = "true"
    ADMIN_USERNAME                              = "admin"
    ADMIN_EMAIL                                 = "admin@geonoxt.dev"
    GEONODE_TASKFERRY_ENABLED                   = var.enable_geonode ? "true" : "false"
    GEONODE_TASKFERRY_PROVIDER                  = var.enable_geonode ? "cloudtasks" : ""
    GEONODE_TASKFERRY_CLOUD_QUEUE               = var.enable_geonode ? "geonode-media" : ""
    GEONODE_TASKFERRY_AUDIENCE                  = var.enable_geonode ? local.geonode_site_origin : ""
    GEONODE_TASKFERRY_SERVICE_ACCOUNT           = var.enable_geonode ? google_service_account.geonode_task_delivery[0].email : ""
    TASKFERRY_CONFIG = var.enable_geonode ? jsonencode({
      backends = {
        "geonode-cloud" = {
          factory = "cloudtasks"
          options = {
            project               = var.project_id
            location              = var.region
            queue                 = "geonode-media"
            url                   = "${local.geonode_site_origin}/_taskferry/execute"
            service_account_email = google_service_account.geonode_task_delivery[0].email
            audience              = local.geonode_site_origin
          }
        }
      }
      routes = [
        { kind = "task", queue = "geoserver.events", backend = "geonode-cloud" },
        { kind = "task", queue = "management_commands_http", backend = "geonode-cloud" },
      ]
      defaults = { task = "geonode-cloud" }
    }) : "{}"
  }

  geonode_secret_env = {
    DATABASE_URL                            = google_secret_manager_secret.geonode["database_url"].secret_id
    GEODATABASE_URL                         = google_secret_manager_secret.geonode["geodatabase_url"].secret_id
    SECRET_KEY                              = google_secret_manager_secret.geonode["secret_key"].secret_id
    ADMIN_PASSWORD                          = google_secret_manager_secret.geonode["admin_password"].secret_id
    OAUTH2_CLIENT_ID                        = google_secret_manager_secret.geonode["oauth_client_id"].secret_id
    OAUTH2_CLIENT_SECRET                    = google_secret_manager_secret.geonode["oauth_client_secret"].secret_id
    NOXT_GEOSERVER_CLOUD_OIDC_CLIENT_ID     = google_secret_manager_secret.geonode["oauth_client_id"].secret_id
    NOXT_GEOSERVER_CLOUD_OIDC_CLIENT_SECRET = google_secret_manager_secret.geonode["oauth_client_secret"].secret_id
    NOXT_GEONODE_OIDC_PRIVATE_KEY           = google_secret_manager_secret.geonode["oidc_private_key"].secret_id
    OAUTH2_API_KEY                          = google_secret_manager_secret.geonode["oauth_api_key"].secret_id
    GEOSERVER_ADMIN_PASSWORD                = google_secret_manager_secret.geoserver_admin_password[0].secret_id
    GEOSERVER_ACL_PASSWORD                  = google_secret_manager_secret.geoserver_admin_password[0].secret_id
    NOXT_GEOSERVER_ACL_PASSWORD             = google_secret_manager_secret.geoserver_admin_password[0].secret_id
  }
}

data "google_project" "current" {
  project_id = var.project_id
}

resource "google_project_service" "required" {
  for_each = local.required_apis

  project            = var.project_id
  service            = each.value
  disable_on_destroy = false
}

resource "google_project_service" "cloud_scheduler_api" {
  count = var.enable_geoserver_cloud ? 1 : 0

  project            = var.project_id
  service            = "cloudscheduler.googleapis.com"
  disable_on_destroy = false
}

resource "google_artifact_registry_repository" "images" {
  project       = var.project_id
  location      = var.region
  repository_id = "${var.name_prefix}-images"
  description   = "GeoNoxT and GeoServer Cloud images for the dev Cloud Run deployment"
  format        = "DOCKER"
  labels        = var.labels

  depends_on = [google_project_service.required]
}

resource "google_storage_bucket" "cloudbuild_source" {
  project                     = var.project_id
  name                        = "${var.project_id}-${var.name_prefix}-build-source"
  location                    = var.region
  storage_class               = "STANDARD"
  uniform_bucket_level_access = true
  public_access_prevention    = "enforced"
  force_destroy               = false
  labels                      = var.labels

  lifecycle_rule {
    action {
      type = "Delete"
    }
    condition {
      age = 7
    }
  }

  depends_on = [google_project_service.required]
}

resource "google_service_account" "cloudbuild" {
  project      = var.project_id
  account_id   = "${var.name_prefix}-cloudbuild"
  display_name = "Scoped Cloud Build identity for Cloud Run overlay images"
}

resource "google_project_iam_member" "cloudbuild_submitter" {
  for_each = toset([
    "roles/serviceusage.serviceUsageConsumer",
    "roles/cloudbuild.builds.editor",
    "roles/logging.logWriter",
  ])

  project = var.project_id
  role    = each.value
  member  = "serviceAccount:${google_service_account.cloudbuild.email}"
}

resource "google_storage_bucket_iam_member" "cloudbuild_source_access" {
  bucket = google_storage_bucket.cloudbuild_source.name
  role   = "roles/storage.objectUser"
  member = "serviceAccount:${google_service_account.cloudbuild.email}"
}

resource "google_storage_bucket_iam_member" "cloudbuild_source_bucket_viewer" {
  bucket = google_storage_bucket.cloudbuild_source.name
  role   = "roles/storage.bucketViewer"
  member = "serviceAccount:${google_service_account.cloudbuild.email}"
}

resource "google_artifact_registry_repository_iam_member" "cloudbuild_image_reader" {
  project    = var.project_id
  location   = google_artifact_registry_repository.images.location
  repository = google_artifact_registry_repository.images.repository_id
  role       = "roles/artifactregistry.reader"
  member     = "serviceAccount:${google_service_account.cloudbuild.email}"
}

resource "google_artifact_registry_repository_iam_member" "cloudbuild_image_writer" {
  project    = var.project_id
  location   = google_artifact_registry_repository.images.location
  repository = google_artifact_registry_repository.images.repository_id
  role       = "roles/artifactregistry.writer"
  member     = "serviceAccount:${google_service_account.cloudbuild.email}"
}

resource "google_storage_bucket" "application_data" {
  project                     = var.project_id
  name                        = "${var.project_id}-${var.name_prefix}-data"
  location                    = var.region
  storage_class               = "STANDARD"
  uniform_bucket_level_access = true
  public_access_prevention    = "enforced"
  force_destroy               = false
  labels                      = var.labels

  depends_on = [google_project_service.required]
}

resource "google_storage_bucket" "geowebcache_tiles" {
  count = var.enable_geoserver_cloud ? 1 : 0

  project                     = var.project_id
  name                        = "${var.project_id}-${var.name_prefix}-gwc-tiles"
  location                    = var.region
  storage_class               = "STANDARD"
  uniform_bucket_level_access = true
  public_access_prevention    = "enforced"
  force_destroy               = false
  labels                      = var.labels

  depends_on = [google_project_service.required]
}

resource "google_storage_bucket_iam_member" "geowebcache_tiles" {
  count = var.enable_geoserver_cloud ? 1 : 0

  bucket = google_storage_bucket.geowebcache_tiles[0].name
  role   = "roles/storage.objectUser"
  member = "serviceAccount:${google_service_account.geoserver_cloud[0].email}"
}

# Published source datasets are isolated from uploaded media and user files.
# Django writes through STORAGES; GeoServer reads COGs from GCS through its
# workload identity. Cloud Run has no GCSFuse dataset or legacy-asset mounts.
resource "google_storage_bucket" "geoserver_dataset_sources" {
  count = var.enable_geonode || var.enable_geoserver_cloud ? 1 : 0

  project                     = var.project_id
  name                        = "${var.project_id}-${var.name_prefix}-dataset-sources"
  location                    = var.region
  storage_class               = "STANDARD"
  uniform_bucket_level_access = true
  public_access_prevention    = "enforced"
  force_destroy               = false
  labels                      = var.labels

  # Import objects are temporary copies used by asynchronous upload tasks.
  # Completed jobs delete them eagerly; this is a backstop for abandoned jobs.
  lifecycle_rule {
    action {
      type = "Delete"
    }
    condition {
      age            = 7
      matches_prefix = ["imports/"]
    }
  }

  depends_on = [google_project_service.required]
}

resource "google_compute_network" "runtime" {
  project                 = var.project_id
  name                    = "${var.name_prefix}-runtime"
  auto_create_subnetworks = false
  routing_mode            = "REGIONAL"
  mtu                     = 1460
  description             = "Private egress for Cloud Run to reach Cloud SQL and Memorystore"

  depends_on = [google_project_service.required]
}

resource "google_compute_subnetwork" "runtime" {
  project                  = var.project_id
  name                     = "${var.name_prefix}-runtime-${var.region}"
  region                   = var.region
  network                  = google_compute_network.runtime.id
  ip_cidr_range            = "10.60.0.0/24"
  private_ip_google_access = true
  description              = "Direct VPC egress subnet for Cloud Run"
}

resource "google_compute_global_address" "private_services" {
  project       = var.project_id
  name          = "${var.name_prefix}-private-services"
  purpose       = "VPC_PEERING"
  address_type  = "INTERNAL"
  prefix_length = 16
  network       = google_compute_network.runtime.id
  description   = "Private Service Access range shared by Cloud SQL and Memorystore"
}

resource "google_service_networking_connection" "private_services" {
  network                 = google_compute_network.runtime.id
  service                 = "servicenetworking.googleapis.com"
  reserved_peering_ranges = [google_compute_global_address.private_services.name]

  depends_on = [google_project_service.required]
}

resource "google_sql_database_instance" "postgres" {
  count = var.enable_cloud_sql ? 1 : 0

  project             = var.project_id
  name                = "${var.name_prefix}-postgres"
  region              = var.region
  database_version    = "POSTGRES_15"
  deletion_protection = true
  root_password       = random_password.sql_root[0].result
  settings {
    tier              = local.capacity.sql_tier
    availability_type = "ZONAL"
    disk_type         = "PD_SSD"
    disk_size         = var.sql_disk_size_gb
    disk_autoresize   = false
    activation_policy = "ALWAYS"
    user_labels       = var.labels

    database_flags {
      name  = "max_connections"
      value = tostring(local.capacity.sql_max_connections)
    }

    backup_configuration {
      enabled = false
    }

    ip_configuration {
      ipv4_enabled       = false
      private_network    = google_compute_network.runtime.id
      allocated_ip_range = google_compute_global_address.private_services.name
    }
  }

  depends_on = [google_service_networking_connection.private_services]
}

resource "random_password" "sql_root" {
  count = var.enable_cloud_sql ? 1 : 0

  length  = 40
  special = false
}

resource "google_sql_database" "application" {
  for_each = var.enable_cloud_sql ? local.databases : {}

  project  = var.project_id
  name     = each.value.name
  instance = google_sql_database_instance.postgres[0].name
  charset  = "UTF8"
}

resource "google_secret_manager_secret" "postgres_admin_password" {
  count = var.enable_cloud_sql ? 1 : 0

  project   = var.project_id
  secret_id = "${var.name_prefix}-postgres-admin-password"
  labels    = var.labels
  replication {
    auto {}
  }
}

resource "google_secret_manager_secret_version" "postgres_admin_password" {
  count = var.enable_cloud_sql ? 1 : 0

  secret      = google_secret_manager_secret.postgres_admin_password[0].id
  secret_data = random_password.sql_root[0].result
}

resource "random_password" "application_users" {
  for_each = var.enable_cloud_sql ? toset(["geonode", "geonode_geodata", "geoserver"]) : toset([])

  length  = 40
  special = false
}

resource "google_sql_user" "application" {
  for_each = var.enable_cloud_sql ? {
    geonode = {
      name = "geonode"
    }
    geonode_geodata = {
      name = "geonode_geodata"
    }
    geoserver = {
      name = "geoserver"
    }
  } : {}

  project  = var.project_id
  instance = google_sql_database_instance.postgres[0].name
  name     = each.value.name
  password = random_password.application_users[each.key].result
}

resource "google_secret_manager_secret" "application_password" {
  for_each = google_sql_user.application

  project   = var.project_id
  secret_id = "${var.name_prefix}-${each.key}-db-password"
  labels    = var.labels
  replication {
    auto {}
  }
}

resource "google_secret_manager_secret_version" "application_password" {
  for_each = google_sql_user.application

  secret      = google_secret_manager_secret.application_password[each.key].id
  secret_data = random_password.application_users[each.key].result
}

resource "google_service_account" "db_bootstrap" {
  count = var.enable_cloud_sql ? 1 : 0

  project      = var.project_id
  account_id   = "${var.name_prefix}-db-bootstrap"
  display_name = "One-time database setup for GeoNoxT Cloud Run"
}

resource "google_project_iam_member" "db_bootstrap_sql_client" {
  count = var.enable_cloud_sql ? 1 : 0

  project = var.project_id
  role    = "roles/cloudsql.client"
  member  = "serviceAccount:${google_service_account.db_bootstrap[0].email}"
}

resource "google_secret_manager_secret_iam_member" "db_bootstrap_admin_secret" {
  count = var.enable_cloud_sql ? 1 : 0

  project   = var.project_id
  secret_id = google_secret_manager_secret.postgres_admin_password[0].secret_id
  role      = "roles/secretmanager.secretAccessor"
  member    = "serviceAccount:${google_service_account.db_bootstrap[0].email}"
}

resource "google_cloud_run_v2_job" "db_bootstrap" {
  count = var.enable_cloud_sql ? 1 : 0

  project  = var.project_id
  name     = "${var.name_prefix}-db-bootstrap"
  location = var.region
  labels   = var.labels

  template {
    task_count  = 1
    parallelism = 1

    template {
      service_account = google_service_account.db_bootstrap[0].email
      max_retries     = 0
      timeout         = "600s"

      vpc_access {
        egress = "PRIVATE_RANGES_ONLY"
        network_interfaces {
          network    = google_compute_network.runtime.name
          subnetwork = google_compute_subnetwork.runtime.name
        }
      }

      containers {
        image   = "postgres:17-alpine"
        command = ["/bin/sh", "-c"]
        args = [<<-SCRIPT
          set -eu
          until pg_isready -h "$PGHOST" -p "$PGPORT" -U "$PGUSER" -d postgres; do sleep 2; done
          psql -v ON_ERROR_STOP=1 -h "$PGHOST" -p "$PGPORT" -U "$PGUSER" -d postgres <<'SQL'
          GRANT CONNECT, CREATE, TEMPORARY ON DATABASE geonode TO geonode;
          GRANT CONNECT, CREATE, TEMPORARY ON DATABASE geonode_data TO geonode_geodata;
          GRANT CONNECT, CREATE, TEMPORARY ON DATABASE geoserver TO geoserver;
          \connect geonode
          CREATE EXTENSION IF NOT EXISTS postgis;
          GRANT USAGE, CREATE ON SCHEMA public TO geonode;
          \connect geonode_data
          CREATE EXTENSION IF NOT EXISTS postgis;
          GRANT USAGE, CREATE ON SCHEMA public TO geonode_geodata;
          \connect geoserver
          CREATE EXTENSION IF NOT EXISTS postgis;
          GRANT USAGE, CREATE ON SCHEMA public TO geoserver;
          SQL
        SCRIPT
        ]

        env {
          name  = "PGHOST"
          value = google_sql_database_instance.postgres[0].private_ip_address
        }
        env {
          name  = "PGPORT"
          value = "5432"
        }
        env {
          name  = "PGUSER"
          value = "postgres"
        }
        env {
          name = "PGPASSWORD"
          value_source {
            secret_key_ref {
              secret  = google_secret_manager_secret.postgres_admin_password[0].secret_id
              version = "latest"
            }
          }
        }
      }
    }
  }

  depends_on = [
    google_sql_database.application,
    google_sql_user.application,
    google_project_iam_member.db_bootstrap_sql_client,
    google_secret_manager_secret_iam_member.db_bootstrap_admin_secret,
  ]
}


resource "google_service_account" "run" {
  for_each = var.run_services

  project      = var.project_id
  account_id   = "${var.name_prefix}-${substr(each.key, 0, 20)}"
  display_name = "Cloud Run runtime for ${each.key}"
}

resource "google_project_iam_member" "run_sql_client" {
  for_each = var.run_services

  project = var.project_id
  role    = "roles/cloudsql.client"
  member  = "serviceAccount:${google_service_account.run[each.key].email}"
}

resource "google_storage_bucket_iam_member" "run_data_access" {
  for_each = var.run_services

  bucket = google_storage_bucket.application_data.name
  role   = "roles/storage.objectUser"
  member = "serviceAccount:${google_service_account.run[each.key].email}"
}

resource "google_secret_manager_secret_iam_member" "run_secret_access" {
  for_each = { for ref in local.run_secret_refs : ref.key => ref }

  project   = var.project_id
  secret_id = each.value.secret_name
  role      = "roles/secretmanager.secretAccessor"
  member    = "serviceAccount:${google_service_account.run[each.value.service_name].email}"
}

resource "google_cloud_run_v2_service" "application" {
  for_each = var.run_services

  project             = var.project_id
  name                = each.key
  location            = var.region
  ingress             = each.value.public ? "INGRESS_TRAFFIC_ALL" : "INGRESS_TRAFFIC_INTERNAL_ONLY"
  deletion_protection = false
  labels              = var.labels

  template {
    service_account                  = google_service_account.run[each.key].email
    max_instance_request_concurrency = 20

    scaling {
      min_instance_count = 0
      max_instance_count = each.value.max_instances
    }

    vpc_access {
      egress = "PRIVATE_RANGES_ONLY"
      network_interfaces {
        network    = google_compute_network.runtime.name
        subnetwork = google_compute_subnetwork.runtime.name
      }
    }

    containers {
      image = each.value.image
      ports {
        container_port = each.value.port
      }

      resources {
        limits = {
          cpu    = each.value.cpu
          memory = each.value.memory
        }
        cpu_idle = true
      }

      dynamic "env" {
        for_each = each.value.env
        content {
          name  = env.key
          value = env.value
        }
      }

      dynamic "env" {
        for_each = each.value.secret_env
        content {
          name = env.key
          value_source {
            secret_key_ref {
              secret  = env.value
              version = "latest"
            }
          }
        }
      }
    }
  }

  depends_on = [
    google_project_service.required,
    google_service_networking_connection.private_services,
    google_project_iam_member.run_sql_client,
    google_storage_bucket_iam_member.run_data_access,
    google_secret_manager_secret_iam_member.run_secret_access,
  ]
}

resource "random_password" "geoserver_admin" {
  count = var.enable_geoserver_cloud ? 1 : 0

  length  = 40
  special = false
}

resource "google_secret_manager_secret" "geoserver_admin_password" {
  count = var.enable_geoserver_cloud ? 1 : 0

  project   = var.project_id
  secret_id = "${var.name_prefix}-geoserver-admin-password"
  labels    = var.labels
  replication {
    auto {}
  }
}

resource "google_secret_manager_secret_version" "geoserver_admin_password" {
  count = var.enable_geoserver_cloud ? 1 : 0

  secret      = google_secret_manager_secret.geoserver_admin_password[0].id
  secret_data = random_password.geoserver_admin[0].result
}

resource "google_secret_manager_secret" "acl_users_password" {
  count = var.enable_geoserver_cloud ? 1 : 0

  project   = var.project_id
  secret_id = "${var.name_prefix}-geoserver-acl-users-password"
  labels    = var.labels
  replication {
    auto {}
  }
}

resource "google_secret_manager_secret_version" "acl_users_password" {
  count = var.enable_geoserver_cloud ? 1 : 0

  secret      = google_secret_manager_secret.acl_users_password[0].id
  secret_data = "{noop}${random_password.geoserver_admin[0].result}"
}

resource "google_service_account" "geoserver_cloud" {
  count = var.enable_geoserver_cloud ? 1 : 0

  project      = var.project_id
  account_id   = "${var.name_prefix}-geoserver"
  display_name = "Cloud Run GeoServer Cloud multi-container service"
}

resource "google_project_iam_member" "geoserver_cloud_sql_client" {
  count = var.enable_geoserver_cloud ? 1 : 0

  project = var.project_id
  role    = "roles/cloudsql.client"
  member  = "serviceAccount:${google_service_account.geoserver_cloud[0].email}"
}

resource "google_project_iam_custom_role" "geoserver_cloud_pubsub_bus" {
  count = var.enable_geoserver_cloud ? 1 : 0

  project     = var.project_id
  role_id     = "geoserver_cloud_pubsub_bus"
  title       = "GeoServer Cloud Pub/Sub event bus"
  description = "Create and use the GeoServer Cloud event bus topics and subscriptions."
  permissions = [
    "pubsub.topics.create",
    "pubsub.topics.get",
    "pubsub.topics.publish",
    "pubsub.topics.attachSubscription",
    "pubsub.subscriptions.create",
    "pubsub.subscriptions.delete",
    "pubsub.subscriptions.get",
    "pubsub.subscriptions.consume",
    "pubsub.subscriptions.update",
  ]
  stage = "GA"
}

resource "google_project_iam_member" "geoserver_cloud_pubsub_bus" {
  count = var.enable_geoserver_cloud ? 1 : 0

  project = var.project_id
  role    = google_project_iam_custom_role.geoserver_cloud_pubsub_bus[0].name
  member  = "serviceAccount:${google_service_account.geoserver_cloud[0].email}"
}

resource "google_secret_manager_secret_iam_member" "geoserver_cloud_secret_access" {
  for_each = var.enable_geoserver_cloud ? merge({
    geoserver_db = try(google_secret_manager_secret.application_password["geoserver"].secret_id, "")
    admin        = try(google_secret_manager_secret.geoserver_admin_password[0].secret_id, "")
    acl_users    = try(google_secret_manager_secret.acl_users_password[0].secret_id, "")
    }, var.enable_geonode ? {
    geonode_oidc_client_id     = google_secret_manager_secret.geonode["oauth_client_id"].secret_id
    geonode_oidc_client_secret = google_secret_manager_secret.geonode["oauth_client_secret"].secret_id
  } : {}) : {}

  project   = var.project_id
  secret_id = each.value
  role      = "roles/secretmanager.secretAccessor"
  member    = "serviceAccount:${google_service_account.geoserver_cloud[0].email}"
}

resource "google_cloud_run_v2_service" "geoserver_cloud" {
  count = var.enable_geoserver_cloud ? 1 : 0

  project              = var.project_id
  name                 = "${var.name_prefix}-geoserver"
  location             = var.region
  ingress              = var.geoserver_cloud_public ? "INGRESS_TRAFFIC_ALL" : "INGRESS_TRAFFIC_INTERNAL_ONLY"
  invoker_iam_disabled = var.geoserver_cloud_public
  deletion_protection  = false
  labels               = var.labels

  lifecycle {
    precondition {
      condition     = local.capacity_connections + local.capacity.reserve_connections <= local.capacity.sql_max_connections
      error_message = "Sizing exceeds PostgreSQL connection budget. Reduce pools/instances or select a larger SQL profile."
    }
    precondition {
      condition     = local.capacity.datastore_min >= 0 && local.capacity.datastore_min <= local.capacity.datastore_max && local.capacity.pgconfig_rest_max >= 2
      error_message = "Invalid datastore limits or restconfig startup pool (needs at least 2)."
    }
  }

  template {
    service_account                  = google_service_account.geoserver_cloud[0].email
    max_instance_request_concurrency = local.capacity.geoserver_concurrency
    execution_environment            = "EXECUTION_ENVIRONMENT_GEN2"

    scaling {
      min_instance_count = 0
      max_instance_count = local.capacity.geoserver_max_instances
    }

    vpc_access {
      egress = "ALL_TRAFFIC"
      network_interfaces {
        network    = google_compute_network.runtime.name
        subnetwork = google_compute_subnetwork.runtime.name
      }
    }

    dynamic "containers" {
      for_each = { gateway = local.geoserver_cloud_containers.gateway }
      content {
        name       = containers.key
        image      = containers.value.image
        depends_on = []

        dynamic "ports" {
          for_each = containers.key == "gateway" ? [containers.value.port] : []
          content {
            container_port = ports.value
          }
        }

        resources {
          limits = {
            cpu    = containers.value.cpu
            memory = containers.value.memory
          }
          cpu_idle = true
        }

        dynamic "env" {
          for_each = merge(containers.value.env, {
            NOXT_BROWSER_TILE_CACHE_SECONDS = tostring(var.gwc_browser_tile_cache_seconds)
            NOXT_SESSION_ENABLED            = "true"
            NOXT_SESSION_COOKIE_NAME        = "NOXT_GATEWAY_SESSION"
            PGCONFIG_HOST                   = google_sql_database_instance.postgres[0].private_ip_address
            PGCONFIG_PORT                   = "5432"
            PGCONFIG_DATABASE               = "geoserver"
            PGCONFIG_USERNAME               = "geoserver"
            TARGETS_ACL                     = google_cloud_run_v2_service.geoserver_acl[0].uri
            TARGETS_REST                    = google_cloud_run_v2_service.geoserver_ogc["restconfig"].uri
            TARGETS_WEBUI                   = google_cloud_run_v2_service.geoserver_ogc["webui"].uri
            TARGETS_WEBUI_DEMO              = google_cloud_run_v2_service.geoserver_ogc["webui"].uri
            TARGETS_WFS                     = google_cloud_run_v2_service.geoserver_ogc["wfs"].uri
            TARGETS_WMS                     = google_cloud_run_v2_service.geoserver_ogc["wms"].uri
            TARGETS_WCS                     = google_cloud_run_v2_service.geoserver_ogc["wcs"].uri
            TARGETS_WPS                     = google_cloud_run_v2_service.geoserver_ogc["wps"].uri
            TARGETS_GWC                     = google_cloud_run_v2_service.geoserver_ogc["gwc"].uri
          })
          content {
            name  = env.key
            value = env.value
          }
        }

        dynamic "env" {
          for_each = merge(containers.value.secret_env, {
            PGCONFIG_PASSWORD = google_secret_manager_secret.application_password["geoserver"].secret_id
          })
          content {
            name = env.key
            value_source {
              secret_key_ref {
                secret  = env.value
                version = "latest"
              }
            }
          }
        }

        startup_probe {
          initial_delay_seconds = 10
          period_seconds        = 10
          timeout_seconds       = 5
          failure_threshold     = 20
          http_get {
            path = try(containers.value.health_path, "/actuator/health/liveness")
            port = containers.value.port
          }
        }
      }
    }
  }

  traffic {
    type    = "TRAFFIC_TARGET_ALLOCATION_TYPE_LATEST"
    percent = 100
  }

  depends_on = [
    google_project_service.required,
    google_service_networking_connection.private_services,
    google_project_iam_member.geoserver_cloud_sql_client,
    google_project_iam_member.geoserver_cloud_pubsub_bus,
    google_storage_bucket_iam_member.geoserver_dataset_source_reader,
    google_storage_managed_folder_iam_member.geoserver_legacy_asset_reader,
    google_secret_manager_secret_iam_member.geoserver_cloud_secret_access,
  ]
}

resource "google_cloud_run_v2_service" "geoserver_acl" {
  count = var.enable_geoserver_cloud ? 1 : 0

  project              = var.project_id
  name                 = "${var.name_prefix}-geoserver-acl"
  location             = var.region
  ingress              = "INGRESS_TRAFFIC_INTERNAL_ONLY"
  invoker_iam_disabled = true
  deletion_protection  = false
  labels               = var.labels

  lifecycle {
    precondition {
      condition     = local.capacity_connections + local.capacity.reserve_connections <= local.capacity.sql_max_connections
      error_message = "Sizing exceeds PostgreSQL connection budget. Reduce pools/instances or select a larger SQL profile."
    }
    precondition {
      condition     = local.capacity.datastore_min >= 0 && local.capacity.datastore_min <= local.capacity.datastore_max && local.capacity.pgconfig_rest_max >= 2
      error_message = "Invalid datastore limits or restconfig startup pool (needs at least 2)."
    }
  }

  template {
    service_account                  = google_service_account.geoserver_cloud[0].email
    max_instance_request_concurrency = 1
    execution_environment            = "EXECUTION_ENVIRONMENT_GEN2"

    scaling {
      min_instance_count = 0
      max_instance_count = 1
    }

    vpc_access {
      egress = "ALL_TRAFFIC"
      network_interfaces {
        network    = google_compute_network.runtime.name
        subnetwork = google_compute_subnetwork.runtime.name
      }
    }

    dynamic "containers" {
      for_each = { acl = local.geoserver_cloud_containers.acl }
      content {
        name       = containers.key
        image      = containers.value.image
        depends_on = []

        dynamic "ports" {
          for_each = true ? [containers.value.port] : []
          content {
            container_port = ports.value
          }
        }

        resources {
          limits = {
            cpu    = containers.value.cpu
            memory = containers.value.memory
          }
          cpu_idle = true
        }

        dynamic "env" {
          for_each = containers.value.env
          content {
            name  = env.key
            value = env.value
          }
        }

        dynamic "env" {
          for_each = containers.value.secret_env
          content {
            name = env.key
            value_source {
              secret_key_ref {
                secret  = env.value
                version = "latest"
              }
            }
          }
        }

        startup_probe {
          initial_delay_seconds = 10
          period_seconds        = 10
          timeout_seconds       = 5
          failure_threshold     = 20
          http_get {
            path = try(containers.value.health_path, "/actuator/health/liveness")
            port = containers.value.port
          }
        }
      }
    }
  }

  traffic {
    type    = "TRAFFIC_TARGET_ALLOCATION_TYPE_LATEST"
    percent = 100
  }

  depends_on = [
    google_project_service.required,
    google_service_networking_connection.private_services,
    google_project_iam_member.geoserver_cloud_sql_client,
    google_project_iam_member.geoserver_cloud_pubsub_bus,
    google_storage_bucket_iam_member.geoserver_dataset_source_reader,
    google_storage_managed_folder_iam_member.geoserver_legacy_asset_reader,
    google_secret_manager_secret_iam_member.geoserver_cloud_secret_access,
  ]
}

resource "google_cloud_run_v2_service" "geoserver_ogc" {
  for_each = var.enable_geoserver_cloud ? { for k, v in local.geoserver_cloud_containers : k => v if !contains(["gateway", "acl"], k) } : {}

  project              = var.project_id
  name                 = "${var.name_prefix}-geoserver-${each.key}"
  location             = var.region
  ingress              = "INGRESS_TRAFFIC_INTERNAL_ONLY"
  invoker_iam_disabled = true
  deletion_protection  = false
  labels               = var.labels

  lifecycle {
    precondition {
      condition     = local.capacity_connections + local.capacity.reserve_connections <= local.capacity.sql_max_connections
      error_message = "Sizing exceeds PostgreSQL connection budget. Reduce pools/instances or select a larger SQL profile."
    }
    precondition {
      condition     = local.capacity.datastore_min >= 0 && local.capacity.datastore_min <= local.capacity.datastore_max && local.capacity.pgconfig_rest_max >= 2
      error_message = "Invalid datastore limits or restconfig startup pool (needs at least 2)."
    }
  }

  template {
    service_account                  = google_service_account.geoserver_cloud[0].email
    max_instance_request_concurrency = each.key == "gwc" ? 1 : local.capacity.geoserver_concurrency
    execution_environment            = "EXECUTION_ENVIRONMENT_GEN2"

    scaling {
      min_instance_count = 0
      max_instance_count = local.capacity.geoserver_max_instances
    }

    vpc_access {
      egress = "ALL_TRAFFIC"
      network_interfaces {
        network    = google_compute_network.runtime.name
        subnetwork = google_compute_subnetwork.runtime.name
      }
    }

    dynamic "containers" {
      for_each = { (each.key) = each.value }
      content {
        name       = containers.key
        image      = containers.value.image
        depends_on = []

        dynamic "ports" {
          for_each = true ? [containers.value.port] : []
          content {
            container_port = ports.value
          }
        }

        resources {
          limits = {
            cpu    = containers.value.cpu
            memory = containers.value.memory
          }
          cpu_idle = true
        }

        dynamic "env" {
          for_each = merge(containers.value.env, { ACL_URL = "${google_cloud_run_v2_service.geoserver_acl[0].uri}/acl/api" }, each.key == "gwc" ? { NOXT_STARTUP_REVISION = "acl-warm-1" } : {}, each.key == "webui" ? {
            NOXT_SESSION_ENABLED     = "true"
            NOXT_SESSION_COOKIE_NAME = "NOXT_WEBUI_SESSION"
          } : {})
          content {
            name  = env.key
            value = env.value
          }
        }

        dynamic "env" {
          for_each = containers.value.secret_env
          content {
            name = env.key
            value_source {
              secret_key_ref {
                secret  = env.value
                version = "latest"
              }
            }
          }
        }

        startup_probe {
          initial_delay_seconds = 10
          period_seconds        = 10
          timeout_seconds       = 5
          failure_threshold     = 22
          http_get {
            path = try(containers.value.health_path, "/actuator/health/liveness")
            port = containers.value.port
          }
        }
      }
    }
  }

  traffic {
    type    = "TRAFFIC_TARGET_ALLOCATION_TYPE_LATEST"
    percent = 100
  }

  depends_on = [
    google_project_service.required,
    google_service_networking_connection.private_services,
    google_project_iam_member.geoserver_cloud_sql_client,
    google_project_iam_member.geoserver_cloud_pubsub_bus,
    google_storage_bucket_iam_member.geoserver_dataset_source_reader,
    google_storage_managed_folder_iam_member.geoserver_legacy_asset_reader,
    google_secret_manager_secret_iam_member.geoserver_cloud_secret_access,
  ]
}

resource "google_cloud_scheduler_job" "geoserver_keepalive" {
  for_each = var.geoserver_keepalive_enabled ? local.keepalive_schedules : {}

  project     = var.project_id
  region      = var.region
  name        = "${var.name_prefix}-geoserver-keepalive-${each.key}"
  description = "Warm GeoServer ${each.value.service} during the configured local daytime window."
  schedule    = each.value.schedule
  time_zone   = var.geoserver_keepalive_time_zone

  attempt_deadline = "180s"

  http_target {
    http_method = "GET"
    uri         = each.value.service == "acl" ? "${google_cloud_run_v2_service.geoserver_acl[0].uri}/acl/actuator/health/liveness" : "${google_cloud_run_v2_service.geoserver_ogc[each.value.service].uri}/actuator/health/liveness"
  }

  depends_on = [
    google_project_service.cloud_scheduler_api,
    google_cloud_run_v2_service.geoserver_cloud,
  ]
}

resource "google_cloud_run_v2_service_iam_member" "public_invoker" {
  for_each = { for name, config in var.run_services : name => config if config.public }

  project  = var.project_id
  location = google_cloud_run_v2_service.application[each.key].location
  name     = google_cloud_run_v2_service.application[each.key].name
  role     = "roles/run.invoker"
  member   = "allUsers"
}

resource "tls_private_key" "geonode_oidc" {
  count = var.enable_geonode ? 1 : 0

  algorithm = "RSA"
  rsa_bits  = 2048
}

resource "random_password" "geonode_runtime" {
  for_each = var.enable_geonode ? toset([
    "secret_key",
    "admin_password",
    "oauth_client_id",
    "oauth_client_secret",
    "oauth_api_key",
  ]) : toset([])

  length  = each.key == "secret_key" ? 64 : 40
  special = false
}

resource "google_secret_manager_secret" "geonode" {
  for_each = var.enable_geonode ? toset([
    "database_url",
    "geodatabase_url",
    "secret_key",
    "admin_password",
    "oauth_client_id",
    "oauth_client_secret",
    "oauth_api_key",
    "oidc_private_key",
  ]) : toset([])

  project   = var.project_id
  secret_id = "${var.name_prefix}-geonode-${each.key}"
  labels    = var.labels

  replication {
    auto {}
  }
}

resource "google_secret_manager_secret_version" "geonode" {
  for_each = google_secret_manager_secret.geonode

  secret = each.value.id
  secret_data = each.key == "database_url" ? "postgis://geonode:${random_password.application_users["geonode"].result}@${google_sql_database_instance.postgres[0].private_ip_address}:5432/geonode" : (
    each.key == "geodatabase_url" ? "postgis://geonode_geodata:${random_password.application_users["geonode_geodata"].result}@${google_sql_database_instance.postgres[0].private_ip_address}:5432/geonode_data" : (
      each.key == "oidc_private_key" ? tls_private_key.geonode_oidc[0].private_key_pem : random_password.geonode_runtime[each.key].result
    )
  )
}

resource "google_service_account" "geonode" {
  count = var.enable_geonode ? 1 : 0

  project      = var.project_id
  account_id   = "${var.name_prefix}-geonode"
  display_name = "Cloud Run GeoNode runtime and bootstrap"
}

resource "google_service_account" "geonode_task_delivery" {
  count = var.enable_geonode ? 1 : 0

  project      = var.project_id
  account_id   = "${var.name_prefix}-task-delivery"
  display_name = "OIDC identity used by Cloud Tasks to invoke GeoNode"
}

resource "google_cloud_tasks_queue" "geonode" {
  for_each = var.enable_geonode ? toset(["geonode-media"]) : toset([])

  project  = var.project_id
  location = var.region
  name     = each.value

  rate_limits {
    max_dispatches_per_second = 1
    max_concurrent_dispatches = 1
  }

  retry_config {
    max_attempts       = 5
    max_retry_duration = "0s"
    min_backoff        = "3s"
    max_backoff        = "30s"
    max_doublings      = 3
  }

  depends_on = [google_project_service.required]
}

resource "google_project_iam_custom_role" "geonode_taskferry_queue_access" {
  count = var.enable_geonode ? 1 : 0

  project     = var.project_id
  role_id     = "${replace(var.name_prefix, "-", "_")}_taskferry_queue_access"
  title       = "GeoNode Taskferry queue access"
  description = "Create, inspect, and delete only queued Cloud Tasks on explicitly bound queues."
  permissions = [
    "cloudtasks.queues.get",
    "cloudtasks.tasks.create",
    "cloudtasks.tasks.delete",
    "cloudtasks.tasks.get",
  ]
  stage = "GA"
}

resource "google_cloud_tasks_queue_iam_member" "geonode_taskferry_queue_access" {
  for_each = google_cloud_tasks_queue.geonode

  project  = var.project_id
  location = each.value.location
  name     = each.value.name
  role     = google_project_iam_custom_role.geonode_taskferry_queue_access[0].name
  member   = "serviceAccount:${google_service_account.geonode[0].email}"
}

resource "google_project_iam_custom_role" "geonode_taskferry_project_metadata" {
  count = var.enable_geonode ? 1 : 0

  project     = var.project_id
  role_id     = "${replace(var.name_prefix, "-", "_")}_taskferry_project_metadata"
  title       = "GeoNode Taskferry project metadata read"
  description = "Read the project metadata Cloud Tasks requires when creating or inspecting tasks."
  permissions = ["resourcemanager.projects.get"]
  stage       = "GA"
}

resource "google_project_iam_member" "geonode_taskferry_project_metadata" {
  count = var.enable_geonode ? 1 : 0

  project = var.project_id
  role    = google_project_iam_custom_role.geonode_taskferry_project_metadata[0].name
  member  = "serviceAccount:${google_service_account.geonode[0].email}"
}

resource "google_service_account_iam_member" "geonode_may_use_task_delivery_identity" {
  count = var.enable_geonode ? 1 : 0

  service_account_id = google_service_account.geonode_task_delivery[0].name
  role               = "roles/iam.serviceAccountUser"
  member             = "serviceAccount:${google_service_account.geonode[0].email}"
}

resource "google_service_account_iam_member" "cloud_tasks_may_use_delivery_identity" {
  count = var.enable_geonode ? 1 : 0

  service_account_id = google_service_account.geonode_task_delivery[0].name
  role               = "roles/iam.serviceAccountUser"
  member             = "serviceAccount:service-${data.google_project.current.number}@gcp-sa-cloudtasks.iam.gserviceaccount.com"

  depends_on = [google_project_service.required]
}

resource "google_project_iam_member" "geonode_sql_client" {
  count = var.enable_geonode ? 1 : 0

  project = var.project_id
  role    = "roles/cloudsql.client"
  member  = "serviceAccount:${google_service_account.geonode[0].email}"
}

resource "google_storage_bucket_iam_member" "geonode_data_access" {
  count = var.enable_geonode ? 1 : 0

  bucket = google_storage_bucket.application_data.name
  role   = "roles/storage.objectUser"
  member = "serviceAccount:${google_service_account.geonode[0].email}"
}

resource "google_storage_bucket_iam_member" "geonode_dataset_source_writer" {
  count = var.enable_geonode ? 1 : 0

  bucket = google_storage_bucket.geoserver_dataset_sources[0].name
  role   = "roles/storage.objectUser"
  member = "serviceAccount:${google_service_account.geonode[0].email}"
}

resource "google_storage_bucket_iam_member" "geoserver_dataset_source_reader" {
  count = var.enable_geoserver_cloud ? 1 : 0

  bucket = google_storage_bucket.geoserver_dataset_sources[0].name
  role   = "roles/storage.objectViewer"
  member = "serviceAccount:${google_service_account.geoserver_cloud[0].email}"
}

# Historical GeoNode assets share the application-data bucket with media.
# Grant GeoServer access only to the managed `assets/` folder and mount only
# that directory; new source datasets use their own bucket above.
resource "google_storage_managed_folder" "legacy_geonode_assets" {
  count = var.enable_geoserver_cloud ? 1 : 0

  bucket        = google_storage_bucket.application_data.name
  name          = "assets/"
  force_destroy = false
}

resource "google_storage_managed_folder_iam_member" "geoserver_legacy_asset_reader" {
  count = var.enable_geoserver_cloud ? 1 : 0

  bucket         = google_storage_bucket.application_data.name
  managed_folder = google_storage_managed_folder.legacy_geonode_assets[0].name
  role           = "roles/storage.objectViewer"
  member         = "serviceAccount:${google_service_account.geoserver_cloud[0].email}"
}

resource "google_secret_manager_secret_iam_member" "geonode_secret_access" {
  for_each = var.enable_geonode ? local.geonode_secret_env : {}

  project   = var.project_id
  secret_id = each.value
  role      = "roles/secretmanager.secretAccessor"
  member    = "serviceAccount:${google_service_account.geonode[0].email}"
}

resource "google_cloud_run_v2_job" "geonode_bootstrap" {
  count = var.enable_geonode ? 1 : 0

  project  = var.project_id
  name     = "${var.name_prefix}-geonode-bootstrap"
  location = var.region
  labels   = var.labels

  template {
    task_count  = 1
    parallelism = 1

    template {
      service_account = google_service_account.geonode[0].email
      max_retries     = 0
      timeout         = "1800s"

      vpc_access {
        egress = "PRIVATE_RANGES_ONLY"
        network_interfaces {
          network    = google_compute_network.runtime.name
          subnetwork = google_compute_subnetwork.runtime.name
        }
      }

      containers {
        image   = "${var.region}-docker.pkg.dev/${var.project_id}/${google_artifact_registry_repository.images.repository_id}/geonoxt@${local.geonode_image_digest}"
        command = ["/bin/bash", "-c"]
        args = [<<-SCRIPT
          set -eu
          service cron restart
          export INVOKE_LOG_STDOUT=true
          invoke update
          source "$HOME/.override_env"
          invoke migrations
          invoke prepare
          invoke fixtures
          invoke initialized
          invoke updateadmin
          invoke loadthesauri
          python manage.py noxt_configure_geoserver_cloud_oauth
          python manage.py shell <<'PY'
          import os
          from django.conf import settings
          from oauth2_provider.models import Application

          app = Application.objects.get(client_id=os.environ["NOXT_GEOSERVER_CLOUD_OIDC_CLIENT_ID"])
          app.redirect_uris = os.environ["NOXT_GEOSERVER_CLOUD_OIDC_REDIRECT_URI"]
          app.save(update_fields=["redirect_uris"])
          print("Updated GeoServer Cloud OIDC callback for the Cloud Run root URL.")
          PY
        SCRIPT
        ]

        resources {
          limits = {
            cpu    = "1"
            memory = "2Gi"
          }
        }

        dynamic "env" {
          for_each = local.geonode_runtime_env
          content {
            name  = env.key
            value = env.value
          }
        }

        dynamic "env" {
          for_each = local.geonode_secret_env
          content {
            name = env.key
            value_source {
              secret_key_ref {
                secret  = env.value
                version = "latest"
              }
            }
          }
        }

      }
    }
  }

  depends_on = [
    google_project_service.required,
    google_service_networking_connection.private_services,
    google_project_iam_member.geonode_sql_client,
    google_storage_bucket_iam_member.geonode_data_access,
    google_storage_bucket_iam_member.geonode_dataset_source_writer,
    google_secret_manager_secret_iam_member.geonode_secret_access,
    google_cloud_tasks_queue_iam_member.geonode_taskferry_queue_access,
    google_project_iam_member.geonode_taskferry_project_metadata,
    google_service_account_iam_member.geonode_may_use_task_delivery_identity,
    google_service_account_iam_member.cloud_tasks_may_use_delivery_identity,
  ]
}

resource "google_cloud_run_v2_service" "geonode" {
  count = var.enable_geonode ? 1 : 0

  project              = var.project_id
  name                 = "${var.name_prefix}-geonode"
  location             = var.region
  ingress              = var.geonode_public ? "INGRESS_TRAFFIC_ALL" : "INGRESS_TRAFFIC_INTERNAL_ONLY"
  invoker_iam_disabled = var.geonode_public
  deletion_protection  = false
  labels               = var.labels

  template {
    service_account = google_service_account.geonode[0].email
    # Keep the revision name RFC 1035 compliant and below Cloud Run's length
    # limit while still making the selected image and runtime config traceable.
    revision                         = "${var.name_prefix}-geonode-${substr(sha256(local.geonode_image_digest), 0, 8)}-${substr(sha256(jsonencode({ env = local.geonode_runtime_env, capacity = local.capacity })), 0, 6)}"
    max_instance_request_concurrency = local.capacity.geonode_concurrency
    execution_environment            = "EXECUTION_ENVIRONMENT_GEN2"
    timeout                          = "1800s"

    scaling {
      min_instance_count = 0
      max_instance_count = local.capacity.geonode_max_instances
    }

    vpc_access {
      egress = "PRIVATE_RANGES_ONLY"
      network_interfaces {
        network    = google_compute_network.runtime.name
        subnetwork = google_compute_subnetwork.runtime.name
      }
    }

    containers {
      image   = "${var.region}-docker.pkg.dev/${var.project_id}/${google_artifact_registry_repository.images.repository_id}/geonoxt@${local.geonode_image_digest}"
      command = ["/usr/src/venv/bin/uwsgi"]
      args = [
        "--http-socket", "0.0.0.0:8080",
        "--buffer-size", "32768",
        "--chdir", "/usr/src/geonode",
        "--module", "geonode.wsgi:application",
        "--master",
        "--processes", tostring(local.capacity.geonode_processes),
        "--threads", tostring(local.capacity.geonode_threads),
        "--die-on-term",
        "--need-app",
      ]

      ports {
        container_port = 8080
      }

      resources {
        limits = {
          cpu    = local.capacity.geonode_cpu
          memory = local.capacity.geonode_memory
        }
        cpu_idle = true
      }

      startup_probe {
        initial_delay_seconds = 0
        period_seconds        = 10
        timeout_seconds       = 5
        failure_threshold     = 30
        http_get {
          path = "/"
          port = 8080
        }
      }

      dynamic "env" {
        for_each = local.geonode_runtime_env
        content {
          name  = env.key
          value = env.value
        }
      }

      dynamic "env" {
        for_each = local.geonode_secret_env
        content {
          name = env.key
          value_source {
            secret_key_ref {
              secret  = env.value
              version = "latest"
            }
          }
        }
      }

    }
  }

  traffic {
    type    = "TRAFFIC_TARGET_ALLOCATION_TYPE_LATEST"
    percent = 100
  }

  depends_on = [
    google_project_service.required,
    google_service_networking_connection.private_services,
    google_project_iam_member.geonode_sql_client,
    google_storage_bucket_iam_member.geonode_data_access,
    google_secret_manager_secret_iam_member.geonode_secret_access,
    google_cloud_tasks_queue_iam_member.geonode_taskferry_queue_access,
    google_project_iam_member.geonode_taskferry_project_metadata,
    google_service_account_iam_member.geonode_may_use_task_delivery_identity,
    google_service_account_iam_member.cloud_tasks_may_use_delivery_identity,
  ]
}

resource "google_cloud_run_v2_service_iam_member" "geonode_task_delivery_invoker" {
  count = var.enable_geonode ? 1 : 0

  project  = var.project_id
  location = google_cloud_run_v2_service.geonode[0].location
  name     = google_cloud_run_v2_service.geonode[0].name
  role     = "roles/run.invoker"
  member   = "serviceAccount:${google_service_account.geonode_task_delivery[0].email}"
}

resource "google_cloud_run_v2_service_iam_member" "geoserver_internal_invoker" {
  count = var.enable_geonode ? 1 : 0

  project  = var.project_id
  location = google_cloud_run_v2_service.geoserver_cloud[0].location
  name     = google_cloud_run_v2_service.geoserver_cloud[0].name
  role     = "roles/run.invoker"
  member   = "serviceAccount:${google_service_account.geonode[0].email}"
}


# Persist the GWC default through its shared configuration API after the gateway is ready.
resource "terraform_data" "geowebcache_default" {
  count = var.enable_geoserver_cloud ? 1 : 0

  triggers_replace = [
    google_storage_bucket.geowebcache_tiles[0].name,
    local.geoserver_cloud_containers.gateway.image,
    filesha256("${path.module}/overlays/geoserver-gwc/configure.py"),
  ]

  provisioner "local-exec" {
    command = "python3 $GWC_CONFIG_SCRIPT"
    environment = {
      GWC_CONFIG_SCRIPT = "${path.module}/overlays/geoserver-gwc/configure.py"
      GWC_PROJECT       = var.project_id
      GWC_BUCKET        = google_storage_bucket.geowebcache_tiles[0].name
      GWC_URL           = local.geoserver_cloud_url
      GWC_ADMIN_SECRET  = google_secret_manager_secret.geoserver_admin_password[0].secret_id
    }
  }

  depends_on = [
    google_cloud_run_v2_service.geoserver_cloud,
    google_storage_bucket_iam_member.geowebcache_tiles,
  ]
}
