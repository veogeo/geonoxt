"""Exercise the real API, broker, worker, storage, spatial SQL and GeoServer."""

import io
import json
import os
import re
import time
from types import SimpleNamespace
from uuid import uuid4

import django
import requests
from defusedxml import ElementTree
from django.conf import settings
from fixtures import (
    ADMIN, API, BROWSER_GROUP_DESCRIPTION, GS, MEMBER, OUTSIDER, PASSWORD, STORE, WORKSPACE,
    ensure_isolated, geoserver,
)
from provision import configure_datastore

ensure_isolated(settings)
django.setup()
required_storage_aliases = {"default", "staticfiles", "datasets", "media", "legacy_assets"}
assert required_storage_aliases.issubset(settings.STORAGES), (
    f"The disposable integration must configure Django storage aliases: {sorted(required_storage_aliases)}"
)

from django.contrib.auth import get_user_model  # noqa: E402
from django.contrib.auth.models import Group  # noqa: E402
from django.db import IntegrityError, connections  # noqa: E402
from geonode.base.models import TopicCategory  # noqa: E402
from geonode.groups.models import GroupCategory, GroupProfile  # noqa: E402
from geonode.layers.models import Dataset  # noqa: E402
from geonode.resource.models import ExecutionRequest  # noqa: E402
from geonode.services.models import Service  # noqa: E402
from dynamic_models.models import ModelSchema  # noqa: E402
from geonoxt.oauth import geonode_cloud_access_token_generator  # noqa: E402

for alias in ("default", "datastore", "geoserver_catalog"):
    with connections[alias].cursor() as cursor:
        cursor.execute("SELECT postgis_version()")
        assert cursor.fetchone()[0], f"Database {alias} was not initialized with PostGIS"
datastore_tables = set(connections["datastore"].introspection.table_names())
assert ModelSchema._meta.db_table in datastore_tables, (
    f"Django migrations did not initialize {ModelSchema._meta.db_table} in datastore; "
    "the database bootstrap must migrate both default and datastore"
)
print("PASS root database initialization: default and datastore schemas are ready", flush=True)
with connections["geoserver_catalog"].cursor() as cursor:
    cursor.execute("SELECT EXISTS (SELECT 1 FROM acl.flyway_schema_history WHERE success)")
    assert cursor.fetchone() == (True,), "ACL did not complete its database migrations"


def client(username=None):
    session = requests.Session()
    if username:
        session.auth = (username, PASSWORD)
    return session


def request(actor, method, path, expected, **kwargs):
    url = path if path.startswith(("http://", "https://")) else API + path
    response = actor.request(method, url, timeout=25, **kwargs)
    acceptable = (expected,) if isinstance(expected, int) else expected
    if response.status_code not in acceptable:
        raise AssertionError(f"{method} {path}: HTTP {response.status_code}; expected {acceptable}: {response.text[:800]}")
    return response


def wait_for_worker(actor, execution_id, timeout=240):
    expiry = time.monotonic() + timeout
    while time.monotonic() < expiry:
        response = request(actor, "GET", f"/executions/{execution_id}/status/", 200).json()
        attrs = response["data"]["attributes"]
        if attrs["status"] == "failed":
            raise AssertionError(f"Worker failed {execution_id}: {attrs['step']} {str(attrs['log'])[:400]}")
        if attrs["status"] == "finished":
            assert attrs["finished"], f"Execution {execution_id} did not record completion"
            return attrs
        time.sleep(2)
    raise AssertionError(f"Worker did not finish {execution_id} within {timeout}s")


def import_file(actor, action, name, content, media_type):
    response = request(
        actor, "POST", "/uploads/upload/", 202, files={"base_file": (name, io.BytesIO(content), media_type)},
        data={"action": action},
    )
    execution = response.json()["data"]["id"]
    result = wait_for_worker(actor, execution)
    assert result["resource-id"], f"Execution {execution} did not link a resource"
    return str(result["resource-id"])


def file_asset(actor, pk, fixture_bytes):
    objects = request(actor, "GET", f"/resources/{pk}/assets/", 200).json()["data"]
    for item in objects:
        # The attachment endpoint intentionally packages the asset directory as
        # a ZIP. The inline link serves the original single document bytes.
        response = request(actor, "GET", f"/assets/{item['id']}/link/", (200, 302))
        if fixture_bytes == response.content:
            return item["id"]
    raise AssertionError(f"No asset attached to resource {pk} returned the original bytes")


def grants(actor, pk, group_profile, level):
    response = request(actor, "PATCH", f"/resources/{pk}/permissions/", 202, json={
        "data": {"type": "resource-permissions", "id": pk, "attributes": {
            "groups": [{"id": str(group_profile.pk), "level": level}],
        }},
    })
    execution_id = response.json()["data"]["id"]
    execution = ExecutionRequest.objects.get(exec_id=execution_id)
    assert execution.func_name == "apply_v4_resource_permissions"
    groups = execution.input_params["permissions"]["groups"]
    assert str(group_profile.group_id) not in groups
    assert (str(group_profile.pk) in groups) == (level != "none")
    wait_for_worker(actor, execution_id)


