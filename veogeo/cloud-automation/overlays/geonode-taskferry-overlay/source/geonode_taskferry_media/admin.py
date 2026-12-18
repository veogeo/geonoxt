from django.contrib import admin

from .models import TaskExecution


@admin.register(TaskExecution)
class TaskExecutionAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "kind",
        "target_id",
        "state",
        "attempt_count",
        "dispatch_attempt_count",
        "created_at",
        "updated_at",
    )
    list_filter = ("kind", "state")
    search_fields = ("id", "target_id", "taskferry_execution_id", "provider_id")
    readonly_fields = tuple(field.name for field in TaskExecution._meta.fields)
    ordering = ("-created_at",)
