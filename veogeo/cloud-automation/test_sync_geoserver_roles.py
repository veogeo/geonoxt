import importlib.util
import json
from pathlib import Path
from unittest import TestCase

spec = importlib.util.spec_from_file_location("sync", Path(__file__).with_name("sync-geoserver-roles.py"))
sync = importlib.util.module_from_spec(spec)
spec.loader.exec_module(sync)


class RoleSyncTests(TestCase):
    def environment(self):
        return {"SPRING_APPLICATION_JSON": json.dumps({"geoserver": {"extension": {"security": {
            "bearer-auth": {"role-mappings": sync.OLD}}}}, "unrelated": {"preserve": True}}),
            sync.BEARER: "groups", sync.OIDC: sync.OLD_OIDC}

    def test_updates_only_expected_settings_and_is_idempotent(self):
        env = self.environment()
        changes = sync.desired(env, True)
        spring = json.loads(changes["SPRING_APPLICATION_JSON"])
        self.assertTrue(spring["unrelated"]["preserve"])
        self.assertEqual(spring["geoserver"]["extension"]["security"]["bearer-auth"]["role-mappings"], sync.NEW)
        self.assertEqual(changes[sync.BEARER], "roles")
        self.assertEqual(changes[sync.OIDC_CLAIM], "geoserver_roles")
        self.assertEqual(sync.desired({**env, **changes}, True), changes)

    def test_rejects_unexpected_mapping(self):
        env = self.environment()
        env["SPRING_APPLICATION_JSON"] = env["SPRING_APPLICATION_JSON"].replace('"ADMIN"', '"OTHER"')
        with self.assertRaises(ValueError):
            sync.desired(env, False)
