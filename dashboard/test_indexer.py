import json
from hashlib import sha256
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from PIL import Image

from dashboard import track
from dashboard.delivery import engines
from dashboard.indexer import Index, ReviewConflict


class IndexTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve() / "项目"
        self.index = Index(self.root)
        self.output = self.root / "交付内容" / "饰品" / "2026-12-04"
        self.folder = self.output / "2026-12-04-咖啡桌-01"
        self.job = self.root / ".work" / "咖啡桌"

    def write(self, path, data):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(data, ensure_ascii=False))

    def jpg(self, path):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"\xff\xd8\xff\xe0JFIF\x00\xff\xd9")

    def board(self):
        self.index.sync()
        return self.index.snapshot()

    def register(self):
        self.write(self.root / ".dashboard/batches/first.json", {
            "id": "first", "product": "饰品", "target": 2, "source": "https://example.com/a",
            "outputDir": str(self.output.relative_to(self.root)), "createdAt": "2026-12-04T09:00:00+08:00",
            "series": [{"id": "one", "name": "咖啡桌", "job": ".work/咖啡桌", "attention": "请确认页数"}],
        })

    def test_pending_error_is_page_specific_and_clears_after_submission(self):
        self.register()
        attempt = {"serverBatch": "b", "phase": "batch_waiting", "submissionStatus": "blocked",
                   "submissionError": "图片提示词最多 1000 个字符 https://example.com/private"}
        job = {"plan": {"pages": [{"number": 1}]}, "pages": [{"number": 1, "attempts": [attempt]}]}
        self.write(self.job / "job.json", job)
        page = self.board()["series"][0]["pages"][0]
        self.assertEqual(page["status"], "blocked")
        self.assertEqual(page["submissionError"], "图片提示词最多 1000 个字符 [已隐藏]")
        attempt["phase"] = "submission_started"
        self.write(self.job / "job.json", job)
        self.assertNotIn("submissionError", self.board()["series"][0]["pages"][0])

    def test_batch_waiting_status(self):
        for flag, expected in [(None, "waiting"), ("rate_limited", "rate_limited"), ("unconfirmed", "unconfirmed")]:
            attempt = {"serverBatch": "original", "phase": "batch_waiting",
                       "submissionStartedAt": "2026-12-21", "submissionStatus": flag}
            pages = self.index._job_pages(self.job, {"plan": {"pages": [{"number": 1}]},
                                                   "pages": [{"number": 1, "attempts": [attempt]}]})
            self.assertEqual(pages[0][1], expected)

    def test_only_series_with_a_submitted_cover_leaves_planning(self):
        self.register()
        manifest = self.root / ".dashboard/batches/first.json"
        batch = json.loads(manifest.read_text())
        batch["series"].clear()
        batch["target"] = 5
        for n in range(1, 6):
            series_id = f"s{n:02d}"
            draft = self.root / f"{series_id}.json"
            self.write(draft, {"theme": f"主题 {n}", "cover": "用实拍展示细节", "pages": ["封面", "商品对比"]})
            track.register_series(self.root, manifest, SimpleNamespace(
                id=series_id, name=f"方案 {n}", job=f".work/works/{series_id}", summary=None,
                draft=draft, cover_job=f".work/jobs/covers/{series_id}/c001",
            ), batch)
        self.assertEqual(len(self.board()["series"]), 5)
        self.assertTrue(all(item["stage"] == "planned" for item in self.board()["series"]))
        cover_job = self.root / ".work/jobs/covers/s03/c001/job.json"
        journal = {"pages": [{"number": 1, "attempts": [{"task": {"state": "quoted"}}]}]}
        self.write(cover_job, journal)
        self.assertTrue(all(item["stage"] == "planned" for item in self.board()["series"]))
        journal["pages"][0]["attempts"][0]["task"]["state"] = "submitted"
        self.write(cover_job, journal)
        items = self.board()["series"]
        self.assertEqual([item["name"] for item in items if item["stage"] == "generating"], ["方案 3"])
        self.assertEqual({item["draft"]["seriesId"] for item in items if item["stage"] == "planned"},
                         {"s01", "s02", "s04", "s05"})
        draft = next(item["draft"] for item in items if item["name"] == "方案 5")
        self.assertEqual(draft, {"seriesId": "s05", "theme": "主题 5", "cover": "用实拍展示细节",
                                 "pages": ["封面", "商品对比"]})

        preview = cover_job.parent / "候选.jpg"
        self.jpg(preview)
        request = cover_job.parent / "request.json"
        self.write(request, {"model": "cover-image-model"})
        journal["textMode"] = "local"
        journal["pages"][0]["attempts"][0].update(
            task={"state": "completed", "billingState": "captured", "chargedCredits": "36.2"}, file={"savedPath": preview.name}, requestFile=request.name,
        )
        self.write(cover_job, journal)
        generating = next(item for item in self.board()["series"] if item["name"] == "方案 3")
        self.assertEqual(generating["stage"], "generating")
        self.assertEqual([page["image"] for page in generating["pages"]], [True, False])
        self.assertEqual(generating["pages"][0]["chargedCredits"], "36.2")
        self.assertEqual(generating["pages"][0]["imageModel"], "cover-image-model")
        self.assertEqual(self.index.image(generating["id"], 1), preview)

    def test_delivery_model_follows_exported_image_instead_of_active_version(self):
        self.register()
        manifest = self.root / ".dashboard/batches/first.json"
        batch = json.loads(manifest.read_text())
        job = self.root / ".work/v2/works/one"
        batch["series"][0]["job"] = str(job)
        self.write(manifest, batch)

        cover = self.folder / "01.jpg"
        page = self.folder / "02.jpg"
        self.jpg(cover)
        self.jpg(page)
        (self.folder / "发布计划.md").write_text("发布文案")
        original = {"image": {"sha256": sha256(page.read_bytes()).hexdigest()},
                    "chargedCredits": "37.1", "parameters": {"model": "original-image-model"}}
        revision = {"image": {"sha256": sha256(b"replacement image").hexdigest()},
                    "parameters": {"model": "revision-image-model"}}
        self.write(job / "record.json", {
            "schema": 2, "id": "one", "outline": [{"number": 1}, {"number": 2}],
            "cover": {"image": original["image"], "correction": "局部修订"},
            "pages": {"2": {"active": 2, "versions": [original, revision]}},
            "exports": [{"kind": "delivery", "completedAt": "2026-12-05T09:00:00.123456+08:00",
                         "directory": str(self.folder)}],
        })

        item = self.board()["series"][0]
        self.assertEqual(item["date"], "2026-12-04")
        self.assertEqual(item["archivedAt"], "2026-12-05T01:00:00.123456+00:00")
        pages = item["pages"]
        self.assertNotIn("imageModel", pages[0])
        self.assertTrue(pages[0]["imageEdited"])
        self.assertEqual(pages[1]["chargedCredits"], "37.1")
        self.assertEqual(pages[1]["imageModel"], "original-image-model")

        page.write_bytes(page.read_bytes() + b"local edit")
        rescanned = self.board()["series"][0]
        self.assertEqual(rescanned["archivedAt"], item["archivedAt"])
        self.assertNotIn("imageModel", rescanned["pages"][1])

    def test_review_waits_for_all_pages_then_exports_only_after_confirmation(self):
        from PIL import Image

        self.register()
        image = self.job / "page.jpg"
        image.parent.mkdir(parents=True)
        Image.new("RGB", (16, 16), "white").save(image)
        attempt = {"task": {"state": "quoted"}}
        pages = [{"number": n, "attempts": [attempt] if n == 1 else []} for n in (1, 2)]
        job = {"version": 1, "outputDir": str(self.output), "plan": {"pages": [{"number": 1}, {"number": 2}]},
               "pages": pages}
        self.write(self.job / "job.json", job)
        self.assertEqual(self.board()["series"][0]["stage"], "planning")
        manifest=self.root/".dashboard/batches/first.json"
        batch=json.loads(manifest.read_text())
        p=dict(purpose="实物展示",visual="桌上的咖啡杯",copy="无",references="A01",
               sketch=dict(ratio="3:4",textBox=[8,8,80,15],layers=[["cup","杯",50,60,30,30]]))
        batch["series"][0]["draft"]=dict(theme="咖啡时间",cover="咖啡杯",pages=[p,p])
        self.write(manifest,batch)
        self.assertEqual(self.board()["series"][0]["stage"], "planned")

        attempt.update(task={"state": "submitted"}, phase="observed")
        self.write(self.job / "job.json", job)
        self.assertEqual(self.board()["series"][0]["stage"], "generating")

        attempt.update(file={"path": str(image), "sha256": sha256(image.read_bytes()).hexdigest()},
                       review={"decision": "pass"})
        self.write(self.job / "job.json", job)
        self.assertEqual(self.board()["series"][0]["stage"], "generating")

        pages[1]["attempts"] = [attempt]
        self.write(self.job / "job.json", job)
        self.assertEqual(self.board()["series"][0]["stage"], "review")
        self.assertFalse(self.board()["series"][0]["canDeliver"])

        draft = self.job / "发布计划.md"
        draft.write_text("## 购物车标题\n咖啡桌\n\n## 发布内容\n发布文案\n")
        ready = self.board()["series"][0]
        self.assertTrue(ready["canDeliver"])
        self.assertEqual(self.index.publication(ready["id"]), draft)
        legacy, _ = engines()
        with patch.object(legacy, "BOARD_ROOT", self.root), self.assertRaisesRegex(ValueError, "确认交付"):
            legacy.deliver(self.job, job, SimpleNamespace(publication_file=draft, name="咖啡桌", date="2026-12-04"))
        self.assertFalse(self.folder.exists())
        self.assertEqual(self.board()["series"][0]["stage"], "review")

        board = self.index.review_series(ready["id"], ready["reviewToken"], "revise", 2, "第二页换个角度")
        waiting = board["series"][0]
        self.assertFalse(waiting["canDeliver"])
        self.assertEqual(waiting["pages"][1]["feedback"], "第二页换个角度")
        with self.assertRaises(ReviewConflict):
            self.index.review_series(ready["id"], ready["reviewToken"], "deliver")

        replacement = self.job / "new-page.jpg"
        Image.new("RGB", (16, 16), "blue").save(replacement)
        pages[1]["attempts"] = [{**attempt, "file": {
            "path": str(replacement), "sha256": sha256(replacement.read_bytes()).hexdigest(),
        }}]
        self.write(self.job / "job.json", job)
        ready = self.board()["series"][0]
        self.assertTrue(ready["canDeliver"])
        publication = self.index.publication_content(ready["id"])
        edited = "## 购物车标题\n咖啡桌\n\n## 发布内容\n网页修改后的文案\n"
        saved = self.index.save_publication(ready["id"], publication["version"], edited)["series"][0]
        self.assertNotEqual(saved["reviewToken"], ready["reviewToken"])
        with self.assertRaises(ReviewConflict):
            self.index.save_publication(ready["id"], publication["version"], "另一处未同步的修改")
        delivered = self.index.review_series(ready["id"], saved["reviewToken"], "deliver")
        self.assertTrue(delivered["series"][0]["hasStoryboard"])
        self.assertEqual(track.storyboard_library.library(self.root,"饰品")["patterns"][0]["name"],"咖啡时间")
        reasons=list(track.storyboard_library.records(self.root,"reviews"))
        self.assertIn("第二页换个角度",[record["note"] for record in reasons])
        self.assertEqual(delivered["series"][0]["stage"], "delivered")
        recorded = json.loads((self.job / "job.json").read_text())["deliveryCompletedAt"]
        self.assertEqual(delivered["series"][0]["archivedAt"], recorded)
        self.assertEqual(sorted(p.name for p in self.folder.iterdir()), ["01.jpg", "02.jpg", "发布计划.md"])
        self.assertEqual((self.folder / "发布计划.md").read_text(), edited)
        self.assertFalse(self.index.publication_content(ready["id"])["editable"])
        with self.assertRaises(ReviewConflict):
            self.index.save_publication(ready["id"], publication["version"], "已交付后的修改")
        self.assertEqual(self.index.review_series(ready["id"], ready["reviewToken"], "deliver")["series"],
                         delivered["series"])

    def test_discard_preserves_plan_and_generated_files(self):
        self.register()
        image = self.job / "first.jpg"
        self.jpg(image)
        self.write(self.job / "job.json", {"pages": [{"number": 1, "attempts": [
            {"file": {"path": str(image)}},
        ]}]})
        ready = self.board()["series"][0]
        self.assertEqual(ready["stage"], "review")
        self.assertEqual(self.index.review_series(ready["id"], ready["reviewToken"], "discard")["series"], [])
        self.assertTrue(image.exists())
        self.assertTrue((self.job / "job.json").exists())

    def test_v2_review_accepts_the_current_version_and_uses_its_exporter(self):
        self.register()
        work_root = self.root / ".work" / "v2"
        workdir = work_root / "works" / "one"
        manifest = self.root / ".dashboard/batches/first.json"
        data = json.loads(manifest.read_text())
        data["series"][0]["job"] = str(workdir)
        self.write(manifest, data)
        image = work_root / "assets" / "cover.jpg"
        image.parent.mkdir(parents=True)
        Image.new("RGB", (24, 42), "red").save(image, xmp=b"<sample>AI-generated</sample>")
        self.write(workdir / "record.json", {
            "schema": 2, "id": "one", "name": "咖啡桌", "date": "2026-12-04",
            "outputDir": str(self.output), "policy": "manual", "test": False,
            "revision": 1, "outline": [{"number": 1}], "pages": {},
            "cover": {"image": {"path": str(image), "sha256": sha256(image.read_bytes()).hexdigest()}},
            "reviews": [{"stage": "ai", "revision": 1, "decision": "pass"}], "exports": [],
        })
        waiting = self.board()["series"][0]
        self.assertFalse(waiting["canDeliver"])
        self.assertEqual(waiting["seriesId"], data["series"][0]["id"])
        plan = workdir / "发布计划.md"
        plan.write_text(" \n")
        invalid = self.board()["series"][0]
        self.assertTrue(invalid["publication"])
        self.assertFalse(invalid["canDeliver"])
        self.assertIn("发布计划不能为空", invalid["deliveryBlocker"])
        with self.assertRaisesRegex(ReviewConflict, "发布计划不能为空"):
            self.index.review_series(invalid["id"], invalid["reviewToken"], "deliver")
        self.assertEqual(len(json.loads((workdir / "record.json").read_text())["reviews"]), 1)
        self.assertFalse(self.folder.exists())
        publication = self.index.publication_content(waiting["id"])
        with self.assertRaises(ReviewConflict):
            self.index.save_publication(waiting["id"], publication["version"], " \t\n")
        text = "发布文案 #咖啡桌\n"
        ready = self.index.save_publication(waiting["id"], publication["version"], text)["series"][0]
        self.assertTrue(ready["canDeliver"])
        legacy, v2 = engines()
        with patch.object(legacy, "BOARD_ROOT", self.root), self.assertRaisesRegex(ValueError, "确认交付"):
            v2.Production(work_root).export({"id": "one", "publication": str(workdir / "发布计划.md")}, preview=False)
        self.assertFalse(self.folder.exists())
        self.assertEqual(self.board()["series"][0]["stage"], "review")
        result = self.index.review_series(ready["id"], ready["reviewToken"], "deliver")
        self.assertEqual(result["series"][0]["stage"], "delivered")
        with Image.open(self.folder / "01.jpg") as exported:
            self.assertEqual(exported.size, (24, 42))
            self.assertNotIn("xmp", exported.info)
        with Image.open(image) as original:
            self.assertIn("xmp", original.info)
        self.assertEqual((self.folder / "发布计划.md").read_text(), text)
        journal = json.loads((workdir / "record.json").read_text())
        self.assertEqual(journal["reviews"][-1]["stage"], "human")

    def test_v2_composed_page_needing_rework_is_previewable_without_delivery(self):
        self.register()
        work_root = self.root / ".work" / "v2"
        workdir = work_root / "works" / "one"
        manifest = self.root / ".dashboard/batches/first.json"
        batch = json.loads(manifest.read_text())
        batch["series"][0]["job"] = str(workdir)
        self.write(manifest, batch)
        cover = workdir / "cover.jpg"
        pending = work_root / "jobs" / "p02"
        composed = pending / "composed.jpg"
        self.jpg(cover)
        self.jpg(composed)
        self.write(workdir / "record.json", {
            "schema": 2, "id": "one", "outputDir": str(self.output),
            "outline": [{"number": 1}, {"number": 2}],
            "cover": {"image": {"path": str(cover)}},
            "pages": {"2": {"pending": {"job": str(pending)}}},
        })
        attempt = {"file": {"savedPath": composed.name}}
        job = {"textMode": "local", "pages": [{"number": 1, "attempts": [attempt]}]}
        self.write(pending / "job.json", job)
        self.assertEqual(self.board()["series"][0]["stage"], "generating")

        attempt["review"] = {"decision": "rework"}
        self.write(pending / "job.json", job)
        ready = self.board()["series"][0]
        self.assertEqual(ready["stage"], "review")
        self.assertEqual(ready["pages"][1]["status"], "rework")
        self.assertEqual(self.index.image(ready["id"], 2), composed)
        self.assertFalse(ready["canDeliver"])
        with self.assertRaisesRegex(ReviewConflict, "第 2 页尚未通过质检"):
            self.index.review_series(ready["id"], ready["reviewToken"], "deliver")

    def test_delivery_and_registered_retries_have_one_stable_identity(self):
        self.register()
        board = self.board()
        self.assertEqual(len(board["batches"]), 1)
        series = board["series"][0]
        self.assertEqual(series["status"], "planning")
        self.assertEqual(series["attention"], "请确认页数")
        key = series["id"]

        image = self.job / "待验收/01-check.jpg"
        self.jpg(image)
        first = {"number": 1, "attempts": [{"review": {"decision": "pass"}, "file": {"savedPath": str(image)}}]}
        second = {"number": 2, "attempts": [{"review": {"decision": "rework"}}, {"phase": "batch_waiting"}]}
        job = {"pages": [first, second], "plan": {"pages": [{"number": 1}, {"number": 2}]}}
        self.write(self.job / "job.json", job)
        active = self.board()["series"][0]
        self.assertEqual(active["status"], "rework")
        self.assertEqual([p["status"] for p in active["pages"]], ["passed", "rework"])
        self.assertEqual(self.index.image(key, 1), image)

        job["delivery"] = str(self.root.parent / self.folder.relative_to(self.root))
        self.write(self.job / "job.json", job)
        self.jpg(self.folder / "01.jpg")
        (self.folder / "发布计划.md").write_text("文案")
        self.assertEqual(len(self.board()["series"]), 1)
        self.assertIsNone(self.index.folder(key))  # Only one of two promised pages is present.
        self.jpg(self.folder / "02.jpg")
        board = self.board()
        self.assertEqual(len(board["series"]), 1)
        self.assertEqual(board["series"][0]["id"], key)
        self.assertEqual(board["series"][0]["status"], "delivered")
        self.assertEqual(self.index.image(key, 2), self.folder / "02.jpg")
        self.assertEqual(self.index.publication(key), self.folder / "发布计划.md")
        self.assertEqual(self.index.folder(key), self.folder)

    def test_local_text_page_shows_composition_state_then_uses_composed_image(self):
        self.register()
        original = self.job / "downloads/original.jpg"
        self.jpg(original)
        attempt = {"task": {"state": "completed"}, "file": {"path": str(original)}}
        job = {"textMode": "local", "pages": [{"number": 1, "attempts": [attempt]}]}
        self.write(self.job / "job.json", job)
        series = self.board()["series"][0]
        self.assertEqual(series["status"], "compose")
        self.assertEqual(series["pages"][0], {"number": 1, "status": "compose", "image": False})

        composed = self.job / "待验收/01-composed.jpg"
        self.jpg(composed)
        attempt["file"]["savedPath"] = str(composed)
        self.write(self.job / "job.json", job)
        series = self.board()["series"][0]
        self.assertEqual(series["pages"][0]["status"], "review")
        self.assertEqual(self.index.image(series["id"], 1), composed)

    def test_trashing_registered_delivery_preserves_history_and_detects_finder_restore(self):
        self.register()
        self.write(self.job / "job.json", {"delivery": str(self.folder)})
        self.jpg(self.folder / "01.jpg")
        (self.folder / "发布计划.md").write_text("文案")
        rendition = self.board()["series"][0]
        self.assertTrue(rendition["trashable"])
        trash = self.root / "test-trash"
        with self.assertRaises(ValueError):
            self.index.trash_delivery(rendition["id"], "stale", lambda path: path.rename(trash))
        self.assertTrue(self.folder.exists())

        def failing_move(_):
            raise OSError("trash unavailable")

        with self.assertRaises(OSError):
            self.index.trash_delivery(rendition["id"], rendition["updatedAt"], failing_move)
        self.assertTrue(self.folder.exists())
        result = self.index.trash_delivery(rendition["id"], rendition["updatedAt"], lambda path: path.rename(trash))
        self.assertEqual(result["series"][0]["status"], "trashed")
        self.assertEqual(result["series"][0]["pages"], [])
        self.assertFalse(self.folder.exists())
        self.assertIsNone(self.index.image(rendition["id"], 1))
        self.index = Index(self.root)
        self.assertEqual(self.board()["series"][0]["status"], "trashed")
        trash.rename(self.folder)
        self.assertEqual(self.board()["series"][0]["status"], "delivered")

    def test_trashing_standalone_removes_only_that_delivery(self):
        other = self.folder.with_name("2026-12-04-其他-02")
        for folder in (self.folder, other):
            self.jpg(folder / "01.jpg")
            (folder / "发布计划.md").write_text("文案")
        rendition = next(s for s in self.board()["series"] if s["name"] == "咖啡桌")
        trash = self.root / "test-trash"
        result = self.index.trash_delivery(rendition["id"], rendition["updatedAt"], lambda path: path.rename(trash))
        self.assertEqual([s["name"] for s in result["series"]], ["其他"])
        self.assertTrue(other.is_dir())
        self.assertTrue(trash.is_dir())

    def test_bulk_trash_reports_stale_entries_and_moves_the_rest(self):
        other = self.folder.with_name("2026-12-04-其他-02")
        for folder in (self.folder, other):
            self.jpg(folder / "01.jpg")
            (folder / "发布计划.md").write_text("文案")
        by_name = {item["name"]: item for item in self.board()["series"]}
        current, stale = by_name["咖啡桌"], by_name["其他"]
        trash = self.root / "test-trash"
        result = self.index.trash_deliveries(
            {stale["id"]: "stale", current["id"]: current["updatedAt"]},
            lambda path: path.rename(trash),
        )
        self.assertEqual(set(result["failures"]), {stale["id"]})
        self.assertEqual([item["id"] for item in result["board"]["series"]], [stale["id"]])
        self.assertTrue(other.is_dir())
        self.assertTrue(trash.is_dir())

    def test_progress_removal_supports_unstarted_work_and_deliveries_in_one_batch(self):
        self.register()
        manifest = self.root / ".dashboard/batches/first.json"
        batch = json.loads(manifest.read_text())
        batch["series"].append({"id": "two", "name": "进行中", "job": ".work/current"})
        self.write(manifest, batch)
        journal = self.root / ".work/current/job.json"
        self.write(journal, {"pages": [{"number": 1, "attempts": [
            {"task": {"state": "submitted"}, "phase": "observed"},
        ]}]})
        self.jpg(self.folder / "01.jpg")
        (self.folder / "发布计划.md").write_text("文案")
        board = self.board()
        planning = next(item for item in board["series"] if item["stage"] == "planning")
        generating = next(item for item in board["series"] if item["stage"] == "generating")
        delivered = next(item for item in board["series"] if item["stage"] == "delivered")
        result = self.index.remove_progress({
            planning["id"]: ("planning", planning["updatedAt"]),
            generating["id"]: ("planning", generating["updatedAt"]),
            delivered["id"]: ("delivered", delivered["updatedAt"]),
        })
        self.assertEqual(set(result["failures"]), {generating["id"]})
        remaining = {item["id"]: item for item in result["board"]["series"]}
        self.assertEqual(set(remaining), {generating["id"], delivered["id"]})
        self.assertTrue(remaining[delivered["id"]]["progressHidden"])
        self.assertTrue(remaining[delivered["id"]]["trashable"])
        self.assertEqual(self.index.image(delivered["id"], 1), self.folder / "01.jpg")
        self.assertEqual(self.index.publication(delivered["id"]).read_text(), "文案")

        result = self.index.remove_progress({
            generating["id"]: (generating["status"], generating["updatedAt"]),
        })
        self.assertEqual(result["failures"], {})
        self.assertTrue(journal.is_file())
        self.index = Index(self.root)
        self.assertEqual(self.board()["series"], [remaining[delivered["id"]]])

    def test_trashing_progress_saves_only_the_selected_entry_and_rolls_back_a_failed_move(self):
        self.register()
        manifest = self.root / ".dashboard/batches/first.json"
        batch = json.loads(manifest.read_text())
        original = batch["series"][0]
        batch["series"].append({"id": "two", "name": "第二套"})
        self.write(manifest, batch)
        journal = self.job / "job.json"
        self.write(journal, {"pages": [{"number": 1}]})
        items = self.board()["series"]
        selected = next(item for item in items if item["name"] == original["name"])
        other = next(item for item in items if item != selected)
        trash = self.root / "test-trash.json"

        def move(path):
            if json.loads(path.read_text())["series"] != [original]:
                raise OSError("无法移到废纸篓")
            path.rename(trash)

        result = self.index.remove_progress(
            {item["id"]: (item["status"], item["updatedAt"]) for item in items}, move_to_trash=move,
        )
        self.assertEqual(set(result["failures"]), {other["id"]})
        self.assertEqual([item["id"] for item in result["board"]["series"]], [other["id"]])
        self.assertEqual(json.loads(trash.read_text()), {**batch, "series": [original]})
        updated = json.loads(manifest.read_text())["series"]
        self.assertTrue(updated[0]["discardedAt"])
        self.assertEqual(updated[1], batch["series"][1])
        self.assertTrue(journal.is_file())

    def test_hiding_registered_delivery_from_progress_keeps_it_in_library(self):
        self.register()
        self.write(self.job / "job.json", {"delivery": str(self.folder)})
        self.jpg(self.folder / "01.jpg")
        (self.folder / "发布计划.md").write_text("文案")
        delivered = self.board()["series"][0]
        result = self.index.remove_progress({delivered["id"]: ("delivered", delivered["updatedAt"])})
        self.assertEqual(result["failures"], {})
        self.assertEqual(result["board"]["series"], [{**delivered, "progressHidden": True}])
        self.assertTrue(self.folder.is_dir())
        trash = self.root / "test-trash"
        result = self.index.trash_delivery(delivered["id"], delivered["updatedAt"], lambda path: path.rename(trash))
        self.assertEqual(result["series"][0]["status"], "trashed")
        self.assertEqual((trash / "发布计划.md").read_text(), "文案")

    def test_standalone_delivery_and_no_exposure_of_outside_files(self):
        self.jpg(self.folder / "01.jpg")
        self.assertEqual(self.board()["series"], [])
        (self.folder / "发布计划.md").write_text("文案")
        historical = self.board()["series"][0]
        self.assertIsNone(historical["batchId"])
        self.assertEqual(historical["status"], "delivered")
        self.assertEqual(self.board()["products"], ["饰品"])

        self.register()
        outside = self.root.parent / "unrelated.jpg"
        self.jpg(outside)
        (self.folder / "01.jpg").unlink()
        (self.folder / "01.jpg").symlink_to(outside)
        self.assertIsNone(self.index.image(historical["id"], 1))
        self.write(self.job / "job.json", {"pages": [
            {"number": 1, "attempts": [{"file": {"path": str(outside)}, "task": {"state": "processing"}}]},
        ]})
        board = self.board()
        active = board["series"][0]
        self.assertEqual(len(board["series"]), 1)
        self.assertFalse(active["pages"][0]["image"])
        self.assertIsNone(self.index.image(active["id"], 1))

    def test_interrupted_export_retains_prior_same_day_delivery(self):
        self.register()
        self.jpg(self.folder / "01.jpg")
        (self.folder / "发布计划.md").write_text("相同文案")
        time.sleep(0.02)
        self.write(self.job / "job.json", {"pages": [{"number": 1}, {"number": 2}]})
        stage = self.job / ".remake-export-fixture"
        self.jpg(stage / "01.jpg")
        self.jpg(stage / "02.jpg")
        (stage / "发布计划.md").write_text("相同文案")
        other = self.output / "2026-12-04-咖啡桌-02"
        self.jpg(other / "01.jpg")
        (other / "发布计划.md").write_text("相同")
        for complete in [False, True]:
            if complete:
                self.jpg(other / "02.jpg")
                (other / "发布计划.md").write_text("相同文案")
            rows = self.board()["series"]
            self.assertEqual(len(rows), 2)
            delivered = [s for s in rows if s["status"] == "delivered"]
            self.assertEqual([self.index.folder(s["id"]) for s in delivered], [self.folder])

        final = self.output / "2026-12-04-咖啡桌-03"
        self.jpg(final / "01.jpg")
        self.jpg(final / "02.jpg")
        (final / "发布计划.md").write_text("相同文案")
        self.write(self.job / "job.json", {"pages": [{"number": 1}, {"number": 2}], "delivery": str(final)})
        rows = self.board()["series"]
        self.assertEqual({self.index.folder(s["id"]) for s in rows}, {self.folder, final})

    def test_malformed_fields_do_not_block_other_jobs(self):
        self.register()
        self.write(self.job / "job.json", {"plan": {"pages": 12}, "pages": [
            {"number": 1, "attempts": 7}, {"number": 2, "attempts": [{"phase": [], "file": 1,
                                                                       "review": "pass", "task": ["x"]}]},
        ]})
        self.write(self.root / ".dashboard/batches/other.json", {
            "id": "other", "product": "另一个产品", "target": 1, "series": 7,
        })
        self.jpg(self.folder / "01.jpg")
        (self.folder / "发布计划.md").write_text("文案")
        board = self.board()
        self.assertEqual(len(board["batches"]), 2)
        self.assertEqual(len(board["series"]), 2)
        current = next(s for s in board["series"] if s["batchId"] == "first")
        self.assertEqual([p["status"] for p in current["pages"]], ["planned", "planned"])


if __name__ == "__main__":
    unittest.main()
