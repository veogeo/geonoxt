"""Map GeoNode membership to the explicit GeoServer role contract."""

GEOSERVER_ADMIN = "__noxt_geoserver_admin__"


def geoserver_roles(group_names, is_superuser):
    """Reserve administrative authority for GeoNode superusers."""
    roles = []
    for name in group_names:
        if name.casefold() in {"admin", GEOSERVER_ADMIN.casefold()} or name.upper().startswith("ROLE_"):
            continue
        if name not in roles:
            roles.append(name)
    if "authenticated" not in roles:
        roles.append("authenticated")
    if is_superuser:
        roles.append(GEOSERVER_ADMIN)
    return roles
