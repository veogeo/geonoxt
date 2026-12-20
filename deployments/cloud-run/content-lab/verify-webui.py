"""Verify an OIDC WebUI session through the gateway and a separate service."""
import importlib
import secrets
from html.parser import HTMLParser
from urllib.parse import urlsplit, urljoin

import requests
from django.conf import settings
from django.contrib.auth import get_user_model
from django.utils import timezone
from google.auth.transport.requests import Request
from google.oauth2.id_token import fetch_id_token


class Page(HTMLParser):
    def __init__(self):
        super().__init__()
        self.links = []
        self.current = None

    def handle_starttag(self, tag, attrs):
        if tag == "a":
            self.current = [dict(attrs).get("href", ""), ""]

    def handle_endtag(self, tag):
        if tag == "a" and self.current:
            self.links.append(self.current)
            self.current = None

    def handle_data(self, data):
        if self.current:
            self.current[1] += data

    def find(self, term):
        return [href for href, label in self.links if term in (href + " " + label).lower()]


def parse(response):
    page = Page()
    page.feed(response.text)
    return page


user = None
session = None
logout_url = None
try:
    user = get_user_model().objects.create_user(username="noxt-webui-" + secrets.token_hex(6), is_staff=True, is_superuser=True)
    user.set_unusable_password()
    user.last_login = timezone.now()
    user.save(update_fields=["password", "last_login"])
    backend = None
    for name in settings.AUTHENTICATION_BACKENDS:
        module, cls = name.rsplit(".", 1)
        if getattr(importlib.import_module(module), cls)().get_user(user.pk) == user:
            backend = name
            break
    assert backend, "No authentication backend"
    session = importlib.import_module(settings.SESSION_ENGINE).SessionStore()
    session["_auth_user_id"] = str(user.pk)
    session["_auth_user_backend"] = backend
    session["_auth_user_hash"] = user.get_session_auth_hash()
    session.set_expiry(300)
    session.save()
    site = urlsplit(settings.SITEURL)
    gateway = settings.GEOSERVER_PUBLIC_LOCATION.rstrip("/")
    gateway_origin = urlsplit(gateway)
    allowed = {site.netloc, gateway_origin.netloc}
    iam = fetch_id_token(Request(), gateway_origin.scheme + "://" + gateway_origin.netloc)
    with requests.Session() as client:
        client.cookies.set(settings.SESSION_COOKIE_NAME, session.session_key, domain=site.hostname, path="/")

        def get(url):
            parsed = urlsplit(url)
            assert parsed.scheme == "https" and parsed.netloc in allowed, "Unexpected OIDC origin"
            headers = {"X-Serverless-Authorization": "Bearer " + iam} if parsed.netloc == gateway_origin.netloc else {}
            return client.get(url, headers=headers, timeout=(10, 90), allow_redirects=False)

        url = gateway + "/web/"
        first = get(url)
        assert first.status_code == 200, ("WebUI", first.status_code)
        links = parse(first).find("oauth2/authorization")
        assert links, "OIDC login link missing"
        url = urljoin(url, links[0])
        history = []
        for _ in range(12):
            response = get(url)
            history.append((urlsplit(url).path, response.status_code))
            if response.is_redirect:
                url = urljoin(url, response.headers["Location"])
                continue
            break
        else:
            raise AssertionError("OIDC redirect loop")
        assert response.status_code == 200
        assert any(path.endswith("/o/authorize/") for path, _ in history), history
        assert any("/login/oauth2/code/" in path for path, _ in history), history
        assert parse(response).find("logout") or parse(response).find("log out"), "No authenticated logout control"
        logout = parse(response).find("logout") or parse(response).find("log out")
        logout_url = urljoin(url, logout[0]) if logout else None
        cookies = [c for c in client.cookies if c.name.startswith("NOXT_")]
        assert cookies, "No WebUI session cookie"
        webui_iam = fetch_id_token(Request(), WEBUI_ROOT)
        cookie = "; ".join(c.name + "=" + c.value for c in cookies)
        direct = requests.get(WEBUI_ROOT + "/web/", headers={
            "X-Serverless-Authorization": "Bearer " + webui_iam, "Cookie": cookie
        }, timeout=(10, 90), allow_redirects=False)
        assert direct.status_code == 200, ("Direct WebUI", direct.status_code)
        assert parse(direct).find("logout") or parse(direct).find("log out"), "Session not shared with WebUI"
        csp = direct.headers.get("Content-Security-Policy", "")
        assert "style-src" in csp and "'unsafe-inline'" not in csp, "Unexpected WebUI CSP"
        acl_links = parse(response).find("data access rules")
        assert acl_links, "ACL Data Access Rules link missing"
        acl = get(urljoin(url, acl_links[0]))
        assert acl.status_code == 200, ("ACL page", acl.status_code)
        assert "rules-table-action-buttons" in acl.text, "ACL table actions missing"
        assert "style-src" in acl.headers.get("Content-Security-Policy", ""), "ACL CSP missing"
        assert 'style="white-space:nowrap"' not in acl.text, "ACL inline nowrap remains"
        print("Verified OIDC, shared WebUI session, ACL table and strict CSP", flush=True)
finally:
    if logout_url:
        try:
            get(logout_url)
        except requests.RequestException:
            pass
    if session and session.session_key:
        session.delete()
    if user:
        user.delete()
