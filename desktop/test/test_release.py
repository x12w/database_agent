"""Exercise the release check with synthetic credentials only."""
import runpy
import tempfile
import unittest
from pathlib import Path

check = runpy.run_path(str(Path(__file__).parents[1] / "scripts/check_release.py"))["check"]


class ReleaseTests(unittest.TestCase):
    def test_private_state_is_rejected_without_a_key(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for name in (".env.local", "preferences.json", "model.key", "dbchat.sqlite3"):
                with self.subTest(name=name):
                    (root / name).touch()
                    with self.assertRaises(SystemExit):
                        check(root)
                    (root / name).unlink()

    def test_detects_split_and_utf16_keys_without_printing_them(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            key = "synthetic-release-test"
            for encoding in ("utf-8", "utf-16-le"):
                with self.subTest(encoding=encoding):
                    (root / "app.asar").write_bytes(b"x" * (1024 * 1024 - 3) + key.encode(encoding))
                    with self.assertRaises(SystemExit) as caught:
                        check(root, key)
                    self.assertNotIn(key, str(caught.exception))
                    self.assertEqual(check(root, "different-test-value"), 1)
