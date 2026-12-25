import base64
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi import HTTPException
from PIL import Image
from pydantic import ValidationError

from creator_tasks import CreatorTasks, Selection, SubmitRequest
from indexer import Index
from product_library import read_products


class CreatorTaskTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.hall = CreatorTasks(self.root, Index(self.root))
        self.key = "a" * 64
        self.detail = dict(id="cup", name="杯子", accountId=3, suggestedCount=2, binding=self.key,
                           description="白瓷杯", sellingPoints="轻巧", imageCount=1)
        self.calls = []
        self.receipt = {"found": False}
        self.fail = False
        self.downloads = 0
        mock = patch("creator_tasks.call", side_effect=self.service)
        mock.start()
        self.addCleanup(mock.stop)
        self.name = self.hall.import_product("cup", 3)["product"]
        self.folder = self.root / "交付内容" / self.name / "2026-12-01" / "2026-12-01-桌面-01"
        self.folder.mkdir(parents=True)
        (self.folder / "发布计划.md").write_text("test")
        self.cover = self.folder / "01.jpg"
        Image.new("RGB", (200, 250), "red").save(self.cover)
        Image.new("RGB", (200, 250), "blue").save(self.folder / "02.jpg")
        self.hall.index.sync()
        self.selected = [Selection(**self.hall.preview(self.key)["covers"][0])]

    def service(self, operation, *args, payload=None):
        if operation == "product":
            if "--output-dir" in args:
                self.downloads += 1
                dest = Path(args[-1])
                dest.mkdir()
                Image.new("RGB", (200, 250), "white").save(dest / "0.img", "JPEG")
            return self.detail
        if operation == "receipt":
            return self.receipt
        self.assertEqual(operation, "submit")
        self.calls.append(payload)
        if self.fail:
            raise HTTPException(503, "timeout")
        return {"id": "batch"}

    def test_mixed_cover_references(self):
        from creator_references import resolve
        ref = dict(url="https://example.test/original", expiresAt="2099-01-01T00:00:00Z", expiresIn=3600)
        with patch("creator_references.call", return_value=ref) as hall, \
                patch("creator_references.checked_cli", return_value=("ready", "cli")), \
                patch("creator_references.cli_data", return_value=dict(ref, url="https://example.test/mine")) as own:
            data = resolve(self.root, self.name, ["SH01", "SH01"], [("p", "m"), ("p", "m")])
            self.assertEqual([r["source"] for r in data["images"]], ["merchant", "mine"])
            hall.assert_called_once_with("product", "cup", "--account-id", "3", "--binding", self.key,
                                         "--reference-sha256", data["images"][0]["sha256"])
            own.assert_called_once_with("cli", "inspiration", "products", "images", "reference-url", "p", "m")
            hall.return_value = {}
            with self.assertRaises(ValueError):
                resolve(self.root, self.name, ["SH01"], [("p", "m")])
            own.assert_called_once()
            with self.assertRaises(ValueError):
                resolve(self.root, self.name, ["SH99"], [])

    def test_cancel_keeps_linked_library_product(self):
        import json
        from creator_tasks import INDEX
        path = self.root / "产品素材" / self.name / INDEX
        data = json.loads(path.read_text(encoding="utf-8"))
        data["hall_linked_existing"] = True
        path.write_text(json.dumps(data), encoding="utf-8")
        self.assertTrue(self.hall.tasks(3)[0]["linkedExisting"])
        result = self.hall.cancel_task(self.key, 3, delete_local=True)
        self.assertFalse(result["localDeleted"])
        self.assertTrue(path.exists())

    def test_import_reuse_and_delivery(self):
        self.assertEqual(self.hall.import_product("cup", 3)["product"], self.name)
        self.assertEqual(self.downloads, 1)
        self.assertEqual(self.hall.tasks(4), [])
        self.assertIn("白瓷杯", read_products(self.root)[0]["description"])
        self.assertEqual(self.hall.submit(self.key, self.selected), {"batch": "batch"})
        self.assertEqual(self.calls[0]["images"], [base64.b64encode(self.cover.read_bytes()).decode()])
        with self.assertRaises(HTTPException):
            self.hall.submit(self.key, self.selected)
        self.assertEqual(len(self.calls), 1)

    def test_reject_changed_cover_and_reference(self):
        Image.new("RGB", (200, 250), "green").save(self.cover)
        with self.assertRaises(HTTPException):
            self.hall.submit(self.key, self.selected)
        Image.new("RGB", (200, 250), "white").save(self.cover)
        self.assertIn("参考图", self.hall.preview(self.key)["covers"][0]["issue"])
        with self.assertRaises(ValidationError):
            SubmitRequest(confirmed=False, covers=self.selected)
        with self.assertRaises(HTTPException):
            self.hall.submit(self.key, [Selection(id="other", digest="b" * 64)])
        self.assertFalse(self.calls)

    def test_timeout_and_identical_retry(self):
        self.fail = True
        with self.assertRaises(HTTPException):
            self.hall.submit(self.key, self.selected)
        request = self.calls[0]["requestId"]
        self.assertTrue(self.hall.preview(self.key)["covers"][0]["used"])
        self.fail = False
        self.assertEqual(self.hall.submit(self.key, self.selected, request)["batch"], "batch")
        self.assertEqual(self.calls[0], self.calls[1])

    def test_receipt_after_timeout_skips_resubmit(self):
        self.fail = True
        with self.assertRaises(HTTPException):
            self.hall.submit(self.key, self.selected)
        self.receipt = {"found": True, "id": "earlier"}
        request = self.calls[0]["requestId"]
        self.assertEqual(self.hall.submit(self.key, self.selected, request)["batch"], "earlier")
        self.assertEqual(len(self.calls), 1)

    def test_sync_updates_document_and_appends_new_images_without_overwriting_catalog(self):
        catalog_path = self.root / "产品素材" / self.name / "产品素材清单.md"
        catalog_path.write_text(catalog_path.read_text(encoding="utf-8") + "\n自定义分析笔记\n", encoding="utf-8")
        self.detail["document"] = "## 产品介绍\n\n完整介绍内容\n\n## 目标人群\n\n- 户外玩家"
        diff = self.hall.local_diff(self.detail)
        self.assertEqual(diff["localProduct"], self.name)
        self.assertTrue(diff["documentChanged"])
        self.assertTrue(diff["hasUpdate"])

        result = self.hall.sync_product("cup", 3)
        self.assertTrue(result["documentUpdated"])
        self.assertEqual(result["addedImages"], 0)
        desc = read_products(self.root)[0]["description"]
        self.assertIn("完整介绍内容", desc)
        self.assertIn("## 目标人群", desc)
        self.assertIn("自定义分析笔记", catalog_path.read_text(encoding="utf-8"))
        self.assertFalse(self.hall.local_diff(self.detail)["hasUpdate"])

    def test_changed_authorization(self):
        self.detail.update(binding="b"*64, accountId=5)
        with self.assertRaises(HTTPException):
            self.hall.preview(self.key)
        with self.assertRaises(HTTPException):
            self.hall.import_product("cup", 3)
        self.assertFalse(self.calls)

    def test_task_stats_and_cancel(self):
        tasks_with_stats = self.hall.tasks(3, {"cup": {"submitted": 5, "selected": 2}})
        self.assertEqual(tasks_with_stats[0]["submittedCount"], 5)
        self.assertEqual(tasks_with_stats[0]["selectedCount"], 2)

        tasks_fallback = self.hall.tasks(3)
        self.assertEqual(tasks_fallback[0]["submittedCount"], 0)
        self.assertIsNone(tasks_fallback[0]["selectedCount"])

        # Cancel without deleting local product folder
        res = self.hall.cancel_task(self.key, 3, delete_local=False)
        self.assertTrue(res["removed"])
        self.assertFalse(res["localDeleted"])
        self.assertEqual(self.hall.tasks(3), [])
        self.assertTrue((self.root / "产品素材" / self.name).is_dir())

        # Re-import and cancel with delete_local=True
        self.hall.import_product("cup", 3)
        res2 = self.hall.cancel_task(self.key, 3, delete_local=True)
        self.assertTrue(res2["removed"])
        self.assertTrue(res2["localDeleted"])
        self.assertEqual(self.hall.tasks(3), [])
        self.assertFalse((self.root / "产品素材" / self.name).exists())
