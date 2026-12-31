from types import SimpleNamespace
from unittest.mock import MagicMock, patch
from urllib.parse import urlsplit

from django.contrib.auth.models import AnonymousUser
from django.db.models import Q
from django.http import QueryDict
from django.test import SimpleTestCase, override_settings
from django.urls import Resolver404, resolve, reverse
from geonode.base.models import ResourceBase
from geonode.groups import models as group_models
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.test import APIRequestFactory, force_authenticate
from veogeo_geonode_api.query import filter_ids, resource_kind_model_names
from veogeo_geonode_api_catalog.api.v4 import views as catalog
from veogeo_geonode_api_facets.api.v4.views import FacetViewBase
from veogeo_geonode_api_groups.api.v4 import views as groups
from veogeo_geonode_api_harvesting.api.v4.views import HarvesterView, HarvestingSessionView
from veogeo_geonode_api_metadata.api.v4 import views as metadata
from veogeo_geonode_api_metadata.api.v4.views import MetadataOptionsView
from veogeo_geonode_api_resources.api.v4.bulk import ResourceBulkView
from veogeo_geonode_api_resources.api.v4.views import (
    FavoriteListView,
    LinkedResourcesView,
    ResourceView,
)
from veogeo_geonode_api_styles.api.v4 import views as styles
from veogeo_geonode_api_upload_settings.api.v4 import views as upload_settings
from veogeo_geonode_api_users.api.v4.views import UserView


