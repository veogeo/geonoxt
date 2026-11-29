output "queue_name" {
  value = google_cloud_tasks_queue.geonode.name
}

output "queue_resource" {
  value = google_cloud_tasks_queue.geonode.id
}

output "runtime_service_account" {
  value = var.runtime_service_account
}
