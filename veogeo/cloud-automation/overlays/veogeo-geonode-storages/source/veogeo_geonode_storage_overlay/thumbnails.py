from __future__ import annotations

import hashlib
import mimetypes
from pathlib import PurePosixPath
from urllib.parse import unquote, urlsplit

from django.conf import settings
from django.urls import reverse

from veogeo_geonode_storages import StorageRef

from .location import from_location


def thumbnail_ref(resource) -> StorageRef | None:
    """Resolve managed and legacy local thumbnail references safely."""
    value = getattr(resource, "thumbnail_path", None)
    if value:
        try:
            if isinstance(value, str) and value.startswith("storage://"):
                return StorageRef.from_value(value)
            if isinstance(value, str) and value.startswith("/"):
                return from_location(value, default_storage="media")
            return StorageRef("media", value.replace("\\", "/"))
        except (TypeError, ValueError):
            return None

    # Older records may only have the generated URL and Thumbnail link.
    candidates = [getattr(resource, "thumbnail_url", None)]
    links = getattr(resource, "link_set", None)
    if links is not None:
        candidates.extend(links.filter(name="Thumbnail").values_list("url", flat=True))
    media_path = urlsplit(settings.MEDIA_URL).path or settings.MEDIA_URL
    media_prefix = "/" + media_path.strip("/") + "/"
    for value in candidates:
        if not value:
            continue
        try:
            parsed = urlsplit(value)
            path = unquote(parsed.path)
            if not path.startswith(media_prefix):
                continue
            name = path[len(media_prefix) :]
            if name:
                return StorageRef("media", name)
        except (TypeError, ValueError):
            continue
    return None


def thumbnail_endpoint(resource, request=None) -> str:
    """Return a stable GeoNoXT URL; it never contains storage credentials."""
    path = reverse("geonoxt_resource_thumbnail", kwargs={"resource_id": resource.pk})
    ref = thumbnail_ref(resource)
    if ref:
        version = hashlib.sha256(ref.as_uri().encode("utf-8")).hexdigest()[:16]
        path = f"{path}?v={version}"
    return request.build_absolute_uri(path) if request else path


def thumbnail_content_type(ref: StorageRef) -> str:
    return mimetypes.guess_type(PurePosixPath(ref.name).name)[0] or "application/octet-stream"
