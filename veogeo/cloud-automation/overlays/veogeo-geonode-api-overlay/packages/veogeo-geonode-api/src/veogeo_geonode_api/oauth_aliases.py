"""Protocol aliases whose v4 method contract is narrower than the legacy URL."""

try:
    # GeoNoXT's deployed /o/authorize/ adds the silent OIDC consent flow.
    # The v4 alias must keep that dispatch behavior while dropping PUT.
    from geonoxt.oidc_authorize import CloudAuthorizationView as LegacyAuthorizationView
except ModuleNotFoundError as error:
    if error.name not in {"geonoxt", "geonoxt.oidc_authorize"}:
        raise
    from oauth2_provider.views.base import AuthorizationView as LegacyAuthorizationView


class V4AuthorizationView(LegacyAuthorizationView):
    """Keep the OAuth consent flow on GET/POST without Django's inherited PUT."""

    http_method_names = [method for method in LegacyAuthorizationView.http_method_names if method != "put"]
