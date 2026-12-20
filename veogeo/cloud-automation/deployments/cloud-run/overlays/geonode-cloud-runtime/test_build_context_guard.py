import tempfile
import unittest
from pathlib import Path

from validate_build_context import validate_build_context


class BuildContextGuardTests(unittest.TestCase):
    def test_clean_context(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "config.json").write_text('{"name": "example"}')
            validate_build_context(root)

    def test_rejects_credentials_without_printing_values(self):
        for name, content in (
            (".env.production", "test-only"),
            ("secrets/key", "test-only"),
            ("private.pem", "test-only"),
            ("other.json", '{"type":"service_account","private_key":"test-only"}'),
        ):
            with self.subTest(name=name), tempfile.TemporaryDirectory() as directory:
                root = Path(directory)
                path = root / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(content)
                with self.assertRaises(RuntimeError) as error:
                    validate_build_context(root)
                self.assertNotIn("test-only", str(error.exception))


if __name__ == "__main__":
    unittest.main()
