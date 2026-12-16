"""Permission-aware delivery for GeoNode thumbnails in Django storage."""

import mimetypes
from urllib.parse import unquote, urlsplit

from django.conf import settings
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404
from django.views.decorators.http import require_safe

from geonode.base.models import ResourceBase
from geonode.security.registry import permissions_registry
from veogeo_geonode_storages import (
    InvalidStorageRef,
    StorageObjectNotFound,
    StorageRef,
    storage_access,
)


@require_safe
def uploaded_media(request, path):
    """Serve only a resource thumbnail visible to the requesting user.

    The public ``/uploaded/`` URL is retained, but raw filesystem access would
    bypass GeoNode permissions for private resources. Only files registered as
    a ResourceBase thumbnail are eligible for this route; dataset/document
    assets continue through GeoNode's permission-checked asset download views.
    """
    resource = get_object_or_404(ResourceBase, thumbnail_path=path)
    return _serve_thumbnail(request, resource, path)


@require_safe
def resource_thumbnail(request, resource_id):
    """Serve the permission-checked thumbnail for a GeoNode resource ID."""
    resource = get_object_or_404(ResourceBase, pk=resource_id)
    if not resource.thumbnail_path:
        raise Http404
    return _serve_thumbnail(request, resource, resource.thumbnail_path)


def _serve_thumbnail(request, resource, path):
    if not permissions_registry.user_has_perm(
        request.user,
        resource,
        "view_resourcebase",
    ):
        # Avoid confirming the existence of a private resource by its URL.
        raise Http404

    try:
        storage_name = _thumbnail_storage_name(path)
        media_file = storage_access.open(StorageRef("media", storage_name), "rb")
    except (InvalidStorageRef, StorageObjectNotFound, ValueError) as exc:
        raise Http404 from exc

    response = FileResponse(
        media_file,
        content_type=mimetypes.guess_type(storage_name)[0] or "application/octet-stream",
    )
    # These files can belong to private resources; shared browser/proxy caches
    # must not retain them after permissions change or a user signs out.
    response["Cache-Control"] = "private, no-store"
    return response


def _thumbnail_storage_name(path):
    """Resolve legacy thumbnail paths to a safe object under ``thumbs/``.

    Older GeoNode rows can store a filesystem path or a storage URL rather
    than the relative object name returned by Django Storage. Keep the
    thumbnail directory as the trust boundary and reject traversal before
    removing legacy prefixes.
    """
    if not isinstance(path, str) or not path or "\\" in path or "\x00" in path:
        raise InvalidStorageRef("Invalid thumbnail storage path")

    parsed = urlsplit(path)
    if parsed.scheme == "storage":
        ref = StorageRef.from_value(path)
        if ref.storage != "media":
            raise InvalidStorageRef("Thumbnail must use media storage")
        path = ref.name
    elif parsed.scheme:
        path = unquote(parsed.path)
    else:
        path = unquote(path)

    segments = path.split("/")
    if ".." in segments:
        raise InvalidStorageRef("Thumbnail path contains traversal")

    # Leading and repeated separators and a legacy ``.`` segment are common
    # in paths persisted before the storage adapter was introduced.
    segments = [segment for segment in segments if segment not in ("", ".")]
    thumbnail_dir = settings.THUMBNAIL_LOCATION.strip("/").split("/")[-1]
    try:
        thumbnail_index = segments.index(thumbnail_dir)
    except ValueError as exc:
        raise InvalidStorageRef("Thumbnail path is outside the thumbnail directory") from exc

    storage_name = "/".join(segments[thumbnail_index:])
    return StorageRef("media", storage_name).name
