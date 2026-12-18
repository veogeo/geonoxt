import os
from pathlib import Path

import django
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from django.conf import settings
from fixtures import ADMIN, MEMBER, OUTSIDER, PASSWORD, ensure_isolated

# The Cloud Run settings require an issuer key before Django can initialize.
assert os.environ.get("V4_IT_DISPOSABLE") == "1"
key_file = Path("/suite/oidc/private.pem")
if not key_file.exists():
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    with open(key_file, "xb", opener=lambda path, flags: os.open(path, flags, 0o600)) as file:
        file.write(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))

ensure_isolated(settings)
django.setup()

from django.contrib.auth import get_user_model  # noqa: E402
from django.core.management import call_command  # noqa: E402
from oauth2_provider.models import Application  # noqa: E402

# GeoNode routes ``dynamic_models`` (and importer state) to the separate
# ``datastore`` database. A plain migrate only initializes ``default`` and
# leaves dataset uploads to fail later with missing Dynamic Models tables.
for database in ("default", "datastore"):
    call_command("migrate", database=database, interactive=False, verbosity=1)
    print(f"Django migrations completed for database alias: {database}", flush=True)
users = get_user_model()
for name in (ADMIN, MEMBER, OUTSIDER):
    user, _ = users.objects.get_or_create(username=name)
    user.set_password(PASSWORD)
    user.is_active = True
    user.is_staff = user.is_superuser = name == ADMIN
    user.save()
call_command("noxt_configure_geoserver_cloud_oauth")
Application.objects.filter(client_id=os.environ["NOXT_GEOSERVER_CLOUD_OIDC_CLIENT_ID"]).update(
    redirect_uris=os.environ["NOXT_GEOSERVER_CLOUD_OIDC_REDIRECT_URI"],
)
print("Disposable GeoNoXT database and OIDC issuer initialized.")
