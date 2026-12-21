import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from release_update import RELEASES, create_update_check, update_info


class ReleaseTest(unittest.TestCase):
    def test_newer_stable_release(self):
        release = {"tag_name": "V1.10", "body": "## V1.10\n- **改进** [预览](url)\n- 二\n- 三\n- 四"}
        info = update_info("V1.9", release)
        self.assertEqual(info["notes"], ["改进 预览", "二", "三"])
        self.assertEqual(info["url"], f"{RELEASES}/tag/V1.10")
        self.assertIsNotNone(update_info("V1.10", {"tag_name": "V1.10.1"}))

    def test_hidden(self):
        for tag in ("V1.9", "V1.10", "V1.10.0", "V1.11-beta", "V2.0/other", None):
            self.assertIsNone(update_info("V1.10", {"tag_name": tag}))
        for flag in ("draft", "prerelease"):
            self.assertIsNone(update_info("V1.10", {"tag_name": "V2.0", flag: True}))

    @patch("release_update.latest")
    def test_version_cache_and_offline(self, latest):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            package = root / "dashboard" / "web" / "package.json"
            package.parent.mkdir(parents=True)
            package.write_text('{"version":"dev"}', encoding="utf-8")
            self.assertIsNone(create_update_check(root)())
            latest.assert_not_called()
            package.write_text('{"version":"1.9.0"}', encoding="utf-8")
            latest.return_value = {"tag_name": "V1.10"}
            check = create_update_check(root)
            self.assertEqual(check()["tag"], "V1.10")
            self.assertEqual(check()["current"], "V1.9")
            latest.assert_called_once()
            latest.side_effect = TimeoutError
            self.assertIsNone(create_update_check(root)())
