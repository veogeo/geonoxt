import json
from types import SimpleNamespace

from django.test import SimpleTestCase
from django.urls import resolve
from rest_framework.exceptions import PermissionDenied, ValidationError
from unittest.mock import patch

from veogeo_geonode_api_metadata.api.v4 import sparse_bulk


class SparseBulkContractTests(SimpleTestCase):
    def test_route_advertises_all_batch_operations(self):
        callback = resolve("/api/v4/metadata/instances/1/sparse/bulk/").func
        self.assertIs(callback.view_class, sparse_bulk.SparseMetadataBulkView)
        self.assertTrue({"get", "post", "put", "delete"} <= set(callback.view_class.http_method_names))

    def test_create_requires_jsonapi_documents_with_object_values(self):
        request = SimpleNamespace(data={"data": [
            {"type": "sparse-fields", "attributes": {"value": {"name": "uno"}}},
            {"type": "sparse-fields", "attributes": {"value": {"name": "dos"}}},
        ]})
        ids, values = sparse_bulk.SparseMetadataBulkView._items(request, "post")
        self.assertEqual(ids, [])
        self.assertEqual([json.loads(value)["name"] for value in values], ["uno", "dos"])
        for invalid in ([], [{}], [{"type": "sparse-fields", "attributes": {"value": "text"}}],
                        [{"type": "sparse-fields", "attributes": {"value": {"x": "a" * 1025}}}]):
            with self.subTest(invalid=invalid), self.assertRaises(ValidationError):
                sparse_bulk.SparseMetadataBulkView._items(SimpleNamespace(data={"data": invalid}), "post")

    def test_update_and_delete_reject_duplicate_or_invalid_ids(self):
        duplicate = {"data": [{"type": "sparse-fields", "id": "4"}, {"type": "sparse-fields", "id": "4"}]}
        with self.assertRaises(ValidationError):
            sparse_bulk.SparseMetadataBulkView._items(SimpleNamespace(data=duplicate), "delete")
        invalid = {"data": [{"type": "sparse-fields", "id": "-1"}]}
        with self.assertRaises(ValidationError):
            sparse_bulk.SparseMetadataBulkView._items(SimpleNamespace(data=invalid), "delete")
        update = {"data": [{"type": "sparse-fields", "id": "4", "attributes": {"value": {"name": "new"}}}]}
        self.assertEqual(sparse_bulk.SparseMetadataBulkView._items(SimpleNamespace(data=update), "put"),
                         ([4], ['{"name": "new"}']))

    def test_write_requires_metadata_permission_on_visible_resource(self):
        request = SimpleNamespace(user=object())
        resource = SimpleNamespace(pk=7)
        with patch.object(sparse_bulk, "_metadata_resource", return_value=resource), patch.object(
            sparse_bulk.permissions_registry, "user_has_perm", return_value=False
        ):
            with self.assertRaises(PermissionDenied):
                sparse_bulk.SparseMetadataBulkView._resource(request, 7, write=True)

    def test_response_carries_stable_ids_and_keeps_corrupt_values_out_of_data(self):
        item = sparse_bulk._document(SimpleNamespace(pk=4, name="extra_1", value='{"name":"uno"}'))
        self.assertEqual(item, {"type": "sparse-fields", "id": "4", "attributes": {
            "key": "extra_1", "value": {"name": "uno"},
        }})
        corrupt = sparse_bulk._document(SimpleNamespace(pk=5, name="extra_2", value="[1]"))
        self.assertEqual(corrupt["attributes"]["value"], {})
