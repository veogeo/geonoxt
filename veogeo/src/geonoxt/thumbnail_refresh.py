"""Generate catalog thumbnails after style changes and for unsupported dataset types."""

import logging
import math
from io import BytesIO

from django.conf import settings
from django.db import transaction

logger = logging.getLogger(__name__)
EXTENT_TYPES = {"3dtiles", "cog", "flatgeobuf"}


def enqueue_thumbnail(resource_id, only_missing=False):
    from geonode.geoserver.tasks import refresh_styled_thumbnail
    from geonode.taskferry_support import enqueue_taskferry

    return enqueue_taskferry(refresh_styled_thumbnail, resource_id, only_missing, expires=None)


def schedule_thumbnail(resource_id, only_missing=False):
    """Dispatch after commit so workers see the new style and resource."""
    transaction.on_commit(lambda: enqueue_thumbnail(resource_id, only_missing), robust=True)


def extent_preview(resource):
    """Render an explicitly labelled extent preview for sources without WMS."""
    from PIL import Image, ImageDraw

    width, height = settings.THUMBNAIL_SIZE["width"], settings.THUMBNAIL_SIZE["height"]
    image = Image.new("RGB", (width, height), "#edf3f5")
    draw = ImageDraw.Draw(image)
    top, bottom = 22, max(23, height - 24)
    for lon in range(-180, 181, 30):
        x = round((lon + 180) / 360 * (width - 1))
        draw.line((x, top, x, bottom), fill="#cfdee3")
    for lat in range(-90, 91, 30):
        y = round(top + (90 - lat) / 180 * (bottom - top))
        draw.line((0, y, width - 1, y), fill="#cfdee3")
    if resource.ll_bbox_polygon:
        west, east, south, north, crs = resource.ll_bbox
        if crs.upper() == "EPSG:4326" and all(math.isfinite(v) for v in (west, east, south, north)):
            x0 = max(0, min(width - 1, (west + 180) / 360 * (width - 1)))
            x1 = max(x0, min(width - 1, (east + 180) / 360 * (width - 1)))
            y0 = max(top, min(bottom, top + (90 - north) / 180 * (bottom - top)))
            y1 = max(y0, min(bottom, top + (90 - south) / 180 * (bottom - top)))
            draw.rectangle((x0, y0, max(x0 + 2, x1), max(y0 + 2, y1)), fill="#77b6b0", outline="#176b69", width=2)
            if x1 - x0 < 4 or y1 - y0 < 4:
                x, y = (x0 + x1) / 2, (y0 + y1) / 2
                draw.line((x - 4, y, x + 4, y), fill="#176b69", width=2)
                draw.line((x, y - 4, x, y + 4), fill="#176b69", width=2)
    draw.text((7, 5), str(resource.subtype or "Resource").upper(), fill="#184b55")
    draw.text((7, height - 17), "Extent preview", fill="#184b55")
    with BytesIO() as output:
        image.save(output, format="PNG")
        return output.getvalue()


def service_preview(resource):
    """Create a labelled preview for a service without a map of its own."""
    from urllib.parse import urlsplit
    from PIL import Image, ImageDraw

    width, height = settings.THUMBNAIL_SIZE["width"], settings.THUMBNAIL_SIZE["height"]
    image = Image.new("RGB", (width, height), "#edf3f5")
    draw = ImageDraw.Draw(image)
    draw.rectangle((0, 0, 8, height), fill="#176b69")
    def label(value, limit):
        return str(value or "").encode("ascii", "replace").decode("ascii")[:limit]
    draw.text((24, 18), "REMOTE SERVICE", fill="#176b69")
    draw.text((24, height // 3), label(resource.title or resource.name, 65), fill="#184b55")
    draw.text((24, height // 2 + 12), label(resource.service_type, 65), fill="#345e68")
    draw.text((24, height - 22), label(urlsplit(resource.base_url or "").hostname, 70), fill="#345e68")
    with BytesIO() as output:
        image.save(output, format="PNG")
        return output.getvalue()


def arcgis_preview(resource):
    """Fetch the ArcGIS export endpoint using the registered service credentials."""
    from urllib.parse import urlsplit, urlunsplit

    from geonode.thumbs.thumbnails import _get_auth
    from geonode.utils import safe_request_url

    parsed = urlsplit(resource.ows_url)
    path = parsed.path.rstrip("/")
    endpoint = "exportImage" if path.lower().endswith("/imageserver") else "export"
    url = urlunsplit((parsed.scheme, parsed.netloc, path + "/" + endpoint, parsed.query, ""))
    west, east, south, north, _ = resource.ll_bbox
    size = settings.THUMBNAIL_SIZE
    params = {
        "bbox": f"{west},{south},{east},{north}",
        "bboxSR": "4326",
        "imageSR": "4326",
        "size": f"{size['width']},{size['height']}",
        "format": "png",
        "f": "image",
    }
    response = safe_request_url("GET", url, params=params, auth=_get_auth(resource), timeout=45)
    response.raise_for_status()
    from PIL import Image

    with Image.open(BytesIO(response.content)) as image:
        image.verify()
    return response.content


def refresh_thumbnail(resource_id, only_missing=False):
    from geonode.base.models import ResourceBase
    from geonode.layers.models import Dataset
    from geonode.maps.models import Map
    from geonode.services.models import Service
    from geonode.thumbs.thumbnails import _generate_thumbnail_name, create_thumbnail
    from geonode.thumbs.utils import thumb_size

    base = ResourceBase.objects.filter(pk=resource_id).first()
    if not base:
        return False
    resource = base.get_real_instance()
    if only_missing and resource.thumbnail_path and thumb_size(resource.thumbnail_path):
        return False
    if isinstance(resource, Dataset) and resource.subtype in EXTENT_TYPES:
        resource.save_thumbnail(_generate_thumbnail_name(resource), extent_preview(resource))
    elif isinstance(resource, Dataset) and resource.ows_url and resource.ows_url.rstrip("/").lower().endswith(
        ("/imageserver", "/mapserver")
    ):
        resource.save_thumbnail(_generate_thumbnail_name(resource), arcgis_preview(resource))
    elif isinstance(resource, Dataset):
        # An empty WMS style requests the server's current default. The local
        # default_style relation may still be synchronizing after a REST update.
        create_thumbnail(resource, overwrite=True, styles=[""])
    elif isinstance(resource, Service):
        resource.save_thumbnail(_generate_thumbnail_name(resource), service_preview(resource))
    elif isinstance(resource, Map):
        create_thumbnail(resource, overwrite=True)
    else:
        from geonode.resource.registry import resource_manager_registry

        if not resource_manager_registry.get_registry():
            resource_manager_registry.init_registry()
        if not resource_manager_registry.get_for_instance(resource).set_thumbnail(
            None, instance=resource, overwrite=True
        ):
            resource.save_thumbnail(_generate_thumbnail_name(resource), extent_preview(resource))
    resource.refresh_from_db()
    if not resource.thumbnail_path or not thumb_size(resource.thumbnail_path):
        raise RuntimeError(f"Thumbnail was not stored for resource {resource_id}")
    return True
