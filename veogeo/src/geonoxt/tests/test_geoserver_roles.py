from unittest import TestCase

from geonoxt.roles import GEOSERVER_ADMIN, geoserver_roles


class GeoServerRoleTests(TestCase):
    def test_only_superusers_receive_administrator_role(self):
        groups = ["admin", GEOSERVER_ADMIN, "ROLE_ADMINISTRATOR", "private_readers", "team"]
        ordinary = geoserver_roles(groups, False)
        self.assertEqual(ordinary, ["private_readers", "team", "authenticated"])
        self.assertEqual(geoserver_roles(groups, True), ordinary + [GEOSERVER_ADMIN])

    def test_preserves_groups_without_duplicates(self):
        self.assertEqual(geoserver_roles(["authenticated", "team", "team"], False), ["authenticated", "team"])

    def test_reserved_names_are_case_insensitive(self):
        self.assertEqual(geoserver_roles(["ADMIN", GEOSERVER_ADMIN.upper(), "role_administrator"], False),
                         ["authenticated"])
