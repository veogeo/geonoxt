from functools import lru_cache
from urllib.parse import urlparse

import jwt
from django.conf import settings
from django.core.exceptions import ImproperlyConfigured
from rest_framework.authentication import BaseAuthentication, get_authorization_header
from rest_framework.exceptions import APIException, AuthenticationFailed

from .models import OIDCIdentity


class OIDCProviderUnavailable(APIException):
    status_code = 503
    default_detail = "The configured OIDC provider is temporarily unavailable."
    default_code = "oidc_provider_unavailable"


@lru_cache(maxsize=64)
def _jwk_client(jwks_url):
    return jwt.PyJWKClient(jwks_url, cache_keys=True, timeout=5)


def _trusted_providers():
    configured = getattr(settings, "VEOGEO_OIDC_PROVIDERS", ())
    if not isinstance(configured, (list, tuple)):
        raise ImproperlyConfigured("VEOGEO_OIDC_PROVIDERS must be a list of provider dictionaries.")

    providers = {}
    allow_http = getattr(settings, "VEOGEO_OIDC_ALLOW_INSECURE_HTTP", False)
    for provider in configured:
        if not isinstance(provider, dict):
            raise ImproperlyConfigured("Each VEOGEO_OIDC_PROVIDERS entry must be a dictionary.")
        issuer = provider.get("issuer")
        jwks_url = provider.get("jwks_url")
        audience = provider.get("audience")
        algorithms = provider.get("algorithms", ["RS256"])
        if not isinstance(issuer, str) or not issuer or not isinstance(jwks_url, str) or not jwks_url:
            raise ImproperlyConfigured("Each OIDC provider requires non-empty issuer and jwks_url values.")
        if not (
            (isinstance(audience, str) and audience)
            or (isinstance(audience, (list, tuple)) and audience and all(isinstance(value, str) and value for value in audience))
        ):
            raise ImproperlyConfigured("OIDC audience must be a non-empty string or sequence of strings.")
        if (
            not isinstance(algorithms, (list, tuple))
            or not algorithms
            or not all(isinstance(value, str) and value for value in algorithms)
        ):
            raise ImproperlyConfigured("Each OIDC provider requires audience and allowed algorithms.")
        if "none" in {algorithm.lower() for algorithm in algorithms}:
            raise ImproperlyConfigured("The 'none' JWT algorithm is forbidden for OIDC providers.")
        for endpoint in (issuer, jwks_url):
            parsed = urlparse(endpoint)
            if not parsed.netloc or (parsed.scheme != "https" and not (allow_http and parsed.scheme == "http")):
                raise ImproperlyConfigured("OIDC issuer and JWKS URLs must use HTTPS.")
        if issuer in providers:
            raise ImproperlyConfigured(f"OIDC issuer {issuer!r} is configured more than once.")
        providers[issuer] = {
            "issuer": issuer,
            "jwks_url": jwks_url,
            "audience": audience,
            "algorithms": list(algorithms),
        }
    return providers


def _unverified_issuer(token):
    try:
        claims = jwt.decode(
            token,
            options={"verify_signature": False, "verify_aud": False, "verify_exp": False},
        )
    except jwt.PyJWTError:
        return None
    return claims.get("iss")


class OIDCBearerAuthentication(BaseAuthentication):
    """Validate trusted OIDC access tokens and map issuer/subject explicitly."""

    def authenticate(self, request):
        parts = get_authorization_header(request).split()
        if not parts or parts[0].lower() != b"bearer":
            return None
        if len(parts) != 2:
            raise AuthenticationFailed("Malformed Bearer authorization header.")

        try:
            token = parts[1].decode("ascii")
        except UnicodeDecodeError as error:
            raise AuthenticationFailed("Malformed Bearer token.") from error

        issuer = _unverified_issuer(token)
        if not isinstance(issuer, str):
            return None
        provider = _trusted_providers().get(issuer)
        if provider is None:
            # Let a later OAuth2 authenticator handle GeoNode-issued opaque tokens.
            return None

        try:
            signing_key = _jwk_client(provider["jwks_url"]).get_signing_key_from_jwt(token).key
        except jwt.PyJWKClientConnectionError as error:
            raise OIDCProviderUnavailable() from error
        except jwt.PyJWKClientError as error:
            raise AuthenticationFailed("The OIDC token signing key is invalid or unavailable.") from error

        try:
            leeway = getattr(settings, "VEOGEO_OIDC_LEEWAY_SECONDS", 30)
            if not isinstance(leeway, int) or leeway < 0:
                raise ImproperlyConfigured("VEOGEO_OIDC_LEEWAY_SECONDS must be a non-negative integer.")
            claims = jwt.decode(
                token,
                signing_key,
                algorithms=provider["algorithms"],
                audience=provider["audience"],
                issuer=provider["issuer"],
                leeway=leeway,
                options={"require": ["exp", "iat", "iss", "sub", "aud"]},
            )
        except jwt.PyJWTError as error:
            raise AuthenticationFailed("The OIDC bearer token failed validation.") from error

        subject = claims.get("sub")
        if not isinstance(subject, str) or not subject:
            raise AuthenticationFailed("The OIDC token has no valid subject.")
        try:
            identity = OIDCIdentity.objects.select_related("user").get(issuer=issuer, subject=subject)
        except OIDCIdentity.DoesNotExist as error:
            raise AuthenticationFailed("This OIDC identity is not linked to a GeoNode user.") from error

        user = identity.user
        if not getattr(user, "is_active", True):
            raise AuthenticationFailed("This GeoNode user is inactive.")
        return user, token

    def authenticate_header(self, request):
        return "Bearer"
