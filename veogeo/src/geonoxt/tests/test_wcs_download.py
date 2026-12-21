import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

import requests

from geonoxt import wcs_download as wcs


def response(status=200, chunks=(b"tiff",), content_type="image/tiff"):
    obj = MagicMock()
    obj.__enter__.return_value = obj
    obj.status_code = status
    obj.headers = {"Content-Type": content_type}
    obj.iter_content.return_value = iter(chunks)
    return obj


class CoverageDownloadTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.path = Path(self.directory.name) / "coverage.tif"

    @patch.object(wcs.time, "sleep")
    @patch.object(wcs.requests, "get")
    def test_cold_timeout_retries_and_preserves_authorization(self, get, sleep):
        get.side_effect = [requests.Timeout(), response()]
        wcs.download_coverage("https://own.example", {"request": "GetCoverage"}, "Bearer test", self.path)
        self.assertEqual(self.path.read_bytes(), b"tiff")
        self.assertEqual(get.call_count, 2)
        self.assertGreaterEqual(get.call_args.kwargs["timeout"][1], 90)
        self.assertEqual(get.call_args.kwargs["headers"], {"Authorization": "Bearer test"})
        self.assertFalse(get.call_args.kwargs["allow_redirects"])
        sleep.assert_called_once_with(2)

    @patch.object(wcs.time, "sleep")
    @patch.object(wcs.requests, "get")
    def test_transient_status_retries_once(self, get, sleep):
        get.side_effect = [response(503), response()]
        wcs.download_coverage("https://own.example", {}, "Bearer test", self.path)
        self.assertEqual(get.call_count, 2)
        self.assertEqual(self.path.read_bytes(), b"tiff")

    @patch.object(wcs.requests, "get")
    def test_forbidden_and_non_tiff_do_not_retry(self, get):
        for item in (response(403), response(200, content_type="application/xml")):
            get.reset_mock()
            get.return_value = item
            with self.assertRaises(ValueError):
                wcs.download_coverage("https://own.example", {}, "Bearer test", self.path)
            self.assertEqual(get.call_count, 1)

    @patch.object(wcs, "MAX_SOURCE_BYTES", 3)
    @patch.object(wcs.requests, "get")
    def test_size_limit_is_not_retried(self, get):
        get.return_value = response(chunks=(b"four",))
        with self.assertRaises(ValueError):
            wcs.download_coverage("https://own.example", {}, "Bearer test", self.path)
        self.assertEqual(get.call_count, 1)

    @patch.object(wcs.time, "sleep")
    @patch.object(wcs.requests, "get")
    def test_partial_download_is_replaced(self, get, sleep):
        def broken():
            yield b"partial"
            raise requests.ConnectionError()
        get.side_effect = [response(chunks=broken()), response(chunks=(b"complete",))]
        wcs.download_coverage("https://own.example", {}, "Bearer test", self.path)
        self.assertEqual(self.path.read_bytes(), b"complete")

    @patch.object(wcs.time, "sleep")
    @patch.object(wcs.requests, "get")
    def test_repeated_failure_is_bounded(self, get, sleep):
        get.side_effect = requests.Timeout()
        with self.assertRaises(requests.Timeout):
            wcs.download_coverage("https://own.example", {}, "Bearer test", self.path)
        self.assertEqual(get.call_count, 2)
