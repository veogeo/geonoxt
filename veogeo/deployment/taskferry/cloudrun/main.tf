terraform {
  required_version = ">= 1.6"

  required_providers {
    google = {
      source  = "hashicorp/google"
      version = "~> 6.0"
    }
  }

  # Keep Taskferry's state separate from the GeoNode and GeoServer services.
  backend "local" {
    path = "../../../target/taskferry-cloudrun/terraform.tfstate"
  }
}

provider "google" {
  project      = var.project_id
  region       = var.region
  access_token = var.access_token
}

data "google_project" "current" {
  project_id = var.project_id
}

resource "google_project_service" "cloud_tasks" {
  project                    = var.project_id
  service                    = "cloudtasks.googleapis.com"
  disable_on_destroy         = false
  disable_dependent_services = false
}

resource "google_cloud_tasks_queue" "geonode" {
  project  = var.project_id
  name     = var.queue_name
  location = var.region

  # One concurrent dispatch keeps this development deployment within its
  # single-instance CPU and database budget. The queue is idle-cost-free.
  rate_limits {
    max_concurrent_dispatches = 1
    max_dispatches_per_second = 1
  }

  retry_config {
    max_attempts  = 10
    min_backoff   = "30s"
    max_backoff   = "300s"
    max_doublings = 3
  }

  lifecycle {
    prevent_destroy = true
  }

  depends_on = [google_project_service.cloud_tasks]
}

resource "google_cloud_tasks_queue_iam_member" "enqueue" {
  project  = var.project_id
  location = var.region
  name     = google_cloud_tasks_queue.geonode.name
  role     = "roles/cloudtasks.enqueuer"
  member   = "serviceAccount:${var.runtime_service_account}"
}

resource "google_service_account_iam_member" "cloud_tasks_act_as" {
  service_account_id = "projects/${var.project_id}/serviceAccounts/${var.runtime_service_account}"
  role               = "roles/iam.serviceAccountUser"
  member             = "serviceAccount:service-${data.google_project.current.number}@gcp-sa-cloudtasks.iam.gserviceaccount.com"
}

resource "google_cloud_run_v2_service_iam_member" "task_invoker" {
  project  = var.project_id
  location = var.region
  name     = var.run_service_name
  role     = "roles/run.invoker"
  member   = "serviceAccount:${var.runtime_service_account}"
}
