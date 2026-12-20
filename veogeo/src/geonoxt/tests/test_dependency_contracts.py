"""Check the pinned Django compatibility overrides and active integrations."""
from importlib import import_module, metadata

from django.contrib.auth import get_user_model
from django.test import SimpleTestCase
from packaging.requirements import Requirement
from packaging.version import Version
from dynamic_rest.serializers import DynamicModelSerializer


class DependencyContractTests(SimpleTestCase):
    def test_declared_django_range(self):
        django = Version(metadata.version("Django"))
        for name in ("django-geonode-mapstore-client", "geonode-dynamic-rest", "geonode-pinax-notifications"):
            requirements = [Requirement(r) for r in metadata.requires(name) or []]
            django_requirements = [r for r in requirements if r.name.lower() == "django"]
            self.assertTrue(django_requirements, name)
            self.assertTrue(all(django in r.specifier for r in django_requirements), name)
            self.assertFalse(any(Version("6.2") in r.specifier for r in django_requirements), name)

    def test_dynamic_rest_serializes_a_user(self):
        class UserSerializer(DynamicModelSerializer):
            class Meta:
                model = get_user_model()
                fields = ("username",)

        self.assertEqual(UserSerializer(get_user_model()(username="audit")).data["username"], "audit")

    def test_notification_models_import(self):
        self.assertIsNotNone(import_module("pinax.notifications.models"))
