"""Permission-aware delivery for GeoNode thumbnails in Django storage."""

import mimetypes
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

    response = FileResponse(
        media_file,
        content_type=mimetypes.guess_type(ref.name)[0] or "application/octet-stream",
    )
    # These files can belong to private resources; shared browser/proxy caches
    # must not retain them after permissions change or a user signs out.
    response["Cache-Control"] = "private, no-store"
    return response