token = os.environ.get("V4_IT_TOKEN") or uuid4().hex[:10]
configure_datastore()
slug = "private_readers"  # Maps to ROLE_PRIVATE_READERS in the Cloud Run JWT configuration.
# Move the authorization-group sequence independently, so a false ID join cannot pass accidentally.
for index in range(3):
    Group.objects.create(name=f"{slug}-split-{token}-{index}")
group_profile, _ = GroupProfile.objects.get_or_create(
    slug=slug,
    defaults={"title": "V4 private readers", "access": "private"},
)
assert group_profile.pk != group_profile.group_id, "The fixture must exercise distinct GroupProfile and auth.Group IDs"
legacy_resolved = GroupProfile.objects.get(group_id=group_profile.group_id)
assert legacy_resolved.pk == group_profile.pk
group_profile.join(get_user_model().objects.get(username=MEMBER))

owner, member, outsider, anonymous = client(ADMIN), client(MEMBER), client(OUTSIDER), client()
for docs_path in ("/openapi.json", "/swagger/", "/redoc/"):
    docs_response = request(owner, "GET", docs_path, 200)
    assert docs_response.content, f"{docs_path} returned an empty response"
    if docs_path.endswith("/openapi.json"):
        assert docs_response.headers["Content-Type"].split(";")[0] == "application/vnd.oai.openapi+json"
        openapi = docs_response.json()
        assert openapi["openapi"] == "3.1.0" and "/resources/" in openapi["paths"]
rules = request(owner, "GET", API + "/reqrules/", 200).json()["rules"]
bearer_rules = [
    rule for rule in rules
    if rule.get("headers", {}).get("Authorization", "").startswith("Bearer ")
]


def matches_rule(rule, url):
    pattern = rule.get("urlPattern")
    return isinstance(pattern, str) and re.match(pattern, url) is not None


geoserver_rules = [
    rule for rule in bearer_rules
    if matches_rule(rule, GS.rstrip("/") + "/ows")
]
api_rules = [
    rule for rule in bearer_rules
    if matches_rule(rule, API + "/resources/")
]
assert geoserver_rules, "Signed-in MapStore did not receive a GeoServer-scoped Bearer rule from API v4"
assert api_rules, "Signed-in MapStore did not receive an API v4 Bearer rule"
print("PASS authenticated OpenAPI pages and GeoServer/API-v4-scoped MapStore Bearer rules", flush=True)
# GeoNode assigns newly created accounts to default groups that may include
# `base.add_resourcebase`. Make the negative upload fixture genuinely
# unprivileged instead of letting a format-validation error masquerade as an
# authorization check.
unprivileged = get_user_model().objects.get(username=OUTSIDER)
unprivileged.groups.clear()
unprivileged.user_permissions.clear()
assert not unprivileged.has_perm("base.add_resourcebase"), "The negative upload fixture can import resources"
collection = request(owner, "GET", f"/groups/?filter[slug]={slug}", 200).json()["data"]
assert len(collection) == 1 and collection[0]["id"] == str(group_profile.pk)
root = request(owner, "GET", "/", 200).json()
assert root["collections"]["groups"].endswith("/api/v4/groups/schema/")
contract = request(owner, "GET", "/groups/schema/", 200).json()
assert "filter[auth-group-ids]" in contract["filters"]
metadata_contract = request(owner, "GET", "/metadata/schema/", 200).json()
assert metadata_contract["collection"] == "metadata"
form_schema = request(owner, "GET", "/metadata/form-schema/?lang=es", 200).json()
assert form_schema["type"] == "object"
new_title = f"V4 batch group {token}"
new_group = {"type": "groups", "attributes": {"title": new_title, "description": "Fixture", "access": "private"}}
request(owner, "POST", "/groups/bulk/", 400, json={"data": [new_group, new_group]})
assert not GroupProfile.objects.filter(title=new_title).exists()
created = request(owner, "POST", "/groups/bulk/", 201, json={"data": [new_group]}).json()["data"]
request(owner, "DELETE", "/groups/bulk/", 204, json={"data": [{"type": "groups", "id": created[0]["id"]}]})
assert not GroupProfile.objects.filter(title=new_title).exists()
detail = request(owner, "GET", f"/groups/{group_profile.pk}/", 200).json()["data"]
assert detail["id"] == str(group_profile.pk)
assert detail["id"] != str(group_profile.group_id)
for key, group_id in (("ids", group_profile.pk), ("auth-group-ids", group_profile.group_id)):
    params = {f"filter[{key}]": group_id}
    assert [g["id"] for g in request(owner, "GET", "/groups/", 200, params=params).json()["data"]] == [detail["id"]]
    assert request(outsider, "GET", "/groups/", 200, params=params).json()["data"] == []

