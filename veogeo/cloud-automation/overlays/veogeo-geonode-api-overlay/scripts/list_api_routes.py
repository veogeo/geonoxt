"""Export the effective API route inventory from an installed GeoNode URLConf."""

import json
import re
import sys
from argparse import ArgumentParser
from contextlib import redirect_stdout

import django
from django.urls import URLPattern, URLResolver, get_resolver


def routes(patterns, prefix="", namespace=()):
    for entry in patterns:
        pattern = str(entry.pattern).removeprefix("^")
        # Tastypie captures the API and resource names even when they are fixed literals.
        pattern = re.sub(r"\(\?P<(?:api_name|resource_name)>([A-Za-z0-9_/-]+)\)", lambda match: match[1], pattern)
        path = prefix + pattern
        if isinstance(entry, URLResolver):
            component = (entry.namespace,) if entry.namespace else ()
            yield from routes(entry.url_patterns, path, namespace + component)
        elif isinstance(entry, URLPattern):
            callback = entry.callback
            actions = getattr(callback, "actions", {})
            cls = getattr(callback, "view_class", None) or getattr(callback, "cls", None)
            init = getattr(callback, "view_initkwargs", getattr(callback, "initkwargs", {}))
            names = init.get("http_method_names", getattr(cls, "http_method_names", ()))
            if actions:
                methods = sorted(method for method in actions if not names or method in names)
            else:
                methods = sorted(method for method in names if hasattr(cls, method) or (method == "head" and hasattr(cls, "get")))
            handler = cls or callback
            qualified_name = getattr(handler, "__qualname__", type(handler).__qualname__)
            yield {
                "pattern": "/" + path.removesuffix("$").removesuffix(r"\Z"),
                "name": ":".join((*namespace, entry.name)) if entry.name else None,
                "handler": f"{handler.__module__}.{qualified_name}",
                "methods": [method.upper() for method in methods] if cls and (actions or names) else None,
            }


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--scope", choices=("all", "legacy", "v4"), default="all")
    args = parser.parse_args()
    # Installed Django apps sometimes emit startup notices on stdout.
    with redirect_stdout(sys.stderr):
        django.setup()
        inventory = list(routes(get_resolver().url_patterns))
    for route in inventory:
        path = route["pattern"]
        if not path.startswith(("/api/", "/api/?", "/uploads/upload", "/o/")):
            continue
        if args.scope == "v4" and not path.startswith("/api/v4/"):
            continue
        if args.scope == "legacy" and path.startswith("/api/v4/"):
            continue
        print(json.dumps(route, sort_keys=True))


if __name__ == "__main__":
    main()
