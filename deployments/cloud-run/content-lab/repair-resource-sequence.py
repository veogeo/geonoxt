"""Run explicitly after resource_sequence.py during a controlled maintenance window."""
from django.db import connection

state = repair_resource_sequence(connection)
print("RESOURCE_SEQUENCE_REPAIR", state, flush=True)