browser_category = GroupCategory.objects.create(
    name=f"V4 Browser Category {token}",
    slug=f"v4-browser-category-{token}",
)
browser_group_title = f"V4 Browser Group {token}"
browser_group_payload = {"data": {
    "type": "groups",
    "attributes": {
        "title": browser_group_title,
        "description": BROWSER_GROUP_DESCRIPTION,
        "access": "public",
    },
    "relationships": {"categories": {"data": [
        {"type": "group-categories", "id": str(browser_category.pk)},
    ]}},
}}
browser_group_data = request(owner, "POST", "/groups/", 201, json=browser_group_payload).json()["data"]
browser_group = GroupProfile.objects.get(pk=browser_group_data["id"])
browser_member = get_user_model().objects.get(username=MEMBER)
browser_group.join(browser_member, role="member")
assert browser_group_data["attributes"]["member-count"] == 1
assert browser_group_data["relationships"]["categories"]["data"] == [
    {"type": "group-categories", "id": str(browser_category.pk)},
]
category_params = {
    "filter[slug]": browser_category.slug,
    "page[number]": 1,
    "page[size]": 1,
}
category_page = request(owner, "GET", "/group-categories/", 200, params=category_params).json()
assert category_page["meta"]["page"] == {"number": 1, "size": 1, "total": 1, "pages": 1}
category = category_page["data"][0]
assert category["id"] == str(browser_category.pk)
assert category["attributes"]["group-count"] == 1
assert category["attributes"]["slug"] == browser_category.slug
category_detail = request(owner, "GET", f"/group-categories/{browser_category.pk}/", 200).json()["data"]
assert category_detail == category
for filter_name, filter_value in (
    ("category", browser_category.slug),
    ("category-slugs", browser_category.slug),
    ("category-ids", str(browser_category.pk)),
):
    query = {f"filter[{filter_name}]": filter_value}
    result = request(owner, "GET", "/groups/", 200, params=query).json()["data"]
    assert [item["id"] for item in result] == [str(browser_group.pk)]
    assert request(outsider, "GET", "/groups/", 200, params=query).json()["data"] == [result[0]]
group_detail = request(owner, "GET", f"/groups/{browser_group.pk}/", 200).json()["data"]
assert group_detail["id"] == str(browser_group.pk)
assert group_detail["attributes"]["member-count"] == 2
assert request(outsider, "GET", f"/groups/{browser_group.pk}/", 200).json()["data"]["id"] == group_detail["id"]
request(outsider, "GET", f"/groups/{browser_group.pk}/members/", 403)
managers = request(owner, "GET", f"/groups/{browser_group.pk}/managers/", 200).json()["data"]
assert [item["attributes"]["username"] for item in managers] == [ADMIN]
members = request(member, "GET", f"/groups/{browser_group.pk}/members/", 200).json()["data"]
assert [item["attributes"]["username"] for item in members] == [MEMBER]
assert request(member, "GET", f"/groups/{browser_group.pk}/resources/", 200).json()["data"] == []
member_groups = request(member, "GET", f"/users/{browser_member.pk}/groups/", 200).json()["data"]
assert {item["id"] for item in member_groups} == {str(group_profile.pk), str(browser_group.pk)}

write_group_payload = {"data": {
    "type": "groups",
    "attributes": {"title": f"V4 CRUD Group {token}", "description": "Before patch", "access": "private"},
}}
write_group = request(owner, "POST", "/groups/", 201, json=write_group_payload).json()["data"]
write_group_id = write_group["id"]
patched = request(owner, "PATCH", f"/groups/{write_group_id}/", 200, json={"data": {
    "type": "groups", "id": write_group_id,
    "attributes": {"description": "After patch"},
}}).json()["data"]
assert patched["attributes"]["description"] == "After patch"
replaced = request(owner, "PUT", f"/groups/{write_group_id}/", 200, json={"data": {
    "type": "groups", "id": write_group_id,
    "attributes": {"title": f"V4 CRUD Group {token}", "description": "After put", "access": "private"},
}}).json()["data"]
assert replaced["attributes"]["description"] == "After put"
request(owner, "DELETE", f"/groups/{write_group_id}/", 204)
assert not GroupProfile.objects.filter(pk=write_group_id).exists()
request(owner, "GET", "/group-categories/?filter[unsupported]=x", 400)
print("PASS synthetic group/category collections, detail, CRUD, filters, relations and ID translation", flush=True)

ows = request(owner, "GET", "/ows-endpoints/", 200).json()["data"]
ows_by_service = {item["attributes"]["service"]: item["attributes"]["url"] for item in ows}
for service in ("WMS", "WFS", "WCS"):
    discovery_url = ows_by_service[f"OGC:{service}"]
    assert discovery_url.startswith(f"{GS}/"), f"{service} discovery escaped the Cloud gateway"
    assert "access_token" not in discovery_url
    with geoserver() as manager:
        capabilities = manager.get(discovery_url, timeout=25)
    capabilities.raise_for_status()
    assert "Capabilities" in ElementTree.fromstring(capabilities.content).tag
