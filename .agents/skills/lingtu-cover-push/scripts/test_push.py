import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import push


class Hall(push.API):
    account = 1
    available = 4
    submissions = 0
    version = "1" * 64

    def call(self, path, body=None):
        if path == "creator-hall?productId=demo":
            return dict(id="demo", name="Demo", accountId=self.account,
                        creatorGrant="test", suggestedCount=self.available)
        if path == "creator-hall?productId=demo&overwrite=FM-ABCDEF012345":
            return dict(code="FM-ABCDEF012345", expectedVersion=self.version, accountId=self.account, productId="demo")
        if path == "covers/hall":
            data = json.loads(body)
            self.overwrite = data.pop("overwrite", None)
            assert set(data) == {"productId", "creatorGrant", "requestId", "images"}
            self.request = data["requestId"]
            self.submissions += 1
            return {"id": "batch"}
        if path == "creator-hall?requestId=" + self.request:
            return dict(found=True, id="batch", accountId=self.account, productId="demo",
                        covers=[dict(code="FM-ABCDEF012345", version="0" * 64,
                                     publishedAt="today", withdrawnAt=None)])
        raise AssertionError(path)


class TestHall(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name)
        self.db = push.store(self.home)
        self.addCleanup(self.db.close)
        self.api = Hall("local")
        folder = self.home / "交付内容" / "demo"
        folder.mkdir(parents=True)
        (folder / "01.jpg").write_bytes(b"\xff\xd8\xfftest")
        (self.home / "account-id").write_text("1")
        with patch.object(sys, "argv", ["push.py", "--root", temp.name, "push", "demo",
                                        "--target", "demo", "--files", "交付内容/demo/01.jpg"]):
            self.args = push.parse()
        self.assertEqual(self.args.env, "local")

    def run_push(self):
        return push.run(self.args, self.api, self.db, self.home)

    def test_account_change(self):
        self.args.send = self.run_push()["planId"]
        self.api.account = 56
        with self.assertRaisesRegex(ValueError, "账号"):
            self.run_push()
        self.assertEqual(self.api.submissions, 0)

    def test_quota(self):
        self.api.available = 0
        with self.assertRaisesRegex(ValueError, "剩余"):
            self.run_push()

    def test_receipt_and_dedup(self):
        self.args.send = self.run_push()["planId"]
        self.assertEqual(self.run_push()["sent"]["batch"], "batch")
        self.args.send = None
        self.assertEqual(self.run_push()["skipped"][0]["code"], "FM-ABCDEF012345")
        self.assertEqual(self.api.submissions, 1)

    def test_overwrite(self):
        self.args.overwrite = "FM-ABCDEF012345"
        self.api.available = 0
        plan = self.run_push()
        self.args.send = plan["planId"]
        self.api.version = "2" * 64
        with self.assertRaisesRegex(ValueError, "重新预览"):
            self.run_push()
        self.assertEqual(self.api.submissions, 0)
        self.api.version = "1" * 64
        result = self.run_push()
        self.assertEqual(self.api.overwrite, plan["overwrite"])
        self.assertEqual(result["sent"]["covers"][0]["code"], self.args.overwrite)

    def test_lost_reply(self):
        self.args.send = self.run_push()["planId"]
        detail = self.api.hall("productId=demo")
        with patch.object(self.api, "hall", side_effect=[detail, TimeoutError]):
            with self.assertRaises(TimeoutError):
                self.run_push()
        self.args.command = "retry"
        self.args.request = self.api.request
        self.assertEqual(self.run_push()["batch"], "batch")
        self.assertEqual(self.api.submissions, 1)
