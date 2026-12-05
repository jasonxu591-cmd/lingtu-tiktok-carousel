import unittest
from unittest.mock import patch

from cli_status import read_cli_status


class CliStatusTest(unittest.TestCase):
    @patch("cli_status.cli_data")
    @patch("cli_status.run_json", return_value={"state": "ready", "cli": "/example/lingtu"})
    def test_new_install_is_signed_out_without_verifying_credentials(self, check, cli_data):
        cli_data.return_value = {"configured": False, "verified": False}

        self.assertEqual(read_cli_status(), {"state": "signed_out"})
        cli_data.assert_called_once_with("/example/lingtu", "auth", "status", "--system", "create")
