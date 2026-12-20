from types import SimpleNamespace
from unittest.mock import patch

from django.test import SimpleTestCase, override_settings

from geonoxt.gsxt_rest import _style_resource_extra_headers, _upstream_request


@override_settings(
    OGC_SERVER={
        "default": {
            "LOCATION": "http://geoserver/geoserver",
            "REST_LOCATION": "http://geoserver/geoserver/rest",
            "TIMEOUT": 1,
        }
    },
    GEOSERVER_ADMIN_USER="test-user",
    GEOSERVER_ADMIN_PASSWORD="test-password",
)
class StyleResourceAcceptTests(SimpleTestCase):
    def test_raw_sld_get_overrides_browser_json_accept_header(self):
        request = SimpleNamespace(
            content_type=None,
            headers={"Accept": "application/json, text/plain, */*", "Authorization": "Bearer test-token"},
        )

        with patch("geonoxt.gsxt_rest.requests.request") as upstream_request:
            _upstream_request(
                "GET",
                "rest/workspaces/geonode/styles/roads.sld",
                request=request,
                extra_headers=_style_resource_extra_headers(
                    "GET", "rest/workspaces/geonode/styles/roads.sld"
                ),
            )

        self.assertEqual(upstream_request.call_args.kwargs["headers"]["Accept"], "*/*")

    def test_other_style_requests_keep_their_existing_accept_header(self):
        request = SimpleNamespace(
            content_type=None,
            headers={"Accept": "application/json, text/plain, */*", "Authorization": "Bearer test-token"},
        )

        with patch("geonoxt.gsxt_rest.requests.request") as upstream_request:
            _upstream_request(
                "GET",
                "rest/workspaces/geonode/styles/roads.json",
                request=request,
                extra_headers=_style_resource_extra_headers(
                    "GET", "rest/workspaces/geonode/styles/roads.json"
                ),
            )

        self.assertEqual(
            upstream_request.call_args.kwargs["headers"]["Accept"],
            "application/json, text/plain, */*",
        )

class GeoServerBearerForwardingTests(SimpleTestCase):
    @override_settings(OGC_SERVER={"default": {"LOCATION": "http://geoserver/geoserver", "TIMEOUT": 1}})
    def test_forwards_bearer_without_basic_credentials(self):
        request = SimpleNamespace(content_type=None, headers={"Authorization": "Bearer test-token"})
        with patch("geonoxt.gsxt_rest.requests.request") as upstream:
            _upstream_request("GET", "rest/styles.json", request=request)
        self.assertEqual(upstream.call_args.kwargs["headers"]["Authorization"], "Bearer test-token")
        self.assertNotIn("auth", upstream.call_args.kwargs)

    @override_settings(OGC_SERVER={"default": {"LOCATION": "http://geoserver/geoserver", "TIMEOUT": 1}})
    def test_missing_identity_does_not_send_upstream_request(self):
        with patch("geonoxt.gsxt_rest.requests.request") as upstream:
            response = _upstream_request("GET", "rest/styles.json")
        self.assertEqual(response.status_code, 401)
        upstream.assert_not_called()
