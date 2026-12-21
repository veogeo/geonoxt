"""Run after resource_sequence.py in the GeoNoXT Django shell."""
from django.db import connection

state = check_resource_sequence(connection)
print("RESOURCE_SEQUENCE_PREFLIGHT", state["last"], state["maximum"], flush=True)
