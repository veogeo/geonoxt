from rest_framework.exceptions import ValidationError

IDS_FILTER = "filter[ids]"
MAX_FILTER_VALUES = 100
MAX_ID = 2**63 - 1


def positive_id(value):
    if not isinstance(value, str) or len(value) > 19 or not value.isascii() or not value.isdecimal():
        raise ValueError("Use a positive integer ID.")
    number = int(value)
    if not 0 < number <= MAX_ID:
        raise ValueError("Use a positive integer ID.")
    return number


def csv_values(params, key, *, max_length=255):
    values = params.getlist(key)
    entries = values[0].split(",", MAX_FILTER_VALUES) if len(values) == 1 else []
    if not 1 <= len(entries) <= MAX_FILTER_VALUES or any(
        not entry or len(entry) > max_length or "\x00" in entry for entry in entries
    ):
        raise ValidationError({key: f"Use one comma-separated list of 1-{MAX_FILTER_VALUES} nonempty values."})
    return list(dict.fromkeys(entries))


def filter_ids(queryset, params, *, key=IDS_FILTER, field="pk"):
    if key not in params:
        return queryset
    try:
        ids = [positive_id(value) for value in csv_values(params, key, max_length=19)]
    except ValueError as error:
        raise ValidationError({key: str(error)}) from error
    return queryset.filter(**{f"{field}__in": ids})


def parse_sort_fields(value, *, default=None):
    """Parse the shared JSON:API comma-separated sort grammar."""
    if value is None:
        value = default
    if value is None:
        return []
    fields = value.split(",")
    names = [field[1:] if field.startswith("-") else field for field in fields]
    if not all(names) or len(names) != len(set(names)):
        raise ValidationError({"sort": "Use unique, comma-separated fields; prefix a field with - for descending order."})
    return fields
