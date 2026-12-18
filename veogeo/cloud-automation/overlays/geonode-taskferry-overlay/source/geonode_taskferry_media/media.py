"""Private media delivery for resource thumbnails on GCSFuse and Compose."""

from __future__ import annotations

import posixpath
from pathlib import Path
from urllib.parse import unquote

from django.conf import settings
from django.core.exceptions import SuspiciousFileOperation
from django.http import FileResponse, Http404, HttpResponseNotAllowed
from django.utils._os import safe_join
from django.utils.cache import patch_vary_headers

THUMBNAIL_CONTENT_TYPES = {
    ".gif": "image/gif",
    ".jpeg": "image/jpeg",
    ".jpg": "image/jpeg",
    ".png": "image/png",
    ".webp": "image/webp",
}


def _resource_for_thumbnail(relative_path):
    from geonode.base.models import ResourceBase

    candidates = {relative_path, f"/{relative_path}"}
    return ResourceBase.objects.filter(thumbnail_path__in=candidates).first()


def _authorize_image_path(request, relative_path):
    """Allow only image paths referenced by an authorized GeoNode record."""
    from geonode.security.registry import permissions_registry

    resource = _resource_for_thumbnail(relative_path)
    if resource is not None:
        if not permissions_registry.user_has_perm(
            request.user,
            resource.get_real_instance(),
            "view_resourcebase",
            include_virtual=True,
        ):
            raise Http404
        return

    # GeoNode's user-info and resource APIs intentionally expose profile
    # avatars. Preserve that existing contract, but only for a file currently
    # referenced by the avatar table.
    avatar_dir = str(getattr(settings, "AVATAR_STORAGE_DIR", "avatars")).strip("/")
    if avatar_dir and relative_path.startswith(f"{avatar_dir}/"):
        from avatar.models import Avatar

        if Avatar.objects.filter(avatar=relative_path).exists():
            return
        raise Http404

    # Group logos are visible under the same private/public rule as the group
    # page. Do not expose a private group's uploaded logo by guessing its URL.
    from geonode.groups.models import GroupProfile

    group = GroupProfile.objects.filter(logo=relative_path).first()
    if group is not None:
        if not group.can_view(request.user):
            raise Http404
        return

    # Theme images are global presentation assets; serve only files currently
    # referenced by the enabled theme, never arbitrary objects in the bucket.
    from geonode.themes.models import GeoNodeThemeCustomization

    theme = GeoNodeThemeCustomization.objects.filter(is_enabled=True).first()
    if theme is not None:
        if relative_path in {
            getattr(theme.logo, "name", ""),
            getattr(theme.jumbotron_bg, "name", ""),
        }:
            return
        for slide in theme.jumbotron_slide_show.filter(is_enabled=True):
            if relative_path in {
                getattr(slide.jumbotron_slide_image, "name", ""),
                getattr(slide.jumbotron_slide_image_thumbnail, "name", ""),
            }:
                return
    raise Http404


def serve_uploaded_media(request, path):
    """Serve only image files referenced by GeoNode records and their access rules.

    The private Cloud Storage bucket is never exposed as a public static origin.
    Resource thumbnails and private group logos are checked against their
    GeoNode permissions. Active theme images are global site presentation
    assets. Associated dataset/document files continue to use GeoNode's
    permission-checked assets API.
    """
    if request.method != "GET":
        return HttpResponseNotAllowed(["GET"])

    relative_path = str(path).replace("\\", "/")
    # Django's URL resolver normally decodes once. Decode any remaining
    # percent-encoding here as well so direct callers and double-encoded
    # traversal attempts are rejected before looking up a database reference.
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
        or normalized.startswith("../")
        or normalized.startswith("/")
        or "\x00" in normalized
    ):
        raise Http404

    content_type = THUMBNAIL_CONTENT_TYPES.get(Path(normalized).suffix.lower())
    if content_type is None:
        raise Http404
    try:
        media_root = Path(settings.MEDIA_ROOT).resolve()
        joined_path = Path(safe_join(str(media_root), normalized))
        if not joined_path.resolve().is_relative_to(media_root):
            raise Http404
    except (OSError, SuspiciousFileOperation, ValueError, TypeError):
        raise Http404

    from geonode.storage.manager import storage_manager

    _authorize_image_path(request, normalized)

    try:
        image_file = storage_manager.open(normalized, mode="rb")
    except OSError as exc:
        raise Http404 from exc

    response = FileResponse(image_file, content_type=content_type)
    response["Content-Disposition"] = "inline"
    response["Cache-Control"] = "private, no-store"
    response["X-Content-Type-Options"] = "nosniff"
    response["Content-Security-Policy"] = "default-src 'none'; sandbox"
    patch_vary_headers(response, ("Cookie", "Authorization"))
    return response
