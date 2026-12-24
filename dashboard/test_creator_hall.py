import json
import unittest
from subprocess import CompletedProcess
from unittest.mock import patch

from cli_status import read_creator_hall


class CreatorHallTest(unittest.TestCase):
    @patch("cli_status.checked_cli", return_value=("ready", "/example/lingtu"))
    @patch("cli_status.subprocess.run")
    def test_directions_without_remaining_slots(self, run, check):
        product = {"id": "p1", "name": "cup", "coverDirections": ["更自然", "多用女性模特"]}
        language = {"id": "p2", "name": "case", "coverLanguage": "西班牙语"}
        data = {"state": "enabled", "accountId": 1, "items": [],
                "directionProducts": [dict(product, creatorGrant="private"), dict(product, coverDirections=[123]), dict(language, coverDirections=[])]}
        run.return_value = CompletedProcess([], 0, json.dumps({"ok": True, "data": data}))
        self.assertEqual(read_creator_hall(1)["directionProducts"], [product, language])

    @patch("cli_status.run_json", return_value={"state": "upgrade_required"})
    def test_old_cli(self, check):
        self.assertEqual(read_creator_hall(1), {"state": "upgrade_required"})
        self.assertEqual(check.call_args.args[0][-3:], ["inspiration", "hall", "--json"])

    @patch("cli_status.checked_cli", return_value=("ready", "/example/lingtu"))
    @patch("cli_status.subprocess.run")
    def test_only_public_fields(self, run, check):
        item = {"id": "a", "name": "cup", "suggestedCount": 2}
        for state in ("apply", "pending", "rejected", "enabled"):
            data = {"state": state, "accountId": 1, "items": [dict(item, creatorGrant="private")], "hasMore": True}
            run.return_value = CompletedProcess([], 0, json.dumps({"ok": True, "data": data}))
            expected = {"state": state}
            if state == "enabled":
                expected.update(accountId=1, items=[item], hasMore=True)
            self.assertEqual(read_creator_hall(2), expected)
            self.assertEqual(run.call_args.args[0][1:5], ["inspiration", "hall", "--page", "2"])

    @patch("cli_status.checked_cli", return_value=("ready", "/example/lingtu"))
    @patch("cli_status.subprocess.run")
    def test_only_authentication_failure_prompts_login(self, run, check):
        for kind in ("authentication", "authorization", "network", "not_found"):
            run.return_value = CompletedProcess([], 3, "", json.dumps({"error": {"type": kind}}))
            state = "signed_out" if kind == "authentication" else "unavailable"
            self.assertEqual(read_creator_hall(1), {"state": state})

    @patch("cli_status.checked_cli", return_value=("ready", "/example/lingtu"))
    @patch("cli_status.subprocess.run")
    def test_forwards_accepted_and_product_stats(self, run, check):
        data = {
            "state": "enabled",
            "accountId": 1,
            "tier": 5,
            "submittedCount": 12,
            "acceptedCount": 4,
            "submissionLimit": 32,
            "productStats": {
                "prod_1": {"submitted": 6, "selected": 2},
                "bad id!": {"submitted": 1, "selected": 1},
                "prod_2": {"submitted": -1, "selected": 0},
            },
            "items": [],
            "hasMore": False,
        }
        run.return_value = CompletedProcess([], 0, json.dumps({"ok": True, "data": data}))
        result = read_creator_hall(1)
        self.assertEqual(result["acceptedCount"], 4)
        self.assertEqual(result["productStats"], {"prod_1": {"submitted": 6, "selected": 2}})

    @patch("cli_status.subprocess.run")
    def test_delivery_summary(self, run):
        row = dict(projectId="abcdefgh1234", position=1, product="stand", code="FM-1",
                   state="offered", platform=True)
        data = dict(state="enabled", accountId=1, items=[], deliveries=[dict(row, note="private")])
        def read():
            run.return_value = CompletedProcess([], 0, json.dumps({"ok": True, "data": data}))
            return read_creator_hall(1, development_cli="/example/lingtu")
        self.assertEqual(read()["deliveries"], [row])
        self.assertIn("development", run.call_args.args[0])
        data["deliveries"][0]["feedback"] = "请调整角度"
        self.assertNotIn("feedback", read()["deliveries"][0])
        data["deliveries"][0]["state"] = "revision"
        self.assertEqual(read()["deliveries"][0]["feedback"], "请调整角度")
        data["deliveries"][0]["projectId"] = "../invalid"
        self.assertNotIn("deliveries", read())
        data["deliveries"] = []
        self.assertEqual(read()["deliveries"], [])
