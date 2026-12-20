"""Verify ResourceBase's sequence and a normal ID allocation without retaining rows."""
import re
from django.contrib.auth import get_user_model
from django.contrib.contenttypes.models import ContentType
from django.db import connection, transaction
from geonode.base.models import ResourceBase

with connection.cursor() as cursor:
    cursor.execute("SELECT pg_get_serial_sequence('base_resourcebase', 'id'), MAX(id) FROM base_resourcebase")
    sequence, maximum = cursor.fetchone()
    assert sequence and re.fullmatch(r"[a-zA-Z0-9_.]+", sequence)
    quoted = ".".join(connection.ops.quote_name(part) for part in sequence.split("."))
    cursor.execute("SELECT last_value, is_called FROM " + quoted)
    last, called = cursor.fetchone()
    assert maximum is None or last > maximum or (called and last == maximum), (last, maximum)
with transaction.atomic():
    obj = ResourceBase(title="Temporary sequence verification", owner=get_user_model().objects.get(username="admin"),
                       resource_type="resourcebase", polymorphic_ctype=ContentType.objects.get_for_model(ResourceBase))
    ResourceBase.objects.bulk_create([obj])
    assert obj.pk and (maximum is None or obj.pk > maximum), (obj.pk, maximum)
    transaction.set_rollback(True)
print("Verified ResourceBase sequence and rolled-back allocation", flush=True)
