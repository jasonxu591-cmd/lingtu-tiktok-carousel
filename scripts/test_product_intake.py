from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from PIL import Image

import archive_sample
import product_intake as intake


class IntakeTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve() / "产品素材" / "产品 甲"
        self.raw = self.root / "来源素材"
        self.work = self.root / intake.WORK
        self.raw.mkdir(parents=True)
        Image.new("RGB", (100, 80), "red").save(self.raw / "1.png")

    def run_step(self, command, *extra, fail=False):
        r = subprocess.run([sys.executable, intake.__file__, command, self.root, *extra],
                           capture_output=True, text=True)
        self.assertEqual(r.returncode != 0, fail, r.stdout + r.stderr)
        return r.stdout + r.stderr

    def plan(self, *specs):
        batch = intake.read(self.work / "批次.json")
        path = self.work / batch["analysis"]
        intake.write(path, {"select": list(specs), "confirmed": {"外观": "实拍可见"},
                            "pending": {"材质": "需确认"}, "reshoot": ["背面"]})
        return path

    def build(self):
        self.run_step("build")
        return intake.read(self.work / "待验收.json")["token"]

    def test_first_and_incremental(self):
        shutil.copy2(self.raw / "1.png", self.raw / "副本.png")
        self.run_step("scan")
        batch = intake.read(self.work / "批次.json")
        self.assertEqual(len(batch["images"]), 1)
        self.assertTrue((self.work / batch["sheets"][0]).is_file())
        spec = dict(source="S001", view="正面", pages=["外观"], crop=[0, 0, 70, 60],
                    masks=[[10, 10, 50, 50]])
        self.plan(spec, spec)
        token = self.build()
        self.assertFalse((self.root / intake.INDEX).exists())
        self.run_step("publish", fail=True)
        self.run_step("publish", "--approve", token)
        self.run_step("publish", "--approve", token)
        data = intake.read(self.root / intake.INDEX)
        rows = intake.assets(data)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["dimensions"], [70, 60])
        with Image.open(self.root / rows[0]["path"]) as im:
            self.assertLess(max(im.getpixel((30, 30))), 150)
        data["trashed_assets"] = {"P02": {}}
        intake.write(self.root / intake.INDEX, data)
        catalog = self.root / intake.CATALOG
        intake.write(catalog, catalog.read_text()+"\n人工备注\n")
        self.assertIn("待分析 0", self.run_step("scan"))
        Image.new("RGB", (80, 70), "blue").save(self.raw / "2.jpg")
        self.run_step("scan")
        self.plan(dict(source="S001", view="侧面", pages=["外观", "细节"]))
        self.run_step("publish", "--approve", self.build())
        data = intake.read(self.root / intake.INDEX)
        self.assertEqual(intake.assets(data)[0], rows[0])
        self.assertEqual(data["page_lookup"][0]["optional"], ["P03"])
        self.assertIn("人工备注", catalog.read_text())
        self.assertEqual(catalog.read_text().count("<!-- intake:pages -->"), 1)

    def test_review_guard(self):
        self.run_step("scan")
        spec = dict(source="S001", view="正面", pages=["外观"])
        self.plan(spec)
        old = self.build()
        self.plan(dict(spec, crop=[0, 0, 20, 20]))
        self.run_step("publish", "--approve", old, fail=True)
        new = self.build()
        self.run_step("publish", "--approve", old, fail=True)
        (self.work / "待验收" / new / intake.PREVIEW).write_bytes(b"changed")
        self.run_step("publish", "--approve", new, fail=True)
        self.build()
        (self.raw / "1.png").write_bytes(b"changed")
        self.run_step("publish", "--approve", new, fail=True)
        self.assertFalse((self.root / intake.INDEX).exists())

    def test_pairs_and_bad_input(self):
        Image.new("RGB", (100, 80), "blue").save(self.raw / "2.jpg")
        (self.raw / "2.MOV").write_bytes(b"live")
        (self.raw / "bad.png").write_bytes(b"bad")
        self.assertIn("无法预览", self.run_step("scan"))
        batch = intake.read(self.work / "批次.json")
        self.assertEqual(len(batch["images"]), 2)
        self.assertTrue(batch["files"]["来源素材/2.MOV"]["paired"])
        spec = dict(source="S001", view="对比", pages=["对比"], pair={"source":"S002"})
        self.plan(dict(spec, crop=[0, 0, 600, 1]))
        self.run_step("build", fail=True)
        self.plan(spec)
        self.run_step("publish", "--approve", self.build())
        row = intake.read(self.root / intake.INDEX)["comparison_photos"][0]
        self.assertEqual(len(row["sources"]), 2)
        self.assertEqual(row["dimensions"], [200, 80])

    def test_no_write_on_conflict(self):
        self.run_step("scan")
        self.plan(dict(source="S001", view="正面", pages=["外观"]))
        token = self.build()
        (self.root / intake.CATALOG).write_text("人工修改")
        self.run_step("publish", "--approve", token, fail=True)
        self.assertEqual((self.root / intake.CATALOG).read_text(), "人工修改")
        self.run_step("scan", "来源素材/../", fail=True)


    def test_dashboard_and_rollback(self):
        self.run_step("scan")
        self.plan(dict(source="S001", view="正面", pages=["外观"]))
        token = self.build()
        batch = intake.read(self.work / "批次.json")
        with patch.object(intake.check_library, "check", side_effect=ValueError("校验失败")):
            with self.assertRaises(ValueError):
                intake.publish(self.root, batch, token)
        for path in intake.read(self.work / "待验收.json")["files"]:
            self.assertFalse((self.root / path).exists())
        self.run_step("publish", "--approve", token)
        with patch.object(sys, "path", [str(Path(__file__).resolve().parents[1]/"dashboard"), *sys.path]):
            from product_library import read_products
            product, = read_products(self.root.parent.parent)
        self.assertTrue(product["assets"][0]["available"])
        self.assertEqual(product["routes"][0]["primary"], ["P01"])
        self.assertIn("实拍可见", product["description"])

    @unittest.skipUnless(shutil.which("ffmpeg"), "需要 ffmpeg")
    def test_video(self):
        subprocess.run(["ffmpeg", "-loglevel", "error", "-f", "lavfi", "-i",
                        "color=red:s=80x60:d=1", "-c:v", "mpeg4", str(self.raw / "2.mp4")], check=True)
        self.run_step("scan")
        self.plan(dict(source="S002", seconds=0.3, view="实拍动作", pages=["动作"]))
        self.run_step("publish", "--approve", self.build())
        row = intake.assets(intake.read(self.root / intake.INDEX))[0]
        self.assertEqual(row["dimensions"], [80, 60])
        self.assertEqual(row["processing"]["seconds"], 0.3)

    @unittest.skipUnless(shutil.which("sips"), "需要 macOS sips")
    def test_compress_resume(self):
        big = self.raw / "2.jpg"
        Image.effect_noise((2500, 2200), 120).convert("RGB").save(big, quality=100)
        original = intake.sha(big)
        self.run_step("scan")
        self.assertNotEqual(intake.sha(big), original)
        with Image.open(big) as photo:
            self.assertEqual(max(photo.size), 2048)
        self.plan(dict(source="S002", view="细节", pages=["特写"]))
        self.run_step("scan")
        self.run_step("publish", "--approve", self.build())
        files = intake.read(self.root / intake.RAW)["files"]
        self.assertEqual(files["来源素材/2.jpg"]["original_sha256"], original)

    def test_sample_archive(self):
        self.run_step("scan")
        self.plan(dict(source="S001", view="正面", pages=["外观"]))
        self.run_step("publish", "--approve", self.build())
        sample = self.root.parent.parent / "03.jpg"
        Image.new("RGB", (50, 60), "green").save(sample)
        args = (self.root, sample, "FM-000001 第三页", "待用户确认")
        relative = archive_sample.archive(*args)
        catalog = self.root / intake.CATALOG
        saved = catalog.read_bytes()
        self.assertEqual(archive_sample.archive(*args), relative)
        self.assertEqual(saved, catalog.read_bytes())
        self.assertEqual((self.root / relative).read_bytes(), sample.read_bytes())
        sample.unlink()
        intake.check_library.check(self.root, intake.INDEX)
        self.assertIn("待分析 0", self.run_step("scan"))
        self.assertIn("待分析 0", self.run_step("scan", relative))
        legacy = self.raw / "已验收样片"
        legacy.mkdir()
        shutil.copyfile(self.root / relative, legacy / "03.jpg")
        self.assertIn("待分析 0", self.run_step("scan"))
        Image.new("RGB", (20, 20), "purple").save(sample)
        with self.assertRaises(ValueError):
            archive_sample.archive(*args)
        self.assertEqual(saved, catalog.read_bytes())
        invalid = saved + b"\n[bad](../../03.jpg)\n"
        catalog.write_bytes(invalid)
        with self.assertRaisesRegex(ValueError, "路径超出"):
            archive_sample.archive(self.root, sample, "另一张", "待确认")
        self.assertEqual(catalog.read_bytes(), invalid)
        self.assertEqual(len(list((self.raw / "生成样片").iterdir())), 1)

    def test_paged_overview(self):
        for i in range(25):
            Image.new("RGB", (12, 12), (i, 1, 2)).save(self.raw / f"tile-{i}.png")
        self.run_step("scan")
        self.assertEqual(len(intake.read(self.work / "批次.json")["sheets"]), 2)


if __name__ == "__main__":
    unittest.main()
