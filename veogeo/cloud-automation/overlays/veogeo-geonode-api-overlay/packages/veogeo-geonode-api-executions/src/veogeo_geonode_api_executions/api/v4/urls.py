from django.urls import path

from .views import ExecutionListView, ExecutionStatusView, ExecutionView

app_name = "veogeo_executions_v4"

urlpatterns = [
    path("", ExecutionListView.as_view(), name="execution-list"),
    path("<uuid:pk>/", ExecutionView.as_view(), name="execution-detail"),
    path("<uuid:pk>/status/", ExecutionStatusView.as_view(), name="execution-status"),
]
