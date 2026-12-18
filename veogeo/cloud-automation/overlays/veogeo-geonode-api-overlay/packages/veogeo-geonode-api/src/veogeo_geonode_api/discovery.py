import re
from dataclasses import dataclass
from importlib import import_module

from django.apps import AppConfig, apps
from django.conf import settings
from django.core.exceptions import ImproperlyConfigured


@dataclass(frozen=True)
class ApiV4Plugin:
    """Metadata exported by an installed Django app's ``api.v4.plugin``."""

    name: str
    prefix: str
    namespace: str
    urlconf: str
    order: int = 100
    requires: tuple[str, ...] = ()


def _is_missing_plugin_module(error: ModuleNotFoundError, module_name: str) -> bool:
    """Return true only when the optional plugin module itself is absent."""
    missing_name = error.name
    return bool(missing_name) and (
        module_name == missing_name or module_name.startswith(f"{missing_name}.")
    )


def _load_plugin(app_config: AppConfig) -> ApiV4Plugin | None:
    module_name = f"{app_config.name}.api.v4.plugin"
    try:
        module = import_module(module_name)
    except ModuleNotFoundError as error:
        if _is_missing_plugin_module(error, module_name):
            return None
        # A missing dependency inside a plugin is a real deployment error. Do
        # not hide it by treating the app as if it had no API module.
        raise

    plugin = getattr(module, "plugin", None)
    if plugin is None:
        raise ImproperlyConfigured(
            f"{module_name} exists but does not export an `ApiV4Plugin` named `plugin`."
        )
    if not isinstance(plugin, ApiV4Plugin):
        raise ImproperlyConfigured(f"{module_name}.plugin must be an ApiV4Plugin instance.")
    return plugin


def _validate_plugin(plugin: ApiV4Plugin, app_config: AppConfig) -> None:
    if not plugin.name or not plugin.namespace or not plugin.urlconf:
        raise ImproperlyConfigured(f"API v4 plugin in {app_config.name} has empty metadata.")
    if plugin.prefix and not re.fullmatch(r"[a-z][a-z0-9_-]*(?:/[a-z][a-z0-9_-]*)*", plugin.prefix):
        raise ImproperlyConfigured(
            f"API v4 plugin prefix {plugin.prefix!r} in {app_config.name} must contain lowercase path segments or be empty."
        )
    if not re.fullmatch(r"[a-z][a-z0-9_.-]*", plugin.name):
        raise ImproperlyConfigured(f"API v4 plugin name {plugin.name!r} is invalid.")
    if not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]*", plugin.namespace):
        raise ImproperlyConfigured(f"API v4 plugin namespace {plugin.namespace!r} is invalid.")
    if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_.]*", plugin.urlconf):
        raise ImproperlyConfigured(f"API v4 plugin URLConf {plugin.urlconf!r} is invalid.")


def _collect_routes(urlpatterns, prefix=""):
    for pattern in urlpatterns:
        route = getattr(pattern.pattern, "_route", None)
        if route is None:
            route = getattr(pattern.pattern, "_regex", "")
        full_route = prefix + route
        nested = getattr(pattern, "url_patterns", None)
        if nested is None:
            yield full_route
        else:
            yield from _collect_routes(nested, full_route)


def _validate_routes(plugins) -> None:
    routes: dict[str, str] = {}
    for app_config, plugin in plugins:
        module = import_module(plugin.urlconf)
        for route in _collect_routes(module.urlpatterns, f"{plugin.prefix}/" if plugin.prefix else ""):
            previous = routes.get(route)
            if previous is not None:
                raise ImproperlyConfigured(
                    f"Duplicate API v4 route {route!r} in {previous!r} and {app_config.name!r}."
                )
            routes[route] = app_config.name


def discover_plugins() -> tuple[tuple[AppConfig, ApiV4Plugin], ...]:
    """Discover plugins only among installed Django apps, deterministically."""
    excluded_setting = getattr(settings, "VEOGEO_API_V4_EXCLUDED_APPS", ())
    if isinstance(excluded_setting, str):
        raise ImproperlyConfigured("VEOGEO_API_V4_EXCLUDED_APPS must be a sequence, not a string.")
    excluded = set(excluded_setting)
    loaded: list[tuple[AppConfig, ApiV4Plugin]] = []

    for app_config in sorted(apps.get_app_configs(), key=lambda item: item.label):
        if app_config.name in excluded or app_config.label in excluded:
            continue
        plugin = _load_plugin(app_config)
        if plugin is None:
            continue
        _validate_plugin(plugin, app_config)
        loaded.append((app_config, plugin))

    names: dict[str, str] = {}
    prefixes: dict[str, str] = {}
    namespaces: dict[str, str] = {}
    for app_config, plugin in loaded:
        for value, registry, kind in (
            (plugin.name, names, "name"),
            (plugin.namespace, namespaces, "namespace"),
        ):
            previous_app = registry.get(value)
            if previous_app is not None:
                raise ImproperlyConfigured(
                    f"Duplicate API v4 plugin {kind} {value!r} in "
                    f"{previous_app!r} and {app_config.name!r}."
                )
            registry[value] = app_config.name
        # Multiple domain plugins may contribute top-level paths. Empty
        # prefixes are route roots, so the normal prefix uniqueness rule does
        # not apply; root plugins must still use distinct URL patterns.
        if plugin.prefix:
            previous_app = prefixes.get(plugin.prefix.casefold())
            if previous_app is not None:
                raise ImproperlyConfigured(
                    f"Duplicate API v4 plugin prefix {plugin.prefix!r} in "
                    f"{previous_app!r} and {app_config.name!r}."
                )
            prefixes[plugin.prefix.casefold()] = app_config.name

    for app_config, plugin in loaded:
        missing = set(plugin.requires) - names.keys()
        if missing:
            raise ImproperlyConfigured(
                f"API v4 plugin {plugin.name!r} in {app_config.name!r} requires these enabled plugins: "
                + ", ".join(sorted(missing))
            )

    ordered = tuple(sorted(loaded, key=lambda item: (not bool(item[1].prefix), item[1].order, item[0].label)))
    _validate_routes(ordered)
    return ordered


