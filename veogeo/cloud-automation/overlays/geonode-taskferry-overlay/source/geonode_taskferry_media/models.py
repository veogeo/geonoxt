import uuid

from django.db import models


class TaskExecution(models.Model):
    """Durable claim, retry, expiry, and outcome record for a GeoNode task."""

    QUEUED = "QUEUED"
    RUNNING = "RUNNING"
    RETRYING = "RETRYING"
    SUCCEEDED = "SUCCEEDED"
    FAILED = "FAILED"
    EXPIRED = "EXPIRED"
    SUPERSEDED = "SUPERSEDED"
    DISPATCH_FAILED = "DISPATCH_FAILED"

    STATES = (
        (QUEUED, "Queued"),
        (RUNNING, "Running"),
        (RETRYING, "Retrying"),
        (SUCCEEDED, "Succeeded"),
        (FAILED, "Failed"),
        (EXPIRED, "Expired before execution"),
        (SUPERSEDED, "Superseded by a newer resource revision"),
        (DISPATCH_FAILED, "Dispatch failed"),
    )

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    operation_key = models.CharField(max_length=64, unique=True)
    kind = models.CharField(max_length=48)
    target_id = models.CharField(max_length=128, blank=True, default="")
    payload = models.JSONField(default=dict)
    state = models.CharField(max_length=20, choices=STATES, default=QUEUED, db_index=True)
    attempt_count = models.PositiveIntegerField(default=0)
    taskferry_execution_id = models.CharField(max_length=64, blank=True, default="")
    provider_id = models.CharField(max_length=1024, blank=True, default="")
    submission_generation = models.PositiveIntegerField(default=1)
    expires_at = models.DateTimeField(null=True, blank=True)
    lease_expires_at = models.DateTimeField(null=True, blank=True, db_index=True)
    dispatch_attempt_count = models.PositiveIntegerField(default=0)
    last_dispatch_at = models.DateTimeField(null=True, blank=True)
    last_error = models.TextField(blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    updated_at = models.DateTimeField(auto_now=True)
    started_at = models.DateTimeField(null=True, blank=True)
    finished_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ("-created_at",)
        indexes = [models.Index(fields=("state", "created_at"), name="gn_tf_media_state_created")]

    def __str__(self):
        return f"{self.kind}:{self.target_id} [{self.state}]"

