import unittest
from unittest.mock import patch

from cli_status import read_cli_authorizations, read_cli_status


class CliStatusTest(unittest.TestCase):
    @patch("cli_status.cli_data")
    @patch("cli_status.run_json", return_value={"state": "ready", "cli": "/example/lingtu"})
    def test_new_install_is_signed_out_without_verifying_credentials(self, check, cli_data):
        cli_data.return_value = {"configured": False, "verified": False}

        self.assertEqual(read_cli_status(), {"state": "signed_out"})
        cli_data.assert_called_once_with("/example/lingtu", "auth", "status", "--system", "create")

    @patch("cli_status.verify_authorization", return_value="authorized")
    @patch("cli_status.cli_data")
    @patch("cli_status.checked_cli", return_value=("ready", "/example/lingtu"))
    def test_authorizations_include_unconfigured_products_and_only_public_balance_fields(self, check, cli_data, paijian):
        cli_data.return_value = {"products": [
            {"system": "create", "state": "verified", "account_name": "创作账号", "workspace_name": "团队",
             "balance_state": "ready", "available": "0.0", "frozen": "2.5", "billing_source": "internal"},
            {"system": "audio", "state": "unconfigured"},
            {"system": "lingtuai", "state": "authentication_required"},
            {"system": "link2", "state": "verified", "balance_state": "ready", "points": 0,
             "shared_credits": {"status": "authorized", "availableUnits": "5"}},
        ]}

        result = read_cli_authorizations()
        self.assertEqual(result["state"], "ready")
        self.assertEqual(result["products"], [
            {"system": "create", "state": "authorized", "account": "创作账号", "workspace": "团队",
             "balanceState": "ready", "available": "0.0", "frozen": "2.5", "unit": "算力"},
            {"system": "lingtuai", "state": "expired"},
            {"system": "audio", "state": "unauthorized"},
            {"system": "link2", "state": "authorized", "balanceState": "ready",
             "available": "0", "unit": "积分", "sharedAvailable": "0.5"},
            {"system": "paijian", "state": "authorized", "balanceState": "unavailable"},
        ])
