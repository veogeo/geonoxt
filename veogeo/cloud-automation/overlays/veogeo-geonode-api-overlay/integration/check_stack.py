"""Check the resolved Compose topology before creating the lab."""

import json
import sys

services = json.load(sys.stdin)["services"]
cloud = ("restconfig", "webui", "wfs", "wms", "wcs", "wps", "gwc")
required = {"api", "worker", "init", "verify", "postgis", "redis", "pubsub", "acl", "gateway", *cloud}
assert set(services) == required, set(services)
assert not services["api"].get("ports"), "The API is reached through the isolated Compose network"
assert "suite" in services["api"].get("networks", {}), "The API must join the browser fixture network"
assert all(not spec.get("ports") for spec in services.values()), (
    "The disposable stack must not publish service ports to the host"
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
