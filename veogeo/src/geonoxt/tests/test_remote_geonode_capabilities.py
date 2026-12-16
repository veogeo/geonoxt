"""Regression tests for advertised GeoNode WMS endpoints."""

from unittest.mock import sentinel, patch

from django.test import SimpleTestCase

from geonode.services.serviceprocessors.wms import GeoNodeServiceHandler


class GeoNodeCapabilitiesTests(SimpleTestCase):
    def test_advertised_endpoint_returns_cached_capabilities(self):
        handler = object.__new__(GeoNodeServiceHandler)
        handler.kwargs = {}
        with patch.object(
            GeoNodeServiceHandler,
            "ows_endpoint",
            return_value="https://example.org/gs/ows?SERVICE=WMS&REQUEST=GetCapabilities&VERSION=1.3.0&token=value",
        ) as endpoint, patch(
            "geonode.services.serviceprocessors.wms.WebMapService", return_value=(sentinel.url, sentinel.capabilities)
        ) as capabilities:
            self.assertIs(handler.parsed_service, sentinel.capabilities)
            self.assertIs(handler.parsed_service, sentinel.capabilities)
        endpoint.assert_called_once()
        capabilities.assert_called_once_with("https://example.org/gs/ows?token=value", version="1.3.0", auth=None)