print("PASS group ID translation and GeoServer Cloud capabilities discovery", flush=True)

lifecycle_probe = GroupProfile.objects.create(title=f"Lifecycle {token}", slug=f"{slug}-lifecycle")
auth_group = lifecycle_probe.group
lifecycle_probe.slug = f"{slug}-lifecycle-renamed"
lifecycle_probe.save(update_fields={"slug"})
auth_group.refresh_from_db()
assert auth_group.name == lifecycle_probe.slug
conflicting_group = Group.objects.create(name=f"{slug}-occupied")
saved_slug = lifecycle_probe.slug
lifecycle_probe.slug = conflicting_group.name
try:
    lifecycle_probe.save(update_fields={"slug"})
except IntegrityError:
    pass
else:
    raise AssertionError("A conflicting Django group name was accepted")
lifecycle_probe.refresh_from_db()
auth_group.refresh_from_db()
assert lifecycle_probe.slug == saved_slug and auth_group.name == saved_slug
lifecycle_probe.delete()
conflicting_group.delete()
assert not GroupProfile.objects.filter(pk=lifecycle_probe.pk).exists()
assert not Group.objects.filter(pk=auth_group.pk).exists()
print("PASS linked group rename and atomic profile/group deletion", flush=True)

request(
    outsider,
    "POST",
    "/uploads/upload/",
    403,
    files={"base_file": ("forbidden.txt", b"Unauthorized upload fixture", "text/plain")},
    data={"action": "upload"},
)
document_bytes = f"Disposable storage fixture {token}\n".encode()
document_pk = import_file(owner, "document_upload", f"v4-{token}.txt", document_bytes, "text/plain")
asset_id = file_asset(owner, document_pk, document_bytes)
request(anonymous, "GET", f"/resources/{document_pk}/", (401, 403, 404))
request(outsider, "GET", f"/assets/{asset_id}/download/", (401, 403, 404))
request(member, "GET", f"/resources/{document_pk}/", (403, 404))
print("PASS document import, worker completion and exact storage round trip", flush=True)

grants(owner, document_pk, group_profile, "download")
permissions = request(owner, "GET", f"/resources/{document_pk}/permissions/", 200)
assert {"id": str(group_profile.pk), "level": "download"} in permissions.json()["data"]["attributes"]["groups"]
request(member, "GET", f"/resources/{document_pk}/", 200)
assert file_asset(member, document_pk, document_bytes) == asset_id
request(member, "PATCH", f"/resources/{document_pk}/permissions/", (403, 404), json={})
request(outsider, "GET", f"/resources/{document_pk}/", (403, 404))
grants(owner, document_pk, group_profile, "none")
request(member, "GET", f"/resources/{document_pk}/", (403, 404))
request(member, "GET", f"/assets/{asset_id}/download/", (403, 404))
print("PASS private group grant, download, denial and revocation via worker", flush=True)

dataset = {
    "type": "FeatureCollection",
    "features": [
        {"type": "Feature", "geometry": {"type": "Point", "coordinates": [-101.18, 19.70]}, "properties": {"fixture_id": 1}},
        {"type": "Feature", "geometry": {"type": "Point", "coordinates": [-101.16, 19.72]}, "properties": {"fixture_id": 2}},
    ],
}
dataset_pk = import_file(owner, "upload", f"v4_{token}.geojson", json.dumps(dataset).encode(), "application/geo+json")
profile_title = f"V4 Profile Resource {token}"
profile_search_term = f"V4 Profile Purpose {token}"
profile_category = TopicCategory.objects.create(
    identifier=f"v4_profile_{token}",
    gn_description=f"V4 Profile Category {token}",
)
profile_dataset = Dataset.objects.get(pk=dataset_pk)
profile_dataset.title = profile_title
profile_dataset.purpose = profile_search_term
profile_dataset.category = profile_category
profile_dataset.group = browser_group.group
profile_dataset.save(update_fields={"title", "purpose", "category", "group"})
profile_service = Service.objects.create(
    owner=get_user_model().objects.get(username=ADMIN),
    title=f"V4 Profile Service {token}",
    abstract="Synthetic service for the authenticated profile collection.",
    category=profile_category,
    group=browser_group.group,
    resource_type="service",
    type="WMS",
    method="I",
    base_url="https://example.invalid/geoserver/wms",
    name=f"v4_profile_service_{token}",
    metadata_only=False,
    is_published=True,
    is_approved=True,
)
profile_page = request(owner, "GET", "/resources/", 200, params={
    "filter[owner]": ADMIN,
    "filter[title]": profile_title,
    "page[number]": 1,
    "page[size]": 16,
    "include": "owner,category,group",
}).json()
assert profile_page["meta"]["page"] == {"number": 1, "size": 16, "total": 1, "pages": 1}
profile_resource = profile_page["data"][0]
assert profile_resource["id"] == str(dataset_pk)
profile_attributes = profile_resource["attributes"]
assert profile_attributes["title"] == profile_title
assert isinstance(profile_attributes["dirty-state"], bool)
assert profile_attributes["online"] is True
profile_owner_id = str(get_user_model().objects.get(username=ADMIN).pk)
assert profile_resource["relationships"]["owner"]["data"] == {"type": "users", "id": profile_owner_id}
profile_owner = next(
    item for item in profile_page["included"]
    if item["type"] == "users" and item["id"] == profile_owner_id
)
assert profile_owner["attributes"]["username"] == ADMIN
assert profile_owner["attributes"]["full-name"]
profile_category_id = str(profile_category.pk)
profile_group_id = str(browser_group.pk)
assert profile_resource["relationships"]["category"]["data"] == {
    "type": "categories", "id": profile_category_id,
}
assert profile_resource["relationships"]["group"]["data"] == {"type": "groups", "id": profile_group_id}
profile_category_record = next(
    item for item in profile_page["included"]
    if item["type"] == "categories" and item["id"] == profile_category_id
)
profile_group_record = next(
    item for item in profile_page["included"]
    if item["type"] == "groups" and item["id"] == profile_group_id
)
assert profile_category_record["attributes"]["gn-description"] == profile_category.gn_description
assert profile_group_record["attributes"]["title"] == browser_group_title

