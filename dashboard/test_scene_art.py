"""Regression checks for the shared editor/production renderer and its local library."""

import base64
import json
import tempfile
from pathlib import Path
from unittest import TestCase

from dashboard import product_models, storyboard as sb, storyboard_library as lib, track


def page(layers, **props):
    return dict(
        visual="夜间",
        purpose="封面",
        copy="无",
        references="无",
        sketch=dict(ratio="3:4", textBox=[7, 5, 83, 17], layers=layers, **props),
    )


class SceneTests(TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        (self.root / "产品素材/凉被").mkdir(parents=True)
        self.page = page(
            [["product", "薄被", 65, 76, 70, 48], ["hand", "拉回被沿", 22, 72, 44, 25]],
            camera="第一人称",
            details=[{}, dict(art="pull", action="拉动", target=1)],
        )
        self.page["sketch"]["layers"][0].append(product_models.render(self.root, "凉被", "pull")["snapshot"])

    def test_catalog_geometry(self):
        for kind, keys in (("prop", sb.art.PROPS), ("hand", sb.art.HANDS), ("person", sb.art.POSES)):
            drawings = set()
            for key in keys:
                with self.subTest(kind=kind, key=key):
                    art = sb.art.illustration(kind, key, "")
                    sb.check_snapshot(dict(label=key, anchor="平放", shapes=art))
                    drawings.add(tuple(art))
            if kind != "prop":
                self.assertEqual(len(drawings), len(keys))
        for product, count in [("凉被", 7), ("十字架项链", 5), ("背包", 4)]:
            (self.root / "产品素材" / product).mkdir(exist_ok=True)
            views = product_models.catalog(self.root, product)
            self.assertEqual(len(views), count)
            for v in views:
                sb.check_snapshot(v)

    def test_same_pixels_and_caption_free(self):
        p = self.page
        p.update(copy="First line\nSecond line", scene=dict(cast="蓝袖角色", room="蓝墙", product="浅银灰"))
        for ratio in ["1:1", "9:16", "3:4", "4:5", "2:3"]:
            p["sketch"]["ratio"] = ratio
            path, prompt, _ = sb.compile_page(p, self.root)
            with self.subTest(ratio=ratio):
                preview = sb.preview(p, clean=True)
                self.assertEqual(base64.b64decode(preview["image"].split(",")[1]), Path(path).read_bytes())
                self.assertEqual(preview["sha256"], Path(path).stem)
                self.assertNotEqual(sb.preview(p)["sha256"], Path(path).stem)
                self.assertNotIn("First line", prompt)
                for label in ("蓝墙", "第一人称", "拉动薄被", "蓝袖角色", "手持拉起", "浅银灰"):
                    self.assertIn(label, prompt)
        p["sketch"] = page([["prop", "红扇", 50, 50, 60, 60]])["sketch"]
        _, prompt, _ = sb.compile_page(p, self.root)
        self.assertNotIn("蓝袖角色", prompt)
        self.assertNotIn("浅银灰", prompt)

    def test_panel_clipping_and_order(self):
        p = page(
            [["prop", "风扇", 22, 50, 30, 40], ["surface", "蓝墙", 50, 50, 100, 100]],
            panels=[[0, 0, 50, 100, "特写"], [50, 0, 50, 100, "平视"]],
            details=[dict(panel=1, depth="前景"), dict(panel=1, depth="背景")],
        )
        sketch = sb.validate(p["sketch"])
        objects = sb.resolve(sketch)
        self.assertEqual(objects[0]["index"], 1)
        out = sb.paint(sketch, objects)
        self.assertEqual(out.getpixel((550, 200)), (247, 243, 233))
        self.assertNotEqual(out.getpixel((50, 200)), (247, 243, 233))
        self.assertIn("第 2 格为空", sb.checks(p, sketch, objects)["warnings"])
        p["sketch"]["panels"][0][2] = 51
        with self.assertRaises(ValueError):
            sb.validate(p["sketch"])

    def test_contact_and_masks(self):
        p = self.page
        check = lambda: sb.preflight({"pages": [p]})[0]
        self.assertFalse(check()["errors"])
        p["sketch"]["layers"][1][3] = 15
        self.assertIn("未触及", check()["errors"][0])
        p["sketch"]["details"][1]["action"] = "伸向"
        self.assertFalse(check()["errors"])
        p["copy"] = "Test"
        self.assertTrue(check()["warnings"])
        p["sketch"]["details"][1]["target"] = 2
        with self.assertRaises(ValueError):
            check()

    def test_repeated_pages_and_dependency(self):
        human = self.page
        empty = page([["surface", "蓝墙", 50, 50, 100, 100]])
        empty["dependsOn"] = [1]
        draft = {"pages": [human, empty, empty]}
        check = sb.preflight(draft)
        self.assertIn("无人页", check[1]["errors"][0])
        self.assertIn("上一页", check[2]["warnings"][0])
        empty["waitOnly"] = [1]
        self.assertFalse(sb.preflight(draft)[1]["errors"])

    def test_store_and_reuse(self):
        s = self.page["sketch"]
        s["layers"][0][6]["label"] = "特别折角"
        s["layers"][0][6]["shapes"] = ["#223344 1,1 32,50 70,98"]
        s["layers"].append(["prop", "纸飞机", 20, 30, 30, 20])
        s["details"].append(dict(custom=["#eeeeff 1,1 20,70 90,88"]))
        draft = track.normalize_draft(
            dict(scene={"light": "夜拍"}, theme="主题", cover="封面", pages=[self.page])
        )
        directory = self.root / ".dashboard/batches"
        directory.mkdir(parents=True)
        for _ in range(2):
            track.save(directory / "test.json", dict(product="凉被", series=[dict(draft=draft)]))
            lib.save_pattern(self.root, "凉被", draft, "手动收藏")
        result = lib.library(self.root, "凉被")
        self.assertEqual(len(result["patterns"]), 1)
        self.assertEqual([p["name"] for p in result["props"]], ["纸飞机"])
        self.assertEqual(product_models.catalog(self.root, "凉被")[-1]["label"], "特别折角")
        self.assertEqual(list(lib.states(self.root, "其他", [])), [])
        self.assertNotIn("scene", result["patterns"][0])

    def test_invalid_geometry(self):
        for detail in [
            dict(custom=["<svg>"]),
            dict(art="not-real"),
            dict(color="#fff"),
            dict(flip=1),
            dict(panel=1),
            dict(target=1),
            dict(depth="bad"),
            dict(view="bad"),
            dict(locked="yes"),
        ]:
            with self.subTest(detail=detail), self.assertRaises(ValueError):
                sb.validate(page([["prop", "物件", 20, 20, 20, 20]], details=[detail])["sketch"])

    def test_archive_hash(self):
        base = self.root / ".work/v2-production"
        job = base / "jobs/covers/mock/c001"
        work = base / "works/mock"
        for d in (job, work):
            d.mkdir(parents=True)
        path, _, _ = sb.compile_page(self.page, base / "assets")
        (job / "plan.json").write_text(
            json.dumps(dict(pages=[dict(references=[dict(role="sketch", path=path)])]))
        )
        (work / "record.json").write_text(json.dumps(dict(cover=dict(job=str(job)))))
        self.assertEqual(lib.archived(self.root, dict(job=str(work)), 1), Path(path))
        (work / "record.json").write_text(json.dumps(dict(cover=dict(job=str(job), attemptId=2))))
        self.assertIsNone(lib.archived(self.root, dict(job=str(work)), 1))
        spec = json.loads((job / "plan.json").read_text())["pages"][0]
        (job / "job.json").write_text(
            json.dumps(dict(pages=[dict(attempts=[dict(id=1, spec={}), dict(id=2, spec=spec)])]))
        )
        self.assertEqual(lib.archived(self.root, dict(job=str(work)), 1), Path(path))
        Path(path).write_bytes(b"wrong")
        self.assertIsNone(lib.archived(self.root, dict(job=str(work)), 1))
