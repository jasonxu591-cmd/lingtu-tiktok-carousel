"""Offline batch recovery with real per-page journals and simulated CLI replies."""
import base64
import json
from pathlib import Path
from types import SimpleNamespace
import tempfile
import unittest
from unittest.mock import Mock, patch

import remake_server_batch as batch


def ref(key):
    data = dict(id=key, environment="test", origin="https://example.org",
                organization="original", system="create", capability="inspiration")
    return "lt1_" + base64.urlsafe_b64encode(json.dumps(data).encode()).decode().rstrip("=")


def response(limited=False, uncertain=False):
    items = [dict(id=str(i), prompt=str(i), maxCredits="10", state="submitted",
                  taskState="processing", billingState="held", uncertain=False) for i in (1, 2)]
    result = dict(id="batch", groupId="batch", items=items, state="submitted")
    if limited:
        items[0]["uncertain"] = uncertain
        items[1].update(state="pending", taskState="not_started", billingState="unfunded")
        result.update(code="IMAGE_SUBMISSION_LIMIT", retryAfterSeconds=17, state="paused")
    return dict(batch=result, taskRefs=[ref("1"), ref("2")], ref=ref("batch"))


class RetryTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.args = SimpleNamespace(cooldown=Mock())
        members = [dict(page=i, attemptId=i, prompt=str(i), maxCredits="10") for i in (1, 2)]
        pages = [dict(number=i, attempts=[dict(id=i, phase="batch_waiting", serverBatch="batch")]) for i in (1, 2)]
        batch.workflow.write_private(self.root / "job.json", dict(version=1, pages=pages,
                                     serverBatches={"batch": dict(ref=ref("batch"), members=members)}))

    def advance(self, operation="submit"):
        return batch.advance(self.args, "cli", self.root, "batch", ref("batch"), operation)

    def test_partial(self):
        def resumed(*args):
            pages = batch.workflow.read_json(self.root / "job.json")["pages"]
            self.assertEqual(pages[0]["attempts"][0]["phase"], "submission_started")
            self.assertEqual(pages[1]["attempts"][0]["submissionStatus"], "rate_limited")
            return response()
        with patch.object(batch, "invoke", side_effect=[response(True), response()]) as cli:
            self.args.cooldown.pause.side_effect = resumed
            self.assertEqual(self.advance()["state"], "submitted")
            self.args.cooldown.pause.assert_called_once_with(17)
            self.assertEqual([c.args[2:] for c in cli.call_args_list], [("submit", ref("batch")), ("continue", ref("batch"))])

    def test_admission_and_ambiguous_rejection(self):
        for code, expected in [("BATCH_RATE_LIMITED", "submit"), ("RATE_LIMITED", "get")]:
            error = batch.RateLimited(dict(upstream_code=code, retry_after_seconds=7))
            with patch.object(batch, "invoke", side_effect=[error, response()]) as cli:
                self.advance()
                self.assertEqual(cli.call_args.args[2:], (expected, ref("batch")))

    def test_read_only_and_uncertain(self):
        for op in ("get", "continue"):
            with patch.object(batch, "invoke", return_value=response(True, op == "continue")) as cli:
                self.advance(op)
                self.assertEqual(cli.call_count, 1)

    def test_no_replay_on_timeout_or_missing_batch(self):
        for error in (TimeoutError(), ValueError("404")):
            with patch.object(batch, "invoke", side_effect=error) as cli:
                with self.assertRaises(type(error)):
                    self.advance()
                self.assertEqual(cli.call_count, 1)

    def test_interrupted_rejection_resumes_same_ref(self):
        error = batch.RateLimited(dict(upstream_code="BATCH_RATE_LIMITED", retry_after_seconds=900))
        with patch.object(batch, "invoke", side_effect=error):
            self.assertTrue(self.advance()["needsAttention"])
        self.args.command = "continue"
        selected = [(1, {"serverBatch": "batch", "phase": "batch_waiting"})]
        with patch.object(batch, "invoke", return_value=response()) as cli:
            batch.refresh(self.args, "cli", self.root, self.root, selected, [], "1K")
            cli.assert_called_once_with(self.args, "cli", "submit", ref("batch"))
        self.assertNotIn("submitPending", batch.workflow.read_json(self.root / "job.json")["serverBatches"]["batch"])

    def test_bounded(self):
        with patch.object(batch, "invoke", return_value=response(True)) as cli:
            self.assertTrue(self.advance()["needsAttention"])
            self.assertEqual(cli.call_count, 9)

    def test_failed_page_keeps_error_across_get_until_success(self):
        failure = response(True)
        failure["batch"].update(code="", error="图片提示词最多 1000 个字符", failedItemId="2")
        batch.apply_response(self.root, "batch", failure)
        query = response(True)
        query["batch"].pop("state")
        batch.apply_response(self.root, "batch", query)
        pages = batch.workflow.read_json(self.root / "job.json")["pages"]
        self.assertNotIn("submissionError", pages[0]["attempts"][0])
        self.assertIn("1000", pages[1]["attempts"][0]["submissionError"])
        batch.apply_response(self.root, "batch", response())
        pages = batch.workflow.read_json(self.root / "job.json")["pages"]
        self.assertNotIn("submissionError", pages[1]["attempts"][0])

    def test_recovery_validates_before_continue(self):
        with patch.object(batch, "invoke", return_value=response(True)) as cli:
            with self.assertRaisesRegex(ValueError, "已有任务"):
                self.advance("recover")
            self.assertEqual(cli.call_count, 1)
        self.args.cooldown.reset_mock()
        with patch.object(batch, "invoke", return_value=response()) as cli:
            self.advance("verify")
            self.assertEqual([c.args[2] for c in cli.call_args_list], ["get"])
