"""Permission-aware delivery for GeoNode thumbnails in Django storage."""

import hashlib
import mimetypes
from tempfile import SpooledTemporaryFile
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404
from django.utils.cache import get_conditional_response, patch_vary_headers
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
    try:
        ref = StorageRef("media", path)
    except InvalidStorageRef as exc:
        raise Http404 from exc
    return _serve_thumbnail(request, resource, ref)


@require_safe
def resource_thumbnail(request, resource_id):
    """Serve the permission-checked thumbnail for a GeoNode resource ID."""
    resource = get_object_or_404(ResourceBase, pk=resource_id)
    if not resource.thumbnail_path:
        raise Http404
    try:
        # GeoNode's thumbnail_path field contains a key in the media alias.
        # It is never resolved against MEDIA_ROOT or a filesystem path.
        ref = StorageRef("media", resource.thumbnail_path)
    except InvalidStorageRef as exc:
        raise Http404 from exc
    return _serve_thumbnail(request, resource, ref)


def _serve_thumbnail(request, resource, ref):
    if not permissions_registry.user_has_perm(
        request.user,
        resource,
        "view_resourcebase",
    ):
        # Avoid confirming the existence of a private resource by its URL.
        raise Http404

    try:
        media_file = storage_access.open(ref, "rb")
    except (InvalidStorageRef, StorageObjectNotFound, ValueError) as exc:
        raise Http404 from exc

    # Hash the actual stored bytes, so replacing a thumbnail at the same key
    # invalidates its validator. Spool large images to disk while hashing.
    content = SpooledTemporaryFile(max_size=1024 * 1024, mode="w+b")
    digest = hashlib.sha256()
    try:
        with media_file:
            for chunk in iter(lambda: media_file.read(64 * 1024), b""):
                digest.update(chunk)
                content.write(chunk)
        etag = '"' + digest.hexdigest() + '"'
        # Permission checks above also apply to conditional requests.
        response = get_conditional_response(request, etag=etag)
        if response is None:
            content.seek(0)
            response = FileResponse(
                content,
                content_type=mimetypes.guess_type(ref.name)[0] or "application/octet-stream",
            )
        else:
            content.close()
        response["ETag"] = etag
        response["Cache-Control"] = "private, no-cache"
        patch_vary_headers(response, ("Cookie", "Authorization"))
        return response
    except Exception:
        content.close()
        raise
