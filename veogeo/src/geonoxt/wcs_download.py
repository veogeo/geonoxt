"""Bounded downloads of permission-checked, read-only WCS coverages."""

import time

import requests

MAX_SOURCE_BYTES = 128 * 1024 * 1024
READ_TIMEOUT = 120
DOWNLOAD_BUDGET = 260
TRANSIENT_STATUSES = {502, 503, 504}


class TransientCoverageError(RuntimeError):
    """The coverage service is temporarily unavailable."""


def download_coverage(location, params, authorization, destination):
    """Download a TIFF, retrying a transient GET failure at most once."""
    deadline = time.monotonic() + DOWNLOAD_BUDGET
    for attempt in range(2):
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise TransientCoverageError("WCS download budget exceeded.")
        try:
            with requests.get(
                location.rstrip("/") + "/wcs", params=params,
                headers={"Authorization": authorization}, stream=True,
                timeout=(min(10, remaining), min(READ_TIMEOUT, remaining)),
                allow_redirects=False,
            ) as upstream:
                if upstream.status_code in TRANSIENT_STATUSES:
                    raise TransientCoverageError("WCS returned " + str(upstream.status_code))
                if upstream.status_code != 200 or "tiff" not in upstream.headers.get("Content-Type", "").lower():
                    raise ValueError("GeoServer did not return a TIFF coverage.")
                total = 0
                with destination.open("wb") as stream:
                    for chunk in upstream.iter_content(1024 * 1024):
                        if time.monotonic() >= deadline:
                            raise TransientCoverageError("WCS download budget exceeded.")
                        total += len(chunk)
                        if total > MAX_SOURCE_BYTES:
                            raise ValueError("Coverage exceeds the export limit.")
                        stream.write(chunk)
            return
        except (requests.ConnectionError, requests.Timeout,
                requests.exceptions.ChunkedEncodingError, TransientCoverageError):
            if attempt == 1 or time.monotonic() + 2 >= deadline:
                raise
        time.sleep(2)
