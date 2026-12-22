import importlib.util
from pathlib import Path
import unittest
from unittest.mock import patch

spec = importlib.util.spec_from_file_location("pool", Path(__file__).with_name("promote-wfs-pool.py"))
pool = importlib.util.module_from_spec(spec)
spec.loader.exec_module(pool)


class PoolBudgetTests(unittest.TestCase):
    def test_all_profiles_cover_concurrency_within_budget(self):
        import json
        for profile in json.loads(pool.PROFILES.read_text()).values():
            self.assertLessEqual(pool.validate(profile), profile["sql_max_connections"])

    def test_rejects_exhausted_budget_and_nested_reads(self):
        import json
        profile = json.loads(pool.PROFILES.read_text())["medium"]
        with self.assertRaises(ValueError):
            pool.validate(dict(profile, pgconfig_wfs_max=2))
        with self.assertRaises(ValueError):
            pool.validate(dict(profile, sql_max_connections=100))


    @patch.object(pool.subprocess, "run")
    def test_live_sql_check_uses_job_override(self, run):
        import base64
        import re
        pool.verify_live_sql(154)
        args = run.call_args.args[0]
        self.assertIn("geonoxt-content-lab", args)
        self.assertIn("--wait", args)
        encoded = re.search(r"b64decode\('([^']+)'\)", next(a for a in args if a.startswith("--args="))).group(1)
        code = base64.b64decode(encoded).decode()
        self.assertIn("SHOW max_connections", code)
        self.assertIn("limit < 154", code)
        self.assertTrue(run.call_args.kwargs["check"])


if __name__ == "__main__":
    unittest.main()
