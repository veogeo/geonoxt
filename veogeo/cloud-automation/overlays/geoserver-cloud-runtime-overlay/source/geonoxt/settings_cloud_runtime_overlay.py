"""Compatibility alias for the single shared GeoServer Cloud settings module.

Runtime-specific behavior belongs in the deployment environment. The shared
settings and MapStore bearer rule are defined by geonoxt.settings_gsxt_overlay.
"""

from geonoxt.settings_gsxt_overlay import *  # noqa: F401,F403