# Match the authenticated profile collection request seen in the browser. Keep
# this request separate from the title-scoped assertion above so visibility,
# ordering, and relationship serialization are exercised together.
profile_shape_params = {
    "filter[owner]": ADMIN,
    "filter[metadata-only]": "false",
    "page[number]": 1,
    "page[size]": 16,
    "sort": "-date",
    "include": "owner,category,group",
}
profile_shape_page = request(owner, "GET", "/resources/", 200, params=profile_shape_params).json()
assert profile_shape_page["jsonapi"]["version"] == "1.1"
assert profile_shape_page["meta"]["page"]["number"] == 1
assert profile_shape_page["meta"]["page"]["size"] == 16
profile_shape_resource = next(
    item for item in profile_shape_page["data"] if item["id"] == str(dataset_pk)
)
assert profile_shape_resource["relationships"]["owner"]["data"] == {
    "type": "users", "id": profile_owner_id,
}
assert profile_shape_resource["relationships"]["category"]["data"] == {
    "type": "categories", "id": profile_category_id,
}
assert profile_shape_resource["relationships"]["group"]["data"] == {
    "type": "groups", "id": profile_group_id,
}


def assert_profile_service_projection(context, envelope, resource):
    assert isinstance(envelope, dict), f"{context}: JSON:API envelope is missing or invalid"
    jsonapi = envelope.get("jsonapi")
    assert isinstance(jsonapi, dict) and jsonapi.get("version") == "1.1", (
        f"{context}: expected JSON:API version 1.1, got {jsonapi!r}"
    )
    assert isinstance(resource, dict), f"{context}: Service resource object is missing or invalid"
    assert resource.get("type") == "resources", (
        f"{context}: expected JSON:API type 'resources', got {resource.get('type')!r}"
    )
    assert resource.get("id") == str(profile_service.pk), (
        f"{context}: expected Service ID {profile_service.pk}, got {resource.get('id')!r}"
    )

    attributes = resource.get("attributes")
    assert isinstance(attributes, dict), f"{context}: Service attributes are missing or invalid"
    assert attributes.get("resource-type") == "service", (
        f"{context}: expected resource-type 'service', got {attributes.get('resource-type')!r}"
    )
    assert attributes.get("is-copyable") is False, (
        f"{context}: Service must not be copyable, got {attributes.get('is-copyable')!r}"
    )

    expected_relationships = {
        "owner": ("users", profile_owner_id),
        "category": ("categories", profile_category_id),
        "group": ("groups", profile_group_id),
    }
    relationships = resource.get("relationships")
    assert isinstance(relationships, dict), f"{context}: Service relationships are missing or invalid"
    included = envelope.get("included")
    assert isinstance(included, list), f"{context}: included resource list is missing or invalid"
    for name, (related_type, related_id) in expected_relationships.items():
        relationship = relationships.get(name)
        assert isinstance(relationship, dict), f"{context}: relationship {name!r} is missing"
        expected_data = {"type": related_type, "id": related_id}
        assert relationship.get("data") == expected_data, (
            f"{context}: relationship {name!r} expected {expected_data!r}, "
            f"got {relationship.get('data')!r}"
        )
        included_matches = [
            item for item in included
            if isinstance(item, dict) and item.get("type") == related_type and item.get("id") == related_id
        ]
        assert len(included_matches) == 1, (
            f"{context}: expected one included {related_type} record {related_id}, "
            f"got {len(included_matches)}"
        )
        included_attributes = included_matches[0].get("attributes")
        assert isinstance(included_attributes, dict), (
            f"{context}: included {related_type} record {related_id} has no attributes"
        )

        if name == "owner":
            assert included_attributes.get("username") == ADMIN, (
                f"{context}: included owner should be {ADMIN!r}, "
                f"got {included_attributes.get('username')!r}"
            )
            assert included_attributes.get("full-name"), f"{context}: included owner has no full name"
        elif name == "category":
            expected_category = {
                "identifier": profile_category.identifier,
                "name": profile_category.gn_description or profile_category.identifier,
                "gn-description": profile_category.gn_description,
            }
            for field, value in expected_category.items():
                assert included_attributes.get(field) == value, (
                    f"{context}: included category {field!r} expected {value!r}, "
                    f"got {included_attributes.get(field)!r}"
                )
        else:
            expected_group = {
                "title": browser_group_title,
                "slug": browser_group.slug,
                "description": browser_group.description,
                "email": browser_group.email,
                "access": browser_group.access,
            }
            for field, value in expected_group.items():
                assert included_attributes.get(field) == value, (
                    f"{context}: included group {field!r} expected {value!r}, "
                    f"got {included_attributes.get(field)!r}"
                )


