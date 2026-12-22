"""Protocol aliases whose v4 method contract is narrower than the legacy URL."""

from oauth2_provider.views.base import AuthorizationView


class V4AuthorizationView(AuthorizationView):
    """Keep the OAuth consent flow on GET/POST without Django's inherited PUT."""

    http_method_names = [method for method in AuthorizationView.http_method_names if method != "put"]
