"""Serve public static assets directly from the Cloud Run GCSFuse mount."""

from __future__ import annotations

import mimetypes
import posixpath
from email.utils import parsedate_to_datetime
from pathlib import Path
from urllib.parse import unquote

from django.conf import settings
from django.http import FileResponse, Http404, HttpResponse, HttpResponseNotAllowed
from django.utils._os import safe_join
from django.utils.http import http_date


def serve_cloud_static(request, path):
    """Open a collected static file at request time, bypassing WhiteNoise's index.

    WhiteNoise builds an in-memory file index at application startup. With a
    GCSFuse-backed ``STATIC_ROOT``, that index can miss objects that are already
    in the bucket. This view performs a safe filesystem open against the mount
    for each request. It is enabled only for the Cloud Run profile; VM keeps
    serving ``/static/`` through its existing Nginx alias.
    """
    if request.method not in {"GET", "HEAD"}:
        return HttpResponseNotAllowed(["GET", "HEAD"])

    relative_path = str(path).replace("\\", "/")
    for _ in range(8):
        decoded_path = unquote(relative_path).replace("\\", "/")
        if decoded_path == relative_path:
            break
        relative_path = decoded_path
    else:
        raise Http404

    normalized = posixpath.normpath(relative_path)
    if (
        normalized != relative_path
        or normalized in {"", ".", ".."}
        or normalized.startswith(("../", "/"))
        or "\x00" in normalized
    ):
        raise Http404

    try:
        static_root = Path(settings.STATIC_ROOT).resolve()
        candidate = Path(safe_join(str(static_root), normalized))
        resolved = candidate.resolve(strict=True)
        if not resolved.is_relative_to(static_root) or not resolved.is_file():
            raise Http404
        stat = resolved.stat()
    except Http404:
        raise
    except (OSError, ValueError, TypeError) as exc:
        raise Http404 from exc

    etag = f'"{stat.st_size:x}-{stat.st_mtime_ns:x}"'
    content_type = mimetypes.guess_type(normalized)[0] or "application/octet-stream"
    headers = {
        "Cache-Control": "public, max-age=3600",
        "ETag": etag,
        "Last-Modified": http_date(stat.st_mtime),
        "X-Content-Type-Options": "nosniff",
    }

    if_none_match = request.headers.get("If-None-Match")
    if if_none_match:
        validators = {value.strip().removeprefix("W/") for value in if_none_match.split(",")}
        is_not_modified = "*" in validators or etag in validators
    else:
        is_not_modified = False
        if_modified_since = request.headers.get("If-Modified-Since")
        if if_modified_since:
            try:
                is_not_modified = parsedate_to_datetime(if_modified_since).timestamp() >= stat.st_mtime
            except (TypeError, ValueError, OverflowError):
                pass

    if is_not_modified:
        return HttpResponse(status=304, headers=headers)

    if request.method == "HEAD":
        response = HttpResponse(status=200, content_type=content_type, headers=headers)
        response["Content-Length"] = stat.st_size
        return response

    try:
        static_file = resolved.open("rb")
    except OSError as exc:
        raise Http404 from exc

    response = FileResponse(static_file, content_type=content_type, headers=headers)
    response["Content-Disposition"] = "inline"
    return response
