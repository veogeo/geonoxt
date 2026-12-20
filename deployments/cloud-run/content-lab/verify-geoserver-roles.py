"""Verify the deployed GeoNode/GeoServer role contract without retaining test users."""
import secrets

import jwt
import requests
from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.db import transaction
from django.test import Client, RequestFactory

from geonoxt.oauth import geonode_cloud_access_token_generator
from geonoxt.roles import GEOSERVER_ADMIN

root = settings.GEOSERVER_PUBLIC_LOCATION.rstrip("/")


def token_for(user):
    request = RequestFactory().get("/")
    request.user = user
    return geonode_cloud_access_token_generator(request)


with transaction.atomic():
    if Group.objects.filter(name=GEOSERVER_ADMIN).exists():
        raise AssertionError("Reserved GeoServer role already exists as a GeoNode group")
    admin = get_user_model().objects.get(username="admin", is_superuser=True, is_active=True)
    ordinary = get_user_model().objects.create_user(username="noxt-role-test-" + secrets.token_hex(6))
    for name in ("admin", GEOSERVER_ADMIN, "ROLE_ADMINISTRATOR"):
        group, _ = Group.objects.get_or_create(name=name)
        ordinary.groups.add(group)
    for user, expected in ((admin, True), (ordinary, False)):
        token = token_for(user)
        claims = jwt.decode(token, options={"verify_signature": False})
        assert (GEOSERVER_ADMIN in claims["roles"]) is expected
        assert "ROLE_ADMINISTRATOR" not in claims["roles"]
        response = Client().get("/api/v2/userinfo/", HTTP_AUTHORIZATION="Bearer " + token, secure=True)
        assert response.status_code == 200, ("userinfo", response.status_code)
        assert (GEOSERVER_ADMIN in response.json()["geoserver_roles"]) is expected
        response = requests.get(root + "/rest/workspaces.json", headers={"Authorization": "Bearer " + token}, timeout=120)
        assert response.status_code == 200 if expected else response.status_code in (401, 403), (
            "rest authorization", expected, response.status_code)
    transaction.set_rollback(True)
print("Verified superuser and ordinary-user OIDC, JWT and GeoServer REST roles")
