variable "project_id" {
  type        = string
  description = "Google Cloud project that hosts GeoNode Cloud Run."
}

variable "region" {
  type        = string
  description = "Region shared by the GeoNode service and Cloud Tasks queue."
}

variable "queue_name" {
  type        = string
  description = "Cloud Tasks queue used by the GeoNode Taskferry route."
}

variable "run_service_name" {
  type        = string
  description = "Existing GeoNode Cloud Run service name."
}

variable "runtime_service_account" {
  type        = string
  description = "Existing GeoNode runtime service account; also signs Cloud Tasks OIDC requests."
}

variable "access_token" {
  type        = string
  sensitive   = true
  description = "Short-lived access token from the named gcloud configuration."
}