profile_shape_records = profile_shape_page.get("data")
assert isinstance(profile_shape_records, list), "Profile collection response has no resource list"
profile_shape_service = next(
    (
        item for item in profile_shape_records
        if isinstance(item, dict) and item.get("id") == str(profile_service.pk)
    ),
    None,
)
assert profile_shape_service is not None, (
    f"Authenticated profile collection omitted synthetic Service {profile_service.pk}"
)
assert_profile_service_projection("profile collection Service", profile_shape_page, profile_shape_service)

profile_service_detail_response = request(
    owner, "GET", f"/resources/{profile_service.pk}/", 200,
    params={"include": "owner,category,group"},
).json()
assert isinstance(profile_service_detail_response, dict), (
    f"Service detail {profile_service.pk} response is not a JSON:API object"
)
profile_service_detail = profile_service_detail_response.get("data")
assert isinstance(profile_service_detail, dict), (
    f"Service detail {profile_service.pk} response has no resource object"
)
assert_profile_service_projection("profile detail Service", profile_service_detail_response, profile_service_detail)
anonymous_profile_shape_page = request(
    anonymous, "GET", "/resources/", 200, params=profile_shape_params,
).json()
assert anonymous_profile_shape_page["jsonapi"]["version"] == "1.1"
print("PASS authenticated profile request shape and anonymous contrast", flush=True)

# Keep the authenticated-only execution relationship as a separate probe. The
# browser profile request above does not ask for executions.
profile_execution = ExecutionRequest.objects.create(
    user=get_user_model().objects.get(username=ADMIN),
    status=ExecutionRequest.STATUS_RUNNING,
    func_name="synthetic_profile_execution",
    input_params={"uuid": str(profile_dataset.uuid)},
    output_params={},
    geonode_resource=profile_dataset,
    step="synthetic profile fixture",
    name=f"V4 Profile Execution {token}",
)
execution_shape_params = {
    **profile_shape_params,
    "include": "owner,category,group,executions",
}
execution_shape_page = request(
    owner, "GET", "/resources/", 200, params=execution_shape_params,
).json()
assert any(
    item["type"] == "executions" and item["id"] == str(profile_execution.exec_id)
    for item in execution_shape_page.get("included", [])
)
anonymous_execution_shape_page = request(
    anonymous, "GET", "/resources/", 200, params=execution_shape_params,
).json()
assert not any(
    item["type"] == "executions" for item in anonymous_execution_shape_page.get("included", [])
)
print("PASS separate authenticated executions include probe", flush=True)

# A resource may reference an auth.Group created by a system integration
# without a public GroupProfile. It must still serialize in profile lists.
unprofiled_group = Group.objects.create(name=f"V4 raw auth group {token}")
profile_dataset.group = unprofiled_group
profile_dataset.save(update_fields={"group"})
unprofiled_profile_page = request(owner, "GET", "/resources/", 200, params={
    "filter[owner]": ADMIN,
    "filter[title]": profile_title,
    "page[number]": 1,
    "page[size]": 16,
    "sort": "-date",
    "include": "owner,category,group",
}).json()
unprofiled_profile_resource = unprofiled_profile_page["data"][0]
assert unprofiled_profile_resource["relationships"]["group"]["data"] is None
assert not any(item["type"] == "groups" for item in unprofiled_profile_page.get("included", []))
profile_dataset.group = browser_group.group
profile_dataset.save(update_fields={"group"})
print("PASS profile collection serialization without a GroupProfile", flush=True)

