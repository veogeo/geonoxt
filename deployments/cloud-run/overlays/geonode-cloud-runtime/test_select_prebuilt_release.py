import importlib.util
import unittest
from pathlib import Path

spec = importlib.util.spec_from_file_location("release", Path(__file__).with_name("select-prebuilt-release.py"))
release = importlib.util.module_from_spec(spec)
spec.loader.exec_module(release)


class PrebuiltReleaseTests(unittest.TestCase):
    def test_matching_profiles(self):
        source = "a" * 40
        digest = "sha256:" + "b" * 64
        profile = {"geonode_image_tag": "git-" + source, "geonode_image_digest": digest}
        lock = {"build": {"source_commit": source, "prebuilt_image": release.REGISTRY + "@" + digest},
                "profiles": {"local": profile, "cloud_run": profile}}
        self.assertEqual(release.validate_release(lock)[2], digest)
        lock["profiles"]["cloud_run"] = dict(profile, geonode_image_digest="sha256:" + "c" * 64)
        with self.assertRaises(ValueError):
            release.validate_release(lock)

    def test_reject_application_changes(self):
        release.validate_paths([release.LOCK, ".github/workflows/cloud-run-on-merge.yml"])
        with self.assertRaises(ValueError):
            release.validate_paths(["geonoxt/oauth.py"])


if __name__ == "__main__":
    unittest.main()
