"""Offline editor → saved draft → cover/continuation request integration."""
from pathlib import Path
import shutil
import sys
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

from dashboard import storyboard, track
from dashboard.indexer import Index

ROOT = Path(__file__).resolve().parents[1]
with patch.object(sys, "path", [str(ROOT / ".agents/skills/lingtu-content-inspiration/scripts"), *sys.path]):
    import test_remake_v2 as fixtures
    import remake_workflow as engine


def page(x):
    return dict(purpose="出门前", visual="玄关桌上有随行杯和钥匙", copy="Ready?", references="N01",
                sketch=dict(ratio="9:16", layers=[["cup", "随行杯", x, 65, 34, 43]], textBox=[8, 8, 78, 15]))


class SketchTest(TestCase):
    def test_contract(self):
        for key, value in [("ratio", "4x3"), ("layers", [["cup", "杯", -1, 50, 10, 10]]),
                           ("layers", [["bad", "杯", 1, 2, 50, 40]]), ("textBox", [90, 0, 40, 20])]:
            with self.assertRaises(ValueError):
                storyboard.validate({**page(30)["sketch"], key: value})
        legacy = dict(theme="主题", cover="首图", pages=["无商品"])
        self.assertEqual(track.normalize_draft(legacy), legacy)

    def test_dependency_contract(self):
        pages = [dict(page(25), dependsOn=[]), dict(page(30), dependsOn=[1], waitOnly=[1])]
        draft = dict(theme="主题", cover="封面", pages=pages)
        self.assertEqual(track.normalize_draft(draft), draft)
        for deps in ([1, 1], [0], [2], [3], [True], ["1"], None, []):
            with self.subTest(deps=deps), self.assertRaises(ValueError):
                track.normalize_draft({**draft, "pages": [pages[0], dict(pages[1], dependsOn=deps)]})
        with self.assertRaises(ValueError):
            track.normalize_draft({**draft, "pages": [pages[0], page(50)]})

    def test_planning_to_request(self):
        f = fixtures.ProductionTest()
        f.setUp()
        self.addCleanup(f.doCleanups)
        root = f.root.resolve()
        for file in ("storyboard.py", "scene_art.py", "web/src/sketchShapes.json"):
            target = root / "dashboard" / file
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(ROOT / "dashboard" / file, target)
        production = f.production
        production.root = root / ".work/v2-production"
        production.root.parent.mkdir()
        shutil.copytree(root / "production", production.root)
        work = "trial-s01"
        manifest = root / ".dashboard/batches/trial.json"
        manifest.parent.mkdir(parents=True)
        draft = dict(theme="测试", cover="原稿", pages=[page(61), page(40), page(45)])
        draft["pages"][1]["copy"] = "无"
        entry = dict(id="s01", name="杯子", job=f".work/v2-production/works/{work}",
                     coverJob=f".work/v2-production/jobs/covers/{work}/c001", draft=draft)
        track.save(manifest, dict(id="trial", product="demo", series=[entry], target=1, source="test",
                                  outputDir="交付内容/demo/2026-12-10"))
        index = Index(root)
        index.sync()
        item = index.snapshot()["series"][0]
        variant = dict(idea="玄关", purpose="封面", text="original", prompt="自然光", productVisible=True,
                       selectedCover=str(f.photo))
        production.covers(dict(batch=work, product="dog", productVersion="v1", total=1, test=True,
                               patterns=[dict(id="angles", version="v1", variants=[variant])]))
        locator = dict(batch=work, candidate="c001")
        with patch.object(engine, "BOARD_ROOT", root):
            first = production.stage(locator)
            draft["pages"][0] = page(30)
            for entry, deps in zip(draft["pages"], ([], [], [2])):
                entry["dependsOn"] = deps
            draft["scene"]=dict(room="客厅玄关",light="暖光",cast="此页不应引用角色")
            board = index.update_planning([item["id"]], track.normalize_draft(draft), item["draftVersion"])
            self.assertEqual(board["series"][0]["draft"]["pages"][0]["sketch"], page(30)["sketch"])
            staged = production.stage(locator)
            self.assertNotEqual(first["references"][1], staged["references"][1])
            self.assertEqual([r["role"] for r in staged["references"]], ["product", "sketch", "style"])
            self.assertTrue(production.stage(locator)["reused"])
            job = Path(staged["job"])
            with engine.journal(job) as (_, record):
                for i, ref in enumerate(staged["references"]):
                    path = Path(ref["path"])
                    self.assertEqual(path.stem, engine.sha(path))
                    record["assets"][str(path)] = dict(url=f"https://example.com/{i}", sha256=path.stem)
            args = dict(job=job, page=1)
            engine.execute(SimpleNamespace(command="attempt", reason=None, revision_file=None, **args))
            req = engine.execute(SimpleNamespace(command="request", model="fixture", size="9:16",
                                                  quality="test", resolution="1K", **args))
            body = engine.read_json(req["requestFile"])
            self.assertIn("中心(30%,65%)", body["prompt"])
            self.assertNotIn("Ready?", body["prompt"])
            self.assertIn("系列场景（限本页出镜内容）：客厅玄关",body["prompt"])
            self.assertNotIn("此页不应引用角色",body["prompt"])
            self.assertEqual(storyboard.preview(page(30),True)["sha256"],Path(staged["references"][1]["path"]).stem)
            self.assertEqual(len(body["image_urls"]), 3)
            self.assertEqual(engine.read_json(job / "plan.json")["pages"][0]["text"], "Ready?")
            photo = job / "base.jpg"
            fixtures.Image.new("RGB", (540, 960), "orange").save(photo)
            with engine.journal(job) as (_, journal):
                attempt = journal["pages"][0]["attempts"][0]
                attempt.update(file=dict(path=str(photo), sha256=engine.sha(photo)), submissionStartedAt=fixtures.v2.now())
            layout = job / "layout.json"
            font = ROOT / ".dashboard/fonts/NotoSans.ttf"
            engine.write_private(layout, dict(font=str(font), blocks=[dict(text="Ready?", size=25)]))
            if font.exists():
                engine.execute(SimpleNamespace(command="compose", layout_file=layout, **args))
            else:
                def fake(source, destination, *args, **kwargs):
                    destination.write(source.read_bytes())
                with patch.object(engine, "compose_image", fake):
                    engine.execute(SimpleNamespace(command="compose", layout_file=layout, **args))
            if font.exists():
                (root/".dashboard/fonts").mkdir(exist_ok=True)
                shutil.copyfile(font,root/".dashboard/fonts/NotoSans.ttf")
                engine.write_private(layout,dict(storyboard=True))
                response=engine.execute(SimpleNamespace(command="compose",layout_file=layout,**args))
                report=job/"report.json"
                checks=dict.fromkeys(engine.CHECKS,True)
                comp=dict.fromkeys(["composition","product","pose","continuity","caption"],"pass")
                data=dict(decision="pass",checks=checks,storyboard=comp,imageSha256=response["imageSha256"])
                engine.write_private(report,{k:v for k,v in data.items() if k!="storyboard"})
                with self.assertRaisesRegex(ValueError,"逐项对照"):
                    engine.execute(SimpleNamespace(command="review",report_file=report,**args))
                engine.write_private(report,{**data,"storyboard":dict(comp,pose="deviation")})
                with self.assertRaisesRegex(ValueError,"分镜偏差"):
                    engine.execute(SimpleNamespace(command="review",report_file=report,**args))
                engine.write_private(report,data)
                engine.execute(SimpleNamespace(command="review",report_file=report,**args))
            with engine.journal(job) as (_, journal):
                attempt = journal["pages"][0]["attempts"][0]
                self.assertEqual(attempt["file"]["layout"]["blocks"][0]["box"], [.08, .08, .78, .15])
                attempt["review"] = dict(decision="pass", imageSha256=attempt["file"]["savedSha256"])
            f.start(work, work)
            schedule = production.schedule(dict(id=work))
            self.assertEqual(schedule["ready"], [dict(id=work, page=2)])
            self.assertEqual(schedule["blocked"], [dict(page=3, waitingFor=[2])])
            self.assertEqual(schedule["resume"][0]["item"], locator)
            production.collect(locator)
            self.assertEqual(production.schedule(dict(id=work))["done"], [1])
            follow = production.stage(dict(id=work, page=2))
            spec = engine.read_json(Path(follow["job"]) / "plan.json")["pages"][0]
            self.assertIn("中心(40%,65%)", spec["prompt"])
            self.assertTrue(spec["noOverlay"])
            self.assertNotIn("continuity", [r["role"] for r in spec["references"]])
