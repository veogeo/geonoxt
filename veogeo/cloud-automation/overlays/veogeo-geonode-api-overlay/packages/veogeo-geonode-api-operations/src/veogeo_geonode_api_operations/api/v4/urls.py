from django.urls import path

from .views import CommandView, JobActionView, JobDetailView, JobsView

app_name = "veogeo_operations_v4"
urlpatterns = [
    path("commands/", CommandView.as_view(), name="commands"),
    path("commands/<slug:command>/", CommandView.as_view(), name="command-detail"),
    path("jobs/", JobsView.as_view(), name="jobs"),
    path("jobs/<int:pk>/", JobDetailView.as_view(), name="job-detail"),
    path("jobs/<int:pk>/status/", JobDetailView.as_view(include_worker_status=True), name="job-status"),
    path("jobs/<int:pk>/start/", JobActionView.as_view(operation="start"), name="job-start"),
    path("jobs/<int:pk>/stop/", JobActionView.as_view(operation="stop"), name="job-stop"),
]
