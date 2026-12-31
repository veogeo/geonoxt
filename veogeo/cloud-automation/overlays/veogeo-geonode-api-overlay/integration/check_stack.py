"""Check the resolved Compose topology before creating the lab."""

import json
import os
import sys

services = json.load(sys.stdin)["services"]
cloud = ("restconfig", "webui", "wfs", "wms", "wcs", "wps", "gwc")
required = {"api", "worker", "init", "verify", "postgis", "redis", "pubsub", "acl", "gateway", *cloud}
assert set(services) == required, set(services)
api_ports = services["api"].get("ports", [])
assert len(api_ports) == 1, "The browser fixture must have one API port mapping"
assert api_ports[0].get("host_ip") == "127.0.0.1" and str(api_ports[0].get("target")) == "8000", (
    "The browser fixture must bind only the API to localhost:8000"
)
assert str(api_ports[0].get("published")) == os.environ.get("V4_IT_API_PORT", "18000"), (
    "The browser API URL must use the exact host port declared by the fixture"
)
assert all(not spec.get("ports") for name, spec in services.items() if name != "api"), (
    "Only the API may publish a port, and only on localhost"
)
assert "api_overlay" in services["api"]["build"].get("additional_contexts", {})
postgis_healthcheck = " ".join(services["postgis"]["healthcheck"]["test"])
assert "postgis_version()" in postgis_healthcheck
for database in ("geonode_v4_it", "spatial_v4_it", "geoserver_v4_it"):
    assert database in postgis_healthcheck, f"PostGIS init must verify {database} before services start"
assert services["acl"]["depends_on"]["postgis"]["condition"] == "service_healthy"
assert "bash -c 'echo > /dev/tcp/127.0.0.1/8085'" in " ".join(
    services["pubsub"]["healthcheck"]["test"]
), "The Cloud SDK emulator image has no python3; probe the listening socket with bash"
for service in cloud:
    env = services[service]["environment"]
    assert {"bootstrap-standalone", "bus-pubsub", "pgconfig", "acl"} == set(env["SPRING_PROFILES_ACTIVE"].split(","))
    assert env["PGCONFIG_HOST"] == "postgis"
    assert env["PGCONFIG_DATABASE"] == "geoserver_v4_it"
    assert int(env["PGCONFIG_MAXCONNECTIONS"]) >= 4, (
        f"{service} pgconfig pool needs room for concurrent synthetic import/catalog requests"
    )
    assert env["PGCONFIG_INITIALIZE"] == ("true" if service == "restconfig" else "false")
    assert env["GEOSERVER_BASE_PATH"] == ""
    assert env["ACL_URL"] == "http://acl:8180/acl/api"

for service in (*cloud, "acl", "gateway"):
    spec = services[service]
    assert "geoserver-cloud-" in spec["image"]
    assert spec["environment"]["SPRING_CLOUD_GCP_PUBSUB_EMULATOR_HOST"] == "pubsub:8085"
    assert not any("geoserver_data" in vol.get("target", "") for vol in spec.get("volumes", []))

gateway = services["gateway"]["environment"]
assert gateway["GEOSERVER_BASE_PATH"] == "" and gateway["TARGETS_REST"] == "http://restconfig:8101"
for service in ("api", "worker", "verify"):
    env = services[service]["environment"]
    assert env["GEOSERVER_CLOUD_ENABLED"] == "True"
    assert env["NOXT_GEOSERVER_CLOUD_ENABLED"] == "True"
    assert env["GEOSERVER_LOCATION"] == "http://gateway:8080/"
    assert env["NOXT_GEOSERVER_CLOUD_BEARER_AUTH_ENABLED"] == "true"
    assert env["GEOSERVER_SECURITY_BACKEND"] == "acl"
    assert env["CELERY_TASK_ALWAYS_EAGER"] == "False"