purpose_search = request(owner, "GET", "/resources/", 200, params={
    "filter[owner]": ADMIN,
    "filter[search]": profile_search_term,
    "page[number]": 1,
    "page[size]": 16,
}).json()
assert [item["id"] for item in purpose_search["data"]] == [str(dataset_pk)]
print(
    "PASS profile resource v4 owner/search filters, JSON:API relations, fields, and pagination",
    flush=True,
)
item = request(owner, "GET", f"/datasets/{dataset_pk}/", 200).json()["data"]
attributes = request(owner, "GET", f"/datasets/{dataset_pk}/attributes/?include=statistics", 200).json()["data"]
assert any("statistics" in field["attributes"] for field in attributes)
typename = item["attributes"]["alternate"]
layer_workspace, layer_name = typename.split(":", 1)
assert layer_workspace == WORKSPACE
with geoserver() as manager:
    feature_type = manager.get(
        f"{GS}/rest/workspaces/{WORKSPACE}/datastores/{STORE}/featuretypes/{layer_name}.xml", timeout=25,
    )
    feature_type.raise_for_status()
    feature_type_document = ElementTree.fromstring(feature_type.content)
    native_names = [
        element.text
        for element in feature_type_document.iter()
        if element.tag.rsplit("}", 1)[-1] == "nativeName" and element.text
    ]
    assert len(native_names) == 1, f"GeoServer feature type XML has no unique nativeName: {feature_type.text[:1200]}"
    table = native_names[0]
    wfs = manager.get(f"{GS}/{WORKSPACE}/wfs", params={
        "service": "WFS", "version": "2.0.0", "request": "GetFeature", "typeNames": typename, "outputFormat": "application/json",
    }, timeout=25)
    assert wfs.ok, f"GeoServer WFS GetFeature failed with HTTP {wfs.status_code}: {wfs.text[:1200]}"
    assert len(wfs.json()["features"]) == 2, "GeoServer did not serve the two fixture features"
with connections["datastore"].cursor() as cursor:
    cursor.execute(
        "SELECT f_geometry_column, srid FROM geometry_columns WHERE f_table_schema = 'public' AND f_table_name = %s",
        [table],
    )
    geometry, srid = cursor.fetchone()
    assert srid == 4326
    quote = connections["datastore"].ops.quote_name
    cursor.execute(f"SELECT count(*), count({quote(geometry)}) FROM public.{quote(table)}")
    assert cursor.fetchone() == (2, 2), "PostGIS does not contain the expected fixture"
for bbox, expected in (("-102,19,-100,20", True), ("10,10,11,11", False)):
    response = request(owner, "GET", "/datasets/", 200, params={"filter[id]": dataset_pk, "filter[bbox]": bbox}).json()
    assert any(entry["id"] == dataset_pk for entry in response["data"]) == expected
request(outsider, "GET", f"/datasets/{dataset_pk}/", (403, 404))
for filter_key, filter_value in (("alternate", typename), ("alternates", f"{typename},v4:missing")):
    query = {f"filter[{filter_key}]": filter_value}
    found = request(owner, "GET", "/datasets/", 200, params=query).json()["data"]
    assert [entry["id"] for entry in found] == [dataset_pk]
    assert request(outsider, "GET", "/datasets/", 200, params=query).json()["data"] == []
ids = {"filter[ids]": f"{dataset_pk},{document_pk}", "filter[metadata-only]": "any", "page[size]": 100}
found = request(owner, "GET", "/resources/", 200, params=ids).json()["data"]
assert {entry["id"] for entry in found} == {dataset_pk, document_pk}
assert request(outsider, "GET", "/resources/", 200, params=ids).json()["data"] == []

route = f"/metadata/instances/{dataset_pk}/schema/?lang=en"
schema = request(owner, "GET", route, 200).json()
assert schema["geonode:resource"]["id"] == dataset_pk
assert schema["geonode:resource"]["can-edit"] is True
request(outsider, "GET", route, 404)

prepared = [
    {"type": "resources", "id": pk, "attributes": {"abstract": f"V4 bulk patch {token}"}}
    for pk in (document_pk, dataset_pk)
]
request(outsider, "PATCH", "/resources/bulk/", (403, 404), json={"data": prepared})
updated = request(owner, "PATCH", "/resources/bulk/", 200, json={"data": prepared}).json()["data"]
assert [entry["id"] for entry in updated] == [document_pk, dataset_pk]
assert all(entry["attributes"]["abstract"] == f"V4 bulk patch {token}" for entry in updated)
print("PASS alternate, resource ID lists, contextual schema and resource bulk edit", flush=True)
with connections["geoserver_catalog"].cursor() as cursor:
    cursor.execute("SELECT EXISTS (SELECT 1 FROM pgconfig.resourceinfo WHERE name = %s)", [layer_name])
    assert cursor.fetchone() == (True,), "GeoServer did not persist the resource in pgconfig"
    cursor.execute("SELECT EXISTS (SELECT 1 FROM pg_tables WHERE schemaname = 'acl')")
    assert cursor.fetchone() == (True,), "No ACL schema tables were initialized"

wfs_query = {
    "service": "WFS", "version": "2.0.0", "request": "GetFeature",
    "typeNames": typename, "outputFormat": "application/json",
}


