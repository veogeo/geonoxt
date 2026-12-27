import importlib.util
import io
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

spec = importlib.util.spec_from_file_location("release", Path(__file__).with_name("select-prebuilt-release.py"))
release = importlib.util.module_from_spec(spec)
spec.loader.exec_module(release)


class PrebuiltReleaseTests(unittest.TestCase):
    def test_geoserver_update_builds_new_geonoxt_image(self):
        previous = {"build": {"prebuilt_image": "existing"},
                    "geoserver_cloud": {"commit": "a" * 40}}
        current = {"build": {"prebuilt_image": "existing"},
                   "geoserver_cloud": {"commit": "b" * 40}}
        output = io.StringIO()
        with (mock.patch.object(release, "read_lock", side_effect=[current, previous]),
              mock.patch.object(release, "git") as git,
              mock.patch("sys.argv", ["select-prebuilt-release.py", "--before", "a" * 40,
                                      "--head", "b" * 40]),
              redirect_stdout(output)):
            release.main()
        self.assertEqual(output.getvalue(), "prebuilt=false\n")
        git.assert_not_called()

    def test_stale_prebuilt_source_builds_current_tree(self):
        source = "c" * 40
        digest = "sha256:" + "d" * 64
        profile = {"geonode_image_tag": "git-" + source, "geonode_image_digest": digest}
        lock = {"build": {"source_commit": source, "prebuilt_image": release.REGISTRY + "@" + digest},
                "geoserver_cloud": {"commit": "e" * 40},
                "profiles": {"local": profile, "cloud_run": profile}}
        output = io.StringIO()
        with (mock.patch.object(release, "read_lock", side_effect=[lock, lock]),
              mock.patch.object(release, "git", side_effect=[
                  ".github/workflows/cloud-run-on-merge.yml", "geonode/settings.py"]),
              mock.patch.object(release.subprocess, "run") as fetch,
              mock.patch("sys.argv", ["select-prebuilt-release.py", "--before", "a" * 40,
                                      "--head", "b" * 40]),
              redirect_stdout(output)):
            release.main()
        self.assertEqual(output.getvalue(), "prebuilt=false\n")
        fetch.assert_called_once()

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

    def test_only_geoserver_pins_can_change(self):
        before = {"build": {"source_commit": "a" * 40}, "mapstore": {"commit": "b" * 40},
                  "geoserver_cloud": {"commit": "c" * 40},
                  "profiles": {"local": {"geoserver_cloud_tag": "old"},
                               "cloud_run": {"geoserver_cloud_tag": "old", "geoserver_images": {"wfs": "old"}}}}
        import copy
        after = copy.deepcopy(before)
        after["geoserver_cloud"]["commit"] = "d" * 40
        after["profiles"]["local"]["geoserver_cloud_tag"] = "new"
        after["profiles"]["cloud_run"].update(geoserver_cloud_tag="new", geoserver_images={"wfs": "new"})
        self.assertTrue(release.only_geoserver_pins_changed(before, after))
        for section, key in (("build", "source_commit"), ("mapstore", "commit")):
            changed = copy.deepcopy(after)
            changed[section][key] = "changed"
            self.assertFalse(release.only_geoserver_pins_changed(before, changed))
        after["profiles"]["cloud_run"]["geonode_image_digest"] = "changed"
        self.assertFalse(release.only_geoserver_pins_changed(before, after))

    def test_shared_runtime_changes_are_rejected(self):
        before = {"geoserver_cloud": {"source_commit": "a"}, "mapstore": {"commit": "b"}}
        after = {"geoserver_cloud": {"source_commit": "c"}, "mapstore": {"commit": "b"}}
        self.assertTrue(release.only_bundle_geoserver_pins_changed(before, after))
        after["mapstore"]["commit"] = "changed"
        self.assertFalse(release.only_bundle_geoserver_pins_changed(before, after))

    def test_profile_pins_only(self):
        keys = ("geoserver_cloud_image_tag", "geoserver_cloud_base_image_tag")
        before = 'geoserver_cloud_image_tag = "old"\ngeoserver_cloud_base_image_tag = "old"\nother = 1'
        after = before.replace('"old"', '"new"')
        self.assertTrue(release.only_profile_pins_changed(before, after, keys))
        self.assertFalse(release.only_profile_pins_changed(before, after.replace("other = 1", "other = 2"), keys))
        self.assertFalse(release.only_profile_pins_changed(before, after.replace("geoserver_cloud_image_tag", "unknown"), keys))

    def test_capacity_profile_can_be_added_without_changing_other_settings(self):
        keys = ("geoserver_cloud_image_tag", "capacity_profile")
        before = 'geoserver_cloud_image_tag = "old"\nother = 1'
        after = 'geoserver_cloud_image_tag = "new"\nother = 1\ncapacity_profile = "medium"'
        self.assertTrue(release.only_profile_pins_changed(before, after, keys))
        self.assertFalse(release.only_profile_pins_changed(before, after.replace("other = 1", "other = 2"), keys))

    def test_reject_application_changes(self):
        release.validate_paths([release.LOCK, ".github/workflows/cloud-run-on-merge.yml"])
        with self.assertRaises(ValueError):
            release.validate_paths(["geonoxt/oauth.py"])


if __name__ == "__main__":
    unittest.main()
