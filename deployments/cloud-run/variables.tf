variable "project_id" {
  description = "Google Cloud project used only by this deployment."
  type        = string
  default     = "geonoxt-dev-1"
}

variable "region" {
  description = "Single region keeps service-to-service traffic and data in one region."
  type        = string
  default     = "us-central1"
}

variable "name_prefix" {
  description = "Prefix for resources owned by this OpenTofu stack."
  type        = string
  default     = "geonoxt-dev"
}

variable "capacity_profile" {
  description = "Sizing profile from sizing/profiles.json. Medium is the operational default."
  type        = string
  default     = "medium"

  validation {
    condition     = contains(["minimal", "small", "medium"], var.capacity_profile)
    error_message = "capacity_profile must be minimal, small or medium. Edit sizing/profiles.json to tune a profile."
  }
}

variable "sql_disk_size_gb" {
  description = "Small initial SSD allocation. Disk auto-growth stays disabled to bound charges."
  type        = number
  default     = 10
}


variable "enable_cloud_sql" {
  description = "Creates the shared PostgreSQL instance required by GeoNode and GeoServer Cloud."
  type        = bool
  default     = false
}


variable "enable_geoserver_cloud" {
  description = "Deploys GeoServer Cloud and ACL as one scale-to-zero Cloud Run multi-container service."
  type        = bool
  default     = false

  validation {
    condition     = !var.enable_geoserver_cloud || var.enable_cloud_sql
    error_message = "GeoServer Cloud requires enable_cloud_sql=true."
  }
}

variable "geoserver_keepalive_enabled" {
  description = "Requests GeoServer internal service liveness on a schedule to reduce cold starts."
  type        = bool
  default     = false

  validation {
    condition     = !var.geoserver_keepalive_enabled || var.enable_geoserver_cloud
    error_message = "The GeoServer keepalive schedule requires enable_geoserver_cloud=true."
  }

}

variable "geoserver_keepalive_interval_minutes" {
  description = "Minutes between keepalives for each service, with services staggered by two minutes."
  type        = number
  default     = 16

  validation {
    condition     = var.geoserver_keepalive_interval_minutes >= 14 && var.geoserver_keepalive_interval_minutes <= 60 && floor(var.geoserver_keepalive_interval_minutes) == var.geoserver_keepalive_interval_minutes
    error_message = "geoserver_keepalive_interval_minutes must be an integer between 14 and 60."
  }
}

variable "geoserver_keepalive_start_hour" {
  description = "Local hour when scheduled GeoServer keepalives start (inclusive)."
  type        = number
  default     = 8

  validation {
    condition     = var.geoserver_keepalive_start_hour >= 0 && var.geoserver_keepalive_start_hour <= 22
    error_message = "geoserver_keepalive_start_hour must be between 0 and 22."
  }
}

variable "geoserver_keepalive_end_hour" {
  description = "Local hour of the last allowed GeoServer keepalive."
  type        = number
  default     = 20

  validation {
    condition     = var.geoserver_keepalive_end_hour >= 1 && var.geoserver_keepalive_end_hour <= 23 && var.geoserver_keepalive_end_hour > var.geoserver_keepalive_start_hour
    error_message = "geoserver_keepalive_end_hour must be between 1 and 23 and later than the start hour."
  }
}

variable "geoserver_keepalive_end_minute" {
  description = "Local minute of the last allowed GeoServer keepalive (inclusive)."
  type        = number
  default     = 0

  validation {
    condition     = var.geoserver_keepalive_end_minute >= 0 && var.geoserver_keepalive_end_minute <= 59 && floor(var.geoserver_keepalive_end_minute) == var.geoserver_keepalive_end_minute
    error_message = "geoserver_keepalive_end_minute must be an integer between 0 and 59."
  }
}

variable "geoserver_keepalive_time_zone" {
  description = "IANA time zone used to evaluate the GeoServer Cloud keepalive schedule."
  type        = string
  default     = "America/Mexico_City"
}

variable "enable_geonode" {
  description = "Deploys the private GeoNode service and a one-shot initialization job."
  type        = bool
  default     = false

  validation {
    condition     = !var.enable_geonode || (var.enable_cloud_sql && var.enable_geoserver_cloud)
    error_message = "GeoNode requires Cloud SQL and the GeoServer Cloud service. Taskferry uses Cloud Tasks."
  }
}

variable "geonode_site_url" {
  description = "Canonical GeoNode URL. Set this to the Cloud Run service URL after the first apply."
  type        = string
  default     = "http://localhost/"

  validation {
    condition     = !var.enable_geonode || startswith(var.geonode_site_url, "https://")
    error_message = "Set geonode_site_url to the public HTTPS URL used by OIDC and authenticated Cloud Tasks when GeoNode is enabled."
  }
}

variable "geoserver_cloud_public" {
  description = "Allows public ingress to GeoServer Cloud after OIDC and Bearer JWT validation are configured."
  type        = bool
  default     = false
}

variable "geonode_public" {
  description = "Allows public ingress to GeoNode so browser login, OIDC discovery, and callbacks are reachable."
  type        = bool
  default     = false
}

variable "geoserver_cors_allowed_origins" {
  description = "Browser origins allowed by the GeoServer Cloud gateway. Use [\"*\"] or a list of explicit origins."
  type        = list(string)
  default     = ["*"]
}

variable "geoserver_cloud_runtime_revision" {
  description = "Bump this value to roll the Cloud Run service after an external startup dependency changes."
  type        = string
  default     = "1"
}

variable "geoserver_cloud_site_url" {
  description = "Stable public URL of the GeoServer Cloud Cloud Run service, used by GeoNode and the OIDC callback setup."
  type        = string
  default     = ""

  validation {
    condition     = !var.enable_geonode || startswith(var.geoserver_cloud_site_url, "https://")
    error_message = "Set geoserver_cloud_site_url to the HTTPS Cloud Run service URL when GeoNode integration is enabled."
  }
}

variable "run_services" {
  description = "HTTP Cloud Run services. Background consumers such as Celery are intentionally not modeled as HTTP services."
  type = map(object({
    image         = string
    port          = number
    cpu           = optional(string, "1")
    memory        = optional(string, "512Mi")
    max_instances = optional(number, 1)
    public        = optional(bool, false)
    env           = optional(map(string), {})
    secret_env    = optional(map(string), {})
  }))
  default = {}
}

variable "labels" {
  description = "Labels applied to supported resources."
  type        = map(string)
  default = {
    application = "geonoxt"
    environment = "dev"
    managed-by  = "opentofu"
  }
}


variable "gwc_browser_tile_cache_seconds" {
  description = "Private browser cache lifetime for GWC tile images, in seconds."
  type        = number
  default     = 300

  validation {
    condition     = var.gwc_browser_tile_cache_seconds >= 1 && var.gwc_browser_tile_cache_seconds <= 9999 && floor(var.gwc_browser_tile_cache_seconds) == var.gwc_browser_tile_cache_seconds
    error_message = "The browser tile cache lifetime must be an integer from 1 to 9999 seconds."
  }
}
