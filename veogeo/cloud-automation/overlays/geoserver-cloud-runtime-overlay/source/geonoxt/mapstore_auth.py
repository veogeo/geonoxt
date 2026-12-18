"""Issue GeoServer-scoped bearer rules to the signed-in MapStore client."""

import re
from datetime import timedelta
from urllib.parse import urlsplit

from django.conf import settings
from django.core.exceptions import ImproperlyConfigured
from django.utils import timezone

from geonode_mapstore_client.registry import BaseRequestConfigurationRuleHandler


class GeoServerBearerRuleHandler(BaseRequestConfigurationRuleHandler):
    """Attach a short-lived JWT only to the configured GeoServer endpoint."""

    def get_rules(self, request):
        if not getattr(settings, "NOXT_MAPSTORE_GEOSERVER_BEARER_ENABLED", False):
            return []
        if not getattr(request.user, "is_authenticated", False):
            return []

        location = settings.GEOSERVER_PUBLIC_LOCATION.rstrip("/")
        parsed = urlsplit(location)
        if parsed.scheme not in {"http", "https"} or not parsed.netloc:
            raise ImproperlyConfigured(
                "GEOSERVER_PUBLIC_LOCATION must be an absolute HTTP(S) URL when "
                "MapStore GeoServer bearer rules are enabled."
            )
        if parsed.username or parsed.password:
            raise ImproperlyConfigured(
                "GEOSERVER_PUBLIC_LOCATION must not contain embedded credentials."
            )

        from geonoxt.oauth import geonode_cloud_access_token_generator

        django_request = getattr(request, "_request", request)
        token = geonode_cloud_access_token_generator(django_request)
        expires_in = int(
            getattr(django_request, "expires_in", settings.ACCESS_TOKEN_EXPIRE_SECONDS)
        )
        expires = (timezone.now() + timedelta(seconds=expires_in)).isoformat()
        return [
            {
                "urlPattern": f"^{re.escape(location)}(?:/|$).*",
                "headers": {"Authorization": f"Bearer {token}"},
                "expires": expires,
            }
        ]
