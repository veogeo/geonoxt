from django.urls import path
from veogeo_geonode_api.parameters import DEFAULT_PAGE_SIZE
from veogeo_geonode_api.schema import resource_contract

from .views import EXECUTION_FILTERS, SORT_FIELDS, ExecutionListView, ExecutionStatusView, ExecutionView

app_name = "veogeo_executions_v4"

urlpatterns = [
    path("", ExecutionListView.as_view(), name="execution-list"),
    path("<uuid:pk>/", ExecutionView.as_view(), name="execution-detail"),
    path("<uuid:pk>/status/", ExecutionStatusView.as_view(), name="execution-status"),
]


schema_contracts = {
    "executions": resource_contract(
        "executions",
        "status function-name created finished last-updated input-parameters output-parameters resource-id step log name action tasks",
        filters=EXECUTION_FILTERS, sort=SORT_FIELDS, relationships=("user",), page_size=DEFAULT_PAGE_SIZE,
    ),
}
