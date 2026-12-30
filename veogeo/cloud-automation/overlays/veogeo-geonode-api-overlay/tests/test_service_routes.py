from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from django.apps import apps
from django.test import SimpleTestCase, override_settings
from django.urls import resolve, reverse
from rest_framework.test import APIRequestFactory, force_authenticate
from veogeo_geonode_api_executions.api.v4 import views as executions
from veogeo_geonode_api_identity.api.v4 import service


class IdentityServiceTests(SimpleTestCase):
    @override_settings(VEOGEO_API_V4_IDENTITY_SERVICE_KEY="test-service-key")
    def test_token_info_requires_service_authority(self):
        url = reverse("veogeo_identity_v4:service-token-info")
        request = APIRequestFactory().post(url, {"token": "test-value"}, format="json")
        response = resolve(url).func(request)
        self.assertIn(response.status_code, (401, 403))
        self.assertEqual(response["Cache-Control"], "no-store")

    @override_settings(VEOGEO_API_V4_IDENTITY_SERVICE_KEY="test-service-key")
    def test_inactive_token_does_not_echo_token(self):
        url = reverse("veogeo_identity_v4:service-token-info")
        request = APIRequestFactory().post(
            url, {"token": "test-value"}, format="json", HTTP_X_GEONODE_IDENTITY_KEY="test-service-key",
        )
        model = MagicMock()
        model.objects.select_related.return_value.filter.return_value.first.return_value = None
        with patch.object(service, "get_access_token_model", return_value=model):
            response = resolve(url).func(request)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data, {"active": False})
        self.assertEqual(response["Cache-Control"], "no-store")

    @override_settings(VEOGEO_API_V4_IDENTITY_SERVICE_KEY="test-service-key")
    def test_identity_collection_uses_common_page_parameters_and_keeps_page_alias(self):
        url = reverse("veogeo_identity_v4:service-users")
        queryset = MagicMock()
        queryset.__getitem__.return_value = []
        manager = MagicMock()
        manager.filter.return_value.order_by.return_value.prefetch_related.return_value = queryset
        model = SimpleNamespace(objects=manager)
        with patch.object(service, "get_user_model", return_value=model):
            request = APIRequestFactory().get(
                url, {"page[number]": 2, "page[size]": 3}, HTTP_X_GEONODE_IDENTITY_KEY="test-service-key",
            )
            response = resolve(url).func(request)
            self.assertEqual(response.status_code, 200)
            queryset.__getitem__.assert_called_once_with(slice(3, 6))

            queryset.__getitem__.reset_mock()
            request = APIRequestFactory().get(
                url, {"page": 2}, HTTP_X_GEONODE_IDENTITY_KEY="test-service-key",
            )
            response = resolve(url).func(request)
            self.assertEqual(response.status_code, 200)
            queryset.__getitem__.assert_called_once_with(slice(100, 200))


class ExecutionServiceTests(SimpleTestCase):
    def test_execution_collection_filters_multiple_actions_and_accepts_client_sort(self):
        url = reverse("veogeo_executions_v4:execution-list")
        queryset = MagicMock()
        queryset.order_by.return_value = queryset
        queryset.filter.return_value = queryset
        queryset.count.return_value = 0
        queryset.__getitem__.return_value = []
        user = SimpleNamespace(is_authenticated=True, pk=7)
        request = APIRequestFactory().get(url, {
            "filter[action]": "replace,upsert",
            "filter[resource]": "42",
            "sort": "-created",
        })
        force_authenticate(request, user=user)

        with patch.object(executions.ExecutionRequest.objects, "filter", return_value=queryset) as base_query:
            response = executions.ExecutionListView.as_view()(request)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["data"], [])
        base_query.assert_called_once_with(user=user)
        queryset.filter.assert_any_call(geonode_resource_id=42)
        queryset.filter.assert_any_call(action__in=["replace", "upsert"])
        queryset.order_by.assert_called_once_with("-created", "exec_id")

    def test_execution_resource_filter_requires_a_positive_ascii_id(self):
        url = reverse("veogeo_executions_v4:execution-list")
        user = SimpleNamespace(is_authenticated=True, pk=7)
        for value in ("0", "-1", "１２"):
            request = APIRequestFactory().get(url, {"filter[resource]": value})
            force_authenticate(request, user=user)
            with self.subTest(value=value):
                with patch.object(executions.ExecutionRequest.objects, "filter") as base_query:
                    response = executions.ExecutionListView.as_view()(request)
                self.assertEqual(response.status_code, 400)
                base_query.assert_not_called()


class OperationsTests(SimpleTestCase):
    def setUp(self):
        if not apps.is_installed("veogeo_geonode_api_operations"):
            self.skipTest("Optional operations plugin is not installed.")
        self.factory = APIRequestFactory()

    @override_settings(VEOGEO_API_V4_OPERATIONS={"check": {"command": "check", "kwargs": {"verbosity": 0}}})
    def test_operation_discovery_hides_arguments(self):
        url = reverse("veogeo_operations_v4:commands")
        request = self.factory.get(url)
        force_authenticate(request, user=SimpleNamespace(is_authenticated=True, is_active=True, is_superuser=True))
        response = resolve(url).func(request)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["data"], [{
            "type": "management-commands", "id": "check", "attributes": {"label": "check"},
        }])

    def test_staff_without_superuser_access_are_denied(self):
        url = reverse("veogeo_operations_v4:commands")
        request = self.factory.get(url)
        force_authenticate(request, user=SimpleNamespace(
            is_authenticated=True, is_active=True, is_superuser=False, is_staff=True,
        ))
        self.assertEqual(resolve(url).func(request).status_code, 403)
