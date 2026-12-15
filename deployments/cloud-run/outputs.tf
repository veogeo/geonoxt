output "artifact_registry_repository" {
  description = "Registry path to use when mirroring the locally built application images."
  value       = "${var.region}-docker.pkg.dev/${var.project_id}/${google_artifact_registry_repository.images.repository_id}"
}

output "application_data_bucket" {
  value = google_storage_bucket.application_data.name
}

output "cloud_run_urls" {
  description = "Cloud Run URLs for services declared through run_services."
  value       = { for name, service in google_cloud_run_v2_service.application : name => service.uri }
}

output "geoserver_cloud_url" {
  description = "GeoServer Cloud gateway URL. The current development service is public and enforces GeoServer OIDC/Bearer plus ACL rules."
  value       = try(google_cloud_run_v2_service.geoserver_cloud[0].uri, null)
}

output "geonode_url" {
  description = "GeoNode Cloud Run URL. The current development service is public and provides the OIDC login and issuer."
  value       = try(google_cloud_run_v2_service.geonode[0].uri, null)
}

output "postgres_private_ip" {
  value     = try(google_sql_database_instance.postgres[0].private_ip_address, null)
  sensitive = false
}


output "capacity" {
  description = "Connection budget for the selected sizing profile; excludes credentials."
  value = {
    profile                 = var.capacity_profile
    sql_tier                = local.capacity.sql_tier
    application_connections = local.capacity_connections
    reserve_connections     = local.capacity.reserve_connections
    sql_max_connections     = local.capacity.sql_max_connections
  }
}
