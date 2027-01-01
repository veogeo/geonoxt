"""Request checks for v4 resources; run with the overlay mounted in GeoNode."""

import sys
from io import BytesIO
from types import ModuleType, SimpleNamespace
from unittest.mock import MagicMock, patch

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import SimpleTestCase
from django.urls import resolve, reverse
from PIL import Image
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.test import APIRequestFactory, force_authenticate
from veogeo_geonode_api_resources import tasks
from veogeo_geonode_api_resources.api.v4 import actions, grants, imports, subtype
from veogeo_geonode_api_resources.api.v4.views import ResourceThumbnailView, ResourceView

from geonode.base.models import ResourceBase
from geonode.groups.models import GroupProfile

NS = "veogeo_resources_v4"


class ResourceRoutesTests(SimpleTestCase):
    def setUp(self):
        self.factory = APIRequestFactory()
        self.user = MagicMock(is_authenticated=True, is_superuser=False)
        self.user.has_perm.return_value = True

    def endpoint(self, name, **kwargs):
        url = reverse(f"{NS}:{name}", kwargs=kwargs)
        match = resolve(url)
        return url, match.func, match.kwargs

    def test_legacy_importer_still_resolves(self):
        self.assertEqual(resolve(reverse("importer_upload")).url_name, "importer_upload")
        url, handler, _ = self.endpoint("importer_upload")
        self.assertEqual(url, "/api/v4/uploads/upload/")
        self.assertIs(handler.view_class, imports.ImportView)

    def test_reject_copy_via_upload(self):
        url, handler, kwargs = self.endpoint("importer_upload")
        request = self.factory.post(url, {"action": "copy"}, format="json")
        force_authenticate(request, user=self.user)
        with patch.object(imports.Configuration, "load", return_value=SimpleNamespace(read_only=False, maintenance=False)):
            response = handler(request, **kwargs)
        self.assertEqual(response.status_code, 400)
        self.assertIn("copy endpoint", response.data["errors"][0]["detail"])

    def test_document_import_uses_registered_serializer_and_dispatches_after_commit(self):
        url, handler, kwargs = self.endpoint("importer_upload")
        request = self.factory.post(url, {
            "action": "document_upload", "url": "https://example.org/report.pdf", "title": "Report",
        }, format="json")
        force_authenticate(request, user=self.user)
        execution_id = "a7de5768-1e7b-4d65-a49d-dcdfaa354a34"
        with (
            patch.object(imports.Configuration, "load", return_value=SimpleNamespace(read_only=False, maintenance=False)),
            patch("geonode.upload.handlers.document.serializer.is_safe_url", return_value=True),
            patch.object(imports, "is_safe_url", return_value=True),
            patch.object(imports, "check_add_remote_resource_perm"),
            patch.object(imports, "UploadLimitValidator"),
            patch.object(imports.proxy_urls_registry, "register_host") as register,
            patch.object(imports.orchestrator, "create_execution_request", return_value=execution_id) as create,
            patch.object(imports, "_dispatch") as dispatch,
            patch.object(imports.transaction, "atomic"),
            patch.object(imports.transaction, "on_commit") as on_commit,
        ):
            response = handler(request, **kwargs)
            self.assertEqual(response.status_code, 202, response.data)
            register.assert_called_once_with("example.org")
            self.assertEqual(create.call_args.kwargs["action"], "document_upload")
            dispatch.assert_not_called()
            on_commit.call_args.args[0]()
            dispatch.assert_called_once()
            self.assertEqual(dispatch.call_args.args[2], execution_id)
        self.assertEqual(response.data["data"]["id"], execution_id)

    def test_import_dispatch_uses_the_configured_worker_api(self):
        execution_id = "a7de5768-1e7b-4d65-a49d-dcdfaa354a34"
        args = ({}, execution_id)
        kwargs = {"action": "upload", "step": "start_import"}
        signature = MagicMock()
        with patch.object(imports, "import_orchestrator", SimpleNamespace(s=signature)):
            imports._dispatch(args, kwargs, execution_id)
        signature.assert_called_once_with(*args, **kwargs)
        signature.return_value.apply_async.assert_called_once_with()

        taskferry = ModuleType("geonode.upload.taskferry")
        taskferry.enqueue_upload_task = MagicMock()
        with patch.object(imports, "import_orchestrator", SimpleNamespace()), patch.dict(
            sys.modules, {"geonode.upload.taskferry": taskferry}
        ):
            imports._dispatch(args, kwargs, execution_id)
        taskferry.enqueue_upload_task.assert_called_once_with(
            "geonode.upload.import_orchestrator", args, kwargs
        )

    def test_file_import_persists_inputs_before_dispatch(self):
        class StubSerializer:
            def __init__(self, data):
                self.validated_data = {"action": "upload", "base_file": data.get("base_file")}

            def is_valid(self, raise_exception=False):
                return True

        url, view, kwargs = self.endpoint("importer_upload")
        upload = SimpleUploadedFile("sample.tif", b"fixture", content_type="image/tiff")
        request = self.factory.post(url, {"action": "upload", "base_file": upload}, format="multipart")
        force_authenticate(request, user=self.user)
        handler = MagicMock()
        handler.can_do.return_value = True
        handler.get_task_list.return_value = ("start-import",)
        handler.extract_params_from_data.return_value = ({"action": "upload"}, {"base_file": "/tmp/staged.tif"})
        durable = "storage://datasets/imports/test/sample.tif"
        with (
            patch.object(imports.Configuration, "load", return_value=SimpleNamespace(read_only=False, maintenance=False)),
            patch.object(imports.orchestrator, "get_serializer", return_value=StubSerializer),
            patch.object(imports.orchestrator, "get_handler", return_value=handler),
            patch.object(imports, "UploadLimitValidator"),
            patch.object(imports, "RequestFileStage") as stage,
            patch.object(imports, "persist_local_input_files", return_value=({"base_file": durable}, [durable])) as persist,
            patch.object(imports.orchestrator, "create_execution_request", return_value="55f9a329-f7e1-4b09-b506-3aa0eae9d486") as create,
            patch.object(imports, "_dispatch") as dispatch,
            patch.object(imports.transaction, "atomic"),
            patch.object(imports.transaction, "on_commit") as on_commit,
        ):
            stage.return_value.create.return_value = {"base_file": "/tmp/staged.tif"}
            response = view(request, **kwargs)
            self.assertEqual(response.status_code, 202, response.data)
            stage.return_value.close.assert_called_once()
            persist.assert_called_once()
            self.assertEqual(create.call_args.kwargs["input_params"]["files"], {"base_file": durable})
            self.assertEqual(create.call_args.kwargs["input_params"]["temporary_files"],
                             {"_veogeo_generated": [durable]})
            dispatch.assert_not_called()
            on_commit.call_args.args[0]()
            self.assertEqual(dispatch.call_args.args[0][0], {"base_file": durable})
            self.assertEqual(dispatch.call_args.args[3], [durable])

    def test_timeseries_requires_explicit_boolean(self):
        url, handler, kwargs = self.endpoint("dataset-timeseries", pk=21)
        request = self.factory.put(url, {"data": {
            "type": "dataset-timeseries", "id": "21", "attributes": {"has-time": "true"},
        }}, format="json")
        force_authenticate(request, user=self.user)
        with patch.object(actions.DatasetTimeView, "_instance", return_value=SimpleNamespace(pk=21)):
            response = handler(request, **kwargs)
        self.assertEqual(response.status_code, 400)

    def test_partial_resource_update_skips_untouched_legacy_choice_fields(self):
        resource = ResourceBase(date_type="Creation", csw_type="document")
        with patch.object(ResourceBase, "full_clean") as full_clean:
            ResourceView._validate_metadata(resource, {"abstract": "updated"})
        excluded = set(full_clean.call_args.kwargs["exclude"])
        self.assertIn("date_type", excluded)
        self.assertIn("csw_type", excluded)

    def test_remote_resource_online_projection_matches_legacy_status(self):
        self.assertTrue(ResourceView._online(SimpleNamespace(subtype="vector")))
        self.assertTrue(ResourceView._online(SimpleNamespace(
            subtype="remote", remote_service=SimpleNamespace(probe=200),
        )))
        self.assertFalse(ResourceView._online(SimpleNamespace(
            subtype="remote", remote_service=SimpleNamespace(probe=503),
        )))
        self.assertFalse(ResourceView._online(SimpleNamespace(subtype="remote", remote_service=None)))
        self.assertTrue(ResourceView._online(SimpleNamespace(subtype="remote")))

    def test_group_relationship_uses_profile_id_then_maps_to_backing_group_id(self):
        profile_queryset = MagicMock()
        profile_queryset.filter.return_value.distinct.return_value = profile_queryset
        profile_queryset.get.return_value = SimpleNamespace(group_id=91)
        payload = {"data": {
            "type": "resources", "id": "21",
            "relationships": {"group": {"data": {"type": "groups", "id": "24"}}},
        }}
        with patch.object(GroupProfile.objects, "all", return_value=profile_queryset):
            changes = ResourceView._metadata_payload(
                payload, SimpleNamespace(pk=21), partial=True, user=self.user,
            )
        self.assertEqual(changes, {"group_id": 91})
        profile_queryset.get.assert_called_once_with(pk=24)

    def test_included_group_logo_failure_does_not_break_resource_serialization(self):
        class BrokenLogo:
            @property
            def url(self):
                raise OSError("synthetic missing storage object")

        group = SimpleNamespace(
            pk=24, title="Synthetic group", slug="synthetic", description="", email="", access="public",
            logo=BrokenLogo(),
        )
        instance = SimpleNamespace(
            group=SimpleNamespace(groupprofile=group), group_id=91,
            owner_id=None, category_id=None, keywords=MagicMock(), tkeywords=MagicMock(), regions=MagicMock(),
            license_id=None, restriction_code_type_id=None, spatial_representation_type_id=None,
        )
        instance.keywords.all.return_value = []
        instance.tkeywords.all.return_value = []
        instance.regions.all.return_value = []
        request = SimpleNamespace(query_params={"include": "group"}, build_absolute_uri=lambda value: value)

        self.assertIs(ResourceView._group_profile(instance), group)
        included = ResourceView.included(request, [instance])

        self.assertEqual(included[0]["id"], "24")
        self.assertIsNone(included[0]["attributes"]["logo-url"])

    def test_included_unprofiled_auth_group_does_not_break_resource_serialization(self):
        class UnprofiledGroup:
            @property
            def groupprofile(self):
                raise GroupProfile.DoesNotExist()

        instance = SimpleNamespace(
            group=UnprofiledGroup(), group_id=91, owner_id=None, category_id=None,
            keywords=MagicMock(), tkeywords=MagicMock(), regions=MagicMock(), license_id=None,
            restriction_code_type_id=None, spatial_representation_type_id=None,
        )
        instance.keywords.all.return_value = []
        instance.tkeywords.all.return_value = []
        instance.regions.all.return_value = []
        request = SimpleNamespace(query_params={"include": "group"}, build_absolute_uri=lambda value: value)

        included = ResourceView.included(request, [instance])

        self.assertEqual(included, [])

    def test_included_category_and_keyword_use_fields_available_on_geonode_models(self):
        category = SimpleNamespace(
            pk=7, identifier="elevation", description="Elevation data", gn_description="Altitude",
            is_choice=True,
        )
        keyword = SimpleNamespace(pk=8, name="terrain", slug="terrain")
        instance = SimpleNamespace(
            group=None, group_id=None, owner_id=None, category=category, category_id=7,
            keywords=MagicMock(), tkeywords=MagicMock(), regions=MagicMock(), license_id=None,
            restriction_code_type_id=None, spatial_representation_type_id=None,
        )
        instance.keywords.all.return_value = [keyword]
        instance.tkeywords.all.return_value = []
        instance.regions.all.return_value = []
        request = SimpleNamespace(
            query_params={"include": "category,keywords"}, build_absolute_uri=lambda value: value,
        )

        included = ResourceView.included(request, [instance])
        by_type = {item["type"]: item for item in included}

        self.assertEqual(by_type["categories"]["attributes"]["name"], "Altitude")
        self.assertEqual(by_type["categories"]["attributes"]["identifier"], "elevation")
        self.assertEqual(by_type["keywords"]["attributes"], {
            "name": "terrain", "slug": "terrain", "description": "",
        })

    def test_public_thumbnail_get_checks_resource_visibility_without_authentication(self):
        resource = SimpleNamespace(thumbnail_url="https://cdn.example.test/synthetic.png", thumbnail_path=None)
        request = self.factory.get("/api/v4/resources/24/thumbnail/")
        view = ResourceThumbnailView.as_view()
        with patch.object(ResourceView, "_writable_resource", return_value=resource) as check_resource:
            response = view(request, pk=24)

        self.assertEqual(response.status_code, 302)
        self.assertEqual(response["Location"], resource.thumbnail_url)
        check_resource.assert_called_once()
        request = check_resource.call_args.args[0]
        self.assertFalse(request.user.is_authenticated)
        self.assertEqual(check_resource.call_args.args[1:], (24, "view_resourcebase"))
        self.assertEqual(check_resource.call_args.kwargs, {"check_site": False})
        self.assertEqual(response["Cache-Control"], "private, no-cache")
        self.assertIn("Cookie", response["Vary"])
        self.assertIn("Authorization", response["Vary"])

    def test_managed_thumbnail_get_reads_the_configured_media_storage(self):
        resource = SimpleNamespace(
            thumbnail_url="https://cdn.example.test/synthetic.jpg",
            thumbnail_path="thumbs/synthetic.jpg",
        )
        content = BytesIO()
        Image.new("RGB", (2, 2), "red").save(content, format="JPEG")
        content.seek(0)
        expected = content.getvalue()
        request = self.factory.get("/api/v4/resources/24/thumbnail/")
        view = ResourceThumbnailView.as_view()
        with (
            patch.object(ResourceView, "_writable_resource", return_value=resource),
            patch("veogeo_geonode_api_resources.api.v4.views.storage_access.open", return_value=content) as open_media,
        ):
            response = view(request, pk=24)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Content-Type"], "image/jpeg")
        self.assertEqual(b"".join(response.streaming_content), expected)
        open_media.assert_called_once()
        reference = open_media.call_args.args[0]
        self.assertEqual((reference.storage, reference.name), ("media", "thumbs/synthetic.jpg"))
        self.assertEqual(open_media.call_args.args[1], "rb")
        self.assertEqual(response["Cache-Control"], "private, no-cache")
        self.assertIn("Cookie", response["Vary"])
        self.assertIn("Authorization", response["Vary"])

    def test_resource_thumbnail_link_uses_the_v4_route(self):
        link = SimpleNamespace(
            name="Thumbnail", link_type="image", extension="jpg", mime="image/jpeg",
            url="https://catalog.example/api/v2/resources/24/thumbnail", asset_id=None,
        )
        links = MagicMock()
        links.select_related.return_value.order_by.return_value = [link]
        request = SimpleNamespace(
            build_absolute_uri=lambda path: f"https://catalog.example{path}",
        )
        resource = SimpleNamespace(pk=24, thumbnail_url="/uploaded/thumbs/synthetic.jpg", thumbnail_path="thumbs/synthetic.jpg")

        with patch("veogeo_geonode_api_resources.api.v4.views.Link.objects.filter", return_value=links):
            result = ResourceView._links(request, resource)

        self.assertEqual(result[0]["url"], "https://catalog.example/api/v4/resources/24/thumbnail/")

    def test_thumbnail_delete_uses_the_configured_media_storage(self):
        resource = SimpleNamespace(
            thumbnail_url="https://cdn.example.test/synthetic.jpg",
            thumbnail_path="thumbs/synthetic.jpg",
            save=MagicMock(),
        )
        request = self.factory.delete("/api/v4/resources/24/thumbnail/")
        view = ResourceThumbnailView.as_view()
        links = MagicMock()
        with (
            patch.object(ResourceView, "_writable_resource", return_value=resource),
            patch("veogeo_geonode_api_resources.api.v4.views.Link.objects.filter", return_value=links),
            patch("veogeo_geonode_api_resources.api.v4.views.transaction.atomic"),
            patch("veogeo_geonode_api_resources.api.v4.views.transaction.on_commit") as on_commit,
            patch("veogeo_geonode_api_resources.api.v4.views.storage_access.delete") as delete_media,
        ):
            response = view(request, pk=24)
            on_commit.call_args.args[0]()

        self.assertEqual(response.status_code, 204)
        self.assertIsNone(resource.thumbnail_url)
        self.assertIsNone(resource.thumbnail_path)
        delete_media.assert_called_once()
        reference = delete_media.call_args.args[0]
        self.assertEqual((reference.storage, reference.name), ("media", "thumbs/synthetic.jpg"))

    def test_thumbnail_write_still_checks_resource_change_permission(self):
        request = self.factory.put("/api/v4/resources/24/thumbnail/", {}, format="json")
        with patch.object(ResourceView, "_writable_resource", side_effect=PermissionDenied):
            response = ResourceThumbnailView.as_view()(request, pk=24)

        self.assertEqual(response.status_code, 403)

    def test_resource_execution_include_is_user_scoped_and_uses_v4_status_urls(self):
        from uuid import UUID

        execution = SimpleNamespace(
            exec_id=UUID("5b211d5d-1e14-4ff5-9d35-ccf3f08d3178"),
            user_id=7, user=SimpleNamespace(username="synthetic-user"), status="running",
            func_name="import_resource", created=None, finished=None, last_updated=None,
            input_params={"uuid": ""}, output_params={}, geonode_resource_id=24,
            step="import", log="", name="Synthetic upload", action="upload", tasks={},
        )
        instance = SimpleNamespace(
            pk=24, uuid=UUID("f7118f06-2de1-4bef-83fb-4275ff1b1164"),
            group=None, group_id=None, owner=None, owner_id=None, category=None, category_id=None,
            keywords=MagicMock(), tkeywords=MagicMock(), regions=MagicMock(), license=None, license_id=None,
            restriction_code_type=None, restriction_code_type_id=None,
            spatial_representation_type=None, spatial_representation_type_id=None,
        )
        instance.keywords.all.return_value = []
        instance.tkeywords.all.return_value = []
        instance.regions.all.return_value = []
        request = SimpleNamespace(
            user=self.user,
            query_params={"include": "executions"},
            build_absolute_uri=lambda path: f"https://catalog.example{path}",
        )
        status_path = reverse("veogeo_executions_v4:execution-status", kwargs={"pk": execution.exec_id})
        with patch.object(ResourceView, "_resource_executions", return_value=[execution]) as get_executions:
            included = ResourceView.included(request, [instance])

        get_executions.assert_called_once_with(request, instance)
        self.assertEqual(len(included), 1)
        self.assertEqual(included[0]["type"], "executions")
        self.assertEqual(included[0]["id"], str(execution.exec_id))
        self.assertEqual(included[0]["attributes"]["function-name"], "import_resource")
        self.assertEqual(included[0]["attributes"]["status-url"], f"https://catalog.example{status_path}")

    def test_anonymous_resource_projection_includes_permissions_and_execution_linkage(self):
        from uuid import UUID

        execution = SimpleNamespace(exec_id=UUID("5b211d5d-1e14-4ff5-9d35-ccf3f08d3178"))
        instance = MagicMock()
        instance.pk = 24
        instance.uuid = UUID("f7118f06-2de1-4bef-83fb-4275ff1b1164")
        instance.polymorphic_ctype.model = "dataset"
        instance.get_real_instance.return_value = SimpleNamespace(
            subtype=None, resource_type="dataset", name="synthetic", alternate="synthetic", has_time=False,
        )
        instance.ll_bbox_polygon = None
        instance.group_id = None
        instance.group = None
        instance.owner_id = None
        instance.owner = None
        instance.category_id = None
        instance.category = None
        instance.license_id = None
        instance.license = None
        instance.restriction_code_type_id = None
        instance.restriction_code_type = None
        instance.spatial_representation_type_id = None
        instance.spatial_representation_type = None
        instance.thumbnail_url = None
        instance.thumbnail_path = None
        instance.keywords.all.return_value = []
        instance.tkeywords.all.return_value = []
        instance.regions.all.return_value = []
        request = SimpleNamespace(
            user=SimpleNamespace(is_authenticated=False),
            query_params={"include": "executions"},
            build_absolute_uri=lambda path: f"https://catalog.example{path}",
        )
        with (
            patch.object(ResourceView, "_resource_executions", return_value=[execution]) as get_executions,
            patch.object(ResourceView, "_download_urls", return_value=[{
                "url": "https://catalog.example/api/v4/assets/37/download", "ajax_safe": False, "default": True,
            }]),
            patch.object(ResourceView, "_links", return_value=[]),
            patch("veogeo_geonode_api_resources.api.v4.views.permissions_registry.get_perms",
                  return_value=["view_resourcebase", "download_resourcebase"]) as get_perms,
            patch("veogeo_geonode_api_resources.api.v4.views.resource_manager_registry") as manager_registry,
        ):
            manager_registry.get_for_instance.return_value.user_can_copy.return_value = False
            serialized = ResourceView().serialize(request, instance)

        get_executions.assert_called_once_with(request, instance)
        self.assertEqual(serialized["relationships"]["executions"]["data"], [{
            "type": "executions", "id": str(execution.exec_id),
        }])
        get_perms.assert_called_once_with(instance=instance, user=request.user, use_cache=True)
        self.assertEqual(serialized["attributes"]["permissions"], ["view_resourcebase", "download_resourcebase"])
        self.assertEqual(serialized["attributes"]["perms"], ["view_resourcebase", "download_resourcebase"])
        self.assertEqual(serialized["attributes"]["download-url"], "https://catalog.example/api/v4/assets/37/download")
        self.assertFalse(serialized["attributes"]["favorite"])
        manager_registry.get_for_model.assert_not_called()

    def test_service_projection_uses_base_manager_when_no_service_manager_is_registered(self):
        from uuid import UUID

        instance = MagicMock()
        instance.pk = 50
        instance.uuid = UUID("29b73f24-55d8-4663-a57e-4d824f14c65e")
        instance.polymorphic_ctype.model = "service"
        instance.get_real_instance.return_value = SimpleNamespace(subtype=None)
        instance.ll_bbox_polygon = None
        instance.group_id = None
        instance.group = None
        instance.owner_id = None
        instance.owner = None
        instance.category_id = None
        instance.category = None
        instance.license_id = None
        instance.license = None
        instance.restriction_code_type_id = None
        instance.restriction_code_type = None
        instance.spatial_representation_type_id = None
        instance.spatial_representation_type = None
        instance.thumbnail_url = None
        instance.thumbnail_path = None
        instance.keywords.all.return_value = []
        instance.tkeywords.all.return_value = []
        instance.regions.all.return_value = []
        for role in (
            "poc", "metadata_author", "processor", "publisher", "custodian", "distributor",
            "resource_user", "resource_provider", "originator", "principal_investigator",
        ):
            setattr(instance, role, [])
        request = SimpleNamespace(
            user=SimpleNamespace(is_authenticated=False),
            query_params={"include": "owner,category,group"},
            build_absolute_uri=lambda path: f"https://catalog.example{path}",
        )
        base_manager = MagicMock()
        base_manager.user_can_copy.return_value = False
        with (
            patch.object(ResourceView, "_download_urls", return_value=[]),
            patch.object(ResourceView, "_links", return_value=[]),
            patch("veogeo_geonode_api_resources.api.v4.views.permissions_registry.get_perms", return_value=[]),
            patch("veogeo_geonode_api_resources.api.v4.views.resource_manager_registry") as manager_registry,
        ):
            manager_registry.get_for_instance.side_effect = ValueError("No resource manager registered for instance")
            manager_registry.get_for_model.return_value = base_manager
            serialized = ResourceView().serialize(request, instance)

        self.assertEqual(serialized["type"], "resources")
        self.assertEqual(serialized["id"], "50")
        self.assertEqual(serialized["attributes"]["resource-type"], "service")
        self.assertFalse(serialized["attributes"]["is-copyable"])
        manager_registry.get_for_instance.assert_called_once_with(instance)
        manager_registry.get_for_model.assert_called_once_with(ResourceBase)
        base_manager.user_can_copy.assert_called_once_with(instance, user=request.user)

    def test_document_preview_uses_inline_asset_route_and_keeps_archive_download(self):
        from uuid import UUID

        instance = MagicMock()
        instance.pk = 45
        instance.uuid = UUID("b910c6bb-3169-4b44-a388-5ef9748ac48f")
        instance.polymorphic_ctype.model = "document"
        instance.get_real_instance.return_value = SimpleNamespace(
            resource_type="document", subtype="document", name="Synthetic PDF",
            mime_type="application/pdf", extension="pdf", href="/documents/45/link",
        )
        instance.ll_bbox_polygon = None
        instance.group_id = None
        instance.group = None
        instance.owner_id = None
        instance.owner = None
        instance.category_id = None
        instance.category = None
        instance.license_id = None
        instance.license = None
        instance.restriction_code_type_id = None
        instance.restriction_code_type = None
        instance.spatial_representation_type_id = None
        instance.spatial_representation_type = None
        instance.thumbnail_url = None
        instance.thumbnail_path = None
        instance.keywords.all.return_value = []
        instance.tkeywords.all.return_value = []
        instance.regions.all.return_value = []
        request = SimpleNamespace(
            user=SimpleNamespace(is_authenticated=False), query_params={},
            build_absolute_uri=lambda path: f"https://catalog.example{path}",
        )
        archive_url = "https://catalog.example/api/v4/assets/37/download"
        inline_url = "https://catalog.example/api/v4/assets/37/link"
        with (
            patch.object(ResourceView, "_download_urls", return_value=[{
                "url": archive_url, "ajax_safe": False, "default": True,
            }]),
            patch("veogeo_geonode_api_resources.api.v4.views.get_default_asset", return_value=SimpleNamespace(pk=37)),
            patch("veogeo_geonode_api_resources.api.v4.views.permissions_registry.get_perms", return_value=[]),
            patch("veogeo_geonode_api_resources.api.v4.views.resource_manager_registry") as manager_registry,
            patch.object(ResourceView, "_links", return_value=[]),
        ):
            manager_registry.get_for_instance.return_value.user_can_copy.return_value = False
            serialized = ResourceView().serialize(request, instance)

        self.assertEqual(serialized["attributes"]["download-url"], inline_url)
        self.assertEqual(serialized["attributes"]["download-urls"], [{
            "url": archive_url, "ajax_safe": False, "default": True,
        }])

    def test_document_preview_without_asset_falls_back_to_document_href(self):
        request = SimpleNamespace(build_absolute_uri=lambda path: f"https://catalog.example{path}")
        real = SimpleNamespace(href="/documents/45/link")
        with patch("veogeo_geonode_api_resources.api.v4.views.get_default_asset", return_value=None):
            self.assertEqual(ResourceView._document_preview_url(request, real), "/documents/45/link")

    def test_resource_flag_requires_its_specific_permission(self):
        request = SimpleNamespace(user=self.user)
        resource = SimpleNamespace(get_self_resource=lambda: "resource")
        with patch.object(actions.permissions_registry, "user_has_perm", return_value=False) as has_perm:
            with self.assertRaises(PermissionDenied):
                ResourceView._check_metadata_permissions(request, resource, {"is_published": True})
        has_perm.assert_called_once_with(
            self.user, "resource", "publish_resourcebase", include_virtual=True,
        )

    def test_iso_download_has_xml_media_type(self):
        url, handler, kwargs = self.endpoint("resource-iso-metadata", pk=21)
        request = self.factory.get(url, HTTP_ACCEPT="application/xml")
        with patch.object(actions.ResourceView, "_writable_resource", return_value=SimpleNamespace(metadata_xml="<iso/>")):
            response = handler(request, **kwargs)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Content-Type"], "application/xml")
        self.assertEqual(response.content, b"<iso/>")

    def test_configuration_accepts_jsonapi_and_passes_blob_to_manager(self):
        url, handler, kwargs = self.endpoint("geoapp-configuration", pk=21)
        request = self.factory.put(
            url,
            b'{"data":{"id":"21","type":"resource-configurations","attributes":{"configuration":{"widgets":[]}}}}',
            content_type="application/vnd.api+json",
        )
        force_authenticate(request, user=self.user)
        app = MagicMock(pk=21, uuid="b3ea4c86-cd92-4d47-b9d2-24262b57c29a")
        app.get_real_instance.return_value = app
        with (
            patch.object(subtype.ResourceView, "_writable_resource", return_value=app),
            patch.object(subtype.resource_manager_registry, "get_for_instance") as manager,
            patch.object(subtype.transaction, "atomic"),
        ):
            manager.return_value.update.return_value = SimpleNamespace(pk=21, blob={"widgets": []})
            response = handler(request, **kwargs)
            self.assertEqual(response.status_code, 200, response.data)
            self.assertEqual(manager.return_value.update.call_args.kwargs["vals"], {"blob": {"widgets": []}})

    def test_document_blob_has_a_generic_resource_configuration_route(self):
        url, handler, kwargs = self.endpoint("resource-configuration", pk=38)
        request = self.factory.put(url, {"data": {
            "type": "resource-configurations", "id": "38",
            "attributes": {"configuration": {"download": {"enabled": True}}},
        }}, format="json")
        force_authenticate(request, user=self.user)
        document = MagicMock(pk=38, uuid="document-uuid", blob={"old": True})
        document.get_real_instance.return_value = document
        with (
            patch.object(subtype.ResourceView, "_writable_resource", return_value=document),
            patch.object(subtype.resource_manager_registry, "get_for_instance") as manager,
            patch.object(subtype.transaction, "atomic"),
        ):
            manager.return_value.update.return_value = document
            response = handler(request, **kwargs)
        self.assertEqual(response.status_code, 200, response.data)
        manager.return_value.update.assert_called_once_with(
            "document-uuid", instance=document,
            vals={"blob": {"download": {"enabled": True}}}, user=self.user,
            dataset_names_before_changes=[],
        )

    def test_remote_import_does_not_store_or_queue_authentication_payload(self):
        from geonode.upload.handlers.common.remote import BaseRemoteResourceHandler

        class StubSerializer:
            def __init__(self, data):
                self.validated_data = dict(data)

            def is_valid(self, raise_exception=False):
                return True

        class RemoteHandler(BaseRemoteResourceHandler):
            @staticmethod
            def has_serializer(data):
                return StubSerializer

            @staticmethod
            def can_handle(data):
                return True

            def can_do(self, action):
                return action == "upload"

            def get_task_list(self, action=None):
                return ("remote-step",)

        handler_instance = RemoteHandler()
        remote_data = {
            "action": "upload", "url": "https://example.org/private.tif", "title": "Private",
            "type": "cog", "authentication": {
                "type": "basic", "payload": {"username": "worker", "password": "never-queue-this"},
            },
        }
        url, view, kwargs = self.endpoint("importer_upload")
        request = self.factory.post(url, remote_data, format="json")
        force_authenticate(request, user=self.user)

        def extract(data):
            data.pop("authentication")
            return {"action": "upload", "url": data["url"], "auth_config_id": 55}, {}

        with (
            patch.object(imports.Configuration, "load", return_value=SimpleNamespace(read_only=False, maintenance=False)),
            patch.object(imports.orchestrator, "get_serializer", return_value=StubSerializer),
            patch.object(imports.orchestrator, "get_handler", return_value=handler_instance),
            patch.object(handler_instance, "extract_params_from_data", side_effect=extract),
            patch.object(imports, "check_add_remote_resource_perm"),
            patch.object(imports, "is_safe_url", return_value=True),
            patch.object(imports, "UploadLimitValidator"),
            patch.object(imports.proxy_urls_registry, "register_host"),
            patch.object(
                imports.orchestrator,
                "create_execution_request",
                return_value="55f9a329-f7e1-4b09-b506-3aa0eae9d486",
            ) as create,
            patch.object(imports, "_dispatch") as dispatch,
            patch.object(imports.transaction, "atomic"),
            patch.object(imports.transaction, "on_commit") as on_commit,
        ):
            response = view(request, **kwargs)
            self.assertEqual(response.status_code, 202, response.data)
            input_params = create.call_args.kwargs["input_params"]
            self.assertNotIn("authentication", input_params)
            self.assertNotIn("never-queue-this", repr(input_params))
            dispatch.assert_not_called()
            on_commit.call_args.args[0]()
            dispatch.assert_called_once()
            self.assertNotIn("never-queue-this", repr(dispatch.call_args.args))

    def test_grant_translates_profile_id_to_its_backing_group(self):
        resource = SimpleNamespace(owner_id=42, resource_type="dataset", subtype="vector")
        user_model = MagicMock()
        user_model.objects.filter.return_value.in_bulk.return_value = {}
        existing = {"users": {}, "groups": {}, "audiences": {"public": ["view_resourcebase"]}}
        group_scope = MagicMock()
        group_scope.filter.return_value.select_related.return_value.in_bulk.return_value = {
            24: SimpleNamespace(pk=24, group_id=94, group=SimpleNamespace(pk=94, name="research")),
        }
        with (
            patch.object(grants, "get_user_model", return_value=user_model),
            patch.object(grants, "_group_scope", return_value=group_scope),
            patch.object(grants.permissions_registry, "get_perms", return_value=[]),
        ):
            updated = grants._updated_state(resource, existing, {
                "groups": [{"id": "24", "level": "view"}],
            }, self.user, partial=True)
        self.assertIn("view_resourcebase", updated["groups"][94])
        self.assertEqual(updated["audiences"]["public"], ["view_resourcebase"])
        with patch.object(grants, "GroupProfile") as profiles:
            profiles.objects.filter.return_value.values_list.return_value = [(24, 94)]
            payload = grants._execution_permissions(updated)
        self.assertEqual(payload["groups"], {"24": updated["groups"][94]})

    def test_permission_worker_uses_related_group_current_name(self):
        with (
            patch.object(tasks, "ExecutionRequest") as executions,
            patch.object(tasks, "ResourceBase") as resources,
            patch.object(tasks, "GroupProfile") as profiles,
            patch.object(tasks, "resource_manager_registry") as managers,
            patch.object(tasks.transaction, "atomic"),
        ):
            pending = executions.objects.filter.return_value
            pending.filter.return_value.update.return_value = 1
            pending.get.return_value = SimpleNamespace(
                geonode_resource_id=8,
                input_params={"permissions": {"groups": {"24": ["view_resourcebase"]}, "users": {}, "audiences": {}}},
            )
            resource = resources.objects.get.return_value
            resource.get_all_level_info.return_value = {"groups": {}}
            target = profiles.objects.filter.return_value
            target.select_related.return_value.order_by.return_value.select_for_update.return_value.in_bulk.return_value = {
                24: SimpleNamespace(group=SimpleNamespace(pk=94, name="renamed-research")),
            }
            tasks.apply_v4_resource_permissions.run("execution")
            manager = managers.get_for_instance.return_value
            self.assertEqual(
                manager.set_permissions.call_args.kwargs["permissions"]["groups"],
                {"renamed-research": ["view_resourcebase"]},
            )
            profiles.objects.filter.assert_any_call(pk__in={24: ["view_resourcebase"]})
            self.assertEqual(pending.update.call_args.kwargs["status"], executions.STATUS_FINISHED)

    def test_rejects_duplicate_grants_even_with_mixed_identifier_types(self):
        with self.assertRaises(ValidationError):
            grants._grants([{"id": "1", "level": "view"}, {"id": 1, "level": "edit"}])

    def test_collection_rejects_detail_methods(self):
        url, handler, kwargs = self.endpoint("resource-list")
        request = self.factory.delete(url)
        force_authenticate(request, user=self.user)
        self.assertEqual(handler(request, **kwargs).status_code, 405)

    def test_wrapped_bbox_builds_two_intersection_polygons(self):
        boxes = ResourceView._bbox_query("170,-10,-170,10")
        self.assertEqual([poly.srid for _, poly in boxes.children], [4326, 4326])
        self.assertEqual([poly.extent for _, poly in boxes.children], [
            (170.0, -10.0, 180.0, 10.0), (-180.0, -10.0, -170.0, 10.0),
        ])
