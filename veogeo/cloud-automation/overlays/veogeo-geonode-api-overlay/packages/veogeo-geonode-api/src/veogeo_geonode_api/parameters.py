"""Shared JSON:API query parameter conventions for API v4."""

from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter
from rest_framework.exceptions import ValidationError

DEFAULT_PAGE_SIZE = 25
MAX_PAGE_SIZE = 100
BOOLEAN_FILTERS = {
    "advertised", "approved", "favorite", "featured", "is-choice", "is-superuser", "metadata-only",
    "owners-only", "published", "with-resources",
}
INTEGER_FILTERS = {"dataset", "harvester", "id", "layer", "parent", "resource"}


def parse_page(query_params, *, default_size=DEFAULT_PAGE_SIZE, max_size=MAX_PAGE_SIZE):
    """Validate the shared one-based ``page[number]`` / ``page[size]`` grammar."""
    values = {}
    for name, default in (("page[number]", "1"), ("page[size]", str(default_size))):
        supplied = query_params.getlist(name) if hasattr(query_params, "getlist") else [query_params.get(name, default)]
        if len(supplied) > 1:
            raise ValidationError({name: "Send this pagination parameter once."})
        raw = supplied[0] if supplied else default
        if not isinstance(raw, str) or not raw.isascii() or not raw.isdecimal():
            raise ValidationError({name: "Use a positive integer."})
        values[name] = int(raw)
    number = values["page[number]"]
    size = values["page[size]"]
    if number < 1:
        raise ValidationError({"page[number]": "Use a positive one-based page number."})
    if not 1 <= size <= max_size:
        raise ValidationError({"page[size]": f"Use a page size from 1 to {max_size}."})
    return number, size


def validate_query_parameters(query_params, *, allowed=(), filter_names=(), repeatable=()):
    """Reject undocumented and unexpectedly repeated query parameters."""
    supported = set(allowed)
    supported.update(
        name if name.startswith("filter[") else f"filter[{name}]"
        for name in filter_names
    )
    unknown = sorted(set(query_params) - supported)
    if unknown:
        raise ValidationError({name: "Unsupported query parameter." for name in unknown})
    if hasattr(query_params, "getlist"):
        repeated = sorted(
            name for name in supported - set(repeatable)
            if len(query_params.getlist(name)) > 1
        )
        if repeated:
            raise ValidationError({name: "Send this query parameter once." for name in repeated})


def parse_boolean(value, *, key):
    """Parse the common case-insensitive JSON boolean query spelling."""
    normalized = value.lower() if isinstance(value, str) else ""
    if normalized not in {"true", "false"}:
        raise ValidationError({key: "Use true or false."})
    return normalized == "true"


def filter_parameters(names, descriptions=None):
    """Build documented ``filter[field]`` parameters for one collection."""
    descriptions = descriptions or {}
    parameters = []
    for name in sorted(names):
        parameter_name = name if name.startswith("filter[") else f"filter[{name}]"
        filter_name = parameter_name[7:-1] if parameter_name.startswith("filter[") and parameter_name.endswith("]") else parameter_name
        description = descriptions.get(
            name,
            "Use true, false, or any; omission keeps the collection's default visibility behavior."
            if filter_name == "metadata-only"
            else "Use true or false. Other values are rejected."
            if filter_name in BOOLEAN_FILTERS
            else "Use a positive integer ID."
            if filter_name in INTEGER_FILTERS
            else "Collection-specific JSON:API filter.",
        )
        parameter_type = (
            OpenApiTypes.STR if filter_name == "metadata-only"
            else OpenApiTypes.BOOL if filter_name in BOOLEAN_FILTERS
            else OpenApiTypes.INT if filter_name in INTEGER_FILTERS
            else OpenApiTypes.STR
        )
        parameters.append(OpenApiParameter(parameter_name, parameter_type, description=description))
    return parameters


def pagination_parameters(default_size=DEFAULT_PAGE_SIZE, max_size=MAX_PAGE_SIZE, max_number=None):
    """Build the common one-based, bounded JSON:API page parameters."""
    page_number_schema = {"type": "integer", "minimum": 1, "default": 1}
    if max_number is not None:
        page_number_schema["maximum"] = max_number
    return [
        OpenApiParameter(
            "page[number]",
            page_number_schema,
            default=1,
            description="One-based page number. Defaults to 1.",
        ),
        OpenApiParameter(
            "page[size]",
            {"type": "integer", "minimum": 1, "maximum": max_size, "default": default_size},
            default=default_size,
            description=f"Page size from 1 to {max_size}; defaults to {default_size}.",
        ),
    ]


def sort_parameter(fields, *, multiple=True, default=None):
    """Build the common comma-separated JSON:API sort parameter."""
    values = ", ".join(sorted(fields))
    grammar = "Comma-separated fields" if multiple else "One field"
    return OpenApiParameter(
        "sort",
        OpenApiTypes.STR,
        default=default,
        description=f"{grammar}; prefix a field with - for descending order. Supported fields: {values}.",
    )
