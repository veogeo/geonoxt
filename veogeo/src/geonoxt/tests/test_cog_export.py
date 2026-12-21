from types import SimpleNamespace
from unittest.mock import patch

from django.test import SimpleTestCase
from rest_framework.test import APIRequestFactory, force_authenticate

from geonoxt.cog_export import DatasetCOGExportView, coverage_parameters


class COGExportTests(SimpleTestCase):
    def test_view_parameters_are_bounded(self):
        dataset = SimpleNamespace(typename="ws:coverage")
        query = {"bbox": "-1,-2,3,4", "crs": "EPSG:4326", "outputCrs": "EPSG:3857", "width": "512"}
        params = coverage_parameters(dataset, query)
        self.assertEqual(params["coverageId"], "ws:coverage")
        self.assertEqual(params["outputCrs"], "EPSG:3857")
        self.assertEqual(params["scaleSize"], "i(512),j(1024)")
        for change in ({"width": "99999"}, {"bbox": "nan,0,1,2"}, {"crs": "file:///etc/passwd"},
                       {"bbox": "1,2,0,0"}, {"outputCrs": "https://example.org"}):
            with self.assertRaises(ValueError):
                coverage_parameters(dataset, {**query, **change})

    @patch("geonoxt.cog_export._has_permission", return_value=False)
    @patch("geonoxt.cog_export.Dataset.objects.get")
    def test_download_denied_before_wcs(self, get_dataset, permission):
        get_dataset.return_value = SimpleNamespace(pk=42)
        request = APIRequestFactory().get("/gsxt/datasets/42/cog")
        force_authenticate(request, user=SimpleNamespace(is_authenticated=True))
        with self.settings(NOXT_GEOSERVER_CLOUD_ENABLED=True):
            response = DatasetCOGExportView.as_view()(request, dataset_id=42)
        self.assertEqual(response.status_code, 403)
