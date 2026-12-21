import importlib.util
from pathlib import Path
import unittest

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


if __name__ == "__main__":
    unittest.main()
