"""Handle silent OIDC requests before the toolkit's interactive login check."""

from django.conf import settings
from django.utils.cache import patch_cache_control, patch_response_headers
from oauth2_provider.exceptions import OAuthToolkitError
from oauth2_provider.models import get_application_model
from oauth2_provider.views import AuthorizationView
from oauthlib.common import add_params_to_uri


class CloudAuthorizationView(AuthorizationView):
    """Return login_required to a validated code-flow client when no session exists."""

    def dispatch(self, request, *args, **kwargs):
        query = request.GET
        silent_code_request = (
            getattr(settings, "NOXT_GEOSERVER_CLOUD_ENABLED", False)
            and request.method == "GET"
            and not request.user.is_authenticated
            and query.getlist("prompt") == ["none"]
            and query.get("response_type") == "code"
            and "openid" in query.get("scope", "").split()
            and query.get("response_mode", "query") == "query"
        )
        if not silent_code_request:
            return super().dispatch(request, *args, **kwargs)

        # The toolkit validates the client and redirect URI before we redirect.
        try:
            _, credentials = self.validate_authorization_request(request)
        except OAuthToolkitError as error:
            return self.error_response(error, application=None)

        application = get_application_model().objects.get(client_id=credentials["client_id"])
        params = [("error", "login_required")]
        if credentials.get("state") is not None:
            params.append(("state", credentials["state"]))
        location = add_params_to_uri(credentials["redirect_uri"], params)
        response = self.redirect(location, application)
        patch_cache_control(response, no_store=True)
        patch_response_headers(response, cache_timeout=0)
        return response
