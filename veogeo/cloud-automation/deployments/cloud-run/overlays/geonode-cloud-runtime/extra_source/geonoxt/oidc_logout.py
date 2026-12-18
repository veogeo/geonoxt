"""Cloud Run OIDC discovery and logout endpoints for GeoNoXT."""

import json
import os
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from django.conf import settings
from django.contrib.auth import logout
from django.db import transaction
from django.http import HttpResponseBadRequest, HttpResponseRedirect, JsonResponse
from django.shortcuts import render
from django.views import View
from oauth2_provider.models import (
    get_access_token_model,
    get_id_token_model,
    get_refresh_token_model,
)
from oauth2_provider.views.oidc import ConnectDiscoveryInfoView


def _post_logout_redirect_uri():
    """Return the single deployment-approved GeoServer WebUI return URL."""
    return os.getenv("NOXT_OIDC_POST_LOGOUT_REDIRECT_URI", "").strip()


class GeoNodeOIDCDiscoveryView(ConnectDiscoveryInfoView):
    """Add the logout endpoint while preserving GeoNode's OIDC metadata."""

    def get(self, request, *args, **kwargs):
        response = super().get(request, *args, **kwargs)
        if response.status_code != 200:
            return response

        metadata = json.loads(response.content)
        metadata["end_session_endpoint"] = f"{settings.SITEURL.rstrip('/')}/o/logout/"
        updated = JsonResponse(metadata, status=response.status_code)
        if "Access-Control-Allow-Origin" in response:
            updated["Access-Control-Allow-Origin"] = response["Access-Control-Allow-Origin"]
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
