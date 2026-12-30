from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from django.apps import apps
from django.test import SimpleTestCase, override_settings
from django.urls import resolve, reverse
from rest_framework.test import APIRequestFactory, force_authenticate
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
