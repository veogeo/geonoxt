from django.contrib.gis.geos import GEOSGeometry
from django.test import SimpleTestCase

from geonoxt.geoserver.acl_rules import Noxt_ACLRule


class ACLGeometryTests(SimpleTestCase):
    def test_polygon_and_multipolygon_are_sent_as_multipolygon(self):
        polygon = "POLYGON ((-99 19, -98 19, -98 20, -99 19))"
        multi = "MULTIPOLYGON (((-99 19, -98 19, -98 20, -99 19)))"
        for wkt in (polygon, multi):
            area = Noxt_ACLRule(True, geo_limit=wkt).fields["limits"]["allowedArea"]["wkt"]
            self.assertEqual(GEOSGeometry(area).geom_type, "MultiPolygon")
            self.assertTrue(GEOSGeometry(area).equals(GEOSGeometry(polygon)))

    def test_invalid_or_nonpolygon_limits_fail_closed(self):
        for wkt in ("POINT (0 0)", "POLYGON EMPTY", "POLYGON ((0 0, 1 1, 0 1, 1 0, 0 0))"):
            with self.assertRaises(ValueError):
                Noxt_ACLRule(True, geo_limit=wkt)

    def test_projected_polygon_is_transformed_to_wgs84(self):
        polygon = GEOSGeometry("SRID=3857;POLYGON ((0 0, 1000 0, 1000 1000, 0 0))")
        area = Noxt_ACLRule(True, geo_limit=polygon.wkt if polygon.srid is None else polygon.ewkt).fields
        geometry = GEOSGeometry(area["limits"]["allowedArea"]["wkt"])
        self.assertEqual(geometry.geom_type, "MultiPolygon")
        self.assertLess(geometry.extent[2], 1)