def wfs_transaction(layer_name, access_token):
    transaction = f'''<?xml version="1.0" encoding="UTF-8"?>
<wfs:Transaction service="WFS" version="1.1.0"
  xmlns:wfs="http://www.opengis.net/wfs"
  xmlns:ogc="http://www.opengis.net/ogc"
  xmlns:geonode="http://geonode">
  <wfs:Update typeName="geonode:{layer_name}">
    <wfs:Property><wfs:Name>fixture_id</wfs:Name><wfs:Value>11</wfs:Value></wfs:Property>
    <ogc:Filter><ogc:PropertyIsEqualTo>
      <ogc:PropertyName>fixture_id</ogc:PropertyName><ogc:Literal>1</ogc:Literal>
    </ogc:PropertyIsEqualTo></ogc:Filter>
  </wfs:Update>
</wfs:Transaction>'''
    # Keep this request independent from the GeoNode API's Basic-auth session.
    # requests applies Session.auth after request headers and would replace the
    # GeoServer Cloud Bearer token with the fixture's Basic credentials.
    response = requests.post(
        f"{GS}/wfs", data=transaction.encode(),
        headers={
            "Authorization": f"Bearer {access_token}",
            "Content-Type": "text/xml; charset=UTF-8",
        },
        timeout=25,
    )
    assert response.ok, f"Qualified WFS-T failed with HTTP {response.status_code}: {response.text[:1200]}"
    document = ElementTree.fromstring(response.content)
    exceptions = [node for node in document.iter() if node.tag.rsplit("}", 1)[-1] == "Exception"]
    assert not exceptions, f"Qualified WFS-T failed: {response.text[:800]}"
    updated = [node for node in document.iter() if node.tag.rsplit("}", 1)[-1] == "totalUpdated"]
    assert updated and updated[0].text == "1", f"Expected one updated fixture feature: {response.text[:800]}"


def bearer(actor):
    user = get_user_model().objects.get(username=actor)
    return geonode_cloud_access_token_generator(SimpleNamespace(user=user))


def feature_count(access_token):
    response = requests.get(
        f"{GS}/{WORKSPACE}/wfs", params=wfs_query,
        headers={"Authorization": f"Bearer {access_token}"}, timeout=25,
    )
    if response.status_code in {401, 403, 404}:
        return 0
    if "xml" in response.headers.get("Content-Type", ""):
        report = ElementTree.fromstring(response.content)
        exceptions = [node for node in report.iter() if node.tag.rsplit("}", 1)[-1] == "Exception"]
        # In HIDE mode GeoServer may report the protected type as an unknown name.
        if exceptions and all(
            item.attrib.get("exceptionCode") == "InvalidParameterValue"
            and (item.attrib.get("locator") or "").lower() in {"typename", "typenames"}
            for item in exceptions
        ):
            return 0
        raise AssertionError("Cloud WFS returned an unexpected OGC exception")
    assert response.ok, f"Cloud WFS GetFeature failed with HTTP {response.status_code}: {response.text[:1200]}"
    return len(response.json()["features"])


def await_feature_count(actor, count):
    access_token = bearer(actor)
    expiry = time.monotonic() + 45
    while time.monotonic() < expiry:
        if feature_count(access_token) == count:
            return
        time.sleep(2)
    raise AssertionError(f"Cloud WFS did not converge to {count} features for {actor}")


await_feature_count(MEMBER, 0)
grants(owner, dataset_pk, group_profile, "download")
jwt = bearer(MEMBER)
with requests.Session() as member_bearer:
    member_bearer.headers["Authorization"] = f"Bearer {jwt}"
    request(member_bearer, "GET", f"/datasets/{dataset_pk}/", 200)
await_feature_count(MEMBER, 2)
wfs_transaction(layer_name, bearer(ADMIN))
with geoserver() as manager:
    updated_fixture = manager.get(
        f"{GS}/{WORKSPACE}/wfs", params={**wfs_query, "typeNames": typename}, timeout=25,
    )
    assert updated_fixture.ok, (
        f"GeoServer WFS GetFeature after WFS-T failed with HTTP {updated_fixture.status_code}: "
        f"{updated_fixture.text[:1200]}"
    )
    assert any(
        feature.get("properties", {}).get("fixture_id") == 11
        for feature in updated_fixture.json()["features"]
    ), "The authorized WFS-T transaction did not change the isolated fixture"
print("PASS qualified, authenticated WFS-T update on the disposable fixture", flush=True)
await_feature_count(OUTSIDER, 0)
grants(owner, dataset_pk, group_profile, "none")
await_feature_count(MEMBER, 0)
print("PASS GeoNoXT Bearer through v4 and Cloud WFS; ACL grant and revoke; persisted pgconfig catalog", flush=True)
print("PASS vector import, PostGIS geometry, v4 bbox filter and GeoServer WFS publication", flush=True)
