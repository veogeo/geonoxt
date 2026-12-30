from django.urls import path

from .views import ParallelismLimitDetailView, ParallelismLimitView, SizeLimitDetailView, SizeLimitView

app_name = "veogeo_upload_settings_v4"

urlpatterns = [
    path("limits/sizes/", SizeLimitView.as_view(http_method_names=["get", "post", "head", "options"]), name="size-limit-list"),
    path("limits/sizes/<slug:pk>/", SizeLimitDetailView.as_view(http_method_names=["get", "head", "options"]), name="size-limit-detail"),
    path("limits/parallelism/", ParallelismLimitView.as_view(http_method_names=["get", "post", "head", "options"]), name="parallelism-limit-list"),
    path("limits/parallelism/<slug:pk>/", ParallelismLimitDetailView.as_view(http_method_names=["get", "head", "options"]), name="parallelism-limit-detail"),
]
