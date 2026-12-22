from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from contextlib import redirect_stderr, redirect_stdout
from io import BytesIO, StringIO
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from PIL import Image, ImageChops, ImageFont

from dashboard import cover_planning, track
from dashboard.indexer import Index


class CoverPlanningTest(unittest.TestCase):
    def test_positioned_hooks_stay_inside_the_safe_area(self):
        original = Image.new("RGB", (237, 419), "gray")
        preview = original.copy()
        with patch.object(cover_planning, "caption_font", return_value=ImageFont.load_default(size=16)):
            cover_planning.write_caption(preview, "Hook", [0.50, 0.81, 0.50, 0.19])
            with self.assertRaisesRegex(ValueError, "安全区"):
                cover_planning.write_caption(original.copy(), "Hook", [0.91, 0.8, 0.09, 0.2])

        ink = ImageChops.difference(original, preview).getbbox()
        self.assertIsNotNone(ink)
        left, top, right, bottom = ink
        self.assertGreaterEqual(left, 24)
        self.assertGreaterEqual(top, 42)
        self.assertLessEqual(right, 213)
        self.assertLessEqual(bottom, 377)

    def test_positioned_captions_only_appear_in_previews_and_stay_with_the_plan(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary).resolve()
            grid_id = "a" * 32
            plain_id = "b" * 32
            product = "测试商品"
            (root / "产品素材" / product).mkdir(parents=True)
            buffer = BytesIO()
            Image.new("RGB", (800, 1200), "gray").save(buffer, format="PNG")
            captions = [{"text": "Look closer", "box": [0.2, 0.8, 0.75, 0.15]}] * 16
            content = buffer.getvalue()
            with patch.object(cover_planning, "caption_font", return_value=ImageFont.load_default(size=16)):
                codes = cover_planning.save_grid(root, grid_id, content, captions)
                self.assertEqual(cover_planning.save_grid(root, grid_id, content, captions), codes)
            cover_planning.save_grid(root, plain_id, content)

            plain = cover_planning.cell_image(root, plain_id, 1)
            reference = cover_planning.cell_image(root, grid_id, 1)
            preview = cover_planning.cell_preview(root, grid_id, 1)
            self.assertEqual(reference.read_bytes(), plain.read_bytes())
            self.assertEqual(cover_planning.cell_preview(root, plain_id, 1), plain)
            with Image.open(reference) as before, Image.open(preview) as after:
                diff = ImageChops.difference(before, after)
                self.assertIsNotNone(diff.crop((40, 240, 190, 286)).getbbox())
                self.assertIsNone(diff.crop((0, 100, 200, 220)).getbbox())
            batch, _ = cover_planning.register_batch(root, grid_id, product, "", [1])
            path = root / ".dashboard" / "batches" / f"{batch}.json"
            planning = json.loads(path.read_text())["series"][0]["planningInput"]
            self.assertEqual(root / planning["reference"], reference)
            self.assertEqual(planning["caption"], "Look closer")

    def test_request_file_binds_the_product_and_idea_to_one_grid(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary).resolve()
            grid_id = "e" * 32
            product = "1203-测试背心"
            (root / "产品素材" / product).mkdir(parents=True)
            origin = "http://127.0.0.1:47321"
            path = cover_planning.save_request(root, grid_id, product, "测试想法", origin)
            self.assertEqual(path, f".dashboard/cover-requests/{grid_id}.json")
            self.assertEqual(json.loads((root / path).read_text(encoding="utf-8")),
                             {"gridId": grid_id, "product": product, "idea": "测试想法", "origin": origin})
            self.assertEqual(cover_planning.save_request(root, grid_id, product, "测试想法", origin), path)
            with self.assertRaises(cover_planning.GridConflict):
                cover_planning.save_request(root, grid_id, product, "其他想法", origin)
            with self.assertRaises(ValueError):
                cover_planning.save_request(root, grid_id, "../其他目录", "", origin)

    def test_pending_groups_follow_image_generation_time(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary).resolve()
            older, newer = "a" * 32, "b" * 32
            origin = "http://127.0.0.1:47321"
            for grid_id, product in ((older, "先生成"), (newer, "后生成")):
                (root / "产品素材" / product).mkdir(parents=True)
                cover_planning.save_request(root, grid_id, product, "", origin)
                buffer = BytesIO()
                Image.new("RGB", (40, 40)).save(buffer, format="PNG")
                cover_planning.save_grid(root, grid_id, buffer.getvalue())
            cover_planning.register_batch(root, older, "先生成", "", [1])
            batch = root / ".dashboard" / "batches" / f"cover-{older}.json"
            saved = json.loads(batch.read_text(encoding="utf-8"))
            saved["createdAt"] = "2099-01-01T00:00:00+00:00"
            batch.write_text(json.dumps(saved), encoding="utf-8")
            os.utime(root / ".dashboard" / "cover-grids" / older / "original", (1_700_000_000, 1_700_000_000))
            os.utime(root / ".dashboard" / "cover-grids" / newer / "original", (1_800_000_000, 1_800_000_000))

            groups = {item["product"]: item["createdAt"] for item in cover_planning.pending_groups(root)}
            self.assertLess(datetime.fromisoformat(groups["先生成"]), datetime.fromisoformat("2099-01-01T00:00:00+00:00"))
            self.assertGreater(datetime.fromisoformat(groups["后生成"]), datetime.fromisoformat(groups["先生成"]))

    def test_selected_cells_become_pending_and_keep_their_reference_when_drafted(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary).resolve()
            grid_id = "a" * 32
            product = "1202-测试商品"
            (root / "产品素材" / product).mkdir(parents=True)
            picture = Image.new("RGB", (161, 203))
            for index in range(16):
                row, col = divmod(index, 4)
                picture.paste((col * 60, row * 60, 100),
                              (col * 161 // 4, row * 203 // 4, (col + 1) * 161 // 4, (row + 1) * 203 // 4))
            buffer = BytesIO()
            picture.save(buffer, format="PNG")
            codes = cover_planning.save_grid(root, grid_id, buffer.getvalue())
            self.assertEqual(cover_planning.save_grid(root, grid_id, buffer.getvalue()), codes)
            with Image.open(cover_planning.cell_image(root, grid_id, 16)) as last:
                self.assertEqual(last.size, (41, 51))
                for actual, expected in zip(last.getpixel((20, 20)), (180, 180, 100)):
                    self.assertLess(abs(actual - expected), 4)

            batch, added = cover_planning.register_batch(root, grid_id, product, "突出商品细节", [16, 3])
            self.assertEqual(added, 2)
            self.assertEqual(cover_planning.register_batch(root, grid_id, product, "突出商品细节", [3, 16]), (batch, 0))
            self.assertEqual(cover_planning.register_batch(root, grid_id, product, "突出商品细节", [3]), (batch, 0))
            path = root / ".dashboard" / "batches" / f"{batch}.json"
            saved = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual(sorted(entry["planningInput"]["cell"] for entry in saved["series"]), [3, 16])
            with self.assertRaises(cover_planning.GridConflict):
                cover_planning.register_batch(root, grid_id, "其他商品", "突出商品细节", [1])
            self.assertEqual(cover_planning.pending_groups(root)[0]["product"], product)
            index = Index(root)
            index.sync()
            items = index.snapshot()["series"]
            self.assertEqual({item["planningInput"]["cell"] for item in items}, {3, 16})
            self.assertEqual({item["planningInput"]["code"] for item in items}, {codes[3], codes[16]})
            self.assertEqual({item["name"] for item in items}, {codes[3], codes[16]})
            self.assertTrue(all(item["stage"] == "pending" and "draft" not in item for item in items))

            series_key = next(item["id"] for item in items if item["planningInput"]["cell"] == 3)
            started = index.update_planning([series_key])["series"]
            stages = {item["id"]: item["stage"] for item in started}
            self.assertEqual(stages[series_key], "planning")
            self.assertCountEqual(stages.values(), ["planning", "pending"])

            draft = root / "draft.json"
            draft.write_text(json.dumps({"theme": "使用前后对比", "cover": "摆出商品", "pages": ["封面", "细节"]}), encoding="utf-8")
            with track.locked_directory(root):
                track.save_draft(path, SimpleNamespace(id="s03", draft=draft), json.loads(path.read_text(encoding="utf-8")))
            index.sync()
            items = {item["planningInput"]["cell"]: item for item in index.snapshot()["series"]}
            self.assertEqual(items[3]["stage"], "planned")
            self.assertEqual(items[3]["draft"]["pages"], ["封面", "细节"])
            self.assertNotIn("draft", items[16])
            draft_edit = track.normalize_draft({
                "theme": "新主题", "cover": "摆出商品",
                "pages": [{"purpose": "开场", "visual": "近景", "copy": "无", "references": "P01",
                           "patternRole": "场景钩子"},
                          "细节"],
                "pattern": {"id": "visual-motif-product-echo", "name": "场景意象到商品呼应",
                            "type": "好奇型", "reason": "复用封面意象", "sequence": ["场景钩子", "商品揭晓"]},
            })
            self.assertEqual(draft_edit["pattern"]["id"], "visual-motif-product-echo")
            self.assertEqual(draft_edit["pages"][0]["patternRole"], "场景钩子")
            version = items[3]["draftVersion"]
            updated = next(item for item in index.update_planning([series_key], draft_edit, version)["series"]
                           if item["id"] == series_key)
            self.assertEqual(updated["draft"]["pages"], draft_edit["pages"])
            self.assertEqual(updated["draft"]["pattern"], draft_edit["pattern"])
            self.assertEqual(updated["stage"], "planned")
            with self.assertRaisesRegex(ValueError, "策划已更新"):
                index.update_planning([series_key], draft_edit, version)
            self.assertTrue((root / items[3]["planningInput"]["reference"]).is_file())
            self.assertEqual(cover_planning.register_batch(root, grid_id, product, "突出商品细节", [1, 3]), (batch, 1))
            index.sync()
            items = {item["planningInput"]["cell"]: item for item in index.snapshot()["series"]}
            saved = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual(saved["target"], 3)
            self.assertEqual(set(items), {1, 3, 16})
            self.assertEqual(items[3]["draft"]["pages"], draft_edit["pages"])

    def test_claim_cover_input_across_groups_and_retry(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary).resolve()
            buffer = BytesIO()
            Image.new("RGB", (40, 40)).save(buffer, format="PNG")
            requests = []
            for i in range(3):
                grid_id = f"{i:032x}"
                product = f"商品{i}"
                (root / "产品素材" / product).mkdir(parents=True)
                codes = cover_planning.save_grid(root, grid_id, buffer.getvalue())
                requests.append(dict(gridId=grid_id, product=product, idea=f"创意\n{i}", codes=[codes[2], codes[6]]))

            def run(groups, expected_status):
                text = "\n".join(json.dumps(group, ensure_ascii=False) for group in groups)
                with redirect_stdout(StringIO()) as out, redirect_stderr(StringIO()) as err:
                    self.assertEqual(cover_planning.claim_cover_input(root, text), expected_status)
                if expected_status:
                    self.assertIn("第 2 行", err.getvalue())
                return [json.loads(line) for line in out.getvalue().splitlines()]

            bad = {**requests[1], "codes": requests[0]["codes"]}
            partial = run([requests[0], bad, requests[2]], 1)
            self.assertEqual([entry["batch"] for entry in partial], ["cover-" + requests[i]["gridId"] for i in (0, 2)])
            self.assertEqual([entry["added"] for entry in run(requests, 0)], [0, 2, 0])
            for request, result in zip(requests, run(requests, 0)):
                self.assertEqual(result, dict(batch="cover-" + request["gridId"], series=["s02", "s06"], added=0))
            self.assertEqual(run(requests[:1], 0), [partial[0] | {"added": 0}])
            index = Index(root)
            index.sync()
            items = index.snapshot()["series"]
            self.assertEqual(len(items), 6)
            self.assertEqual({(item["name"], item["product"], item["planningInput"]["idea"], item["stage"])
                              for item in items},
                             {(code, r["product"], r["idea"], "planning") for r in requests for code in r["codes"]})

    def test_agent_claim_starts_only_selected_covers_once(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary).resolve()
            grid_id = "a" * 32
            buffer = BytesIO()
            Image.new("RGB", (40, 40)).save(buffer, format="PNG")
            codes = cover_planning.save_grid(root, grid_id, buffer.getvalue())
            product = "测试商品"
            (root / "产品素材" / product).mkdir(parents=True)
            request = dict(gridId=grid_id, product=product, idea="夜间", codes=[codes[2], codes[3]])
            with self.assertRaises(cover_planning.GridConflict):
                cover_planning.claim_covers(root, {**request, "gridId": "b" * 32})
            self.assertEqual(cover_planning.candidate_codes(root, grid_id, codes), codes)
            result = cover_planning.claim_covers(root, request)
            self.assertEqual(result, {"batch": f"cover-{grid_id}", "series": ["s02", "s03"], "added": 2})
            self.assertEqual(cover_planning.claim_covers(root, request)["added"], 0)
            cover_planning.register_batch(root, grid_id, product, "", [4, 5])
            more = cover_planning.claim_covers(root, {**request, "codes": [codes[3], codes[4], codes[6]]})
            self.assertEqual(more["added"], 1)
            index = Index(root)
            index.sync()
            items = index.snapshot()["series"]
            self.assertEqual(len(items), 5)
            self.assertEqual({item["name"]: item["stage"] for item in items},
                             {codes[i]: "pending" if i == 5 else "planning" for i in range(2, 7)})
            self.assertEqual(set(cover_planning.candidate_codes(root, grid_id, codes)),
                             set(codes) - set(range(2, 7)))

    def test_deleted_planning_series_returns_with_same_code_and_new_job(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary).resolve()
            grid_id = "a" * 32
            buffer = BytesIO()
            Image.new("RGB", (40, 40)).save(buffer, format="PNG")
            codes = cover_planning.save_grid(root, grid_id, buffer.getvalue())
            product = "测试商品"
            (root / "产品素材" / product).mkdir(parents=True)
            with ThreadPoolExecutor(max_workers=2) as executor:
                first = executor.submit(cover_planning.register_batch, root, grid_id, product, "", [1, 2])
                second = executor.submit(cover_planning.register_batch, root, grid_id, product, "", [1, 2])
                self.assertCountEqual([first.result()[1], second.result()[1]], [0, 2])
            candidates = {cell: codes[cell] for cell in range(3, 17)}
            self.assertEqual(cover_planning.candidate_codes(root, grid_id, codes), candidates)

            index = Index(root)
            index.sync()
            first = next(item for item in index.snapshot()["series"] if item["name"] == codes[1])
            result = index.remove_progress(
                {first["id"]: (first["status"], first["updatedAt"])},
                move_to_trash=lambda path: path.rename(root / "deleted-task.json"),
            )
            self.assertEqual(result["failures"], {})
            self.assertEqual([item["name"] for item in result["board"]["series"]], [codes[2]])
            self.assertEqual(cover_planning.candidate_codes(root, grid_id, codes), {1: codes[1], **candidates})
            request = dict(gridId=grid_id, product=product, idea="重新策划", codes=[codes[1], codes[3]])
            result = cover_planning.claim_covers(root, request)
            self.assertEqual(result["series"], ["s01-r2", "s03"])
            self.assertEqual(cover_planning.claim_covers(root, request)["added"], 0)
            index.sync()
            current = {s["name"]: s for s in index.snapshot()["series"]}
            self.assertEqual(set(current), {codes[i] for i in (1, 2, 3)})
            self.assertNotEqual(current[codes[1]]["id"], first["id"])
            self.assertEqual(current[codes[1]]["stage"], "planning")
            self.assertEqual(current[codes[2]]["stage"], "pending")
            manifest = root / ".dashboard/batches" / f"cover-{grid_id}.json"
            entries = {s["id"]: s for s in json.loads(manifest.read_text())["series"]}
            self.assertTrue(entries["s01"]["discardedAt"])
            self.assertNotEqual(entries["s01"]["job"], entries["s01-r2"]["job"])
            self.assertNotEqual(entries["s01"]["coverJob"], entries["s01-r2"]["coverJob"])

    def test_fully_deleted_grid_can_be_replanned_or_trashed(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary).resolve()
            grid_id = "c" * 32
            buffer = BytesIO()
            Image.new("RGB", (40, 40)).save(buffer, format="PNG")
            codes = cover_planning.save_grid(root, grid_id, buffer.getvalue())
            for product in ("原商品", "新商品"):
                (root / "产品素材" / product).mkdir(parents=True)
            request = dict(gridId=grid_id, product="原商品", idea="", codes=list(codes.values()))
            cover_planning.claim_covers(root, request)
            self.assertEqual(cover_planning.pending_groups(root), [])
            index = Index(root)
            index.sync()
            items = index.snapshot()["series"]
            result = index.remove_progress({s["id"]: (s["status"], s["updatedAt"]) for s in items})
            self.assertEqual(result["failures"], {})
            self.assertEqual(cover_planning.pending_groups(root)[0]["id"], grid_id)
            self.assertEqual(cover_planning.candidate_codes(root, grid_id, codes), codes)
            cover_planning.trash_cells(root, grid_id, [2], lambda paths: paths[0].rename(root / "trash.jpg"))
            with self.assertRaises(FileNotFoundError):
                cover_planning.cover_by_code(root, codes[2])
            (root / "产品素材" / "原商品").rmdir()
            result = cover_planning.claim_covers(root, dict(request, product="新商品", codes=[codes[1]]))
            self.assertEqual(result["series"], ["s01-r2"])
            index.sync()
            self.assertEqual([(s["product"], s["name"]) for s in index.snapshot()["series"]], [("新商品", codes[1])])
            self.assertEqual(cover_planning.pending_groups(root)[0]["product"], "新商品")

    def test_backfill_and_concurrent_lookup_keep_globally_unique_codes(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary).resolve()
            grid_ids = ("c" * 32, "d" * 32)
            buffer = BytesIO()
            Image.new("RGB", (40, 40)).save(buffer, format="PNG")
            for grid_id in grid_ids:
                cover_planning.save_grid(root, grid_id, buffer.getvalue())
            (root / ".dashboard" / "cover-catalog.sqlite").unlink()

            with ThreadPoolExecutor(max_workers=4) as executor:
                first, second, retried_first, retried_second = executor.map(
                    lambda grid_id: cover_planning.cover_codes(root, grid_id), (*grid_ids, *grid_ids)
                )
            self.assertEqual(first, retried_first)
            self.assertEqual(second, retried_second)
            self.assertEqual(len(set(first.values()) | set(second.values())), 32)

            cover_planning.backfill_catalog(root)
            found = cover_planning.cover_by_code(root, first[16].lower())
            self.assertEqual((found["code"], found["gridId"], found["cell"]), (first[16], grid_ids[0], 16))
            self.assertTrue((root / found["reference"]).is_file())

    def test_invalid_upload_does_not_publish_a_grid(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary).resolve()
            grid_id = "b" * 32
            with self.assertRaises(ValueError):
                cover_planning.save_grid(root, grid_id, b"invalid image")
            with self.assertRaises(FileNotFoundError):
                cover_planning.require_grid(root, grid_id)

    def test_trashing_candidates_keeps_other_covers_available_and_allows_retry(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary).resolve()
            grid_id = "f" * 32
            product = "测试商品"
            (root / "产品素材" / product).mkdir(parents=True)
            buffer = BytesIO()
            Image.new("RGB", (40, 40)).save(buffer, format="PNG")
            content = buffer.getvalue()
            codes = cover_planning.save_grid(root, grid_id, content)
            trash = root / "trash"
            trash.mkdir()

            def move_first(paths):
                paths[0].rename(trash / paths[0].name)
                raise OSError("模拟移除失败")

            with self.assertLogs("uvicorn.error", level="WARNING"):
                self.assertEqual(cover_planning.trash_cells(root, grid_id, [1, 2], move_first), [1])
            self.assertTrue((trash / "01.jpg").is_file())
            with self.assertLogs("uvicorn.error", level="WARNING"):
                self.assertEqual(cover_planning.trash_cells(root, grid_id, [1, 2], move_first), [1, 2])
            self.assertTrue((trash / "02.jpg").is_file())
            self.assertEqual(cover_planning.save_grid(root, grid_id, content), codes)
            self.assertEqual(cover_planning.available_codes(root, grid_id, codes),
                             {cell: codes[cell] for cell in range(3, 17)})
            with self.assertRaises(FileNotFoundError):
                cover_planning.cover_by_code(root, codes[1])
            with self.assertRaises(FileNotFoundError):
                cover_planning.register_batch(root, grid_id, product, "", [1, 3])
            cover_planning.register_batch(root, grid_id, product, "", [3])
            with self.assertRaises(cover_planning.GridConflict):
                cover_planning.trash_cells(root, grid_id, [3], move_first)
            self.assertEqual(cover_planning.cover_by_code(root, codes[3])["cell"], 3)

            def move_all(paths):
                for path in paths:
                    path.rename(trash / path.name)

            self.assertEqual(cover_planning.trash_cells(root, grid_id, [4], move_all), [4])
            self.assertTrue((trash / "04.jpg").is_file())