class V4EquivalencesTests(SimpleTestCase):
    def setUp(self):
        self.factory = APIRequestFactory()
        self.user = SimpleNamespace(is_authenticated=True)

    def call(self, method, path, data=None, *, authenticated=True, **headers):
        factory_method = getattr(self.factory, method)
        request = factory_method(path, data, format="json", **headers) if data is not None else factory_method(path, **headers)
        force_authenticate(request, user=self.user if authenticated else AnonymousUser())
        match = resolve(urlsplit(path).path)
        return match.func(request, **match.kwargs)

    @override_settings(
        SITEURL="https://catalog.example/",
        VEOGEO_API_V4_OWS_URL="https://user:pass@ogc.example/ows?access_token=private&other=secret",
        CATALOGUE={"default": {"URL": "/catalogue/csw?api_key=private"}},
        API_LOCKDOWN=True,
    )
    def test_federation_only_announces_public_ows_and_csw_links(self):
        response = self.call("get", "/api/v4/ows-endpoints/", authenticated=False)
        self.assertEqual(response.status_code, 200)
        endpoints = {item["attributes"]["service"]: item["attributes"]["url"] for item in response.data["data"]}
        self.assertEqual(endpoints["OGC:WMS"], "https://ogc.example/ows?service=WMS&request=GetCapabilities&version=1.3.0")
        self.assertEqual(endpoints["OGC:CSW"], "https://catalog.example/catalogue/csw")
        self.assertEqual(set(endpoints), {"OGC:WMS", "OGC:WCS", "OGC:WFS", "OGC:CSW", "WWW:LINK"})

    @override_settings(API_LOCKDOWN=True)
    def test_public_metadata_instance_uses_resource_permission(self):
        request = SimpleNamespace(user=AnonymousUser())
        resource = object()
        visible = MagicMock()
        visible.get.return_value = resource
        with patch.object(metadata, "get_visible_resources", return_value=visible) as permissions, patch.object(
            metadata.permissions_registry, "user_has_perm", return_value=True
        ):
            self.assertIs(metadata._metadata_resource(request, 65), resource)
        permissions.assert_called_once()

    @override_settings(API_LOCKDOWN=True)
    def test_public_styles_keep_visible_dataset_filter(self):
        request = SimpleNamespace(user=AnonymousUser(), _api_v4_visible_dataset_ids={65})
        with patch.object(styles.Style, "objects") as manager:
            queryset = manager.filter.return_value
            styles.StyleView().get_queryset(request)
        queryset.none.assert_not_called()
        manager.filter.assert_called_once()

    @override_settings(API_LOCKDOWN=True)
    def test_public_upload_limits_return_existing_rows(self):
        item = SimpleNamespace(pk="default", slug="default", description="limit", max_size=10, max_size_label="10 B")
        queryset = MagicMock()
        queryset.count.return_value = 1
        queryset.__getitem__.return_value = [item]
        request = SimpleNamespace(
            user=AnonymousUser(), query_params=QueryDict(), resolver_match=None, path="/api/v4/uploads/limits/sizes/",
            build_absolute_uri=lambda path=None: "https://catalog.example" + (path or "/api/v4/uploads/limits/sizes/"),
        )
        with patch.object(upload_settings.SizeLimitView, "model") as model:
            model.objects.all.return_value.order_by.return_value = queryset
            response = upload_settings.SizeLimitView().get(request)
        self.assertEqual(response.data["meta"]["page"]["total"], 1)
        self.assertEqual(response.data["data"][0]["id"], "default")
        queryset.none.assert_not_called()

    def test_anonymous_harvesting_session_projection_has_legacy_brief_fields_only(self):
        instance = SimpleNamespace(
            pk=17, started=None, updated=None, ended=None, total_records_to_process=10,
            records_done=3, status="ready", session_type="harvesting", harvester_id=4,
        )
        public = HarvestingSessionView._serialize(instance)
        admin = HarvestingSessionView._serialize(instance, include_admin_details=True)
        self.assertEqual(public["id"], "17")
        self.assertEqual(set(public["attributes"]), {
            "started", "updated", "ended", "total-records-to-process", "records-done",
        })
        self.assertNotIn("relationships", public)
        self.assertEqual(admin["relationships"]["harvester"]["data"]["id"], "4")

    def test_harvesting_session_sort_maps_legacy_brief_fields_to_jsonapi(self):
        queryset = MagicMock()
        ascending = SimpleNamespace(query_params=QueryDict("sort=started"))
        descending = SimpleNamespace(query_params=QueryDict("sort=-started,-records-done"))
        HarvestingSessionView._order_queryset(ascending, queryset)
        queryset.order_by.assert_called_with("started", "pk")
        HarvestingSessionView._order_queryset(descending, queryset)
        queryset.order_by.assert_called_with("-started", "-records_done", "-pk")
        with self.assertRaises(ValidationError):
            HarvestingSessionView._order_queryset(
                SimpleNamespace(query_params=QueryDict("sort=--started")), queryset
            )

    def test_alternate_and_ids_are_intersected_in_the_queryset(self):
        request = SimpleNamespace(query_params=QueryDict("filter[alternates]=ws%3Aone,ws%3Atwo&filter[ids]=2,7"))
        with patch.object(ResourceView, "get_queryset", return_value=ResourceBase.objects.all()):
            query = ResourceView().filter_queryset(request).query
        sql, params = query.sql_with_params()
        self.assertIn('"alternate" IN', sql)
        self.assertIn('"id" IN', sql)
        self.assertEqual(params, ("ws:one", "ws:two", "dataset", 2, 7))

    def test_resource_type_and_application_type_filters_target_distinct_model_fields(self):
        cases = (
            ("filter[resource-type]=layer", "polymorphic_ctype__model__in", {"dataset"}),
            ("filter[application-type]=geostory", "resource_type", "geostory"),
        )
        for query, lookup, value in cases:
            with self.subTest(query=query):
                queryset = MagicMock()
                request = SimpleNamespace(query_params=QueryDict(query))
                with patch.object(ResourceView, "get_queryset", return_value=queryset):
                    ResourceView().filter_queryset(request)
                queryset.filter.assert_called_once_with(**{lookup: value})

    def test_geoapp_resource_kind_includes_registered_polymorphic_subtypes(self):
        from django.apps import apps
        from geonode.geoapps.models import GeoApp

        class SyntheticGeoApp(GeoApp):
            class Meta:
                app_label = GeoApp._meta.app_label
                abstract = True

        with patch.object(apps, "get_models", return_value=[GeoApp, SyntheticGeoApp]):
            self.assertEqual(resource_kind_model_names("geoapp"), {"geoapp", "syntheticgeoapp"})

        queryset = MagicMock()
        request = SimpleNamespace(query_params=QueryDict("filter%5Bresource-type%5D=geoapp"))
        with patch.object(ResourceView, "get_queryset", return_value=queryset), patch(
            "veogeo_geonode_api_resources.api.v4.views.resource_kind_model_names",
            return_value={"geoapp", "geostory"},
        ):
            ResourceView().filter_queryset(request)
        queryset.filter.assert_called_once_with(polymorphic_ctype__model__in={"geoapp", "geostory"})

        resource = SimpleNamespace(
            polymorphic_ctype=SimpleNamespace(model="syntheticgeoapp", model_class=lambda: SyntheticGeoApp)
        )
        self.assertEqual(ResourceView._kind(resource), "geoapp")

        visible = MagicMock()
        selected = visible.select_related.return_value
        prefetched = selected.prefetch_related.return_value
        request = SimpleNamespace(user=AnonymousUser())
        with patch("veogeo_geonode_api_resources.api.v4.views.get_visible_resources", return_value=visible), patch(
            "veogeo_geonode_api_resources.api.v4.views.resource_kind_model_names",
            return_value={"geoapp", "geostory"},
        ):
            ResourceView(resource_kind="geoapp").get_queryset(request)
        prefetched.filter.assert_called_once_with(polymorphic_ctype__model__in={"geoapp", "geostory"})

    def test_authenticated_collection_filters_reject_foreign_domain_filters(self):
        self.user = SimpleNamespace(is_authenticated=True, is_active=True, is_superuser=True)
        for path in (
            "/api/v4/executions/?filter%5Bbbox%5D=0%2C0%2C1%2C1",
            "/api/v4/harvesters/?filter%5Bresource-type%5D=dataset",
            "/api/v4/management/jobs/?filter%5Bbbox%5D=0%2C0%2C1%2C1",
        ):
            with self.subTest(path=path):
                response = self.call("get", path)
                self.assertEqual(response.status_code, 400)
                self.assertIn("errors", response.data)

    def test_resource_kind_aliases_are_shared_across_related_resource_filters(self):
        from veogeo_geonode_api.query import normalize_resource_kind

        self.assertEqual(normalize_resource_kind(" LAYER "), "dataset")
        self.assertEqual(normalize_resource_kind("service"), "service")
        with self.assertRaises(ValueError):
            normalize_resource_kind("asset")

        request = SimpleNamespace(
            query_params=QueryDict("filter%5Bresource-type%5D=service"),
            user=AnonymousUser(),
        )
        visible = MagicMock()
        filtered = MagicMock()
        visible.filter.return_value = filtered
        with patch("veogeo_geonode_api_users.api.v4.views.get_resources_with_perms", return_value=visible) as lookup:
            self.assertIs(UserView().visible_resources(request), filtered)
        self.assertEqual(lookup.call_args.args[1], {"title_filter": None})
        visible.filter.assert_called_once_with(polymorphic_ctype__model__in={"service"})

    def test_user_counts_keep_services_out_of_the_geoapp_bucket(self):
        user = SimpleNamespace(pk=19)
        rows = [{"owner_id": 19, "polymorphic_ctype__model": "service", "total": 3}]
        resources = MagicMock()
        resources.filter.return_value.values.return_value.annotate.return_value = rows
        with patch.object(UserView, "visible_resources", return_value=resources):
            counts = UserView().counts_by_user(SimpleNamespace(), [user])
        self.assertEqual(counts[19]["all"], 3)
        self.assertEqual(counts[19]["service"], 3)
        self.assertEqual(counts[19]["geoapp"], 0)

    def test_user_counts_only_classify_registered_geoapps_as_geoapps(self):
        user = SimpleNamespace(pk=20)
        rows = [
            {"owner_id": 20, "polymorphic_ctype__model": "dataset", "total": 1},
            {"owner_id": 20, "polymorphic_ctype__model": "geostory", "total": 2},
            {"owner_id": 20, "polymorphic_ctype__model": "customresource", "total": 4},
        ]
        resources = MagicMock()
        resources.filter.return_value.values.return_value.annotate.return_value = rows
        with patch.object(UserView, "visible_resources", return_value=resources), patch(
            "veogeo_geonode_api_users.api.v4.views.resource_kind_model_names",
            return_value={"geoapp", "geostory"},
        ):
            counts = UserView().counts_by_user(SimpleNamespace(), [user])
        self.assertEqual(counts[20]["all"], 7)
        self.assertEqual(counts[20]["dataset"], 1)
        self.assertEqual(counts[20]["geoapp"], 2)

    def test_catalog_resource_count_filter_accepts_service_and_layer_alias(self):
        request = SimpleNamespace(query_params=QueryDict("filter%5Bresource-type%5D=service"), user=AnonymousUser())
        resources = MagicMock()
        type_filtered = resources.filter.return_value
        type_filtered.filter.return_value.values.return_value.annotate.return_value = []
        with patch.object(catalog, "get_resources_with_perms", return_value=resources) as lookup:
            self.assertEqual(catalog.CategoryView().resource_counts(request, [4]), {})
        self.assertEqual(lookup.call_args.args[1], {"title_filter": None})
        resources.filter.assert_called_once_with(polymorphic_ctype__model__in={"service"})
        type_filtered.filter.assert_called_once_with(category__in=[4])

        layer_request = SimpleNamespace(
            query_params=QueryDict("filter%5Bresource-type%5D=layer"), user=AnonymousUser()
        )
        self.assertEqual(catalog._resource_type_filter(layer_request), "dataset")

    def test_linked_resource_collection_applies_common_page_controls(self):
        related_resource = object()
        query = MagicMock()
        query.count.return_value = 2
        query.__getitem__.return_value = [related_resource]
        links = MagicMock()
        links.values.return_value = [8, 9]
        source = SimpleNamespace(get_real_instance=lambda: SimpleNamespace(
            get_linked_resources=lambda *, as_target: links
        ))
        request = SimpleNamespace(
            user=AnonymousUser(),
            query_params=QueryDict("page%5Bnumber%5D=2&page%5Bsize%5D=1&filter%5Bdirection%5D=incoming"),
            path="/api/v4/resources/3/linked-resources/",
            build_absolute_uri=lambda path=None: "https://example.test" + (path or request.path),
        )
        with patch.object(LinkedResourcesView, "_source", return_value=source), patch.object(
            ResourceView, "filter_queryset", return_value=MagicMock(filter=MagicMock(return_value=query))
        ), patch.object(ResourceView, "serialize", return_value={"type": "resources", "id": "9"}):
            response = LinkedResourcesView().get(request, "3")
        self.assertEqual(response.data["meta"]["page"], {"number": 2, "size": 1, "total": 2, "pages": 2})
        self.assertEqual(response.data["data"][0]["id"], "9")
        self.assertIn("page%5Bnumber%5D=1", response.data["links"]["prev"])

    def test_favorites_collection_rejects_redundant_favorite_filter(self):
        request = SimpleNamespace(query_params=QueryDict("filter%5Bfavorite%5D=true"))
        with self.assertRaises(ValidationError):
            FavoriteListView().get(request)

    @override_settings(API_LOCKDOWN=True)
    def test_public_resource_reads_keep_geonode_permission_filter(self):
        request = SimpleNamespace(user=AnonymousUser())
        visible = MagicMock()
        with patch("veogeo_geonode_api_resources.api.v4.views.get_visible_resources", return_value=visible) as permissions:
            ResourceView().get_queryset(request)
        permissions.assert_called_once()
        self.assertIsInstance(permissions.call_args.args[0], type(ResourceBase.objects.all()))
        self.assertIs(permissions.call_args.args[1], request.user)
        self.assertIsNone(permissions.call_args.kwargs["metadata_only"])
        visible.none.assert_not_called()

    def test_service_resources_keep_their_model_kind(self):
        service = SimpleNamespace(polymorphic_ctype=SimpleNamespace(model="service"), resource_type="service")
        self.assertEqual(ResourceView._kind(service), "service")

    def test_facet_queries_forward_only_shared_resource_parameters(self):
        request = SimpleNamespace(
            user=AnonymousUser(),
            query_params=QueryDict(
                "page%5Bnumber%5D=2&lang=es&key=synthetic&topic-contains=rain&include-config=true&"
                "filter%5Bsearch%5D=synthetic"
            ),
        )
        filtered = object()
        visible = object()
        with patch.object(ResourceView, "filter_queryset", return_value=filtered) as resource_filter, patch(
            "veogeo_geonode_api_facets.api.v4.views.get_visible_resources", return_value=visible
        ) as visibility:
            self.assertIs(FacetViewBase._queryset(request), visible)

        forwarded = resource_filter.call_args.args[0]
        self.assertEqual(set(forwarded.query_params), {"page[number]", "filter[search]"})
        self.assertEqual(forwarded.query_params["filter[search]"], "synthetic")
        visibility.assert_called_once_with(queryset=filtered, user=request.user)

    def test_facet_collection_requires_topics_before_applying_resource_filters(self):
        request = SimpleNamespace(
            user=AnonymousUser(), query_params=QueryDict("filter%5Bsearch%5D=synthetic")
        )
        from veogeo_geonode_api_facets.api.v4.views import FacetCollectionView

        with self.assertRaises(ValidationError):
            FacetCollectionView().get(request)

    def test_group_access_filter_rejects_values_outside_model_choices(self):
        request = SimpleNamespace(query_params=QueryDict("filter%5Baccess%5D=imaginary"))
        with patch.object(groups, "_visible_groups", return_value=MagicMock()):
            with self.assertRaises(ValidationError):
                groups._filtered_groups(request)

    def test_harvester_status_filter_rejects_values_outside_model_choices(self):
        request = SimpleNamespace(query_params=QueryDict("filter%5Bstatus%5D=imaginary"))
        with patch.object(HarvesterView, "_admin"):
            with self.assertRaises(ValidationError):
                HarvesterView().get(request)

    @override_settings(API_LOCKDOWN=True)
    def test_public_catalog_reads_are_not_silently_emptied(self):
        request = SimpleNamespace(user=AnonymousUser(), query_params=QueryDict())
        queryset = MagicMock()
        queryset.order_by.return_value.distinct.return_value = queryset
        with patch.object(catalog.CategoryView, "get_queryset", return_value=queryset):
            catalog.CategoryView().filtered_queryset(request)
        queryset.none.assert_not_called()

    def test_catalog_boolean_filter_uses_the_shared_strict_parser(self):
        queryset = MagicMock()
        request = SimpleNamespace(query_params=QueryDict("filter%5Bis-choice%5D=TRUE"))
        with patch.object(catalog.CategoryView, "get_queryset", return_value=queryset):
            catalog.CategoryView().filtered_queryset(request)
        queryset.filter.assert_called_once_with(is_choice=True)

        for value in ("yes", "1", ""):
            request = SimpleNamespace(query_params=QueryDict(f"filter%5Bis-choice%5D={value}"))
            with self.subTest(value=value), patch.object(catalog.CategoryView, "get_queryset", return_value=queryset):
                with self.assertRaises(ValidationError):
                    catalog.CategoryView().filtered_queryset(request)

    def test_catalog_numeric_ids_reject_zero_and_non_ascii_values(self):
        cases = (
            (catalog.ThesaurusKeywordView, "filter%5Bid%5D=0"),
            (catalog.ThesaurusKeywordView, "filter%5Bid%5D=%EF%BC%91"),
            (catalog.RegionView, "filter%5Bparent%5D=-1"),
        )
        for view, query in cases:
            request = SimpleNamespace(query_params=QueryDict(query))
            with self.subTest(query=query), patch.object(
                view, "get_queryset", return_value=MagicMock()
            ):
                with self.assertRaises(ValidationError):
                    view().filtered_queryset(request)

    def test_style_numeric_filter_rejects_zero(self):
        url = reverse("veogeo_styles_v4:style-list")
        request = self.factory.get(url, {"filter[id]": "0"})
        with patch.object(styles, "get_resources_with_perms") as visible, patch.object(
            styles.StyleView, "get_queryset", return_value=MagicMock()
        ):
            visible.return_value.filter.return_value.values_list.return_value = []
            response = styles.StyleView.as_view()(request)
        self.assertEqual(response.status_code, 400)

    def test_public_keywords_follow_visible_resource_tree(self):
        view = catalog.HierarchicalKeywordView()
        view.request = SimpleNamespace(user=AnonymousUser())
        tree = [
            {"href": "used", "tags": [1], "nodes": [{"href": "nested", "tags": [2], "nodes": []}]},
            {"href": "unused", "tags": [], "nodes": []},
        ]
        with patch.object(catalog.HierarchicalKeyword, "resource_keywords_tree", return_value=tree), patch.object(
            catalog.HierarchicalKeyword, "objects"
        ) as manager:
            view.get_queryset()
        self.assertEqual(manager.filter.call_args.kwargs["slug__in"], {"used", "nested"})

    @override_settings(API_LOCKDOWN=True)
    def test_anonymous_owner_collection_uses_visible_resources(self):
        request = SimpleNamespace(user=AnonymousUser(), query_params=QueryDict())
        with patch.object(UserView, "visible_resources", return_value=ResourceBase.objects.all()) as visible:
            UserView().get_queryset(request)
        visible.assert_called_once_with(request)

    def test_bad_id_lists_fail_instead_of_widening_query(self):
        queryset = MagicMock()
        invalid = ("", "0", "-3", "9223372036854775808", "1,,2", "1&filter[ids]=2", ",".join(["1"] * 101))
        for value in invalid:
            with self.subTest(value=value), self.assertRaises(ValidationError):
                filter_ids(queryset, QueryDict(f"filter[ids]={value}"))
        queryset.filter.assert_not_called()

    def test_group_lists_apply_the_correct_id_space(self):
        request = SimpleNamespace(query_params=QueryDict("filter[ids]=4&filter[auth-group-ids]=9"))
        with patch.object(groups, "_visible_groups") as visible:
            groups._filtered_groups(request)
        visible.return_value.filter.assert_called_once_with(pk__in=[4])
        visible.return_value.filter.return_value.filter.assert_called_once_with(group_id__in=[9])

    @override_settings(
        SITEURL="https://catalog.example/",
        STATIC_URL="/static/",
        GROUP_LOGO_URL="/geonode/img/group_logo.png",
    )
    def test_group_reads_fall_back_to_static_url_when_manifest_cannot_resolve_default_logo(self):
        group = SimpleNamespace(logo=None)
        with patch.object(groups, "static", side_effect=ValueError("static storage unavailable")):
            self.assertEqual(
                groups._group_logo_url(group),
                "https://catalog.example/static/geonode/img/group_logo.png",
            )

    @override_settings(
        SITEURL="https://catalog.example/",
        STATIC_URL="/static/",
        GROUP_LOGO_URL="/geonode/img/group_logo.png",
    )
    def test_group_reads_normalize_root_relative_default_logo_before_static(self):
        group = SimpleNamespace(logo=None)
        with patch.object(groups, "static", side_effect=lambda path: f"/static/{path}") as static_url:
            self.assertEqual(
                groups._group_logo_url(group),
                "https://catalog.example/static/geonode/img/group_logo.png",
            )
        static_url.assert_called_once_with("geonode/img/group_logo.png")

    @override_settings(
        SITEURL="https://catalog.example/",
        STATIC_URL="/static/",
        GROUP_LOGO_URL="/static/custom/group_logo.png",
    )
    def test_group_reads_keep_already_prefixed_logo_when_manifest_cannot_resolve_it(self):
        group = SimpleNamespace(logo=None)
        with patch.object(groups, "static", side_effect=ValueError("static storage unavailable")):
            self.assertEqual(
                groups._group_logo_url(group),
                "https://catalog.example/static/custom/group_logo.png",
            )

    @override_settings(
        SITEURL="https://catalog.example/",
        STATIC_URL="/static/",
        GROUP_LOGO_URL="/geonode/img/group_logo.png",
    )
    def test_legacy_group_logo_property_survives_static_storage_failure(self):
        group = SimpleNamespace(logo=None)
        with patch.object(group_models, "static", side_effect=ValueError("static storage unavailable")):
            self.assertEqual(
                group_models.GroupProfile.logo_url.fget(group),
                "https://catalog.example/static/geonode/img/group_logo.png",
            )

    @override_settings(
        SITEURL="https://catalog.example/",
        STATIC_URL="/static/",
        GROUP_LOGO_URL="/geonode/img/group_logo.png",
    )
    def test_legacy_group_logo_property_normalizes_root_relative_default_logo(self):
        group = SimpleNamespace(logo=None)
        with patch.object(group_models, "static", side_effect=lambda path: f"/static/{path}") as static_url:
            self.assertEqual(
                group_models.GroupProfile.logo_url.fget(group),
                "https://catalog.example/static/geonode/img/group_logo.png",
            )
        static_url.assert_called_once_with("geonode/img/group_logo.png")

    def test_group_category_filters_use_canonical_category_identifiers(self):
        for query, expected in (
            ("filter[category]=research", {"categories__slug": "research"}),
            ("filter[category-ids]=3,8", {"categories__pk__in": [3, 8]}),
            ("filter[category-slugs]=research,climate", {"categories__slug__in": ["research", "climate"]}),
        ):
            with self.subTest(query=query), patch.object(groups, "_visible_groups") as visible:
                request = SimpleNamespace(query_params=QueryDict(query))
                groups._filtered_groups(request)
                visible.return_value.filter.assert_called_once_with(**expected)

    def test_group_search_matches_legacy_name_and_title_searches(self):
        request = SimpleNamespace(query_params=QueryDict("filter[search]=water"))
        with patch.object(groups, "_visible_groups") as visible:
            groups._filtered_groups(request)
        visible.return_value.filter.assert_called_once_with(
            Q(title__icontains="water") | Q(slug__icontains="water")
        )

    @override_settings(
        API_LOCKDOWN=False,
        ADMIN_MODERATE_UPLOADS=False,
        RESOURCE_PUBLISHING=False,
        GROUP_PRIVATE_RESOURCES=False,
    )
    def test_group_category_counts_only_include_visible_profiles_and_resources(self):
        request = SimpleNamespace(
            query_params=QueryDict("filter[resource-type]=dataset"),
            user=SimpleNamespace(is_authenticated=True, is_superuser=True),
        )
        group_queryset = MagicMock()
        group_queryset.filter.return_value.values_list.return_value.annotate.return_value = [(4, 2)]
        resource_queryset = MagicMock()
        resource_queryset.values.return_value.annotate.return_value = [{
            "group__groupprofile__categories__pk": 4,
            "polymorphic_ctype__model": "dataset",
            "is_approved": True,
            "is_published": True,
            "count": 3,
        }]
        resource_queryset.filter.return_value = resource_queryset
        with (
            patch.object(catalog.GroupProfile, "objects") as groups_manager,
            patch.object(catalog.ResourceBase, "objects") as resources_manager,
            patch.object(catalog, "get_visible_resources", return_value=resource_queryset),
        ):
            groups_manager.exclude.return_value = group_queryset
            resources_manager.filter.return_value = resource_queryset
            result = catalog.GroupCategoryView().resource_counts(request, [4])
        self.assertEqual(result[4]["group-count"], 2)
        counts = result[4]["resource-counts"]
        self.assertEqual(counts["all"], {"total": 3, "visible": 3, "approved": 3, "published": 3})
        self.assertEqual(counts["dataset"], counts["all"])

    @override_settings(
        API_LOCKDOWN=False,
        ADMIN_MODERATE_UPLOADS=False,
        RESOURCE_PUBLISHING=False,
        GROUP_PRIVATE_RESOURCES=False,
    )
    def test_group_category_counts_roll_geoapp_subtypes_into_geoapp(self):
        request = SimpleNamespace(
            query_params=QueryDict("filter[resource-type]=geoapp"),
            user=SimpleNamespace(is_authenticated=True, is_superuser=True),
        )
        group_queryset = MagicMock()
        group_queryset.filter.return_value.values_list.return_value.annotate.return_value = [(4, 1)]
        resource_queryset = MagicMock()
        resource_queryset.filter.return_value = resource_queryset
        resource_queryset.values.return_value.annotate.return_value = [{
            "group__groupprofile__categories__pk": 4,
            "polymorphic_ctype__model": "geostory",
            "is_approved": True,
            "is_published": True,
            "count": 2,
        }]
        with (
            patch.object(catalog, "resource_kind_model_names", return_value={"geoapp", "dashboard", "geostory"}),
            patch.object(catalog.GroupProfile, "objects") as groups_manager,
            patch.object(catalog.ResourceBase, "objects") as resources_manager,
            patch.object(catalog, "get_visible_resources", return_value=resource_queryset),
        ):
            groups_manager.exclude.return_value = group_queryset
            resources_manager.filter.return_value = resource_queryset
            result = catalog.GroupCategoryView().resource_counts(request, [4])
        resource_queryset.filter.assert_called_once_with(
            polymorphic_ctype__model__in={"geoapp", "dashboard", "geostory"}
        )
        counts = result[4]["resource-counts"]
        self.assertEqual(counts["geoapp"], {"total": 2, "visible": 2, "approved": 2, "published": 2})
        self.assertEqual(counts["geostory"], {"total": 0, "visible": 0, "approved": 0, "published": 0})

    @override_settings(
        API_LOCKDOWN=False,
        ADMIN_MODERATE_UPLOADS=False,
        RESOURCE_PUBLISHING=False,
        GROUP_PRIVATE_RESOURCES=False,
    )
    def test_group_category_counts_keep_services_as_their_own_kind(self):
        request = SimpleNamespace(
            query_params=QueryDict("filter[resource-type]=service"),
            user=SimpleNamespace(is_authenticated=True, is_superuser=True),
        )
        group_queryset = MagicMock()
        group_queryset.filter.return_value.values_list.return_value.annotate.return_value = [(4, 1)]
        resource_queryset = MagicMock()
        resource_queryset.filter.return_value = resource_queryset
        resource_queryset.values.return_value.annotate.return_value = [{
            "group__groupprofile__categories__pk": 4,
            "polymorphic_ctype__model": "service",
            "is_approved": True,
            "is_published": True,
            "count": 5,
        }]
        with (
            patch.object(catalog.GroupProfile, "objects") as groups_manager,
            patch.object(catalog.ResourceBase, "objects") as resources_manager,
            patch.object(catalog, "get_visible_resources", return_value=resource_queryset),
        ):
            groups_manager.exclude.return_value = group_queryset
            resources_manager.filter.return_value = resource_queryset
            result = catalog.GroupCategoryView().resource_counts(request, [4])
        resource_queryset.filter.assert_called_once_with(polymorphic_ctype__model__in={"service"})
        counts = result[4]["resource-counts"]
        self.assertEqual(counts["service"], {"total": 5, "visible": 5, "approved": 5, "published": 5})
        self.assertEqual(counts["geoapp"]["total"], 0)

    def test_contextual_schema_checks_visibility_before_loading_schema(self):
        resource = SimpleNamespace(pk=7, metadata_only=True, polymorphic_ctype=SimpleNamespace(model="dataset"))
        schema = {"properties": {"title": {"type": "string"}}}
        with (
            patch.object(metadata, "get_visible_resources") as visible,
            patch.object(metadata.permissions_registry, "user_has_perm", side_effect=[False, True, True]),
            patch.object(metadata.metadata_manager, "get_schema", return_value=schema) as get_schema,
        ):
            visible.return_value.get.return_value = resource
            hidden = self.call("get", "/api/v4/metadata/instances/7/schema/")
            self.assertEqual(hidden.status_code, 404)
            get_schema.assert_not_called()
            shown = self.call("get", "/api/v4/metadata/instances/7/schema/", HTTP_ACCEPT="application/schema+json")
        self.assertEqual(shown.status_code, 200)
        self.assertEqual(shown.accepted_media_type, "application/schema+json")
        self.assertEqual(shown.data["geonode:resource"]["id"], "7")
        self.assertTrue(shown.data["geonode:resource"]["can-edit"])
        self.assertEqual(shown["Cache-Control"], "private, no-store")
        self.assertNotIn("geonode:resource", schema)

    def test_delete_batch_preflights_all_permissions_before_deletion(self):
        items = [{"type": "resources", "id": str(pk)} for pk in (7, 8)]
        with (
            patch.object(ResourceBulkView, "_check_write_site"),
            patch.object(ResourceBulkView, "_writable_resource", side_effect=[object(), PermissionDenied()]),
            patch.object(ResourceBulkView, "_delete_resource") as delete,
        ):
            response = self.call("delete", "/api/v4/resources/bulk/", {"data": items})
        self.assertEqual(response.status_code, 403)
        delete.assert_not_called()

    def test_all_batch_routes_reject_duplicate_ids_and_query_filters(self):
        for kind in ("resources", "groups", "assets"):
            path = f"/api/v4/{kind}/bulk/"
            item = {"type": kind, "id": "7"}
            with self.subTest(kind=kind):
                self.assertEqual(self.call("patch", path, {"data": [item, item]}).status_code, 400)
                request = self.factory.delete(f"{path}?filter[ids]=7", {"data": [item]}, format="json")
                force_authenticate(request, user=self.user)
                self.assertEqual(resolve(path).func(request).status_code, 400)

    @override_settings(API_LOCKDOWN=False)
    def test_public_schema_describes_installed_collections_and_group_ids(self):
        root = self.call("get", "/api/v4/", authenticated=False)
        self.assertEqual(root.status_code, 200)
        self.assertTrue(root.data["collections"]["groups"].endswith("/api/v4/groups/schema/"))
        response = self.call("get", "/api/v4/groups/schema/", authenticated=False)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["resource"]["properties"]["type"]["const"], "groups")
        self.assertIn("filter[auth-group-ids]", response.data["filters"])
        self.assertIn({"path": "groups/bulk/", "methods": ["POST", "PATCH", "DELETE", "OPTIONS"]}, response.data["routes"])
        self.assertEqual(self.call("get", "/api/v4/uninstalled/schema/", authenticated=False).status_code, 404)
        with self.assertRaises(Resolver404):
            resolve("/api/v4/schema/groups/")
        metadata_contract = self.call("get", "/api/v4/metadata/schema/", authenticated=False)
        self.assertEqual(metadata_contract.status_code, 200)
        self.assertEqual(metadata_contract.data["collection"], "metadata")
        with patch.object(metadata.metadata_manager, "get_schema", return_value={"type": "object"}) as get_schema:
            form = self.call("get", "/api/v4/metadata/form-schema/?lang=es", authenticated=False)
        self.assertEqual(form.status_code, 200)
        self.assertEqual(form.data["type"], "object")
        get_schema.assert_called_once_with("es")
        discovery = self.call("get", "/api/v4/metadata/", authenticated=False)
        self.assertTrue(discovery.data["schema"].endswith("/api/v4/metadata/form-schema/"))

    def test_bulk_map_creation_validates_all_items_before_enqueuing(self):
        self.user.username = "creator"
        good = {"type": "resources", "attributes": {"title": "Maps"}}
        malformed = {"type": "resources", "attributes": {"title": ""}}
        with (
            patch.object(ResourceBulkView, "_create_permission"),
            patch.object(ResourceBulkView, "_enqueue_map") as enqueue,
        ):
            response = self.call("post", "/api/v4/maps/bulk/", {"data": [good, malformed]})
            self.assertEqual(response.status_code, 400, response.data)
            enqueue.assert_not_called()

    def test_attribute_statistics_require_dataset_owner_or_administrator(self):
        from veogeo_geonode_api_resources.api.v4 import actions

        self.user.pk = 16
        self.user.is_superuser = False
        row = SimpleNamespace(pk=43, attribute="height", count=10, last_stats_updated=None)
        for name in (
            "description", "attribute_label", "attribute_type", "visible", "display_order", "featureinfo_type",
            "min", "max", "average", "median", "stddev", "sum", "unique_values",
        ):
            setattr(row, name, None)
        fields = MagicMock()
        fields.order_by.return_value.filter.return_value = [row]
        dataset = SimpleNamespace(owner_id=15, get_self_resource=lambda: None, attributes=fields)
        path = "/api/v4/datasets/10/attributes/"
        match = resolve(path)
        with (
            patch.object(ResourceView, "_writable_resource", return_value=SimpleNamespace(get_real_instance=lambda: dataset)),
            patch.object(actions.permissions_registry, "user_has_perm", return_value=False),
        ):
            regular = self.call("get", path)
            self.assertNotIn("statistics", regular.data["data"][0]["attributes"])
            request = self.factory.get(path, {"include": "statistics"})
            force_authenticate(request, user=self.user)
            self.assertEqual(match.func(request, **match.kwargs).status_code, 403)
            dataset.owner_id = self.user.pk
            request = self.factory.get(path, {"include": "statistics"})
            force_authenticate(request, user=self.user)
            result = match.func(request, **match.kwargs)
            self.assertEqual(result.data["data"][0]["attributes"]["statistics"]["count"], 10)

    def test_metadata_options_accept_canonical_search_and_select2_alias(self):
        with patch.object(MetadataOptionsView, "_options", return_value=(0, [])) as options:
            canonical = self.call(
                "get", "/api/v4/metadata/options/users/?filter%5Bsearch%5D=ana", authenticated=False,
            )
            self.assertEqual(canonical.status_code, 200)
            self.assertEqual(options.call_args.args[2], "ana")
            alias = self.call("get", "/api/v4/metadata/options/users/?q=ana", authenticated=False)
            self.assertEqual(alias.status_code, 200)
            self.assertEqual(options.call_args.args[2], "ana")
            conflict = self.call(
                "get", "/api/v4/metadata/options/users/?q=ana&filter%5Bsearch%5D=map", authenticated=False,
            )
        self.assertEqual(conflict.status_code, 400)
