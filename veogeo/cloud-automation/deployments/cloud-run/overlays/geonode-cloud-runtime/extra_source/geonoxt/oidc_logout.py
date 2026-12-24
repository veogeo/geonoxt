"""Cloud Run OIDC discovery and logout endpoints for GeoNoXT."""

import json
import os
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from django.conf import settings
from django.contrib.auth import logout
from django.db import transaction
from django.http import HttpResponseBadRequest, HttpResponseRedirect
from django.shortcuts import render
from django.views import View
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema
from oauth2_provider.models import (
    get_access_token_model,
    get_id_token_model,
    get_refresh_token_model,
)
from oauth2_provider.views.oidc import ConnectDiscoveryInfoView
from rest_framework.permissions import AllowAny
from rest_framework.renderers import JSONRenderer
from rest_framework.response import Response
from rest_framework.views import APIView


def _post_logout_redirect_uri():
    """Return the single deployment-approved GeoServer WebUI return URL."""
    return os.getenv("NOXT_OIDC_POST_LOGOUT_REDIRECT_URI", "").strip()


class GeoNodeOIDCDiscoveryView(APIView):
    """Serve GeoNode's standard OIDC discovery document through DRF."""

    authentication_classes = []
    permission_classes = [AllowAny]
    renderer_classes = [JSONRenderer]

    @extend_schema(
        operation_id="oidc_discovery",
        tags=["OIDC"],
        description=(
            "OpenID Connect discovery metadata. This is the provider's standard "
            "JSON document, not a JSON:API resource."
        ),
        responses={200: OpenApiTypes.OBJECT},
    )
    def get(self, request, *args, **kwargs):
        provider_response = ConnectDiscoveryInfoView.as_view()(request._request)
        if provider_response.status_code != 200:
            content_type = (
                provider_response.headers.get("Content-Type", "")
                .split(";", 1)[0]
                .lower()
            )
            if (
                content_type != "application/json" and not content_type.endswith("+json")
            ) or not provider_response.content:
                return provider_response
            metadata = json.loads(provider_response.content)
            response = Response(metadata, status=provider_response.status_code)
            if "Access-Control-Allow-Origin" in provider_response:
                response["Access-Control-Allow-Origin"] = provider_response[
                    "Access-Control-Allow-Origin"
                ]
            return response

        metadata = json.loads(provider_response.content)
        metadata["end_session_endpoint"] = f"{settings.SITEURL.rstrip('/')}/o/logout/"
        updated = Response(metadata, status=provider_response.status_code)
        if "Access-Control-Allow-Origin" in provider_response:
            updated["Access-Control-Allow-Origin"] = provider_response[
                "Access-Control-Allow-Origin"
            ]
        return updated


class GeoNodeOIDCLogoutView(View):
    """Confirm logout, revoke the user's OAuth tokens, and return to GeoServer."""

    template_name = "geonoxt/oidc_logout_confirm.html"

    def _validated_redirect(self, request):
        configured = _post_logout_redirect_uri()
        requested = request.GET.get("post_logout_redirect_uri") or request.POST.get(
            "post_logout_redirect_uri", ""
        )
        if not configured or requested != configured:
            return None
        return configured

    def get(self, request, *args, **kwargs):
        redirect_uri = self._validated_redirect(request)
        if redirect_uri is None:
            return HttpResponseBadRequest("Invalid post-logout redirect URI.")

        state = request.GET.get("state", "")
        if len(state) > 2048:
            return HttpResponseBadRequest("Invalid logout state.")

        if not request.user.is_authenticated:
            return HttpResponseRedirect(self._redirect_with_state(redirect_uri, state))

        return render(
            request,
            self.template_name,
            {
                "post_logout_redirect_uri": redirect_uri,
                "state": state,
            },
        )

    def post(self, request, *args, **kwargs):
        redirect_uri = self._validated_redirect(request)
        if redirect_uri is None:
            return HttpResponseBadRequest("Invalid post-logout redirect URI.")

        state = request.POST.get("state", "")
        if len(state) > 2048:
            return HttpResponseBadRequest("Invalid logout state.")

        if request.user.is_authenticated:
            user = request.user
            with transaction.atomic():
                # Removing refresh tokens as well as access and ID tokens means
                # MapStore cannot silently renew its session after GeoNode logout.
                get_refresh_token_model().objects.filter(user=user).delete()
                get_access_token_model().objects.filter(user=user).delete()
                get_id_token_model().objects.filter(user=user).delete()
            logout(request)

        return HttpResponseRedirect(self._redirect_with_state(redirect_uri, state))

    @staticmethod
    def _redirect_with_state(redirect_uri, state):
        if not state:
            return redirect_uri
        parsed = urlsplit(redirect_uri)
        query = parse_qsl(parsed.query, keep_blank_values=True)
        query.append(("state", state))
        return urlunsplit(parsed._replace(query=urlencode(query)))
