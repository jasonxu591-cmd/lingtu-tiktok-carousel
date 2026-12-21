import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest

from dashboard import track
from dashboard.indexer import Index


class RemakeTest(unittest.TestCase):
    def setUp(self):
        root = TemporaryDirectory()
        self.addCleanup(root.cleanup)
        self.root = Path(root.name).resolve()
        (self.root / "产品素材" / "示例商品").mkdir(parents=True)

    def register(self, source="https://www.tiktok.com/@demo/photo/123?lang=en", count=3):
        return track.register_remake(self.root, "a" * 32, "示例商品", source, count, "礼物")

    def test_hide_case_preserves_tasks_and_allows_new_remakes(self):
        key = self.register()
        index = Index(self.root)
        index.sync()
        before = index.snapshot()
        index.hide_remake_batches([key])
        new_key = track.register_remake(self.root, "b" * 32, "示例商品",
                                        before["batches"][0]["source"], 1, "")
        index = Index(self.root)
        index.sync()
        after = index.snapshot()
        self.assertEqual({b["id"]: b["remakeHidden"] for b in after["batches"]},
                         {key: True, new_key: False})
        self.assertEqual([s for s in after["series"] if s["batchId"] == key], before["series"])

    def test_claim_starts_all_variants_and_preserves_progress_on_retry(self):
        request = dict(requestId="c" * 32, product="示例商品", source="https://example.org/case",
                       count=3, idea="礼物")
        key = track.claim_remake(self.root, request)
        index = Index(self.root)
        index.sync()
        self.assertEqual([s["stage"] for s in index.snapshot()["series"]], ["planning"] * 3)
        path = self.root / ".dashboard" / "batches" / (key + ".json")
        batch = json.loads(path.read_text())
        batch["series"][0]["draft"] = {"theme": "保留"}
        batch["series"][1]["discardedAt"] = "2026-01-01T00:00:00Z"
        track.save(path, batch)
        self.assertEqual(track.claim_remake(self.root, request), key)
        self.assertEqual(json.loads(path.read_text()), batch)
        with self.assertRaises(ValueError):
            track.claim_remake(self.root, {**request, "idea": "不同请求"})
        self.assertNotEqual(track.claim_remake(self.root, {**request, "requestId": "d" * 32}), key)

    def test_claim_rejects_invalid_input_before_registration(self):
        request = dict(requestId="c" * 32, product="示例商品", source="分享链接", count=1, idea="")
        for bad in (dict(count=True), dict(count=101), dict(source=" "), dict(requestId="bad")):
            with self.assertRaises(ValueError):
                track.claim_remake(self.root, {**request, **bad})
        self.assertFalse(list((self.root / ".dashboard" / "batches").glob("*.json")))

    def test_lifecycle_and_retry(self):
        key = self.register()
        index = Index(self.root)

        def stages():
            index.sync()
            return sorted(item["stage"] for item in index.snapshot()["series"])

        self.assertEqual(stages(), ["pending"] * 3)
        path = self.root / ".dashboard" / "batches" / (key + ".json")
        batch = json.loads(path.read_text())
        self.assertEqual(len({entry["job"] for entry in batch["series"]}), 3)
        self.assertEqual(batch["series"][0]["planningInput"]["idea"], "礼物")
        track.start_planning(path, SimpleNamespace(id=["s01"]), batch)
        self.assertEqual(self.register(), key)
        self.assertEqual(stages(), ["pending", "pending", "planning"])
        draft = self.root / "draft.json"
        draft.write_text(json.dumps(dict(theme="礼物", cover="拆箱", pages=["首图", "结尾"])))
        track.save_draft(path, SimpleNamespace(id="s01", draft=draft), batch)
        self.assertEqual(stages(), ["pending", "pending", "planned"])
        with self.assertRaises(ValueError):
            self.register(count=2)

    def test_accepts_any_non_empty_source_link(self):
        with self.assertRaises(ValueError):
            self.register("   ")
        for index, source in enumerate((
            "https://vt.tiktok.com/Zabc/",
            "https://aiil.com",
            "https://www.xiaohongshu.com/explore/66123456",
            "复制这段分享文本 https://v.douyin.com/abc/",
        ), start=1):
            key = track.register_remake(self.root, f"{index:032x}", "示例商品", source, 1, "")
            path = self.root / ".dashboard" / "batches" / (key + ".json")
            batch = json.loads(path.read_text())
            self.assertEqual(batch["source"], source)
            self.assertEqual(batch["series"][0]["planningInput"]["url"], source)
            self.assertTrue(batch["series"][0]["name"].startswith("爆款复刻 · "))
