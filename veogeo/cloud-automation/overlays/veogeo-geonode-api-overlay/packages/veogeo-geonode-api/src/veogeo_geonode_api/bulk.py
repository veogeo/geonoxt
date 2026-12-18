import logging

from rest_framework.exceptions import ValidationError

from .query import positive_id

MAX_BATCH_SIZE = 25
logger = logging.getLogger(__name__)


def _batch_data(request):
    if request.query_params:
        raise ValidationError({"query": "Do not send query parameters to a batch operation."})
    body = request.data
    items = body.get("data") if isinstance(body, dict) else None
    if not isinstance(items, list) or not 1 <= len(items) <= MAX_BATCH_SIZE:
        raise ValidationError({"data": f"Send an array of 1-{MAX_BATCH_SIZE} resource objects."})
    if set(body) != {"data"}:
        raise ValidationError({"data": "Send only the data member."})
    return items


def creation_items(request, resource_type, *, relationships=False):
    items = _batch_data(request)
    allowed = {"type", "attributes", "relationships"} if relationships else {"type", "attributes"}
    for index, item in enumerate(items):
        if not isinstance(item, dict) or item.get("type") != resource_type or set(item) - allowed:
            raise ValidationError({f"data[{index}]": f"Send a new {resource_type} object without an ID."})
    return items


def bulk_items(request, resource_type, *, delete=False):
    items = _batch_data(request)
    allowed = {"id", "type"} if delete else {"id", "type", "attributes", "relationships"}
    entries = {}
    for index, item in enumerate(items):
        key = f"data[{index}]"
        if not isinstance(item, dict) or item.get("type") != resource_type or set(item) - allowed:
            raise ValidationError({key: f"Send a {resource_type} object with its ID."})
        try:
            pk = positive_id(item.get("id"))
        except ValueError as error:
            raise ValidationError({key: str(error)}) from error
        if pk in entries or str(pk) != item["id"]:
            raise ValidationError({key: "Use a unique canonical ID string."})
        entries[pk] = item
    return entries


def deletion_results(resource_type, ids, delete_one):
    data = []
    for pk in ids:
        try:
            delete_one(pk)
        except Exception:
            # External systems may already have applied part of this deletion.
            logger.exception("Bulk deletion failed for %s %s", resource_type, pk)
            status = "failed"
        else:
            status = "deleted"
        data.append({"type": resource_type, "id": str(pk), "meta": {"status": status}})
    return {"jsonapi": {"version": "1.1"}, "data": data}
