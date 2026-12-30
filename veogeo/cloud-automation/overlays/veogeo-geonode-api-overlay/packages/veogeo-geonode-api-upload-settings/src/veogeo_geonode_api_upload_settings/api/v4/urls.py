from django.urls import path

from .views import ParallelismLimitView, SizeLimitView

app_name = "veogeo_upload_settings_v4"

urlpatterns = [
    path("limits/sizes/", SizeLimitView.as_view(), name="size-limit-list"),
    path("limits/sizes/<slug:pk>/", SizeLimitView.as_view(), name="size-limit-detail"),
    path("limits/parallelism/", ParallelismLimitView.as_view(), name="parallelism-limit-list"),
    path("limits/parallelism/<slug:pk>/", ParallelismLimitView.as_view(), name="parallelism-limit-detail"),
]
