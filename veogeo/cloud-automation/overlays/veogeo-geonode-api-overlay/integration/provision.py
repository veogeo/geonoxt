"""Configure the spatial datastore through the GeoServer Cloud gateway."""

from fixtures import GS, STORE, WORKSPACE, geoserver


def configure_datastore():
    with geoserver() as session:
        workspace_url = f"{GS}/rest/workspaces/{WORKSPACE}"
        workspace = session.get(f"{workspace_url}.json", timeout=20)
        if workspace.status_code == 404:
            session.post(f"{GS}/rest/workspaces", json={"workspace": {"name": WORKSPACE}}, timeout=20).raise_for_status()
        else:
            workspace.raise_for_status()
        store = session.get(f"{workspace_url}/datastores/{STORE}.json", timeout=20)
        if store.status_code == 404:
            connection = {
                "dbtype": "postgis", "host": "postgis", "port": "5432", "database": "spatial_v4_it",
                "schema": "public", "user": "v4_suite", "passwd": "v4_fixture_db",
            }
            response = session.post(f"{workspace_url}/datastores", timeout=20, json={
                "dataStore": {"name": STORE, "connectionParameters": {
                    "entry": [{"@key": key, "$": value} for key, value in connection.items()],
                }},
            })
            response.raise_for_status()
        else:
            store.raise_for_status()
