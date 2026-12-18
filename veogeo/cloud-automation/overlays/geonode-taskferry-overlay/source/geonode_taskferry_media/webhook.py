"""Authenticated Cloud Tasks HTTP target for the Django Tasks dispatcher."""

from __future__ import annotations

import logging
import os

from taskferry import FunctionRegistry
from taskferry_django.views import make_task_webhook

logger = logging.getLogger("geonode.taskferry.webhook")


def authenticate_cloud_tasks(request) -> bool:
    """Validate Google's OIDC token, exact audience, and dedicated task identity."""
    expected_audience = os.environ.get("GEONODE_TASKFERRY_AUDIENCE", "").strip()
    expected_email = os.environ.get("GEONODE_TASKFERRY_SERVICE_ACCOUNT", "").strip()
    authorization = request.headers.get("Authorization", "")
    scheme, _, token = authorization.partition(" ")
    if scheme.lower() != "bearer" or not token or not expected_audience or not expected_email:
        return False

    try:
        from google.auth.transport.requests import Request
        from google.oauth2 import id_token

        claims = id_token.verify_oauth2_token(token, Request(), audience=expected_audience)
    except Exception as exc:
        # Avoid logging the token or exception text, which can include request data.
        logger.warning("Rejected invalid Cloud Tasks OIDC token (%s)", type(exc).__name__)
        return False

    return claims.get("email") == expected_email and claims.get("email_verified") is True


task_webhook = make_task_webhook(
    registry=FunctionRegistry(allowed_modules=["taskferry_django.execute"]),
    authenticate=authenticate_cloud_tasks,
)
